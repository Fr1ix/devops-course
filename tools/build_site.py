#!/usr/bin/env python3
"""Сборка локального сайта курса из markdown.

    python tools/build_site.py            # собрать сайт в devops-course/site
    python tools/build_site.py --check    # собрать и проверить внутренние ссылки
    python tools/serve.py                 # поднять локальный сервер

Сайт статический: ни интернета, ни сборщиков, ни зависимостей в рантайме.
Единственная зависимость сборки — markdown-it-py.
"""

from __future__ import annotations

import html
import json
import posixpath
import re
import shutil
import sys
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent.parent      # devops-course
WS = ROOT.parent                                   # default-workspace
OUT = ROOT / "site"
ASSETS_SRC = Path(__file__).resolve().parent / "site_assets"


def asset(name: str) -> Path:
    """Общий файл (план, трекер): сначала копия внутри курса, потом рядом с ним."""
    local = ROOT / name
    return local if local.exists() else WS / name

COURSE_TITLE = "DevOps с нуля до оффера"
SITE_NAME = "DevOps-курс"
CAPSTONE_HOURS = 60

MD = MarkdownIt("commonmark", {"html": True})
MD.enable(["table", "strikethrough"])

# ---------------------------------------------------------------- утилиты

TR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def slugify(text: str) -> str:
    out = []
    for ch in text.lower():
        if ch in TR:
            out.append(TR[ch])
        elif ch.isascii() and ch.isalnum():
            out.append(ch)
        elif ch in " -_./:()«»—–":
            out.append("-")
        else:
            out.append("-")
    slug = re.sub(r"-+", "-", "".join(out)).strip("-")
    return slug or "section"


def rel_prefix(url: str) -> str:
    """Префикс от страницы до корня сайта: '' / '../' / '../../'."""
    depth = len([p for p in posixpath.dirname(url).split("/") if p])
    return "../" * depth


def home_from(url: str) -> str:
    return posixpath.relpath("index.html", posixpath.dirname(url) or ".")


