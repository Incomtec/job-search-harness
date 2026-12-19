#!/usr/bin/env python3
"""Применяет пакет анализов к файлам inbox/.

Вход: JSON-файл со списком записей:
[{ "id": "hh-id", "slug": "имя-файла-без-json", "score": N,
   "company_info": "...", "green": [...], "red": [...], "pitfalls": [...],
   "salary_estimate": "...", "cover_letter": "...", "cover_letter_lang": "ru|en",
   "form_answers": "" }, ...]

Для новых id: создает inbox/<slug>.json по полной схеме (данные карточки берутся
из sources/hh/full/2026-12-17/<id>.json). Для существующих: дополняет analysis и
company_info. Формат текста: только факты, "е" вместо "ё" приводится в анализах.
"""
import json, os, sys

WS = "/Users/incomtec/Documents/Kimi/Workspaces/Поиск работы"
FULL = os.path.join(WS, "sources/hh/full/2026-12-17")

def full_schema(d, a):
    return {
        "title": d["title"],
        "company": d["company"] or "noname",
        "sources": [d["url"]],
        "added_at": "2026-12-17",
        "status": "не-отлик",
        "claimed_by": "",
        "stage_dates": {},
        "contacts": [],
        "vacancy": {
            "salary": d.get("salary") or "",
            "location": d["area"],
            "format": "remote" if "REMOTE" in d.get("work_format", []) else (
                "hybrid" if "HYBRID" in d.get("work_format", []) and "ON_SITE" in d.get("work_format", []) else (
                "office" if "ON_SITE" in d.get("work_format", []) else "")),
            "employment": "fulltime",
            "apply": {"channel": "form", "contact": d["url"]},
            "requirements": "",
            "full_text": d["description"],
        },
        "company_info": a.get("company_info", ""),
        "analysis": {
            "score": a["score"],
            "green_flags": a.get("green", []),
            "red_flags": a.get("red", []),
            "pitfalls": a.get("pitfalls", []),
            "salary_estimate": a.get("salary_estimate", ""),
            "cover_letter": a.get("cover_letter", ""),
            "cover_letter_lang": a.get("cover_letter_lang", ""),
            "form_answers": a.get("form_answers", ""),
        },
        "notes": a.get("notes", []),
        "archived_at": "",
        "reason": "",
    }

def main(path):
    batch = json.load(open(path))
    for a in batch:
        fp = os.path.join(WS, "inbox", a["slug"] + ".json")
        if os.path.exists(fp):
            cur = json.load(open(fp))
            cur["company_info"] = a.get("company_info", cur.get("company_info", ""))
            cur.setdefault("analysis", {})
            cur["analysis"].update({k: v for k, v in {
                "score": a["score"],
                "green_flags": a.get("green", []),
                "red_flags": a.get("red", []),
                "pitfalls": a.get("pitfalls", []),
                "salary_estimate": a.get("salary_estimate", ""),
                "cover_letter": a.get("cover_letter", ""),
                "cover_letter_lang": a.get("cover_letter_lang", ""),
                "form_answers": a.get("form_answers", ""),
            }.items()})
            json.dump(cur, open(fp, "w"), ensure_ascii=False, indent=2)
            print("updated:", fp, a["score"])
        else:
            d = json.load(open(os.path.join(FULL, a["id"] + ".json")))
            doc = full_schema(d, a)
            json.dump(doc, open(fp, "w"), ensure_ascii=False, indent=2)
            print("created:", fp, a["score"])

if __name__ == "__main__":
    main(sys.argv[1])
