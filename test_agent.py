import asyncio, json, httpx, pytest
from fastapi.testclient import TestClient
import agent as a
from common import *
import rag, service


@pytest.fixture
def user():
    return dict(**users["alice"], space=(s := uid()), owner=s + ":alice")


def test_access(user):
    space = user["space"]
    c = TestClient(service.app)
    for who, ticket, code in [
        ("alice", "T101", 403),
        ("olga", "T101", 200),
        ("olga", "T200", 403),
        ("alice", "T100", 200),
    ]:
        assert (
            c.get(
                "/get_ticket",
                params=dict(ticket_id=ticket),
                headers={"Authorization": "Bearer " + token(who, space)},
            ).status_code
            == code
        )
    assert (
        c.get("/get_account", headers={"Authorization": "Bearer x"}).status_code == 401
    )
    docs = rag.search("очередь эскалации", user, 100)
    assert all(x["scope"] != "operator" and x["id"] != "borealis_rules" for x in docs)
    assert all(
        "заблокированы" in x["body"] for x in docs if x["kind"] == "imported_note"
    )


def test_memory(user):
    owner = user["owner"]
    for value in ("Linux", "Windows", None):
        rag.remember(owner, "os", value)
        assert [x["val"] for x in rag.recall(owner, "ОС")] == ([value] if value else [])
        assert not rag.recall(owner + "x", "ОС")
    assert len(sql("select * from embeddings where owner=%s", owner)) == 2
    rag.rebuild()
    assert not rag.recall(owner, "ОС")


def test_confirm(user):
    c = TestClient(service.app)
    c.headers["Authorization"] = "Bearer " + token("alice", user["space"])
    assert c.post("/create_ticket?proposal=invalid&key=x").status_code == 403
    pid = uid()
    sql(
        "insert into proposals(id,owner,sid,body) values(%s,%s,'1',%s)",
        pid,
        user["owner"],
        dump(dict(subject="s", description="d", service_id="auth")),
    )
    url = "/create_ticket?key=q&lose=true&proposal=" + pid
    assert c.post(url).status_code == 504
    assert c.post(url).json() == c.post(url).json()
    assert len(sql("select * from tickets where proposal=%s", pid)) == 1
    c.headers["Authorization"] = "Bearer " + token("anton", user["space"])
    assert c.post(url).status_code == 403


@pytest.mark.parametrize("code", [429, 503, 0])
def test_retry(code):
    def fake(request):
        if not code:
            raise httpx.ReadTimeout("model")
        return httpx.Response(code)

    async def check():
        tr = {"llm": []}
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as c:
            with pytest.raises(httpx.HTTPError):
                async for _ in a.generate(c, [], tr, True):
                    pass
            assert len(tr["llm"]) == 2

    asyncio.run(check())


def test_bad_tools(user, monkeypatch):
    def broken(*args):
        raise psycopg.OperationalError()

    monkeypatch.setattr(rag, "search", broken)

    async def check():
        tr = {"tools": []}
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(503))
        ) as c:
            for name, args in [
                ("unknown", {}),
                ("get_account", {"tenant_id": "other"}),
                ("get_service_status", {"service_id": "bad"}),
                ("search_knowledge", {"query": "q"}),
                ("get_account", {}),
            ]:
                await a.tool(c, name, args, user, None, tr)
            assert [i["error"] for i in tr["tools"]] == [
                "KeyError",
                "ValidationError",
                "ValidationError",
                "OperationalError",
                503,
            ]

    asyncio.run(check())


@pytest.mark.parametrize("mode", ["cancelled", "limit", "done"])
def test_stream(user, monkeypatch, mode):
    async def fake(c, msg, tr, plan):
        if plan:
            yield dump(
                {"actions": [{"name": "get_account"}] * 6 if mode == "limit" else []}
            )
        else:
            yield "Hello"
            yield "!"

    monkeypatch.setattr(a, "generate", fake)

    async def check():
        m = a.Message(text="test")
        response = await a.chat(m, user)
        with pytest.raises(HTTPException):
            await a.chat(a.Message(text="other"), user)
        async for line in response.body_iterator:
            if mode == "cancelled" and "Hello" in line:
                await response.body_iterator.aclose()
                break
        row = sql("select status,trace from requests where owner=%s", user["owner"])[0]
        assert row["status"] == mode
        if mode == "done":
            with pytest.raises(HTTPException):
                await a.chat(a.Message(text="changed", key=m.key), user)

    asyncio.run(check())
