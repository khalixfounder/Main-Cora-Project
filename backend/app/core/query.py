from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import Pagination


async def paginate(session: AsyncSession, stmt: Select, page: Pagination, schema) -> dict:
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = (await session.scalars(stmt.limit(page.limit).offset(page.offset))).all()
    return {
        "items": [schema.model_validate(r) for r in rows],
        "total": total or 0,
        "limit": page.limit,
        "offset": page.offset,
    }


def like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
