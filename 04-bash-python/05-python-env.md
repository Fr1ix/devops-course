# 4.5. Python: окружение и структура проекта

**5 часов · как начать проект так, чтобы через месяц он запускался**

---

## 1. Зачем это

Bash хорош для «склеить команды». Как только нужна логика посложнее — JSON с вложенностью, HTTP с
ретраями, тесты, обработка ошибок — начинается Python.

Но у Python есть своя «первая стена»: **зависимости**. Если ставить пакеты в системный Python, через
неделю проект не запускается ни у вас, ни у коллеги, а `apt` ломается. Именно поэтому этот урок —
про окружение и структуру, а не про синтаксис (синтаксис вы знаете или догоните по ходу).

После урока: проект, который разворачивается двумя командами, ставится как CLI-утилита и запускается
как `toolbox --help`.

---

## 2. Теоретический базис

### Почему нельзя `sudo pip install`

В Ubuntu 24.04 работает PEP 668: системный Python помечен «externally managed», и `pip install` вне
venv отказывает:

```
error: externally-managed-environment
```

Это защита: пакеты из `pip` конфликтуют с пакетами из `apt`, и можно сломать систему. Правильные
варианты:

1. **venv** (рекомендуется) — изолированное окружение в каталоге проекта;
2. `pipx` — для CLI-утилит, которые нужны глобально;
3. `apt install python3-<пакет>` — если пакет есть в репозитории.

### venv

```bash
python3 -m venv .venv
source .venv/bin/activate       # активировать
which python                    # .venv/bin/python
deactivate                      # выйти
```

Что делает venv: создаёт каталог со своим `python`, `pip` и `site-packages`. Активация просто меняет
`PATH` и `VIRTUAL_ENV`. **Окружение не «включается» глобально** — только в текущей оболочке.

В `.gitignore` — `.venv/` (окружение не коммитится).

### Зависимости: `requirements.txt` против `pyproject.toml`

| Формат | Где уместен |
|---|---|
| `requirements.txt` | быстрые скрипты, «просто список» |
| `pyproject.toml` (`[project] dependencies`) | проект/пакет, CLI, публикация |
| lock-файл (`uv.lock`, `poetry.lock`, `requirements.lock`) | воспроизводимость сборки |

Современный минимум — `pyproject.toml`:

```toml
[project]
name = "devops-toolbox"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["requests>=2.32,<3", "pyyaml>=6.0,<7"]

[project.scripts]
toolbox = "toolbox.cli:main"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"
```

`[project.scripts]` создаёт консольную команду `toolbox` — после `pip install -e .` она появится
в `.venv/bin/`.

### Структура проекта

```
devops-toolbox/
  pyproject.toml
  README.md
  .gitignore
  src/
    toolbox/
      __init__.py
      __main__.py      # python -m toolbox
      cli.py           # argparse + main()
      checks.py
  tests/
    test_checks.py
```

**src-layout** (пакет в `src/`) — чтобы импорты не «случайно» работали из корня: код либо установлен,
либо его нет. Это ловит ошибки упаковки заранее.

### Стандартная библиотека — сначала она

| Задача | Модуль |
|---|---|
| пути и файлы | `pathlib` |
| JSON/CSV | `json`, `csv` |
| CLI | `argparse` |
| логи | `logging` |
| запуск команд | `subprocess` |
| HTTP | `urllib.request` (для простого), `requests` (удобнее) |
| структуры данных | `dataclasses` |
| типы | `typing` |

Правило: если задача решается stdlib — решайте stdlib. Меньше зависимостей — меньше проблем.

### Типы и стиль

```python
from dataclasses import dataclass

@dataclass
class HostCheck:
    host: str
    port: int
    ok: bool
    latency_ms: float | None = None
```

- Type hints помогают читать код и ловят часть ошибок (`mypy` — опционально).
- `ruff` — линтер + формат (заменяет flake8/black/isort в одном).

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `python3 -m venv .venv` | создать окружение |
| `source .venv/bin/activate` | активировать |
| `pip install -e .` | установить проект в editable-режиме |
| `pip install -r requirements.txt` | поставить зависимости |
| `pip list` / `pip freeze` | что установлено / список версий |
| `python -m toolbox` | запуск пакета (`__main__.py`) |
| `python -c "import sys; print(sys.version)"` | версия |
| `which python` | какое окружение активно |
| `ruff check .` / `ruff format .` | линт / формат |
| `pytest -q` | тесты |
| `python -m pipx install .` | установить CLI глобально (опционально) |

