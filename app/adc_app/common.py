from fastapi import Request
from .security import authenticate, require_role, revalidate_write, public_password
from .db import command, audit


def current_user(request: Request):
    return authenticate(request.app.state.db, request)


def mutate(request, user, operation, body, roles, action):
    db = request.app.state.db
    secret_operation = operation == "user.create" or operation.startswith("user.password_reset:")
    payload = body.model_dump(exclude={"password"} if secret_operation else set())
    now = db.settings.stamp()
    with db.write() as c:
        # Recheck after obtaining the write lock: reset/logout may have revoked
        # the session since the request dependency authenticated it.
        fresh = revalidate_write(c, request, user)
        require_role(fresh, *roles)
        if secret_operation: public_password(db.settings, body.password)
        def execute():
            result = action(c, fresh, now)
            audit(c, fresh, operation, operation.split(":")[0], result.get("id", ""),
                  {"result": result}, now)
            return result
        return command(c, fresh, operation, body.request_key, payload, now, execute,
                       secret=body.password if secret_operation else None)
