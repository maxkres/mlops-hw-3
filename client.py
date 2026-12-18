import sys, httpx
from common import *

root = os.getenv("ROOT", "http://127.0.0.1:8000")


def client(user="alice", space="live"):
    return httpx.Client(
        base_url=root,
        headers={"Authorization": "Bearer " + token(user, space)},
        timeout=60,
        trust_env=False,
    )


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    with client(os.getenv("USER_ID", "alice")) as c:
        if cmd == "chat":
            with c.stream(
                "POST",
                "/chat",
                json=dict(text=args[0], sid=args[1] if len(args) > 1 else "main"),
            ) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    e = json.loads(line[5:])
                    if "text" in e:
                        print(e["text"], end="", flush=True)
                    else:
                        print("\n" + dump(e))
        elif cmd == "memory":
            print(
                c.post(
                    "/memory",
                    json=dict(k=args[0], val=args[1] if len(args) > 1 else None),
                ).json()
            )
        elif cmd == "confirm":
            print(c.post("/confirm", json=dict(proposal=args[0], key=args[0])).json())
        elif cmd == "health":
            h = c.get("/health").json()
            print(h)
            assert h["service"] == 200 and h["embedding"] == 384
        elif cmd == "trace":
            for row in c.get("/traces").json():
                print(row["id"], row["status"])
                if not args or row["id"] == args[0]:
                    print(json.dumps(row["trace"], ensure_ascii=False, indent=2))