def plain(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# ---------------------------------------------------------------- данные


class Lesson:
    def __init__(self, path: Path, num: str, title: str, hours, idx: int, url: str):
        self.path = path
        self.num = num
        self.title = title
        self.hours = hours
        self.idx = idx
        self.url = url


class Module:
    def __init__(self, mid: str, code: str, title: str, hours: int, gate: str, url: str):
        self.id = mid
        self.code = code
        self.title = title
        self.hours = hours
        self.gate = gate
        self.url = url
        self.lessons: list[Lesson] = []
        self.aux: list[tuple[str, str, str, str]] = []   # slug, label, title, url
        self.questions = 0
        self.cases = 0
        self.has_project = False

    @property
    def lesson_hours(self) -> int:
        return sum(l.hours or 0 for l in self.lessons)


def parse_blocks() -> dict[str, dict]:
    """Берём модель прогресса из progress.html — чтобы номера совпадали с трекером."""
    path = asset("progress.html")
    if not path.exists():
        return {}
    text = read(path)
    m = re.search(r"const BLOCKS\s*=\s*(\[.*?\n\]);", text, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}
    return {item["id"]: item for item in data}


def collect() -> dict:
    blocks = parse_blocks()
    modules: list[Module] = []

    for mod_dir in sorted(p for p in ROOT.iterdir() if p.is_dir() and re.match(r"^\d\d-", p.name)):
        readme = mod_dir / "README.md"
        if not readme.exists():
            continue
        head = [ln.strip() for ln in read(readme).splitlines() if ln.strip()]
        title_line = head[0].lstrip("# ").strip()
        m = re.match(r"^(М\d+)\.\s*(.+)$", title_line)
        code, title = (m.group(1), m.group(2)) if m else (mod_dir.name, title_line)
        meta = head[1] if len(head) > 1 else ""
        hours_m = re.search(r"(\d+)\s*час", meta)
        hours = int(hours_m.group(1)) if hours_m else 0
        gate_m = re.search(r"гейт:\s*(.+?)\s*(?:\*\*|$)", meta) or re.search(
            r"артефакт:\s*(.+?)\s*(?:\*\*|$)", meta
        )
        gate = gate_m.group(1).strip(" ·*") if gate_m else ""

        block = blocks.get(mod_dir.name, {})
        if block:
            code = block.get("code", code)
            title = block.get("title", title)
            hours = int(block.get("hours", hours))
            gate = block.get("gate", gate)
        topics = block.get("topics") or []

        mod = Module(mod_dir.name, code, title, hours, gate, f"{mod_dir.name}/index.html")
        modules.append(mod)

        lesson_files = sorted(mod_dir.glob("[0-9][0-9]-*.md"))
        for i, path in enumerate(lesson_files):
            lines = [ln.strip() for ln in read(path).splitlines() if ln.strip()]
            first = lines[0].lstrip("# ").strip()
            lm = re.match(r"^(\d+\.\d+)\.?\s*(.+)$", first)
            num, ltitle = (lm.group(1), lm.group(2)) if lm else ("", first)
            lh = None
            if len(lines) > 1:
                hm = re.search(r"(\d+)\s*час", lines[1])
                if hm:
                    lh = int(hm.group(1))
            if topics and i < len(topics):
                ltitle = topics[i]
            mod.lessons.append(Lesson(path, num, ltitle, lh, i, f"{mod_dir.name}/{path.stem}.html"))

        for slug, label, desc in (
            ("questions", "Вопросы", "Банк вопросов модуля с ответами"),
            ("troubleshooting", "Кейсы", "«Сломалось — что делать»: симптом → причина → лечение"),
            ("checklist", "Гейт", "Чек-лист приёмки модуля"),
            ("project", "Проект", "Артефакт модуля для портфолио"),
        ):
            path = mod_dir / f"{slug}.md"
            if path.exists():
                mod.aux.append((slug, label, desc, f"{mod_dir.name}/{slug}.html"))

        q = mod_dir / "questions.md"
        mod.questions = read(q).count("<details>") if q.exists() else 0
        t = mod_dir / "troubleshooting.md"
        mod.cases = len(re.findall(r"(?m)^## \d+\.", read(t))) if t.exists() else 0
        mod.has_project = (mod_dir / "project.md").exists()

    total_lessons = sum(len(m.lessons) for m in modules)
    total_hours = sum(m.hours for m in modules)
    total_q = sum(m.questions for m in modules)
    total_cases = sum(m.cases for m in modules)

    pages = {"plan": WS / "DevOps-Course-Plan-2026.md"}

    return {
        "modules": modules,
        "total_lessons": total_lessons,
        "total_hours": total_hours,
        "total_questions": total_q,
        "total_cases": total_cases,
        "pages": pages,
    }


def urls_for(course: dict) -> dict[Path, str]:
    urls: dict[Path, str] = {
        ROOT / "README.md": "about.html",
        ROOT / "CONTENTS.md": "contents.html",
        asset("DevOps-Course-Plan-2026.md"): "plan.html",
        asset("progress.html"): "progress-classic.html",
        WS / "progress-preview.png": "assets/progress-preview.png",
        ROOT / "capstone" / "README.md": "capstone/index.html",
        ROOT / "interview" / "README.md": "interview/index.html",
        ROOT / "resume" / "README.md": "resume/index.html",
    }
    for m in course["modules"]:
        urls[ROOT / m.id / "README.md"] = m.url
        for slug, _l, _d, url in m.aux:
            urls[ROOT / m.id / f"{slug}.md"] = url
        for lesson in m.lessons:
            urls[lesson.path] = lesson.url
    return urls


# ---------------------------------------------------------------- markdown


HEAD_RE = re.compile(r"<h([23])>(.*?)</h\1>", re.S)
TASK_RE = re.compile(r"(<li>)\s*\[( |x|X)\]\s+")
LINK_RE = re.compile(r'href="([^"]+)"')
SUMMARY_RE = re.compile(r"<summary>(.*?)</summary>", re.S)


def tune_summary(text: str) -> str:
    """Внутри <summary> markdown не обрабатывается — включаем инлайн-разметку вручную."""

    def repl(m: re.Match) -> str:
        inner = m.group(1)
        inner = re.sub(r"`([^`]+)`", r"<code>\1</code>", inner)
        inner = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", inner)
        return f"<summary>{inner}</summary>"

    return SUMMARY_RE.sub(repl, text)


def add_heading_ids(text: str) -> tuple[str, list[tuple[int, str, str]]]:
    toc: list[tuple[int, str, str]] = []
    seen: dict[str, int] = {}

    def repl(m: re.Match) -> str:
        level = int(m.group(1))
        inner = m.group(2)
        base = slugify(plain(inner))[:60]
        n = seen.get(base, 0)
        seen[base] = n + 1
        hid = base if n == 0 else f"{base}-{n}"
        toc.append((level, plain(inner), hid))
        return (
            f'<h{level} id="{hid}">{inner}'
            f'<a class="anchor" href="#{hid}" aria-hidden="true" tabindex="-1">#</a>'
            f"</h{level}>"
        )

    return HEAD_RE.sub(repl, text), toc


def rewrite_links(text: str, src: Path, page_url: str, urls: dict[Path, str]) -> tuple[str, list[str]]:
    missing: list[str] = []

    def repl(m: re.Match) -> str:
        href = m.group(1)
        if href.startswith(("http://", "https://", "mailto:", "#", "tel:", "data:")):
            return m.group(0)
        path_part, _, frag = href.partition("#")
        if not path_part:
            return m.group(0)
        target = (src.parent / path_part).resolve()
        url = urls.get(target)
        if url is None and target.is_dir():
            url = urls.get(target / "README.md")
        if url is None:
            missing.append(href)
            return m.group(0)
        rel = posixpath.relpath(url, posixpath.dirname(page_url) or ".")
        if frag:
            rel += "#" + frag
        extra = ' target="_blank" rel="noopener"' if url.startswith("http") else ""
        return f'href="{rel}"{extra}'

    return LINK_RE.sub(repl, text), missing


def render_markdown(src: Path, page_url: str, urls: dict[Path, str]) -> tuple[str, list, list[str]]:
    text = MD.render(read(src))
    text = tune_summary(text)
    text = text.replace("<table>", '<div class="tw"><table>').replace("</table>", "</table></div>")
    text = TASK_RE.sub(
        lambda m: m.group(1) + ('class="task is-done">' if m.group(2).lower() == "x" else 'class="task">')
        + '<span class="tcheck" aria-hidden="true"></span>',
        text,
    )
    text, missing = rewrite_links(text, src, page_url, urls)
    text, toc = add_heading_ids(text)
    return text, toc, missing


def strip_lead(text: str) -> tuple[str, str, str]:
    """Отделяет H1 и строку-мету («**8 часов · …**») от остального текста."""
    h1 = ""
    m = re.match(r"\s*<h1>(.*?)</h1>\s*", text, re.S)
    if m:
        h1 = m.group(1).strip()
        text = text[m.end():]
    lead = ""
    m2 = re.match(r"\s*<p>(.*?)</p>\s*", text, re.S)
    if m2:
        candidate = plain(m2.group(1))
        if ("час" in candidate or "Начинается" in candidate or "Правило" in candidate) and len(candidate) < 200:
            lead = candidate
            text = text[m2.end():]
            text = re.sub(r"^\s*<hr\s*/?>\s*", "", text)
            text = re.sub(r'^\s*<p>\s*<img[^>]*>\s*</p>\s*', "", text)
    return h1, lead, text


def lead_tail(lead: str) -> str:
    """«8 часов · первый технический урок курса» → «первый технический урок курса»."""
    parts = [p.strip() for p in lead.split("·")]
    parts = [p for p in parts if p and not re.match(r"^[\d\s=+]+час", p)]
    return " · ".join(parts)


# ---------------------------------------------------------------- обвязка


def sidebar(course: dict, active_url: str, rel: str) -> str:
    quick = [
        ("home", "index.html", "Главная"),
        ("progress", "progress.html", "Прогресс"),
        ("plan", "plan.html", "План курса"),
    ]
    out = ['<nav class="nav" aria-label="Навигация по курсу">']
    out.append('<div class="nav-quick">')
    for key, url, label in quick:
        cls = "nq is-active" if key == active_url else "nq"
        out.append(f'<a class="{cls}" href="{rel}{url}">{label}</a>')
    out.append("</div>")
    out.append('<div class="nav-sec">Модули</div>')

    for m in course["modules"]:
        is_open = active_url.startswith(m.id + "/") or active_url == m.url
        out.append(f'<div class="mod{" is-open" if is_open else ""}" data-nav-mod="{m.id}">')
        out.append(
            f'<button class="mod-head" type="button" aria-expanded="{"true" if is_open else "false"}">'
            f'<span class="mod-code">{m.code}</span>'
            f'<span class="mod-title">{esc(m.title)}</span>'
            f'<span class="mod-chev" aria-hidden="true"></span></button>'
        )
        out.append('<div class="mod-body">')
        for lesson in m.lessons:
            active = " is-active" if active_url == lesson.url else ""
            out.append(
                f'<a class="les{active}" href="{rel}{lesson.url}" data-topic="{m.id}:{lesson.idx}">'
                f'<span class="les-num">{lesson.num or lesson.idx + 1}</span>'
                f'<span class="les-name">{esc(lesson.title)}</span>'
                f'<span class="les-dot" aria-hidden="true"></span></a>'
            )
        out.append(
            f'<a class="mod-more" href="{rel}{m.url}">Обзор модуля · гейт</a>'
        )
        out.append("</div></div>")

    out.append('<div class="nav-sec">Материалы</div>')
    for url, label in (
        ("capstone/index.html", "Капстоун"),
        ("interview/index.html", "Интервью"),
        ("resume/index.html", "Резюме"),
        ("contents.html", "Карта курса"),
        ("about.html", "О курсе"),
    ):
        active = " is-active" if active_url == url else ""
        out.append(f'<a class="nq{active}" href="{rel}{url}">{label}</a>')

    out.append("</nav>")
    return "".join(out)


def toc_html(toc: list[tuple[int, str, str]]) -> str:
    items = [t for t in toc if t[0] in (2, 3)]
    if len(items) < 3:
        return ""
    out = ['<aside class="toc"><div class="toc-in"><div class="toc-title">На странице</div><ul>']
    for level, text, hid in items:
        out.append(
            f'<li class="toc-l{level}"><a href="#{hid}" data-toc-link="{hid}">{esc(text)}</a></li>'
        )
    out.append("</ul></div></aside>")
    return "".join(out)


def shell(
    *,
    course: dict,
    url: str,
    title: str,
    body: str,
    kind: str,
    toc: list[tuple[int, str, str]] | None = None,
    active_url: str = "",
    attrs: str = "",
    crumbs: str = "",
    pager: str = "",
) -> str:
    rel = rel_prefix(url)
    page_title = f"{title} · {COURSE_TITLE}" if title and title != COURSE_TITLE else COURSE_TITLE
    toc_block = toc_html(toc or [])
    has_toc = " has-toc" if toc_block else ""
    return f"""<!doctype html>
<html lang="ru" data-kind="{kind}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(page_title)}</title>
<link rel="stylesheet" href="{rel}assets/site.css">
<link rel="icon" href="{rel}assets/favicon.svg" type="image/svg+xml">
</head>
<body data-base="{rel}" data-url="{url}"{attrs}>
<a class="skip" href="#content">К содержимому</a>
<div class="readbar" aria-hidden="true"><i id="readbar"></i></div>
<header class="topbar">
  <button class="burger" id="burger" type="button" aria-label="Меню" aria-expanded="false">
    <span></span><span></span><span></span>
  </button>
  <a class="brand" href="{rel}index.html">
    <span class="brand-mark" aria-hidden="true"></span>
    <span class="brand-name">DevOps<em>курс</em></span>
  </a>
  <button class="search-btn" id="search-open" type="button">
    <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16.5 16.5L21 21" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>
    <span>Поиск по курсу</span>
    <kbd>Ctrl K</kbd>
  </button>
  <a class="pp" href="{rel}progress.html" title="Открыть прогресс">
    <span class="pp-bar"><i id="pp-fill"></i></span>
    <b id="pp-val">0%</b>
  </a>
</header>
<div class="layout">
  <aside class="sidebar" id="sidebar">{sidebar(course, active_url, rel)}</aside>
  <div class="scrim" id="scrim" hidden></div>
  <main class="main{has_toc}" id="content">
    <div class="doc-wrap">
      {crumbs}
      <article class="doc" id="doc">
{body}
      </article>
      {pager}
      <footer class="foot">
        <span>Курс «DevOps с нуля до оффера» · локальная копия</span>
        <span class="foot-keys"><kbd>Ctrl</kbd>+<kbd>K</kbd> поиск · <kbd>←</kbd><kbd>→</kbd> уроки</span>
      </footer>
    </div>
    {toc_block}
  </main>
</div>
<button class="totop" id="totop" type="button" aria-label="Наверх">↑</button>
<div class="modal" id="modal" hidden>
  <div class="modal-box">
    <div class="search-row">
      <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="11" cy="11" r="7" fill="none" stroke="currentColor" stroke-width="2"/><path d="M16.5 16.5L21 21" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round"/></svg>
      <input id="search-input" type="search" placeholder="Вопрос, команда, тема — например «inode» или «state»" autocomplete="off" spellcheck="false">
      <kbd>Esc</kbd>
    </div>
    <div class="sresults" id="sresults"></div>
    <div class="search-hint" id="search-hint">Ищем по 117 урокам, вопросам и кейсам</div>
  </div>
</div>
<script src="{rel}assets/course.js"></script>
<script src="{rel}assets/app.js"></script>
</body>
</html>
"""


# ---------------------------------------------------------------- страницы


def crumbs(items: list[tuple[str, str]]) -> str:
    parts = ['<div class="crumbs">']
    for i, (label, url) in enumerate(items):
        if i:
            parts.append('<span class="sep">/</span>')
        if url:
            parts.append(f'<a href="{url}">{esc(label)}</a>')
        else:
            parts.append(f"<span>{esc(label)}</span>")
    parts.append("</div>")
    return "".join(parts)


def write(url: str, text: str) -> None:
    path = OUT / url
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_landing(course: dict) -> str:
    rel = ""
    cards = []
    for m in course["modules"]:
        cards.append(
            f"""<a class="mcard" href="{m.url}" data-mod-card="{m.id}">
  <div class="mcard-top"><span class="mcode">{m.code}</span><span class="mhours">{m.hours} ч</span></div>
  <div class="mtitle">{esc(m.title)}</div>
  <div class="mmeta">{len(m.lessons)} уроков · {m.questions} вопросов</div>
  <div class="mbar"><i data-mod-bar="{m.id}"></i></div>
  <div class="mfoot"><span data-mod-pct="{m.id}">0%</span><span class="mfoot-dot"></span><span data-mod-gate="{m.id}">гейт не сдан</span></div>
</a>"""
        )

    body = f"""
<section class="hero">
  <div class="eyebrow">Курс · локальная копия</div>
  <h1>{COURSE_TITLE}</h1>
  <p class="hero-lead">13 модулей от первого <code>ls</code> до продакшена, который не стыдно показать на собеседовании.
  Каждый урок — теория, команды, лаба, «сломай и почини» и контрольные вопросы с ответами.</p>
  <div class="hero-actions">
    <a class="btn primary" href="00-intro/index.html">Начать с М0</a>
    <a class="btn" href="progress.html">Мой прогресс</a>
    <a class="btn ghost" href="plan.html">План курса</a>
  </div>
</section>

<section class="stats">
  <div class="stat-card"><b>{len(course["modules"])}</b><span>модулей</span></div>
  <div class="stat-card"><b>{course["total_lessons"]}</b><span>уроков</span></div>
  <div class="stat-card"><b>{course["total_hours"]}<i> ч</i></b><span>уроков и лаб</span></div>
  <div class="stat-card"><b>{course["total_questions"]}</b><span>вопросов с ответами</span></div>
  <div class="stat-card"><b>{course["total_cases"]}</b><span>кейсов «сломалось»</span></div>
</section>

<section class="continue" id="continue-card" hidden>
  <div class="continue-txt">
    <span class="eyebrow">Продолжить</span>
    <a id="continue-link" class="continue-title" href="#">—</a>
  </div>
  <span class="continue-go" aria-hidden="true">→</span>
</section>

<section class="mods">
  <div class="sec-head">
    <h2>Модули</h2>
    <p>Порядок обязателен: Kubernetes после Docker, Docker после Linux. Прогресс по каждому модулю виден на карточке.</p>
  </div>
  <div class="mcards">
    {''.join(cards)}
  </div>
</section>

<section class="start">
  <div class="start-box">
    <h2>С чего начать</h2>
    <ol>
      <li><a href="00-intro/01-roles-and-market.html">00.1</a> — кто такой DevOps и что спрашивают на junior-собеседовании.</li>
      <li><a href="00-intro/02-vm-setup.html">00.2</a> — Ubuntu Server 24.04 в виртуальной машине, снапшот «чистая установка».</li>
      <li><a href="00-intro/03-network-and-ssh.html">00.3</a> — сеть VM, проброс портов и SSH по ключам.</li>
      <li><a href="00-intro/05-repo-and-gate.html">00.5</a> — репозиторий курса и гейт М0.</li>
    </ol>
    <p class="muted">Перед стартом откройте <a href="plan.html">план курса</a> — там часы, гейты и что курс сознательно не включает.</p>
  </div>
</section>
"""
    return shell(
        course=course,
        url="index.html",
        title=COURSE_TITLE,
        body=body,
        kind="home",
        active_url="home",
    )


def build_module(course: dict, m: Module, urls: dict[Path, str]) -> tuple[str, str, list[str]]:
    text, toc, missing = render_markdown(ROOT / m.id / "README.md", m.url, urls)
    _h1, lead, text = strip_lead(text)
    content_text = plain(text)

    aux_cards = "".join(
        f'<a class="aux-card" href="{posixpath.relpath(url, posixpath.dirname(m.url))}">'
        f'<span class="aux-label">{label}</span>'
        f'<span class="aux-desc">{esc(desc)}</span></a>'
        for slug, label, desc, url in m.aux
    )

    body = f"""
<header class="page-head">
  <div class="eyebrow">{m.code} · {m.hours} ч · {len(m.lessons)} уроков</div>
  <h1>{esc(m.title)}</h1>
  <div class="head-row">
    <div class="modprog" data-mod-progress="{m.id}">
      <div class="modprog-bar"><i data-mod-bar="{m.id}"></i></div>
      <span class="modprog-pct" data-mod-pct="{m.id}">0%</span>
    </div>
    <button class="gate-btn" type="button" data-gate="{m.id}"><span class="gd"></span><span class="gt">гейт не сдан</span></button>
  </div>
  <p class="gate-line"><b>Гейт модуля:</b> {esc(m.gate)}</p>
</header>

<div class="aux-grid">{aux_cards}</div>

<h2 class="sec-title">Уроки модуля</h2>
<ol class="lessons">
{''.join(f'<li><a href="{posixpath.relpath(l.url, posixpath.dirname(m.url))}" data-topic="{m.id}:{l.idx}"><span class="lnum">{l.num or l.idx + 1}</span><span class="lname">{esc(l.title)}</span><span class="lstate" data-topic-state="{m.id}:{l.idx}"></span></a></li>' for l in m.lessons)}
</ol>

<div class="doc-body">
{text}
</div>
"""
    prev_m = course["modules"][course["modules"].index(m) - 1] if course["modules"].index(m) > 0 else None
    idx = course["modules"].index(m)
    next_m = course["modules"][idx + 1] if idx + 1 < len(course["modules"]) else None
    pager_parts = []
    if prev_m:
        pager_parts.append(
            f'<a class="pg prev" href="{posixpath.relpath(prev_m.url, posixpath.dirname(m.url))}">'
            f'<span class="pg-label">← {prev_m.code}</span><span class="pg-title">{esc(prev_m.title)}</span></a>'
        )
    if next_m:
        pager_parts.append(
            f'<a class="pg next" href="{posixpath.relpath(next_m.url, posixpath.dirname(m.url))}">'
            f'<span class="pg-label">{next_m.code} →</span><span class="pg-title">{esc(next_m.title)}</span></a>'
        )
    pager = f'<nav class="pager">{"".join(pager_parts)}</nav>' if pager_parts else ""

    crumb = crumbs([("Курс", home_from(m.url)), (m.code, "")])
    return shell(
        course=course,
        url=m.url,
        title=f"{m.code}. {m.title}",
        body=body,
        kind="module",
        toc=toc,
        active_url=m.url,
        attrs=f' data-module="{m.id}"',
        crumbs=crumb,
        pager=pager,
    ), content_text, missing


def build_lesson(course: dict, m: Module, lesson: Lesson, urls: dict[Path, str]) -> tuple[str, str, list[str]]:
    text, toc, missing = render_markdown(lesson.path, lesson.url, urls)
    _h1, lead, text = strip_lead(text)
    content_text = plain(text)

    body = f"""
<header class="page-head lesson-head">
  <div class="eyebrow">{m.code} · {esc(m.title)} · урок {lesson.idx + 1} из {len(m.lessons)}</div>
  <h1><span class="lnum-big">{lesson.num or lesson.idx + 1}</span>{esc(lesson.title)}</h1>
  <div class="head-row">
    <span class="chip">{lesson.hours} ч</span>
    {f'<span class="chip quiet">{esc(lead_tail(lead))}</span>' if lead else ''}
    <div class="state-ctl" data-topic="{m.id}:{lesson.idx}" role="group" aria-label="Статус урока">
      <button type="button" data-state="0" title="Не начато">Не начато</button>
      <button type="button" data-state="1" title="Повторить">Повторить</button>
      <button type="button" data-state="2" title="Знаю">Знаю</button>
    </div>
  </div>
</header>

<div class="doc-body">
{text}
</div>
"""
    pager_parts = []
    flat: list[tuple[Module, Lesson]] = []
    for mm in course["modules"]:
        for ll in mm.lessons:
            flat.append((mm, ll))
    pos = next(i for i, (_mm, ll) in enumerate(flat) if ll.url == lesson.url)
    if pos > 0:
        pm, pl = flat[pos - 1]
        pager_parts.append(
            f'<a class="pg prev" href="{posixpath.relpath(pl.url, posixpath.dirname(lesson.url))}">'
            f'<span class="pg-label">← {esc(pm.code)} · {pl.num or pl.idx + 1}</span>'
            f'<span class="pg-title">{esc(pl.title)}</span></a>'
        )
    if pos + 1 < len(flat):
        nm, nl = flat[pos + 1]
        pager_parts.append(
            f'<a class="pg next" href="{posixpath.relpath(nl.url, posixpath.dirname(lesson.url))}">'
            f'<span class="pg-label">{esc(nm.code)} · {nl.num or nl.idx + 1} →</span>'
            f'<span class="pg-title">{esc(nl.title)}</span></a>'
        )
    pager = f'<nav class="pager">{"".join(pager_parts)}</nav>' if pager_parts else ""

    crumb = crumbs([
        ("Курс", home_from(lesson.url)),
        (m.code, posixpath.relpath(m.url, posixpath.dirname(lesson.url))),
        (lesson.num or str(lesson.idx + 1), ""),
    ])
    return shell(
        course=course,
        url=lesson.url,
        title=f"{lesson.num or lesson.idx + 1}. {lesson.title}",
        body=body,
        kind="lesson",
        toc=toc,
        active_url=lesson.url,
        attrs=f' data-module="{m.id}" data-cur-topic="{m.id}:{lesson.idx}" data-lesson-title="{esc(lesson.title)}"',
        crumbs=crumb,
        pager=pager,
    ), content_text, missing


def build_doc(course: dict, url: str, src: Path, title: str, urls: dict[Path, str],
              kind: str = "doc", active_url: str = "") -> tuple[str, str, list[str]]:
    text, toc, missing = render_markdown(src, url, urls)
    h1, lead, text = strip_lead(text)
    content_text = plain(text)
    heading = h1 or title

    body = f"""
<header class="page-head">
  <div class="eyebrow">{esc(title)}</div>
  <h1>{heading}</h1>
  {f'<p class="lead">{esc(lead)}</p>' if lead and len(lead) < 220 and "час" not in lead else ''}
</header>
<div class="doc-body">
{text}
</div>
"""
    crumb = crumbs([("Курс", home_from(url)), (title, "")])
    return shell(
        course=course,
        url=url,
        title=title,
        body=body,
        kind=kind,
        toc=toc,
        active_url=active_url or url,
        crumbs=crumb,
    ), content_text, missing


def build_progress(course: dict) -> str:
    body = """
<header class="page-head">
  <div class="eyebrow">Трекер курса</div>
  <h1>Мой прогресс</h1>
  <p class="lead">Три состояния на тему: не начато → повторить → знаю. Гейт модуля отмечается отдельно.
  Данные хранятся в этом браузере и совпадают с классическим трекером <code>progress.html</code>.</p>
</header>

<div class="toolbar">
  <input type="search" id="pq" placeholder="Найти тему…" autocomplete="off">
  <button type="button" id="pexpand" class="btn small">Развернуть всё</button>
  <button type="button" id="psave" class="btn small">Экспорт JSON</button>
  <button type="button" id="pload" class="btn small">Импорт</button>
  <button type="button" id="pmd" class="btn small">Экспорт .md</button>
  <button type="button" id="preset" class="btn small danger">Сброс</button>
  <input type="file" id="pfile" accept=".json,application/json" hidden>
</div>

<div class="prog-grid">
  <aside class="sum-card">
    <div class="donut-wrap">
      <svg class="donut" viewBox="0 0 200 200" aria-hidden="true">
        <circle class="ring-bg" cx="100" cy="100" r="86"></circle>
        <circle id="ringAttn" class="ring-attn" cx="100" cy="100" r="86" stroke-dasharray="0 540.35"></circle>
        <circle id="ringStrong" class="ring-strong" cx="100" cy="100" r="86" stroke-dasharray="0 540.35"></circle>
      </svg>
      <div class="donut-center">
        <p class="donut-cap">тем, в которых<br>вы разбираетесь</p>
        <div class="donut-pct" id="pct">0%</div>
      </div>
      <div class="badge b1" id="badgeStrong">0</div>
      <div class="badge b2" id="badgeTotal">0</div>
    </div>
    <div class="legend">
      <div><span class="lname"><span class="dot d-strong"></span>Знаю</span><b id="cStrong">0</b></div>
      <div><span class="lname"><span class="dot d-attn"></span>Повторить</span><b id="cAttn">0</b></div>
      <div><span class="lname"><span class="dot d-none"></span>Не начато</span><b id="cNone">0</b></div>
    </div>
    <div class="sumstats">
      <div class="stat"><span>Освоено часов</span><b id="sHours">0 из 0</b></div>
      <div class="hours-bar"><i id="hoursFill"></i></div>
      <div class="stat"><span>Гейтов сдано</span><b id="sGates">0 из 13</b></div>
      <div class="stat"><span>Последнее изменение</span><b id="sUpdated">—</b></div>
    </div>
    <p class="note">Открыть классический трекер: <a href="progress-classic.html" target="_blank">progress.html</a>.
    Он использует то же хранилище, поэтому отметки общие.</p>
  </aside>

  <div class="pmods" id="pmods"></div>
</div>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
"""
    return shell(
        course=course,
        url="progress.html",
        title="Прогресс",
        body=body,
        kind="progress",
        active_url="progress",
    )


# ---------------------------------------------------------------- ассеты


def build_course_js(course: dict) -> str:
    data = {
        "title": COURSE_TITLE,
        "modules": [
            {
                "id": m.id,
                "code": m.code,
                "title": m.title,
                "hours": m.hours,
                "gate": m.gate,
                "url": m.url,
                "topics": [l.title for l in m.lessons],
                "lessons": [{"n": l.num, "t": l.title, "u": l.url, "h": l.hours} for l in m.lessons],
            }
            for m in course["modules"]
        ],
        "totals": {
            "modules": len(course["modules"]),
            "lessons": course["total_lessons"],
            "hours": course["total_hours"],
            "questions": course["total_questions"],
            "cases": course["total_cases"],
            "capstone": CAPSTONE_HOURS,
        },
    }
    return "window.COURSE = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"


def build_search(course: dict, pages: list[tuple[str, str, str, str]]) -> str:
    items = []
    for url, title, module_label, text in pages:
        body = re.sub(r"\s+", " ", text).strip()
        if len(body) > 5000:
            body = body[:5000]
        items.append({"u": url, "t": title, "m": module_label, "x": body})
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))


