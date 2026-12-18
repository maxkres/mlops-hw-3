from client import *
from experiment import scenario, cases
import rag, tempfile


def update():
    doc = json.loads(open("data/knowledge.jsonl").readline())
    doc.update(document_id="demo-" + uid(), status="current")
    try:
        with tempfile.NamedTemporaryFile(mode="w") as f:
            for v in (1, 2):
                doc.update(version=v, text="Учебная квота " + str(v))
                f.seek(0)
                f.truncate()
                f.write(dump(doc))
                f.flush()
                rag.seed(f.name)
                found = [
                    d
                    for d in rag.search("Учебная квота", users["alice"], 100)
                    if d["id"] == doc["document_id"]
                ]
                print(found)
                assert len(found) == 1 and found[0]["v"] == v
    finally:
        sql("delete from docs where id=%s", doc["document_id"])


if __name__ == "__main__":
    if sys.argv[1] == "update":
        update()
    elif sys.argv[1] == "rollback":
        with client("alice", "demo") as c:
            rows = c.get("/traces").json()
            text = (
                "Какой у меня тариф?" if not rows else "Повтори мой предыдущий вопрос."
            )
            r = c.post("/chat", json=dict(text=text, sid="rollback"))
            r.raise_for_status()
            tr = c.get("/traces").json()[0]
            assert tr["status"] == "done"
            print(dump(tr))
    else:
        print(dump(scenario((cases("eval")[int(sys.argv[1]) - 1], 1))))