---

## 4. Лабораторная работа

### Шаг 1. Создать проект и окружение

```bash
mkdir -p ~/projects/devops-toolbox && cd ~/projects/devops-toolbox
python3 --version
python3 -m venv .venv
source .venv/bin/activate
which python
python -m pip install -U pip
```

### Шаг 2. Структура и `pyproject.toml`

```bash
mkdir -p src/toolbox tests

cat > pyproject.toml <<'EOF'
[project]
name = "devops-toolbox"
version = "0.1.0"
description = "Учебная CLI-утилита курса DevOps"
requires-python = ">=3.12"
dependencies = []

[project.scripts]
toolbox = "toolbox.cli:main"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.ruff]
line-length = 100
target-version = "py312"
EOF

cat > src/toolbox/__init__.py <<'EOF'
__version__ = "0.1.0"
EOF

cat > src/toolbox/__main__.py <<'EOF'
from toolbox.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
EOF

cat > src/toolbox/cli.py <<'EOF'
"""Точка входа CLI."""
from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="toolbox", description="DevOps toolbox")
    parser.add_argument("--version", action="store_true", help="показать версию")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        from toolbox import __version__

        print(__version__)
        return 0
    print("используйте --help", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
EOF

cat > .gitignore <<'EOF'
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
dist/
build/
*.egg-info/
EOF

cat > README.md <<'EOF'
# devops-toolbox

Учебная CLI-утилита.

## Установка
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

## Использование
toolbox --help
toolbox --version
EOF
```

### Шаг 3. Установить и запустить

```bash
pip install -e .
toolbox --version
toolbox --help
python -m toolbox --version
```

**Что произошло:** `pip install -e .` зарегистрировал консольную команду `toolbox` в `.venv/bin`,
и она работает из любого каталога, пока окружение активно.

Проверьте, что она не работает вне venv:

```bash
deactivate
toolbox --version || echo "вне venv команды нет — это правильно"
source .venv/bin/activate
```

### Шаг 4. Импорты и `sys.path`

```bash
cd ~/projects/devops-toolbox
python -c "import toolbox; print(toolbox.__version__)"    # работает (editable)
cd /tmp
python -c "import toolbox" || echo "из /tmp не найдёт — норм"
```

Запуск `python src/toolbox/cli.py` (как файл) сломается на импортах — это ожидаемо: запускать надо
как модуль (`python -m toolbox`) или через установленную команду.

### Шаг 5. `ruff`

```bash
pip install ruff
ruff check .
ruff format --check .
```

Исправьте замечания: обычно это порядок импортов, длина строк, неиспользуемые импорты.

### Шаг 6. Первая зависимость

```bash
pip install requests pyyaml
pip freeze | grep -E 'requests|PyYAML'
```

Добавьте в `pyproject.toml`:

```toml
dependencies = ["requests>=2.32,<3", "pyyaml>=6.0,<7"]
```

Затем проверьте установку «с нуля»:

```bash
python -m venv .venv-test
source .venv-test/bin/activate
pip install -e .
python -c "import requests, yaml; print('зависимости ок')"
deactivate && rm -rf .venv-test
source .venv/bin/activate
```

**Вывод:** проект должен подниматься из чистого окружения по инструкции из README — это и есть
воспроизводимость.

---

## 5. Частые ошибки новичков

1. **`sudo pip install`.** Ломает системный Python и `apt`; PEP 668 блокирует, и это хорошо.
2. **`pip install` без активации venv.** Ставится в пользовательский/системный каталог; проект
   «работает у меня».
3. **Коммит `.venv/`.** Тысячи файлов и «не тот» Python у коллеги.
4. **Зависимости без версий.** Через полгода `pip install` ставит несовместимые версии.
5. **Относительные импорты в скрипте.** `from .checks import ...` не работает при запуске файла —
   только при `-m` или установке.
6. **`print` вместо `logging`.** Логи не уровневые, не пишутся в stderr, мешают в пайпах.
7. **Хардкод путей.** `/home/user/...` — не работает на сервере; `pathlib.Path`, переменные окружения.
8. **Нет `pyproject.toml`, только `requirements.txt`.** Нет команды и метаданных; проект нельзя
   «поставить».
9. **Секреты в коде.** Читать из переменных окружения/файла (`os.environ`), не коммитить.
10. **Запуск «из IDE».** В CI всё падает, потому что IDE подставляла пути. Проверять из терминала.

