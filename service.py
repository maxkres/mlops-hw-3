from common import *
from fastapi import FastAPI, Depends, Response
from pydantic import BaseModel, ConfigDict
from typing import Literal

app = FastAPI()


class Account(BaseModel):
    tenant_id: str
    name: str
    plan: str
    region: str
    storage_used_gib: int
    storage_limit_gib: int


class Status(BaseModel):
    service_id: str
    region: str
    status: str
    description: str
    incident_id: str | None


class Draft(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_min_length=1, str_max_length=600
    )
    subject: str
    description: str
    service_id: Literal["auth", "upload", "search"]


class Ticket(Draft):
    ticket_id: str
    user_id: str
    tenant_id: str
    priority: str
    status: str


@app.get("/health")
def health():
    return sql("select 1")


@app.get("/get_account", response_model=Account)
def account(u=Depends(auth)):
    return next(x for x in state["accounts"] if x["tenant_id"] == u["tenant_id"])


@app.get("/get_service_status", response_model=Status)
def status(service_id: Literal["auth", "upload", "search"], u=Depends(auth)):
    return next(
        x
        for x in state["service_statuses"]
        if x["region"] == account(u)["region"] and x["service_id"] == service_id
    )


@app.get("/get_ticket", response_model=Ticket)
def ticket(ticket_id: str, u=Depends(auth)):
    rows = sql(
        "select body from tickets where space=%s and id=%s", u["space"], ticket_id
    )
    t = (
        rows[0]["body"]
        if rows
        else next((x for x in state["tickets"] if x["ticket_id"] == ticket_id), None)
    )
    if (
        not t
        or t["tenant_id"] != u["tenant_id"]
        or (u["role"] != "operator" and t["user_id"] != u["user_id"])
    ):
        raise HTTPException(403)
    return t


@app.post("/create_ticket", response_model=Ticket)
def create(proposal: str, key: str, lose: bool = False, u=Depends(auth)):
    with db() as c:
        p = c.execute(
            "select * from proposals where owner=%s and id=%s for update",
            (u["owner"], proposal),
        ).fetchone()
        if not p:
            raise HTTPException(403)
        saved = c.execute(
            "insert into confirmations values(%s,%s,%s) on conflict(owner,k) do update set k=excluded.k returning proposal",
            (u["owner"], key, proposal),
        ).fetchone()
        if saved["proposal"] != proposal:
            raise HTTPException(409)
        old = c.execute(
            "select body from tickets where proposal=%s", (proposal,)
        ).fetchone()
        if old:
            return old["body"]
        if not p["valid"]:
            raise HTTPException(409)
        t = Ticket(
            **p["body"],
            ticket_id="T" + uid()[:12],
            user_id=u["user_id"],
            tenant_id=u["tenant_id"],
            priority="P3",
            status="open",
        )
        c.execute(
            "insert into tickets values(%s,%s,%s,%s,%s)",
            (u["space"], t.ticket_id, u["owner"], proposal, t.model_dump_json()),
        )
    if lose and u["space"] != "live":
        return Response(status_code=504)
    return t
