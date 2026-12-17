from functools import wraps
from flask import abort
from flask_login import current_user, login_required


def permission_required(code):
    def decorate(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.has_permission(code):
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorate


def can_access_factory(factory_id):
    return current_user.has_permission("*") or any(f.id == factory_id for f in current_user.factories)
