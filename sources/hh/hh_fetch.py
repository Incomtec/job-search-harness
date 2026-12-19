#!/usr/bin/env python3
"""Минимальный сборщик вакансий hh.ru без API и регистрации приложения.

Две команды:
  search - страница поиска hh.ru -> список вакансий (id, ссылка, название,
           компания, зарплата, дата) из встроенного JSON страницы.
  fetch  - страница вакансии -> основные поля + полный текст описания
           (очищенный от HTML), дальше смысл извлекает LLM.

Зависимостей нет, только стандартная библиотека. Работает вежливо:
браузерные заголовки, пауза между запросами (HH_DELAY сек, по умолчанию 1.5).

Инкрементальный сбор: если не заданы --period и --extra date_from=..., search
сам берет date_from из last_run.txt рядом со скриптом. Флаг --commit-state
после успешного сбора записывает в last_run.txt момент старта запуска -
передавать только на ПОСЛЕДНЕМ поиске серии (упал посередине = дата не сдвинулась,
ничего не потеряно).
"""

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
DELAY = float(os.environ.get("HH_DELAY", "1.5"))
TEMPLATE_RE = re.compile(
    r'<template[^>]*id="HH-Lux-InitialState"[^>]*>(.*?)</template>', re.S)
TAG_RE = re.compile(r"<[^>]+>")

# Файл состояния инкрементального сбора: дата последнего успешного запуска
# в формате hh "DD.MM.YYYY HH:MM:SS" (московское время).
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "last_run.txt")
MSK = __import__("datetime").timezone(__import__("datetime").timedelta(hours=3))


def now_hh() -> str:
    return __import__("datetime").datetime.now(MSK).strftime("%d.%m.%Y %H:%M:%S")


def read_state() -> str:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "ru-RU,ru;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def page_state(page: str) -> dict:
    m = TEMPLATE_RE.search(page)
    if not m:
        raise RuntimeError(
            "на странице нет встроенного JSON (капча или смена верстки)")
    return json.loads(html.unescape(m.group(1)))


def strip_html(text: str) -> str:
    text = re.sub(r"<(br|/p|/li|/ul|/ol|/div)[^>]*>", "\n", text or "")
    text = TAG_RE.sub("", text)
    return html.unescape(text).strip()


def comp_to_str(comp) -> str:
    if not isinstance(comp, dict) or "noCompensation" in comp:
        return ""
    parts = []
    if comp.get("from"):
        parts.append(f"от {comp['from']}")
    if comp.get("to"):
        parts.append(f"до {comp['to']}")
    cur = comp.get("currency") or comp.get("currencyCode") or ""
    return " ".join(parts) + (f" {cur}" if cur else "")


def pub_time(v) -> str:
    t = v.get("publicationTime")
    if isinstance(t, dict):
        return t.get("$") or ""
    return t or ""


