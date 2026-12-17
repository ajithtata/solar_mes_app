import json
from flask import has_request_context
from flask_login import current_user
from ..extensions import db
from ..models import AuditLog


def record(
    action, entity, entity_id=None, details=None, factory_id=None, actor_id=None
):
    user_id = actor_id or (
        current_user.id
        if has_request_context() and current_user.is_authenticated
        else None
    )
    row = AuditLog(
        user_id=user_id,
        factory_id=factory_id,
        action=action,
        entity_type=entity,
        entity_id=entity_id,
        details=json.dumps(details or {}, default=str, sort_keys=True),
    )
    db.session.add(row)
    return row
