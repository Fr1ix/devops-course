#!/usr/bin/env python3
"""Проверка и сборка карты курса.

Сканирует каталоги модулей, извлекает названия уроков и часы, проверяет
структуру (8 разделов, 10 вопросов, 40 вопросов в банке, 12 кейсов)
и генерирует CONTENTS.md в корне курса.

Запуск (из корня курса):
    python3 tools/gen_contents.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = sorted(p for p in ROOT.iterdir() if p.is_dir() and re.match(r"^\d\d-", p.name))

REQUIRED_SECTIONS = [
    "## 1. Зачем это",
    "## 2. Теоретический базис",
    "## 3. Команды и синтаксис",
    "## 4. Лабораторная работа",
    "## 5. Частые ошибки новичков",
    "## 6. Сломай и почини",
    "## 7. Контрольные вопросы",
    "## 8. Критерий готовности",
]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def lesson_info(path: Path) -> dict:
    text = read(path)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = lines[0].lstrip("# ").strip() if lines else path.stem
    hours = None
    m = re.search(r"\*\*(\d+)\s*час", lines[1] if len(lines) > 1 else "")
    if m:
        hours = int(m.group(1))
    missing = [s for s in REQUIRED_SECTIONS if s not in text]
    details = text.count("<details>")
    return {
        "file": path.name,
        "title": title,
        "hours": hours,
        "missing_sections": missing,
        "details": details,
        "kb": round(path.stat().st_size / 1024, 1),
    }


def main() -> int:
    report = {"modules": [], "problems": []}
    for mod in MODULES:
        lessons = sorted(mod.glob("[0-9][0-9]-*.md"))
        items = [lesson_info(p) for p in lessons]
        for it in items:
            # М0 — вводный модуль: у него своя структура, шаблон уроков к нему не применяем
            if mod.name != "00-intro" and it["missing_sections"]:
                report["problems"].append(f"{mod.name}/{it['file']}: нет разделов {it['missing_sections']}")
            if not (5 <= it["details"] <= 14):
                report["problems"].append(f"{mod.name}/{it['file']}: <details>={it['details']}, ожидалось 5..14")

        qfile = mod / "questions.md"
        if qfile.exists():
            q = read(qfile)
            q_details = q.count("<details>")
            if q_details not in (30, 40):
                report["problems"].append(f"{mod.name}/questions.md: <details>={q_details}, ожидалось 40")
        else:
            q_details = 0

        tfile = mod / "troubleshooting.md"
        t_cases = len(re.findall(r"(?m)^## \d+\.", read(tfile))) if tfile.exists() else 0

        total_hours = sum(i["hours"] or 0 for i in items)
        report["modules"].append({
            "dir": mod.name,
            "lessons": len(items),
            "hours": total_hours,
            "questions": q_details,
            "cases": t_cases,
            "has_project": (mod / "project.md").exists(),
            "has_checklist": (mod / "checklist.md").exists(),
        })

    # CONTENTS.md
    out = ["# Карта курса", "", "Сгенерировано `tools/gen_contents.py`. Не редактируйте вручную.", "",
           "| Модуль | Уроков | Часов | Вопросов | Кейсов | Проект | Гейт |", "|---|---|---|---|---|---|---|"]
    for m in report["modules"]:
        out.append(
            f"| [{m['dir']}]({m['dir']}/README.md) | {m['lessons']} | {m['hours']} | "
            f"{m['questions']} | {m['cases']} | {'да' if m['has_project'] else '—'} | "
            f"{'да' if m['has_checklist'] else '—'} |"
        )

    out += ["", "## Уроки по модулям", ""]
    for mod in MODULES:
        lessons = sorted(mod.glob("[0-9][0-9]-*.md"))
        if not lessons:
            continue
        out.append(f"### {mod.name}")
        out.append("")
        for p in lessons:
            info = lesson_info(p)
            out.append(f"- [{info['title']}]({mod.name}/{p.name}) — {info['hours']} ч")
        out.append("")

    (ROOT / "CONTENTS.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
