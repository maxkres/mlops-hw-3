from experiment import *


def request(i):
    start = time.perf_counter()
    row = dict(i=i, first=None, status="error", version=version)
    q = [
        "Какой у меня тариф?",
        "Пройдёт ли файл 200 МиБ на Team?",
        "Какой статус у T100?",
    ][i % 3]
    row["q"] = q
    try:
        with httpx.stream(
            "POST",
            root + "/chat",
            headers={"Authorization": "Bearer " + token("alice", uid())},
            json=dict(text=q),
            timeout=60,
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                obj = json.loads(line[5:])
                if "start" in obj:
                    row["id"] = obj["start"]
                if obj.get("text", "").strip() and row["first"] == None:
                    row["first"] = time.perf_counter() - start
                if "end" in obj:
                    row["status"] = obj["end"]
    except Exception as e:
        row["error"] = str(e)
    row["seconds"] = time.perf_counter() - start
    if "id" in row:
        row["trace"] = sql("select trace from requests where id=%s", row["id"])[0][
            "trace"
        ]
    return row


def load(n):
    with ThreadPoolExecutor(n) as pool:
        warm = list(pool.map(request, range(3)))
        start = time.perf_counter()
        rows = list(pool.map(request, range(30)))
        seconds = time.perf_counter() - start
        Path("results").mkdir(exist_ok=True)
        Path(f"results/load-{version}-{n}.json").write_text(
            dump(dict(warmup=warm, rows=rows, seconds=seconds))
        )
        print(n, seconds, flush=True)


if __name__ == "__main__":
    for n in sys.argv[1:]:
        load(int(n))
