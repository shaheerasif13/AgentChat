from __future__ import annotations
from app.llm.client import AgentReply
from tests.conftest import auth


async def _create_config(client, user_id=1, org_id=1, initial=None):
    r = await client.post(
        "/search-configurations",
        json={"initial_criteria": initial or {}},
        headers=auth(user_id, org_id),
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_create_seeds_v1(client):
    sc_id = await _create_config(client, initial={"min_revenue": 1})
    r = await client.get(f"/search-configurations/{sc_id}/criteria", headers=auth(1, 1))
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == 1
    assert body["content"] == {"min_revenue": 1}
    assert r.headers["ETag"] == '"1"'

    rv = await client.get(
        f"/search-configurations/{sc_id}/criteria/versions", headers=auth(1, 1)
    )
    versions = rv.json()
    assert len(versions) == 1
    assert versions[0]["source"] == "initial"


async def test_turn_with_patch_applies_and_links(client, llm):
    sc_id = await _create_config(client)
    llm.script.append(
        AgentReply(reply="Set revenue.", criteria_patch={"min_revenue": 5})
    )

    r = await client.post(
        f"/search-configurations/{sc_id}/chat",
        json={"content": "min revenue 5"},
        headers=auth(1, 1),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["criteria_version_after"] == 2
    user_msg_id = body["user_message"]["id"]
    assert body["agent_message"]["metadata"]["applied_criteria_patch"] is True

    # Invariant 4: pointer == MAX(version) and content reflects the patch
    c = (
        await client.get(f"/search-configurations/{sc_id}/criteria", headers=auth(1, 1))
    ).json()
    assert c["version"] == 2
    assert c["content"] == {"min_revenue": 5}

    # Version row links back to the causing user message
    v2 = (
        await client.get(
            f"/search-configurations/{sc_id}/criteria/versions/2", headers=auth(1, 1)
        )
    ).json()
    assert v2["source"] == "agent_edit"
    assert v2["caused_by_message_id"] == user_msg_id
    assert v2["diff"] == {"min_revenue": 5}


async def test_turn_without_patch_writes_reply_only(client, llm):
    sc_id = await _create_config(client)
    llm.script.append(AgentReply(reply="Just chatting.", criteria_patch=None))

    r = await client.post(
        f"/search-configurations/{sc_id}/chat",
        json={"content": "hello"},
        headers=auth(1, 1),
    )
    assert r.status_code == 200
    body = r.json()
    assert body["criteria_version_after"] is None
    assert body["agent_message"]["metadata"]["applied_criteria_patch"] is False

    # No new version was written
    versions = (
        await client.get(
            f"/search-configurations/{sc_id}/criteria/versions", headers=auth(1, 1)
        )
    ).json()
    assert len(versions) == 1


async def test_invariant_1_user_message_survives_llm_failure(client, llm):
    """502 on LLM raise, but the user message is already persisted (Invariant 1)."""
    sc_id = await _create_config(client)
    llm.script.append(RuntimeError("model exploded"))

    r = await client.post(
        f"/search-configurations/{sc_id}/chat",
        json={"content": "boom"},
        headers=auth(1, 1),
    )
    assert r.status_code == 502
    assert r.json()["code"] == "llm_unavailable"

    msgs = (
        await client.get(f"/search-configurations/{sc_id}/chat", headers=auth(1, 1))
    ).json()["items"]
    assert [m["content"] for m in msgs] == ["boom"]
    assert msgs[0]["role"] == "user"

    # No version written pointer still v1
    versions = (
        await client.get(
            f"/search-configurations/{sc_id}/criteria/versions", headers=auth(1, 1)
        )
    ).json()
    assert len(versions) == 1


async def test_invariant_3_dense_monotonic(client, llm):
    sc_id = await _create_config(client)
    for i in range(1, 4):
        llm.script.append(AgentReply(reply=f"edit {i}", criteria_patch={"n": i}))
        r = await client.post(
            f"/search-configurations/{sc_id}/chat",
            json={"content": f"set {i}"},
            headers=auth(1, 1),
        )
        assert r.status_code == 200

    versions = (
        await client.get(
            f"/search-configurations/{sc_id}/criteria/versions", headers=auth(1, 1)
        )
    ).json()
    nums = sorted(v["version"] for v in versions)
    assert nums == [1, 2, 3, 4]  # dense, no gaps


async def test_isolation_403_other_org(client, llm):
    sc_id = await _create_config(client, user_id=1, org_id=1)
    # user 4 is in org 2 so forbidden
    r = await client.get(f"/search-configurations/{sc_id}/criteria", headers=auth(4, 2))
    assert r.status_code == 403
    assert r.json()["code"] == "forbidden"

    # And a write attempt is rejected
    llm.script.append(AgentReply(reply="x", criteria_patch={"a": 1}))
    r = await client.post(
        f"/search-configurations/{sc_id}/chat",
        json={"content": "x"},
        headers=auth(4, 2),
    )
    assert r.status_code == 403


async def test_missing_config_404(client):
    r = await client.get("/search-configurations/999999/criteria", headers=auth(1, 1))
    assert r.status_code == 404


async def test_missing_token_401(client):
    r = await client.get("/search-configurations/1/criteria")
    assert r.status_code == 401


async def test_pagination(client, llm):
    sc_id = await _create_config(client)
    # produce 10 user+agent messages = 20 rows
    for i in range(10):
        llm.script.append(AgentReply(reply=f"r{i}", criteria_patch=None))
        await client.post(
            f"/search-configurations/{sc_id}/chat",
            json={"content": f"m{i}"},
            headers=auth(1, 1),
        )

    seen = []
    cursor = None
    pages = 0
    while True:
        params = {"limit": 7}
        if cursor is not None:
            params["cursor"] = cursor
        page = (
            await client.get(
                f"/search-configurations/{sc_id}/chat",
                params=params,
                headers=auth(1, 1),
            )
        ).json()
        seen.extend(m["id"] for m in page["items"])
        pages += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break
        assert pages < 10

    assert len(seen) == 20
    assert seen == sorted(seen)
    assert len(set(seen)) == 20


async def test_revert_writes_forward(client, llm):
    sc_id = await _create_config(client, initial={})
    llm.script.append(AgentReply(reply="a", criteria_patch={"min_revenue": 5}))
    await client.post(
        f"/search-configurations/{sc_id}/chat",
        json={"content": "a"},
        headers=auth(1, 1),
    )
    llm.script.append(AgentReply(reply="b", criteria_patch={"min_revenue": 50}))
    await client.post(
        f"/search-configurations/{sc_id}/chat",
        json={"content": "b"},
        headers=auth(1, 1),
    )

    # current is v3 (=50) Revert to v2 (=5).
    r = await client.post(
        f"/search-configurations/{sc_id}/criteria/revert/2", headers=auth(2, 1)
    )
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == 4
    assert body["content"] == {"min_revenue": 5}

    # History preserved: v3 still exists with the old value
    v3 = (
        await client.get(
            f"/search-configurations/{sc_id}/criteria/versions/3", headers=auth(1, 1)
        )
    ).json()
    assert v3["content"] == {"min_revenue": 50}
    v4 = (
        await client.get(
            f"/search-configurations/{sc_id}/criteria/versions/4", headers=auth(1, 1)
        )
    ).json()
    assert v4["source"] == "manual_revert"
    assert v4["caused_by_message_id"] is None

    # A system message records the revert
    msgs = (
        await client.get(f"/search-configurations/{sc_id}/chat", headers=auth(1, 1))
    ).json()["items"]
    assert any(m["role"] == "system" and "Reverted" in m["content"] for m in msgs)


async def test_revert_unknown_version_404(client):
    sc_id = await _create_config(client)
    r = await client.post(
        f"/search-configurations/{sc_id}/criteria/revert/99", headers=auth(1, 1)
    )
    assert r.status_code == 404
