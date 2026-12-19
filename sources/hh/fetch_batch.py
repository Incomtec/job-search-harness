#!/usr/bin/env python3
"""Пакетная выкачка полных текстов hh по списку id (вежливо, с паузами)."""
import json, os, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "full", "2026-12-17")
os.makedirs(OUT, exist_ok=True)

ids = {}
for name in ["raw_reloc_2026-12-17.json", "raw_moscow_2026-12-17.json",
             "raw_rfremote_2026-12-17.json"]:
    for v in json.load(open(os.path.join(BASE, name))):
        ids.setdefault(v["id"], v)

todo = [vid for vid in ids if not os.path.exists(os.path.join(OUT, f"{vid}.json"))]
print(f"всего {len(ids)}, уже скачано {len(ids)-len(todo)}, осталось {len(todo)}", flush=True)

ok = fail = 0
for i, vid in enumerate(todo, 1):
    dest = os.path.join(OUT, f"{vid}.json")
    r = subprocess.run([sys.executable, os.path.join(BASE, "hh_fetch.py"),
                        "fetch", vid], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip().startswith("{"):
        with open(dest, "w", encoding="utf-8") as f:
            f.write(r.stdout)
        ok += 1
    else:
        fail += 1
        print(f"FAIL {vid}: {r.stderr.strip()[:200]}", flush=True)
    if i % 10 == 0:
        print(f"прогресс {i}/{len(todo)} (ok={ok} fail={fail})", flush=True)
    time.sleep(1.5)

print(f"ГОТОВО: ok={ok} fail={fail}", flush=True)
