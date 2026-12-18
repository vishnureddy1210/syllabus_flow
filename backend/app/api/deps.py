import time

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import clerk_jwt_verifier
from app.models.all_models import AcademicProfile, User

bearer_scheme = HTTPBearer(auto_error=False)

# In-memory cache of synced users keyed by (bind_id, clerk_user_id) -> (User, cached_at)
_USER_CACHE_TTL_SECONDS = 300.0
_user_cache: dict[tuple[int, str], tuple[User, float]] = {}


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Verify Clerk JWT and upsert user + academic_profile in PostgreSQL."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = await clerk_jwt_verifier.verify_token(credentials.credentials)
    clerk_user_id = payload.get("sub")
    if not clerk_user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject claim",
            headers={"WWW-Authenticate": "Bearer"},
        )

    email = payload.get("email")
    full_name = payload.get("name")
    if not full_name:
        first_name = payload.get("first_name") or ""
        last_name = payload.get("last_name") or ""
        combined = f"{first_name} {last_name}".strip()
        full_name = combined or None
    avatar_url = payload.get("picture")

    bind_id = id(db.get_bind())
    cache_key = (bind_id, clerk_user_id)
    now = time.monotonic()
    cached = _user_cache.get(cache_key)
    if cached is not None:
        cached_user, cached_at = cached
        if (now - cached_at) < _USER_CACHE_TTL_SECONDS:
            email_unchanged = email is None or email == cached_user.email
            name_unchanged = full_name is None or full_name == cached_user.full_name
            avatar_unchanged = avatar_url is None or avatar_url == cached_user.avatar_url
            if email_unchanged and name_unchanged and avatar_unchanged:
                return cached_user

    user_stmt = (
        pg_insert(User)
        .values(
            clerk_user_id=clerk_user_id,
            email=email,
            full_name=full_name,
            avatar_url=avatar_url,
        )
        .on_conflict_do_update(
            index_elements=[User.clerk_user_id],
            set_={
                "email": func.coalesce(email, User.email),
                "full_name": func.coalesce(full_name, User.full_name),
                "avatar_url": func.coalesce(avatar_url, User.avatar_url),
                "updated_at": func.now(),
            },
        )
        .returning(User)
    )
    result = await db.execute(user_stmt)
    user = result.scalar_one()

    profile_stmt = (
        pg_insert(AcademicProfile)
        .values(user_id=user.id)
        .on_conflict_do_nothing(index_elements=[AcademicProfile.user_id])
    )
    await db.execute(profile_stmt)
    await db.commit()

    # Cache detached snapshot of user attributes so subsequent requests skip 2 writes + commit
    cached_snapshot = User(
        id=user.id,
        clerk_user_id=user.clerk_user_id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        is_active=user.is_active,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )
    _user_cache[cache_key] = (cached_snapshot, now)

    return user
