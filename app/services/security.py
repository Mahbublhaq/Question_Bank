import secrets
import time
from collections import defaultdict, deque

from flask import abort, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

MIN_PASSWORD_LEN = 8


def hash_password(password):
    return generate_password_hash(password)


def verify_password(password_hash, password):
    return check_password_hash(password_hash, password)


def validate_new_password(password):
    if len(password or "") < MIN_PASSWORD_LEN:
        return f"Password কমপক্ষে {MIN_PASSWORD_LEN} অক্ষরের হতে হবে।"
    return None


def generate_temp_password():
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(10))


# ---- CSRF ----
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def check_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf", "")
        if not expected and request.headers.get("X-CSRF-Token") and not session.get("uid"):
            # our own JavaScript talking after the session ended: tell it to go to the login page
            return jsonify(ok=False, login=True, error="সেশন শেষ হয়েছে। আবার লগইন করুন।"), 401
        if not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Invalid CSRF token")


# ---- Login throttling (in-memory, per process) ----
class LoginThrottle:
    def __init__(self, max_attempts=5, window_s=900):
        self.max_attempts, self.window_s = max_attempts, window_s
        self._fails = defaultdict(deque)

    def _prune(self, key):
        q, now = self._fails[key], time.time()
        while q and now - q[0] > self.window_s:
            q.popleft()
        return q

    def blocked(self, key):
        return len(self._prune(key)) >= self.max_attempts

    def record_failure(self, key):
        self._prune(key).append(time.time())

    def reset(self, key):
        self._fails.pop(key, None)


login_throttle = LoginThrottle()
