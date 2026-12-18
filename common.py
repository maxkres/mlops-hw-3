import os, json, hmac, uuid
from pathlib import Path
from fastapi import HTTPException, Header
import psycopg
from psycopg.rows import dict_row

state = json.loads(Path("data/service_state.json").read_text())
users = {x["user_id"]: x for x in state["identities"]}


def uid():
    return uuid.uuid4().hex


def dump(x):
    return json.dumps(x, ensure_ascii=False, default=str)


def db():
    return psycopg.connect(
        os.getenv("DSN", "postgresql://postgres:nimbus@db/postgres"),
        row_factory=dict_row,
        connect_timeout=3,
    )


def sql(q, *args):
    with db() as c:
        cur = c.execute(q, args or None)
        return cur.fetchall() if cur.description else []


def token(user, space="live"):
    payload = space + "." + user
    return (
        payload
        + "."
        + hmac.digest(
            os.environ["AUTH_SECRET"].encode(), payload.encode(), "sha256"
        ).hex()
    )


def auth(authorization: str = Header()):
    try:
        space, user, _ = authorization.removeprefix("Bearer ").split(".")
        if user in users and hmac.compare_digest(
            authorization, "Bearer " + token(user, space)
        ):
            return dict(**users[user], space=space, owner=space + ":" + user)
    except ValueError:
        pass
    raise HTTPException(401)
