"""Public publications router — no authentication required.

Exposes published articles for the public-facing publications slideshow.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ArticleModel, ArticleStatus, ArticleResponse
from app.core.database import get_session

router = APIRouter(prefix="/api/v1/publications", tags=["publications"])


@router.get("", response_model=list[ArticleResponse])
async def public_publications(
    skip: int = 0,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
):
    """Return published articles for the public publications page. No auth required."""
    stmt = (
        select(ArticleModel)
        .where(ArticleModel.status == ArticleStatus.PUBLISHED)
        .order_by(ArticleModel.published_at.desc())
        .offset(skip)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return [ArticleResponse.model_validate(a) for a in result.scalars().all()]
