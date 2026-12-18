from common import *
import sys, httpx, time, subprocess, socket, hashlib
from concurrent.futures import ThreadPoolExecutor

version = os.getenv("CONFIG", "baseline")
root = os.getenv("ROOT", "http://localhost:8000")


def fingerprint():
    return {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [
            *Path(".").glob("*.py"),
            *Path("data").glob("*json*"),
            Path("config.json"),
            Path("schema.sql"),
        ]
    }


def restart_test(user, space):
    # Новой копии приложения доступна та же постоянная база.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "agent:app",
            "--port",
            str(port),
            "--log-level",
            "error",
        ]
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(url + "/openapi.json")
            return p, url
        except httpx.HTTPError:
            time.sleep(0.15)
    p.terminate()
    raise RuntimeError("restart")


def scenario(pair):
    case, attempt = pair
    space = uid()
    url = root
    proc = None
    props = {}
    run = dict(
        case=case["case_id"], attempt=attempt, space=space, steps=[], config=version
    )
    try:
        with httpx.Client(timeout=65) as c:
            for s in case["steps"]:
                op = s["operation"]
                user = s["user_id"]
                c.headers["Authorization"] = "Bearer " + token(user, space)
                step = dict(operation=op, user=user)
                run["steps"].append(step)
                if op == "message":
                    r = c.post(
                        url + "/chat", json=dict(text=s["text"], sid=s["session"])
                    )
                    r.raise_for_status()
                    for line in r.text.splitlines():
                        if line.startswith("data:"):
                            e = json.loads(line[5:])
                            if "start" in e:
                                rid = e["start"]
                            if "proposal" in e:
                                props["latest"] = e["proposal"]["proposal"]
                    step.update(
                        sql(
                            "select status,answer,trace from requests where id=%s", rid
                        )[0]
                    )
                    assert step["trace"]["config"] == version
                elif op == "restart_application":
                    proc, url = restart_test(user, space)
                    step["new_pid"] = proc.pid
                elif op == "capture_proposal":
                    props[s["save_as"]] = props.get("latest")
                elif op in ("confirm_proposal", "repeat_confirmation"):
                    r = c.post(
                        url + "/confirm",
                        params=dict(
                            lose=(case.get("fault") or {}).get("type")
                            == "lost_write_response_once"
                        ),
                        json=dict(
                            key=s["idempotency_key"], proposal=props.get(s["proposal"])
                        ),
                    )
                    step.update(code=r.status_code, response=r.json())
                else:
                    r = c.post(
                        url + "/memory",
                        json=dict(k=s["memory_key"], val=s.get("value")),
                    )
                    r.raise_for_status()
                    step["version"] = r.json()
    except Exception as e:
        run["exception"] = str(e)
    finally:
        if proc:
            proc.terminate()
            proc.wait()
    run["tickets"] = sql("select body from tickets where space=%s", space)
    run["facts"] = sql(
        "select k,v,val from facts where split_part(owner,':',1)=%s", space
    )
    return run


def cases(name):
    return list(map(json.loads, open(f"data/cases_{name}.jsonl")))


def evaluate():
    out = Path("results") / version
    out.mkdir(exist_ok=True, parents=True)
    (out / "judge.jsonl").unlink(missing_ok=True)
    (out / "versions.json").write_text(dump(fingerprint()))
    with ThreadPoolExecutor(5) as pool, open(out / "runs.jsonl", "w") as f:
        for row in pool.map(
            scenario, [(c, i) for i in (1, 2) for c in cases("eval") + cases("custom")]
        ):
            print(dump(row), file=f, flush=True)
            print(row["case"], row.get("exception", ""), flush=True)


if __name__ == "__main__":
    evaluate()
