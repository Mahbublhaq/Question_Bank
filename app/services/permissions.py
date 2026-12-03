"""Role -> permission map. Checked on the server for every protected request."""

PERMISSIONS = {
    "super_admin": {"*"},
    "admin": {"users.manage", "users.view", "audit.view", "curriculum.manage", "exams.manage",
              "questions.view", "questions.moderate", "system.view"},
    "operator": {"exams.manage", "questions.view", "submissions.view_all", "submissions.review", "papers.build", "ai.use"},
    "head_teacher": {"questions.view", "papers.approve", "papers.view", "submissions.view_all"},
    "teacher": {"questions.view", "questions.create", "papers.draft", "ai.use"},
}

# Roles an actor is allowed to create/modify
MANAGEABLE_ROLES = {
    "super_admin": {"super_admin", "admin", "operator", "head_teacher", "teacher"},
    "admin": {"operator", "head_teacher", "teacher"},
}


def has_permission(role, perm):
    perms = PERMISSIONS.get(role, set())
    return "*" in perms or perm in perms


def can_manage_role(actor_role, target_role):
    return target_role in MANAGEABLE_ROLES.get(actor_role, set())
