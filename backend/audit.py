from datetime import datetime, timezone
from typing import Any

from backend.database import audit_logs_collection


def record_audit(
    actor: dict,
    action: str,
    entity_type: str,
    entity_id: str,
    *,
    changes: dict[str, Any] | None = None,
    detail: str | None = None,
) -> None:
    audit_logs_collection.insert_one({
        "actor_id": actor.get("id", ""),
        "actor_name": actor.get("full_name", ""),
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "changes": changes or {},
        "detail": detail,
        "result": "success",
        "created_at": datetime.now(timezone.utc),
    })
