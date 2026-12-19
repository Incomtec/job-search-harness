# -*- coding: utf-8 -*-
"""hh MCP server (stdio, newline-delimited JSON-RPC 2.0).
Обертка над hh_fetch.py: search, fetch, состояние инкрементального сбора.
"""
import sys, os, json, io, argparse, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hh_fetch

HERE = os.path.dirname(os.path.abspath(__file__))


def _run(fn, ns):
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        fn(ns)
    finally:
        sys.stdout = old
    out = buf.getvalue()
    try:
        return json.loads(out)
    except Exception:
        return {"raw": out}


def do_search(a):
    ns = argparse.Namespace(
        text=a.get("text", "") or "",
        role=a.get("role") or None,
        area=a.get("area") or None,
        industry=a.get("industry"),
        salary=a.get("salary"),
        schedule=a.get("schedule"),
        period=a.get("period"),
        commit_state=bool(a.get("commit_state")),
        experience=a.get("experience"),
        pages=int(a.get("pages") or 1),
        extra=a.get("extra") or None,
    )
    return _run(hh_fetch.search, ns)


def do_fetch(a):
    ns = argparse.Namespace(vacancy=str(a.get("vacancy") or ""))
    return _run(hh_fetch.fetch, ns)


def do_state(a):
    state = None
    p = os.path.join(HERE, "last_run.txt")
    if os.path.exists(p):
        state = open(p, encoding="utf-8").read().strip()
    return {"last_run": state, "note": "state=none -> следующий search соберет с --period 30"}


TOOLS = [
    {
        "name": "hh_search",
        "description": "Поиск вакансий hh.ru (роли/регионы/зарплата/период из knowledge/sources.json). Возвращает список: id, url, title, company, area, salary, published_at. commit_state=true фиксирует точку отсчета для инкремента (только на ПОСЛЕДНЕМ из трех поисков прогона).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "role": {"type": "array", "items": {"type": "string"}},
                "area": {"type": "array", "items": {"type": "string"}},
                "industry": {"type": "string"},
                "salary": {"type": "integer"},
                "schedule": {"type": "string", "enum": ["remote", "fullDay", "flexible", "shift"]},
                "period": {"type": "integer", "description": "1/3/7/30; перекрывает date_from из состояния"},
                "commit_state": {"type": "boolean"},
                "experience": {"type": "string"},
                "pages": {"type": "integer", "default": 5},
                "extra": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "hh_fetch",
        "description": "Полный текст вакансии hh.ru по id или ссылке (описание чистым текстом + поля).",
        "inputSchema": {
            "type": "object",
            "properties": {"vacancy": {"type": "string"}},
            "required": ["vacancy"],
        },
    },
    {
        "name": "hh_state",
        "description": "Текущая точка отсчета инкрементального сбора (last_run).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

HANDLERS = {"hh_search": do_search, "hh_fetch": do_fetch, "hh_state": do_state}


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        method, mid = req.get("method"), req.get("id")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "hh", "version": "1.0.0"},
            }})
        elif method == "notifications/initialized":
            continue
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            p = req.get("params") or {}
            name, a = p.get("name"), p.get("arguments") or {}
            try:
                res = HANDLERS[name](a)
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}]}})
            except Exception as e:
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "content": [{"type": "text", "text": json.dumps(
                        {"error": str(e), "trace": traceback.format_exc()[-1500:]}, ensure_ascii=False)}],
                    "isError": True}})
        else:
            if mid is not None:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": method}})


if __name__ == "__main__":
    main()
