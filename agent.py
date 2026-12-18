from common import *
from service import Draft, Account, Status, Ticket
import asyncio, httpx, rag, time
from fastapi import FastAPI, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from contextlib import aclosing

os.environ["NO_PROXY"] = "localhost,127.0.0.1,service," + os.getenv("NO_PROXY", "")
os.environ["no_proxy"] = os.environ["NO_PROXY"]
app = FastAPI()
cfg = json.loads(Path("config.json").read_text())
version = os.getenv("CONFIG", "baseline")
api = os.getenv("API", "http://service:8000")
llm = "https://api.deepseek.com"
headers = {"Authorization": "Bearer " + os.getenv("LLM_API_KEY", "")}
now = time.perf_counter
slots = asyncio.Semaphore(cfg["parallel"])
busy = set()


class Empty(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_max_length=500, str_min_length=1
    )


class Search(Empty):
    query: str


class Service(Empty):
    service_id: Literal["auth", "upload", "search"]


class Lookup(Empty):
    ticket_id: str = Field(pattern="^T[a-zA-Z0-9]+$")


class Message(Empty):
    text: str = Field(max_length=1500)
    sid: str = "main"
    key: str = Field(default_factory=uid)


class Memory(Empty):
    k: str
    val: str | None


class Confirm(Empty):
    proposal: str
    key: str


schemas = {
    "search_knowledge": Search,
    "get_account": Empty,
    "get_ticket": Lookup,
    "get_service_status": Service,
    "draft": Draft,
}
results = {
    "get_account": Account,
    "get_ticket": Ticket,
    "get_service_status": Status,
    "create_ticket": Ticket,
}


def elapsed(t):
    return round(now() - t, 4)


def price(usage):
    a, b, c = cfg["usd_per_million"]
    hit = usage.get("prompt_cache_hit_tokens", 0)
    return (
        hit * a + (usage["prompt_tokens"] - hit) * b + usage["completion_tokens"] * c
    ) / 1e6


