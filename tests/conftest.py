from __future__ import annotations
import os
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert
from app.core import db as db_module
from app.core.security import mint_token
from app.llm.client import ScriptedLLMClient
from app.main import create_app
from app.models import Base, User

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/AgentChatTest",
)

SEED_USERS = [
    {"id": 1, "org_id": 1, "email": "a1@org1.test"},
    {"id": 2, "org_id": 1, "email": "a2@org1.test"},
    {"id": 3, "org_id": 1, "email": "a3@org1.test"},
    {"id": 4, "org_id": 2, "email": "b1@org2.test"},
    {"id": 5, "org_id": 2, "email": "b2@org2.test"},
    {"id": 6, "org_id": 2, "email": "b3@org2.test"},
]


@pytest_asyncio.fixture
async def engine():
    eng = db_module.build_engine(TEST_DATABASE_URL)
    db_module.configure(eng)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with eng.begin() as conn:
        await conn.execute(insert(User.__table__), SEED_USERS)
    yield eng
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await eng.dispose()


@pytest.fixture
def llm():
    return ScriptedLLMClient()


@pytest_asyncio.fixture
async def client(engine, llm):
    app = create_app(llm=llm)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def auth(user_id: int, org_id: int) -> dict:
    return {"Authorization": f"Bearer {mint_token(user_id, org_id)}"}
