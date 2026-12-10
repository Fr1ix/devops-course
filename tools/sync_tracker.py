#!/usr/bin/env python3
"""Обновляет трекер progress.html реальными уроками курса.

Берёт каталоги модулей, извлекает название модуля из README и названия уроков,
и заменяет массив BLOCKS в progress.html. Остальная разметка не меняется.

Запуск: python3 tools/sync_tracker.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRACKER = ROOT / "progress.html"
if not TRACKER.exists():                      # старая раскладка: трекер рядом с курсом
    TRACKER = ROOT.parent / "progress.html"

CODES = {
    "00-intro": "М0", "01-linux": "М1", "02-network": "М2", "03-git": "М3",
    "04-bash-python": "М4", "05-docker": "М5", "06-cicd": "М6", "07-cloud": "М7",
    "08-iac": "М8", "09-kubernetes": "М9", "10-observability": "М10",
    "11-devsecops": "М11", "12-gitops-sre": "М12",
}


def module_title(readme: Path) -> str:
    text = readme.read_text(encoding="utf-8")
    first = text.splitlines()[0].lstrip("# ").strip()
    return re.sub(r"^М\d+\.\s*", "", first)


def module_hours(readme: Path, lessons: list[Path]) -> int:
    total = 0
    for p in lessons:
        lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        m = re.search(r"\*\*(\d+)\s*час", lines[1] if len(lines) > 1 else "")
        if m:
            total += int(m.group(1))
    return total


def gate_text(readme: Path) -> str:
    text = readme.read_text(encoding="utf-8")
    m = re.search(r"\*\*[^\n]*?\*\*\s*", text)
    for line in text.splitlines()[:6]:
        if "гейт" in line.lower():
            g = re.search(r"гейт[:\s]+([^\n|*]+)", line, re.IGNORECASE)
            if g:
                return g.group(1).strip().rstrip(".")
    return "артефакт модуля"


def main() -> int:
    blocks = []
    for d in sorted(p for p in ROOT.iterdir() if p.is_dir() and re.match(r"^\d\d-", p.name)):
        readme = d / "README.md"
        lessons = sorted(d.glob("[0-9][0-9]-*.md"))
        if not readme.exists() or not lessons:
            continue
        topics = []
        for p in lessons:
            lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            title = re.sub(r"^\d+\.\d+\.\s*", "", lines[0].lstrip("# ").strip())
            topics.append(title)
        blocks.append({
            "id": d.name,
            "code": CODES.get(d.name, d.name),
            "title": module_title(readme),
            "hours": module_hours(readme, lessons),
            "gate": gate_text(readme),
            "topics": topics,
        })

    html = TRACKER.read_text(encoding="utf-8")
    payload = json.dumps(blocks, ensure_ascii=False, indent=2)
    new_block = "const BLOCKS = " + payload + ";"
    html, n = re.subn(r"const BLOCKS = \[.*?\n\];", new_block, html, flags=re.S)
    if n != 1:
        raise SystemExit(f"не удалось заменить BLOCKS (совпадений: {n})")
    TRACKER.write_text(html, encoding="utf-8")

    total_topics = sum(len(b["topics"]) for b in blocks)
    total_hours = sum(b["hours"] for b in blocks)
    print(f"модулей: {len(blocks)}, тем: {total_topics}, часов: {total_hours}")
    for b in blocks:
        print(f"  {b['code']:<4} {b['title'][:40]:<42} {len(b['topics']):>2} тем, {b['hours']:>3} ч")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
