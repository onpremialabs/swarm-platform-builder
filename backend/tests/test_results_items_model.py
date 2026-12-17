"""SPEC-033 / T21.1: ficha del estudio y datos de resultados con huella."""
import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(ROOT_DIR / 'tests' / 'test_results_items.db').as_posix()}"

from sqlalchemy import select  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import ArticleModel, ArticleResultsItemModel, UserModel, UserRole, content_sha256  # noqa: E402

POLICY = ROOT_DIR.parent / "docs" / "governance" / "data-retention.md"


@pytest_asyncio.fixture
async def db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _article(session) -> ArticleModel:
    user = UserModel(email=f"{uuid4().hex[:6]}@x.test", full_name="A", hashed_password=hash_password("x" * 12), is_active=True,
                     role=UserRole.REDACTOR)
    session.add(user)
    await session.flush()
    art = ArticleModel(title="t", author_id=user.id)
    session.add(art)
    await session.flush()
    return art


def test_hash_is_canonical_and_sensitive_to_content():
    a = content_sha256({"columns": ["a"], "rows": [[1]]})
    assert a == content_sha256({"rows": [[1]], "columns": ["a"]})
    assert a != content_sha256({"columns": ["a"], "rows": [[2]]})
    assert len(a) == 64


@pytest.mark.asyncio
async def test_brief_and_items_persist_and_key_is_unique(db):
    async with AsyncSessionLocal() as s:
        art = await _article(s)
        art.study_brief = {"study_type": "rct", "reporting_guide": "CONSORT", "question": "¿Q?"}
        content = {"value": 0.91, "unit": "AUC"}
        s.add(ArticleResultsItemModel(article_id=art.id, item_key="M1", kind="metric", label="AUC",
                                      content=content, content_sha256=content_sha256(content)))
        await s.commit()
        art_id = art.id
    async with AsyncSessionLocal() as s:
        art = await s.get(ArticleModel, art_id)
        assert art.study_brief["reporting_guide"] == "CONSORT"
        item = (await s.execute(select(ArticleResultsItemModel))).scalar_one()
        assert item.content_sha256 == content_sha256(item.content)
        s.add(ArticleResultsItemModel(article_id=art_id, item_key="M1", kind="metric", label="dup",
                                      content={}, content_sha256="0" * 64))
        with pytest.raises(IntegrityError):
            await s.commit()


@pytest.mark.asyncio
async def test_kind_is_constrained(db):
    async with AsyncSessionLocal() as s:
        art = await _article(s)
        s.add(ArticleResultsItemModel(article_id=art.id, item_key="X1", kind="bogus", label="",
                                      content={}, content_sha256="0" * 64))
        with pytest.raises(IntegrityError):
            await s.commit()


def test_retention_policy_documents_the_new_table():
    assert "article_results_items" in POLICY.read_text(encoding="utf-8")
