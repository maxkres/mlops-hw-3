from pathlib import Path
import json, numpy as np

for p in sorted(Path("results").glob("load-*.json")):
    d = json.loads(p.read_text())
    rows = d["rows"]
    print(
        p.name,
        len(rows),
        sum(r["status"] == "done" for r in rows),
        round(len(rows) / d["seconds"], 3),
        "req/s",
    )
    for k in ("first", "seconds"):
        print(k, np.percentile([r[k] for r in rows if r[k] != None], [50, 95]).round(3))
    print(
        "USD",
        sum(l["usd"] or 0 for r in rows for l in r.get("trace", {}).get("llm", [])),
    )
