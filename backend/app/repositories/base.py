import uuid
from typing import Any, Generic, TypeVar

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

ModelT = TypeVar("ModelT")


class UserScopedRepository(Generic[ModelT]):
    """Generic async repository enforcing strict tenant isolation via user_id."""

    def __init__(self, session: AsyncSession, model: type[ModelT], user_id: uuid.UUID) -> None:
        self.session = session
        self.model = model
        self.user_id = user_id

    def _base_query(self) -> Any:
        return select(self.model).where(self.model.user_id == self.user_id)  # type: ignore[attr-defined]

    async def get_by_id(self, entity_id: uuid.UUID) -> ModelT | None:
        stmt = self._base_query().where(self.model.id == entity_id)  # type: ignore[attr-defined]
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(self, limit: int = 100, offset: int = 0) -> list[ModelT]:
        stmt = self._base_query().limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(self, **kwargs: Any) -> ModelT:
        kwargs["user_id"] = self.user_id
        instance = self.model(**kwargs)
        self.session.add(instance)
        await self.session.flush()
        await self.session.refresh(instance)
        return instance

    async def update(self, entity_id: uuid.UUID, **kwargs: Any) -> ModelT | None:
        instance = await self.get_by_id(entity_id)
        if instance is None:
            return None

        for key, value in kwargs.items():
            if key in {"id", "user_id"}:
                continue
            if hasattr(instance, key):
                setattr(instance, key, value)

        await self.session.flush()
        await self.session.refresh(instance)
        return instance

    async def delete(self, entity_id: uuid.UUID) -> bool:
        stmt = delete(self.model).where(
            self.model.id == entity_id,  # type: ignore[attr-defined]
            self.model.user_id == self.user_id,  # type: ignore[attr-defined]
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return (result.rowcount or 0) > 0