async def generate(client, messages, tr, plan):
    for i in range(cfg["attempts"]):
        if len(tr["llm"]) >= cfg["calls"] or len(dump(messages)) > cfg["input_chars"]:
            raise OverflowError
        limit = cfg["output"] - sum(x["budget"] for x in tr["llm"])
        if limit < 1:
            raise OverflowError
        params = dict(
            model=cfg["model"],
            thinking={"type": "disabled"},
            temperature=cfg["temperature"],
            max_tokens=min(270 if plan else 500, limit),
            stream=True,
            stream_options={"include_usage": True},
        )
        if plan:
            params["response_format"] = {"type": "json_object"}
        record = dict(
            params=params,
            attempt=i + 1,
            budget=params["max_tokens"],
            state="error",
            ttft=None,
            usd=None,
            reason="нет usage",
        )
        tr["llm"].append(record)
        start = now()
        try:
            async with client.stream(
                "POST",
                llm + "/chat/completions",
                headers=headers,
                json=dict(**params, messages=messages),
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    if line[5:].strip() == "[DONE]":
                        record["state"] = "done"
                        return
                    data = json.loads(line[5:])
                    if usage := data.get("usage"):
                        record.update(
                            usage=usage,
                            usd=price(usage),
                            budget=usage["completion_tokens"],
                            reason=None,
                        )
                    for x in data["choices"]:
                        if x["finish_reason"] == "length":
                            raise OverflowError
                        if chunk := x["delta"].get("content"):
                            if record["ttft"] is None and chunk.strip():
                                record["ttft"] = elapsed(start)
                            yield chunk
                raise httpx.ReadError("incomplete")
        except httpx.HTTPError as e:
            code = getattr(getattr(e, "response", None), "status_code", 0)
            record["error"] = code or type(e).__name__
            if (
                record["ttft"] != None
                or i + 1 == cfg["attempts"]
                or (code and code < 500 and code != 429)
            ):
                raise
            await asyncio.sleep(0.2)
        finally:
            record["seconds"] = elapsed(start)


async def remote(client, u, name, args, log):
    for i in range(cfg["attempts"]):
        try:
            r = await client.request(
                "POST" if name == "create_ticket" else "GET",
                api + "/" + name,
                params=args,
                headers={"Authorization": "Bearer " + token(u["user_id"], u["space"])},
                timeout=4,
            )
            log.append(r.status_code)
            if r.status_code < 500:
                if r.is_error:
                    raise HTTPException(r.status_code)
                return results[name].model_validate(r.json()).model_dump()
        except httpx.HTTPError as e:
            log.append(type(e).__name__)
    raise HTTPException(503)


@app.post("/confirm")
async def confirm(m: Confirm, lose: bool = False, u=Depends(auth)):
    log = []
    start = now()
    async with httpx.AsyncClient() as c:
        result = await remote(
            c, u, "create_ticket", dict(**m.model_dump(), lose=lose), log
        )
    return dict(
        id=uid(),
        tool="create_ticket",
        config=version,
        result=result,
        attempts=log,
        seconds=elapsed(start),
    )


@app.post("/memory")
def memory(m: Memory, u=Depends(auth)):
    return rag.remember(u["owner"], m.k, m.val)


async def tool(client, name, args, u, m, tr):
    start = now()
    item = dict(name=name, args=args, attempts=[])
    tr["tools"].append(item)
    try:
        args = schemas[name].model_validate(args).model_dump()
        if name == "search_knowledge":
            item["result"] = rag.search(args["query"], u, cfg["top_k"])
        elif name == "draft":
            pid = uid()
            with db() as c:
                c.execute(
                    "update proposals set valid=false where owner=%s and sid=%s",
                    (u["owner"], m.sid),
                )
                c.execute(
                    "insert into proposals(id,owner,sid,body) values(%s,%s,%s,%s)",
                    (pid, u["owner"], m.sid, dump(args)),
                )
            item["result"] = dict(proposal=pid, **args)
        else:
            item["result"] = await remote(client, u, name, args, item["attempts"])
    except (ValueError, KeyError, HTTPException, psycopg.Error) as e:
        item["error"] = getattr(e, "status_code", type(e).__name__)
    finally:
        item["seconds"] = elapsed(start)


def messages(prompt, data):
    return [dict(role="system", content=prompt), dict(role="user", content=dump(data))]


def event(name, value):
    return "data: " + dump({name: value}) + "\n\n"


async def run(m, u, rid, t):
    owner = u["owner"]
    tr = dict(
        id=rid,
        config=version,
        index="e5-v1",
        filters=[u["tenant_id"], u["role"], "current"],
        llm=[],
        tools=[],
        ttft=None,
    )
    answer = ""
    status = "cancelled"
    try:
        yield event("start", rid)
        async with (
            asyncio.timeout(max(0.01, cfg["timeout"] - elapsed(t))),
            slots,
            httpx.AsyncClient(timeout=15) as client,
        ):
            h = now()
            hist = sql(
                "select question,left(answer,650) as answer from requests where owner=%s and sid=%s and status='done' and historic order by started desc limit 2",
                owner,
                m.sid,
            )
            tr["history_s"] = elapsed(h)
            h = now()
            mem = rag.recall(owner, m.text)
            tr["memory_s"] = elapsed(h)
            ctx = dict(
                history=hist[::-1],
                memory=mem,
                question=m.text,
                organization=u["tenant_id"],
            )
            tr["context"] = ctx
            raw = "".join(
                [
                    s
                    async for s in generate(
                        client, messages(cfg[version] + cfg["plan"], ctx), tr, True
                    )
                ]
            )
            actions = json.loads(raw)["actions"]
            if not isinstance(actions, list) or len(actions) > cfg["tools"]:
                raise OverflowError
            seen = set()
            for a in actions:
                name = a["name"]
                if name in seen:
                    raise OverflowError
                seen.add(name)
                yield event("tool", name)
                await tool(client, name, a.get("args", {}), u, m, tr)
            ctx["results"] = tr["tools"]
            for item in tr["tools"]:
                if item["name"] == "draft" and "result" in item:
                    yield event("proposal", item["result"])
            async with aclosing(
                generate(client, messages(cfg["answer"], ctx), tr, False)
            ) as chunks:
                async for s in chunks:
                    if s.strip() and tr["ttft"] == None:
                        tr["ttft"] = elapsed(t)
                    answer += s
                    yield event("text", s)
            if not answer.strip():
                raise ValueError()
            status = "done"
    except Exception as e:
        status = "limit" if isinstance(e, (OverflowError, TimeoutError)) else "error"
        tr["error"] = type(e).__name__
    finally:
        tr["total"] = elapsed(t)
        busy.discard((owner, m.sid))
        sql(
            "update requests set answer=%s,status=%s,trace=%s where id=%s",
            answer,
            status,
            dump(tr),
            rid,
        )
    yield event("end", status)


@app.post("/chat")
async def chat(m: Message, u=Depends(auth)):
    t = now()
    pair = (u["owner"], m.sid)
    old = sql("select * from requests where owner=%s and k=%s", u["owner"], m.key)
    if old:
        x = old[0]
        if (x["question"], x["sid"], x["status"]) != (m.text, m.sid, "done"):
            raise HTTPException(409)
        return StreamingResponse(
            iter(
                [
                    event("start", x["id"]),
                    event("text", x["answer"]),
                    event("end", "done"),
                ]
            ),
            media_type="text/event-stream",
        )
    if pair in busy:
        raise HTTPException(409)
    rid = uid()
    sql(
        "insert into requests(id,owner,sid,k,question,status,config) values(%s,%s,%s,%s,%s,'running',%s)",
        rid,
        *pair,
        m.key,
        m.text,
        version,
    )
    busy.add(pair)
    return StreamingResponse(run(m, u, rid, t), media_type="text/event-stream")


@app.get("/traces")
def traces(u=Depends(auth)):
    return sql(
        "select id,status,answer,trace from requests where owner=%s order by started desc limit 10",
        u["owner"],
    )


@app.get("/health")
async def health():
    async with httpx.AsyncClient() as c:
        out = dict(
            db=sql("select count(*) from docs"),
            embedding=len(json.loads(rag.vector("query: test"))),
            service=(await c.get(api + "/health")).status_code,
            config=version,
        )
        try:
            out["llm"] = (await c.get(llm + "/models", headers=headers)).status_code
        except httpx.HTTPError:
            out["llm"] = "offline"
        return out