def build_assets(course: dict, search_items: list[tuple[str, str, str, str]]) -> None:
    assets = OUT / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name in ("site.css", "app.js"):
        shutil.copyfile(ASSETS_SRC / name, assets / name)
    icon = ASSETS_SRC / "favicon.ico"
    if icon.exists():
        shutil.copyfile(icon, OUT / "favicon.ico")
    (assets / "course.js").write_text(build_course_js(course), encoding="utf-8")
    (assets / "search.json").write_text(build_search(course, search_items), encoding="utf-8")
    (assets / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#4f8cff"/><stop offset="1" stop-color="#f472a8"/>'
        "</linearGradient></defs>"
        '<rect width="64" height="64" rx="16" fill="#0b0b0e"/>'
        '<path d="M18 18h14a14 14 0 0 1 0 28H18z" fill="url(#g)"/>'
        "</svg>",
        encoding="utf-8",
    )
    classic = asset("progress.html")
    if classic.exists():
        shutil.copyfile(classic, OUT / "progress-classic.html")


# ---------------------------------------------------------------- проверка


def check() -> int:
    problems = 0
    for path in OUT.rglob("*.html"):
        text = read(path)
        for href in re.findall(r'href="([^"]+)"', text):
            if href.startswith(("http://", "https://", "mailto:", "#", "data:", "tel:")):
                continue
            target = (path.parent / href.split("#")[0]).resolve()
            if href.split("#")[0] == "":
                continue
            if not target.exists():
                print(f"битая ссылка: {path.relative_to(OUT)} -> {href}")
                problems += 1
        if ".md" in text and re.search(r'href="[^"]+\.md"', text):
            print(f"остался .md-хреф: {path.relative_to(OUT)}")
            problems += 1
    print(f"проверка: {'ок' if not problems else str(problems) + ' проблем'}")
    return 1 if problems else 0