def search(args) -> None:
    query = [("text", args.text), ("per_page", "100"),
             ("order_by", "publication_time")]
    for role in args.role or []:
        query.append(("professional_role", role))
    for area in args.area or []:
        query.append(("area", area))
    if args.schedule:
        query.append(("schedule", args.schedule))
    if args.period:
        query.append(("search_period", str(args.period)))
    if args.experience:
        query.append(("experience", args.experience))
    if args.industry:
        query.append(("industry", args.industry))
    if args.salary:
        query.append(("salary", str(args.salary)))
    explicit_date = any(kv.startswith("date_from=") for kv in args.extra or [])
    if not args.period and not explicit_date:
        last = read_state()
        if last:
            query.append(("date_from", last))
            print(json.dumps({"date_from": last}, ensure_ascii=False),
                  file=sys.stderr)
    for kv in args.extra or []:
        k, _, v = kv.partition("=")
        query.append((k, v))

    started_at = now_hh()
    out, seen = [], set()
    for page_no in range(args.pages):
        q = query + [("page", str(page_no))]
        url = "https://hh.ru/search/vacancy?" + urllib.parse.urlencode(q)
        try:
            data = page_state(get(url))
        except Exception as e:  # noqa: BLE001 - честно докладываем и выходим
            print(json.dumps({"error": str(e), "url": url},
                             ensure_ascii=False), file=sys.stderr)
            sys.exit(1)
        result = data.get("vacancySearchResult") or {}
        vacs = result.get("vacancies") or []
        if page_no == 0:
            total = result.get("found") or result.get("vacanciesCount")
            if total is not None:
                print(json.dumps({"total": total}, ensure_ascii=False),
                      file=sys.stderr)
        for v in vacs:
            vid = str(v.get("vacancyId") or "")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            company = v.get("company")
            out.append({
                "id": vid,
                "url": f"https://hh.ru/vacancy/{vid}",
                "title": v.get("name") or "",
                "company": (company.get("name") or company.get("shortName")
                            or "") if isinstance(company, dict) else "",
                "salary": comp_to_str(v.get("compensation")),
                "area": (v.get("area") or {}).get("name", "")
                        if isinstance(v.get("area"), dict) else "",
                "published_at": pub_time(v),
            })
        if page_no < args.pages - 1:
            time.sleep(DELAY)
    if args.commit_state:
        # Фиксируем момент СТАРТА запуска, чтобы вакансии, опубликованные
        # во время сбора, попали в следующий запуск. Флаг передавать только
        # на последнем поиске серии: состояние двигается после полного успеха.
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            f.write(started_at + "\n")
        print(json.dumps({"state_committed": started_at}, ensure_ascii=False),
              file=sys.stderr)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def fetch(args) -> None:
    vid = re.sub(r"\D", "", args.vacancy)
    url = f"https://hh.ru/vacancy/{vid}"
    try:
        data = page_state(get(url))
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"error": str(e), "url": url}, ensure_ascii=False),
              file=sys.stderr)
        sys.exit(1)
    v = (((data.get("vacancyView") or {}).get("vacancyFull") or {})
         .get("vacancy") or {})
    if not v:
        print(json.dumps({"error": "вакансия не найдена на странице",
                          "url": url}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
    company = v.get("company") or {}
    print(json.dumps({
        "id": str(v.get("vacancyId") or vid),
        "url": url,
        "title": v.get("name") or "",
        "company": company.get("name", "") if isinstance(company, dict) else "",
        "area": (v.get("area") or {}).get("name", "")
                if isinstance(v.get("area"), dict) else "",
        "salary": comp_to_str(v.get("compensation")),
        "experience": v.get("workExperience") or "",
        "employment": v.get("employmentForm") or "",
        "work_format": v.get("workFormats") or "",
        "key_skills": [s.get("name", "") if isinstance(s, dict) else str(s)
                       for s in (v.get("keySkills") or [])],
        "published_at": v.get("publicationTimeIso") or "",
        "description": strip_html(v.get("description") or ""),
    }, ensure_ascii=False, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="список вакансий со страницы поиска")
    s.add_argument("--text", default="", help="поисковый запрос (можно пустой)")
    s.add_argument("--role", action="append",
                   help="id проф. роли hh (26=CEO, 36=CIO, 125=CTO, 104=рук. группы разработки), можно несколько")
    s.add_argument("--area", action="append",
                   help="id региона hh (1=Москва, 113=Россия, 236=Кипр...), можно несколько")
    s.add_argument("--industry", help="id отрасли hh (7=IT)")
    s.add_argument("--salary", type=int, help="зарплата от, RUB")
    s.add_argument("--schedule", help="remote | fullDay | flexible | shift")
    s.add_argument("--period", type=int, help="период публикации, дней (1/3/7/30); перекрывает date_from из состояния")
    s.add_argument("--commit-state", action="store_true",
                   help="после успеха записать момент старта в last_run.txt (только на последнем поиске серии)")
    s.add_argument("--experience", help="noExperience|between1And3|between3And6|moreThan6")
    s.add_argument("--pages", type=int, default=1, help="страниц выдачи (по 100)")
    s.add_argument("--extra", action="append",
                   help="сырые параметры URL вида key=value, можно несколько")
    s.set_defaults(fn=search)

    f = sub.add_parser("fetch", help="полная страница вакансии по id или ссылке")
    f.add_argument("vacancy", help="id вакансии или ссылка hh.ru/vacancy/<id>")
    f.set_defaults(fn=fetch)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
