from __future__ import annotations
from dataclasses import dataclass
from app.core import db as db_module
from app.llm.client import AgentReply
from app.models import CriteriaVersionSource
from app.repository import repository as repo
from tests.conftest import auth


@dataclass
class RacingLLMClient:
    """On call, simulate a concurrent writer, then return a patch."""

    sc_id: int
    reply: AgentReply

    async def call(self, **kwargs):
        # Concurrent writer bumps the version in its own committed transaction.
        async with db_module.unit_of_work() as uow:
            criteria = await repo.get_criteria_by_sc(uow.session, self.sc_id)
            new_version = await repo.bump_criteria_if_version(
                uow.session,
                criteria_id=criteria.id,
                expected_version=criteria.version,
                new_content={"raced": True},
                updated_by_user_id=2,
            )
            await repo.insert_version(
                uow.session,
                criteria_id=criteria.id,
                version=new_version,
                content={"raced": True},
                diff={"raced": True},
                editor_user_id=2,
                source=CriteriaVersionSource.agent_edit,
                caused_by_message_id=None,
            )
        return self.reply


async def test_version_race_returns_409(engine, llm):
    # Build a config first using the default scripted client
    from app.main import create_app
    from httpx import ASGITransport, AsyncClient

    app = create_app(llm=llm)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post(
            "/search-configurations", json={"initial_criteria": {}}, headers=auth(1, 1)
        )
        sc_id = r.json()["id"]

        # Swap in the racing client and fire the turn
        app.state.llm = RacingLLMClient(
            sc_id=sc_id,
            reply=AgentReply(reply="late", criteria_patch={"min_revenue": 5}),
        )
        r = await client.post(
            f"/search-configurations/{sc_id}/chat",
            json={"content": "go"},
            headers=auth(1, 1),
        )
        assert r.status_code == 409
        assert r.json()["code"] == "version_conflict"

        # The racer's edit is present (v2 = raced), but OUR patch wrote nothing
        # no agent message, and the latest version is the racer's, not ours
        versions = (
            await client.get(
                f"/search-configurations/{sc_id}/criteria/versions", headers=auth(1, 1)
            )
        ).json()
        assert [v["version"] for v in versions] == [2, 1]
        v2 = (
            await client.get(
                f"/search-configurations/{sc_id}/criteria/versions/2",
                headers=auth(1, 1),
            )
        ).json()
        assert v2["content"] == {"raced": True}

        # Invariant 1 still holds: our user message survived
        msgs = (
            await client.get(f"/search-configurations/{sc_id}/chat", headers=auth(1, 1))
        ).json()["items"]
        assert any(m["content"] == "go" and m["role"] == "user" for m in msgs)
        # No agent message was written for the conflicted turn
        assert not any(m["role"] == "agent" for m in msgs)
