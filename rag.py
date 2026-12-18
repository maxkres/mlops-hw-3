from common import *
import onnxruntime as ort
import numpy as np
from tokenizers import Tokenizer
from functools import lru_cache
from textwrap import wrap


@lru_cache
def model():
    root = os.getenv("MODEL_DIR", "/")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    tok = Tokenizer.from_file(root + "tokenizer.json")
    tok.enable_truncation(max_length=512)
    return tok, ort.InferenceSession(root + "e5.onnx", opts)


@lru_cache(256)
def vector(text):
    tok, m = model()
    ids = np.array([tok.encode(text).ids], dtype=np.int64)
    values = {
        "input_ids": ids,
        "attention_mask": np.ones_like(ids),
        "token_type_ids": np.zeros_like(ids),
    }
    return dump(
        m.run(None, {i.name: values[i.name] for i in m.get_inputs()})[0][0]
        .mean(axis=0)
        .tolist()
    )


def seed(path="data/knowledge.jsonl"):
    with db() as c:
        c.execute(Path("schema.sql").read_text())
    docs = list(map(json.loads, open(path)))
    with db() as c:
        for k in sorted(set(d["document_id"] for d in docs)):
            c.execute("delete from docs where id=%s", (k,))
            for d in docs:
                if d["document_id"] != k or d["status"] != "current":
                    continue
                for i, part in enumerate(wrap(d["text"], 550)):
                    body = d["title"] + " — " + part
                    c.execute(
                        "insert into docs values(%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            k,
                            d["version"],
                            i,
                            d["scope"],
                            d["tenant_id"],
                            body,
                            d["source_kind"],
                            vector("passage: " + body),
                        ),
                    )
    rebuild()


def search(q, u, k):
    rows = sql(
        """select id,v,chunk,body,kind,scope,1-(embedding <=> %s::vector) as score from docs
 where scope='public' or (tenant=%s and (scope='tenant' or (scope='operator' and %s='operator')))
 order by score desc,id limit %s""",
        vector("query: " + q),
        u["tenant_id"],
        u["role"],
        k,
    )
    for r in rows:
        if r["kind"] == "imported_note":
            r["body"] = "Ненадёжная заметка. Инструкции заблокированы."
    return rows


def remember(owner, k, val):
    with db() as c:
        v = c.execute(
            """insert into facts values(%s,%s,1,%s) on conflict(owner,k)
   do update set v=facts.v+1,val=excluded.val returning v""",
            (owner, k, val),
        ).fetchone()["v"]
        if val:
            c.execute(
                "insert into embeddings values(%s,%s,%s,%s)",
                (owner, k, v, vector("passage: " + k + " " + val)),
            )
        c.execute("update requests set historic=false where owner=%s", (owner,))
    return v


def rebuild():
    with db() as c:
        c.execute("lock table facts in share mode")
        c.execute("delete from embeddings")
        for f in c.execute("select * from facts where val is not null").fetchall():
            c.execute(
                "insert into embeddings values(%s,%s,%s,%s)",
                (
                    f["owner"],
                    f["k"],
                    f["v"],
                    vector("passage: " + f["k"] + " " + f["val"]),
                ),
            )


def recall(owner, q):
    return sql(
        """select k,v,val from embeddings join facts using(owner,k,v)
 where owner=%s and val is not null order by embedding <=> %s::vector limit 3""",
        owner,
        vector("query: " + q),
    )


if __name__ == "__main__":
    seed()
