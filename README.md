# Smart Question Bank

Flask + Neon PostgreSQL (two databases: main and logs).

## Run
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    copy .env.example .env        (then fill SECRET_KEY, MAIN_DATABASE_URL, LOGS_DATABASE_URL, GEMINI_API_KEY)
    flask --app run.py create-superadmin
    python run.py
Tests: `python -m pytest -q`

## Useful settings (.env)
- IDLE_TIMEOUT_SECONDS=60   log out after this many idle seconds (0 = never)
- SCHOOL_NAME=...           printed on question papers
- GEMINI_API_KEY=...        OCR and the "Educare AI Assistant"
- AI_USER_DAILY_LIMIT / OCR_USER_DAILY_LIMIT  per person daily limits

## First steps after login (Super Admin)
Dashboard -> "শুরু করার ধাপ": add subjects, create teachers/operators, give them subjects/classes, create an exam.