# ---------------------------------------------------------------- сборка


def main() -> int:
    course = collect()
    urls = urls_for(course)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    write("index.html", build_landing(course))
    write("progress.html", build_progress(course))

    search_items: list[tuple[str, str, str, str]] = []
    missing_all: list[str] = []

    for m in course["modules"]:
        html_text, content_text, missing = build_module(course, m, urls)
        write(m.url, html_text)
        missing_all += missing
        search_items.append((m.url, f"{m.code}. {m.title}", m.code, content_text))

        for lesson in m.lessons:
            page, content_text, missing = build_lesson(course, m, lesson, urls)
            write(lesson.url, page)
            missing_all += missing
            search_items.append(
                (lesson.url, f"{lesson.num or lesson.idx + 1}. {lesson.title}", f"{m.code} · {m.title}", content_text)
            )

        for slug, label, _desc, url in m.aux:
            page, content_text, missing = build_doc(course, url, ROOT / m.id / f"{slug}.md",
                                                    f"{m.code} · {label}", urls)
            write(url, page)
            missing_all += missing
            search_items.append((url, f"{m.code}. {label}", m.code, content_text))

    for url, src, title in (
        ("capstone/index.html", ROOT / "capstone" / "README.md", "Капстоун"),
        ("interview/index.html", ROOT / "interview" / "README.md", "Интервью"),
        ("resume/index.html", ROOT / "resume" / "README.md", "Резюме"),
        ("contents.html", ROOT / "CONTENTS.md", "Карта курса"),
        ("about.html", ROOT / "README.md", "О курсе"),
        ("plan.html", WS / "DevOps-Course-Plan-2026.md", "План курса"),
    ):
        page, content_text, missing = build_doc(course, url, src, title, urls)
        write(url, page)
        missing_all += missing
        search_items.append((url, title, "Материалы", content_text))

    build_assets(course, search_items)

    print(f"модулей: {len(course['modules'])}")
    print(f"уроков: {course['total_lessons']}")
    print(f"часов: {course['total_hours']}")
    print(f"вопросов: {course['total_questions']}, кейсов: {course['total_cases']}")
    print(f"страниц: {len(list(OUT.rglob('*.html')))}")
    if missing_all:
        print("неразрешённые ссылки:")
        for href in sorted(set(missing_all)):
            print("  ", href)
    return 0


if __name__ == "__main__":
    code = main()
    if "--check" in sys.argv:
        code = max(code, check())
    raise SystemExit(code)
