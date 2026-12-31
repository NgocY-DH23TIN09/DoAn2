from backend.database import settings_collection

MODULES = (
    "employees", "documents", "tasks", "meetings", "approvals",
    "document_archive", "assistant", "reports",
)
ACTIONS = ("view", "add", "edit", "delete")

FULL_ACCESS = {module: list(ACTIONS) for module in MODULES}
DEFAULT_PERMISSIONS = {
    "admin": {},
    "manager": FULL_ACCESS,
    "employee": {"approvals": ["view", "add", "edit"]},
}
LEGACY_DEFAULT_PERMISSIONS = {
    "employee": {
        "documents": ["view"],
        "tasks": ["view", "edit"],
        "meetings": ["view"],
        "document_archive": ["view"],
        "assistant": ["view"],
    },
}


def system_config() -> dict:
    return settings_collection.find_one({"_id": "global_config"}, {"_id": 0}) or {}


def _normalize_permissions(value) -> dict[str, list[str]]:
    if isinstance(value, list):
        selected = set(value)
        return {
            module: list(ACTIONS)
            for module in MODULES
            if module in selected
        }
    if not isinstance(value, dict):
        return {}
    normalized = {}
    for module in MODULES:
        module_value = value.get(module)
        if isinstance(module_value, list):
            normalized[module] = [action for action in module_value if action in ACTIONS]
        elif isinstance(module_value, dict):
            normalized[module] = [
                action for action in ACTIONS if module_value.get(action) is True
            ]
    return normalized


def effective_permissions(user: dict | None) -> dict[str, list[str]]:
    if not user:
        return {}
    role = user.get("role", "employee")
    if role == "manager":
        return {module: list(ACTIONS) for module in MODULES}
    if role == "admin":
        return {}

    override = user.get("permissions")
    if isinstance(override, dict):
        normalized = _normalize_permissions(override)
        if role == "employee" and "approvals" not in override:
            normalized["approvals"] = ["view", "add", "edit"]
        return normalized

    role_permissions_config = system_config().get("permissions", {})
    if isinstance(role_permissions_config, dict) and role in role_permissions_config:
        return _normalize_permissions(role_permissions_config[role])
    return {
        module: list(actions)
        for module, actions in DEFAULT_PERMISSIONS.get(role, {}).items()
    }


def modules_for(role: str, user: dict | None = None) -> list[str]:
    if user is None:
        user = {"role": role}
    permissions = effective_permissions(user)
    return [module for module in MODULES if permissions.get(module)]


def has_permission(user: dict, module: str, action: str) -> bool:
    if module == "schedules":
        return action in ACTIONS
    if action not in ACTIONS or module not in MODULES:
        return False
    if user.get("role") == "manager":
        return True
    if user.get("role") == "admin":
        return False
    return action in effective_permissions(user).get(module, [])
