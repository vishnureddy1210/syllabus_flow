import jwt
from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

RATE_LIMIT_DETAIL = (
    "You've reached the hourly limit for this action. "
    "Please wait a few minutes and try again."
)


def get_rate_limit_key(request: Request) -> str:
    """Key rate limits by Clerk user_id when present, falling back to client IP."""
    state_user_id = getattr(request.state, "user_id", None)
    if state_user_id:
        return f"user:{state_user_id}"

    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        if token:
            try:
                # Keying only (never used for authorization; get_current_user verifies signature)
                claims = jwt.decode(token, options={"verify_signature": False})
                sub = claims.get("sub")
                if sub:
                    return f"user:{sub}"
            except jwt.PyJWTError:
                pass

    forwarded_for = request.headers.get("x-forwarded-for") or request.headers.get("X-Forwarded-For")
    if forwarded_for:
        first_ip = forwarded_for.split(",", 1)[0].strip()
        if first_ip:
            return f"ip:{first_ip}"

    return f"ip:{get_remote_address(request)}"


limiter = Limiter(key_func=get_rate_limit_key)


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Return a clean 429 JSON payload (CORSMiddleware wraps exception responses)."""
    headers: dict[str, str] = {}
    retry_after = getattr(exc, "retry_after", None)
    if retry_after:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        status_code=429,
        content={"detail": RATE_LIMIT_DETAIL},
        headers=headers,
    )