---

## 6. Сломай и почини

### Поломка 1: установка в системный Python

```bash
deactivate 2>/dev/null || true
python3 -m pip install requests 2>&1 | tail -5
```

Ожидаемо: `error: externally-managed-environment` (PEP 668) с подсказкой про venv/pipx/apt.

**Вывод:** система защищена от вас. Не обходите (`--break-system-packages`) — это путь к «сломанному
apt».

### Поломка 2: `ModuleNotFoundError` при запуске не оттуда

```bash
cd ~/projects/devops-toolbox
python src/toolbox/cli.py --version; echo "код: $?"
```

Ожидаемо: `ModuleNotFoundError: No module named 'toolbox'` — потому что `src` не в `sys.path`.

**Лечение:** запускать `python -m toolbox` из корня проекта или через установленную команду
`toolbox`. Это не «Python сломался», а отсутствие установки.

---

## 7. Контрольные вопросы

<details><summary>1. Почему в Ubuntu 24.04 `pip install` в систему запрещён?</summary>

PEP 668: системный Python помечен externally-managed, чтобы pip-пакеты не конфликтовали с apt и не
ломали систему.
</details>

<details><summary>2. Что делает `python3 -m venv .venv`?</summary>

Создаёт изолированное окружение со своими `python`, `pip` и `site-packages`. Активация меняет `PATH`.
</details>

<details><summary>3. Чем `requirements.txt` отличается от `pyproject.toml`?</summary>

`requirements.txt` — простой список зависимостей. `pyproject.toml` — метаданные проекта (имя, версия,
зависимости, команды, сборка), стандарт для пакетов и CLI.
</details>

<details><summary>4. Что делает `pip install -e .`?</summary>

Устанавливает проект в editable-режиме: изменения в коде сразу видны, команда `toolbox` появляется
в окружении.
</details>

<details><summary>5. Зачем src-layout?</summary>

Пакет не импортируется «случайно» из корня: либо он установлен, либо нет. Ловит ошибки упаковки.
</details>

<details><summary>6. Почему `python src/module.py` может не работать?</summary>

При запуске файла `sys.path[0]` — каталог файла, а не корень проекта; пакетные импорты не находятся.
Нужно `python -m package` или установка.
</details>

<details><summary>7. Что делает `[project.scripts]`?</summary>

Регистрирует консольную команду, которая вызывает указанную функцию (`toolbox = "toolbox.cli:main"`).
</details>

<details><summary>8. Зачем нужен `.gitignore` для Python?</summary>

Исключить `.venv/`, `__pycache__/`, `*.pyc`, кэши линтеров/тестов, `dist/`, `*.egg-info` — мусор и
окружения не должны попадать в Git.
</details>

<details><summary>9. Чем `ruff` отличается от `black`/`flake8`?</summary>

`ruff` — быстрый линтер и форматтер в одном инструменте (заменяет несколько). Настраивается в
`pyproject.toml`.
</details>

<details><summary>10. Как проверить, что проект разворачивается «с нуля»?</summary>

Чистое venv → `pip install -e .` → запуск по инструкции из README. Если падает — инструкция/зависимости
неполные.
</details>

<details><summary>11. Почему зависимость стоит фиксировать диапазоном (`requests>=2.32,<3`)?</summary>

Полная фиксация устаревает, отсутствие — ломается на мажорных обновлениях. Диапазон — компромисс;
lock-файл — для полной воспроизводимости.
</details>

<details><summary>12. Где хранить секреты в Python-проекте?</summary>

В переменных окружения/файле, который не в Git (`os.environ`), либо в секрет-менеджере (М11). Никогда —
в коде и `pyproject.toml`.
</details>

---

## 8. Критерий готовности

- [ ] Создал venv, установил проект через `pip install -e .`.
- [ ] `toolbox --version` и `python -m toolbox` работают; вне venv — нет.
- [ ] `pyproject.toml` с зависимостями и `[project.scripts]`.
- [ ] Структура `src/toolbox/` с `__init__.py`, `__main__.py`, `cli.py`.
- [ ] `.gitignore` исключает `.venv/`, кэши, `dist/`.
- [ ] `ruff check .` проходит.
- [ ] Проект поднимается из чистого venv по README.
- [ ] Воспроизвёл PEP 668 и `ModuleNotFoundError`, объяснил причины.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [4.6. Python: файлы, JSON/YAML, HTTP и API](06-python-files-http.md).
