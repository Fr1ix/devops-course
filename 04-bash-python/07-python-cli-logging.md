# 4.7. Python: CLI, логирование, ошибки, ретраи

**6 часов · как сделать инструмент, которым удобно пользоваться в CI и в 3 часа ночи**

---

## 1. Зачем это

Скрипт и инструмент отличаются не объёмом кода, а интерфейсом:

- **инструмент** имеет `--help`, подкоманды, коды возврата, `--dry-run` и понятные сообщения об ошибках;
- **скрипт** «работает, если знаешь, как запускать».

И второе: когда что-то пошло не так в 3 часа ночи, вы смотрите **логи**. Если их нет или они в
`stdout` вперемешку с данными — вы ничего не поймёте.

Этот урок — про интерфейс и наблюдаемость: `argparse`, `logging`, собственные исключения, ретраи и
правильные коды возврата.

---

## 2. Теоретический базис

### `argparse`: подкоманды

```python
parser = argparse.ArgumentParser(prog="toolbox")
sub = parser.add_subparsers(dest="cmd", required=True)

p_check = sub.add_parser("check", help="проверить хосты")
p_check.add_argument("--config", required=True)
p_check.add_argument("--format", choices=["table", "json"], default="table")
p_check.add_argument("--timeout", type=float, default=2.0)

p_report = sub.add_parser("report", help="собрать отчёт")
p_report.add_argument("--out", required=True)
```

- `dest="cmd"` — куда попадёт имя подкоманды.
- `required=True` — без подкоманды ошибка (код 2).
- `choices` — валидация значения.
- `type=float` — приведение типа (и понятная ошибка при неверном вводе).

Общие флаги (`-v/--verbose`) удобно выносить в «родительский» парсер:

```python
common = argparse.ArgumentParser(add_help=False)
common.add_argument("-v", "--verbose", action="count", default=0)
common.add_argument("-q", "--quiet", action="store_true")
```

### Коды возврата

| Код | Значение |
|---|---|
| 0 | успех |
| 1 | «проверка не прошла» / runtime-ошибка |
| 2 | ошибка использования (неверные аргументы) — это делает argparse сам |
| 3+ | свои смыслы (например, «нет доступа», «таймаут») |

```python
def main(argv: list[str] | None = None) -> int:
    ...
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
```

**Правило:** библиотека/функции **не вызывают** `sys.exit` — они возвращают код или бросают исключение.
Решение «завершиться» принимает только `main`.

### `stdout` — данные, `stderr` — диагностика

Это не стиль, а контракт:

```bash
toolbox check --format json | jq '.failed'     # в stdout должен быть только JSON
toolbox check --format json 2>/dev/null | jq   # ошибки/прогресс не мешают
```

Поэтому:

- результат (JSON/таблица) — `print(...)` в stdout;
- логи, прогресс, предупреждения — `logging` в stderr;
- `--quiet` отключает информационные сообщения, но не ошибки.

### `logging`

```python
import logging

log = logging.getLogger(__name__)

def setup_logging(verbose: int = 0) -> None:
    level = logging.WARNING
    if verbose == 1:
        level = logging.INFO
    elif verbose >= 2:
        level = logging.DEBUG
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        stream=sys.stderr,          # важно: stderr, не stdout
    )
```

- `getLogger(__name__)` в каждом модуле — по имени видно, откуда сообщение.
- Уровни: DEBUG (детали), INFO (что делаем), WARNING (странно, но живём), ERROR (сломалось),
  CRITICAL (всё).
- `basicConfig` вызывается **один раз** — в точке входа. В библиотеке — нет.
- **Не логировать секреты**: токены, пароли, содержимое `Authorization`.

### Свои исключения

```python
class ToolboxError(Exception):
    """Базовая ошибка инструмента."""

class ConfigError(ToolboxError):
    """Проблема с конфигом."""

class HostUnavailable(ToolboxError):
    """Хост не отвечает."""
```

Зачем: можно ловить «свои» ошибки отдельно от «чужих» (баги), и сообщения становятся осмысленными.

```python
try:
    cfg = load_hosts(path)
except ConfigError as e:
    log.error("конфиг: %s", e)
    return 2
```

Не глотать:

```python
try:
    ...
except Exception:      # ПЛОХО
    pass
```

Правильно: ловить конкретное, логировать, либо пробрасывать с контекстом (`raise ... from e`).

### Ретраи

Ручной вариант с backoff и jitter:

```python
import random
import time

def retry(fn, attempts: int = 4, base: float = 0.3):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except (TimeoutError, ConnectionError) as e:
            last = e
            if i == attempts - 1:
                break
            delay = base * (2 ** i) * (0.5 + random.random() / 2)
            time.sleep(delay)
    raise last
```

Правила: только для временных ошибок и идемпотентных операций; ограничение попыток; backoff
обязателен (иначе «retry storm»).

---

## 3. Команды и синтаксис

| Что | Как |
|---|---|
| подкоманды | `add_subparsers(dest="cmd", required=True)` |
| общие флаги | `argparse.ArgumentParser(add_help=False)` |
| версия | `add_argument("--version", action="version", version=__version__)` |
| типы/выбор | `type=float`, `choices=[...]` |
| коды | `return 2` из `main`, `raise SystemExit(main())` |
| лог | `logging.getLogger(__name__)`, `basicConfig(stream=sys.stderr)` |
| уровни | `-v` → INFO, `-vv` → DEBUG |
| исключения | `class XError(Exception)`, `raise XError(...) from e` |
| ретраи | backoff + jitter, max attempts |
| пайп | результат в stdout, логи в stderr |

---

## 4. Лабораторная работа

```bash
cd ~/projects/devops-toolbox
source .venv/bin/activate
```

### Шаг 1. Переписать `cli.py` на подкоманды

```bash
cat > src/toolbox/errors.py <<'EOF'
class ToolboxError(Exception):
    """Базовая ошибка инструмента."""


class ConfigError(ToolboxError):
    """Ошибка конфигурации."""


class HostUnavailable(ToolboxError):
    """Хост не отвечает."""
EOF

cat > src/toolbox/logging_setup.py <<'EOF'
from __future__ import annotations

import logging
import sys


def setup_logging(verbose: int = 0, quiet: bool = False) -> None:
    level = logging.WARNING
    if quiet:
        level = logging.ERROR
    elif verbose == 1:
        level = logging.INFO
    elif verbose >= 2:
        level = logging.DEBUG

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        stream=sys.stderr,
        force=True,
    )
EOF

cat > src/toolbox/cli.py <<'EOF'
"""Точка входа CLI."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from toolbox import __version__
from toolbox.config import load_hosts
from toolbox.errors import ConfigError, ToolboxError
from toolbox.logging_setup import setup_logging
from toolbox.report import write_jsonl, write_markdown

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="count", default=0, help="подробнее (-vv — debug)")
    common.add_argument("-q", "--quiet", action="store_true", help="только ошибки")

    parser = argparse.ArgumentParser(prog="toolbox", description="DevOps toolbox (учебный)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", parents=[common], help="проверить хосты из конфига")
    p_check.add_argument("--config", required=True, type=Path)
    p_check.add_argument("--format", choices=["table", "json"], default="table")

    p_report = sub.add_parser("report", parents=[common], help="собрать отчёт")
    p_report.add_argument("--config", required=True, type=Path)
    p_report.add_argument("--out", required=True, type=Path)
    p_report.add_argument("--format", choices=["md", "jsonl"], default="md")

    return parser


def cmd_check(args: argparse.Namespace) -> int:
    hosts = load_hosts(args.config)
    rows = [{"host": h.name, "address": h.address, "port": h.port, "ok": True} for h in hosts]

    if args.format == "json":
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            print(f"{r['host']:<15} {r['address']}:{r['port']}  {'OK' if r['ok'] else 'FAIL'}")

    return 0 if all(r["ok"] for r in rows) else 1


def cmd_report(args: argparse.Namespace) -> int:
    hosts = load_hosts(args.config)
    rows = [{"host": h.name, "address": h.address, "port": h.port, "ok": True} for h in hosts]
    if args.format == "jsonl":
        write_jsonl(args.out, rows)
    else:
        write_markdown(args.out, rows, title="Проверка хостов")
    log.info("отчёт записан: %s", args.out)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(getattr(args, "verbose", 0), getattr(args, "quiet", False))

    try:
        if args.cmd == "check":
            return cmd_check(args)
        if args.cmd == "report":
            return cmd_report(args)
    except ConfigError as e:
        log.error("конфигурация: %s", e)
        return 2
    except ToolboxError as e:
        log.error("%s", e)
        return 1
    except KeyboardInterrupt:
        log.error("прервано пользователем")
        return 130

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
EOF

pip install -e . >/dev/null
```

### Шаг 2. Проверить интерфейс и коды

```bash
toolbox --help
toolbox check --help
toolbox check --config config/hosts.yaml
echo "код: $?"
toolbox check --config nope.yaml; echo "код: $?"
toolbox check --format json --config config/hosts.yaml | jq .
```

**Проверьте:**

- `--help` у каждой подкоманды;
- отсутствующий конфиг → код 2 и **понятное** сообщение;
- `--format json` даёт чистый JSON в stdout (никаких логов), поэтому `| jq` работает.

### Шаг 3. Убедиться, что логи не ломают пайп

```bash
toolbox check --format json --config config/hosts.yaml -v | jq -e '.[0].host' >/dev/null && echo "JSON чистый"
```

Затем добавьте в `cmd_check` пару `log.info(...)` — с `-v` они пойдут в **stderr** и пайп не сломают:

```bash
toolbox check --config config/hosts.yaml -v 2>/dev/null
```

### Шаг 4. Свои исключения в конфиге

```bash
cat > /tmp/bad.yaml <<'EOF'
hosts:
  - name: broken
EOF

toolbox check --config /tmp/bad.yaml; echo "код: $?"
```

Ожидаемо: `ConfigError`-сообщение «у хоста нет name/address» и код 2.

### Шаг 5. Ретраи

```bash
cat > src/toolbox/retry.py <<'EOF'
from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

from toolbox.errors import ToolboxError

log = logging.getLogger(__name__)
T = TypeVar("T")


def with_retry(fn: Callable[[], T], attempts: int = 4, base: float = 0.3) -> T:
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except (TimeoutError, ConnectionError) as e:
            last = e
            if i == attempts - 1:
                break
            delay = base * (2**i) * (0.5 + random.random() / 2)
            log.warning("попытка %d/%d не удалась: %s; повтор через %.2fs", i + 1, attempts, e, delay)
            time.sleep(delay)
    raise ToolboxError(f"не удалось после {attempts} попыток: {last}") from last
EOF
```

Проверка на «флаки»-сервере из 4.6:

```bash
# сервер из 4.6 должен быть запущен на 8099
python - <<'PY'
import logging
from toolbox.logging_setup import setup_logging
from toolbox.retry import with_retry
import requests

setup_logging(verbose=2)
s = requests.Session()

def call():
    r = s.get("http://127.0.0.1:8099/flaky", timeout=2)
    if r.status_code >= 500:
        raise ConnectionError(f"server {r.status_code}")
    return r.json()

try:
    print(with_retry(call))
except Exception as e:
    print("итог:", type(e).__name__, e)
PY
```

### Шаг 6. `--dry-run`

Добавьте в подкоманду:

```python
p_check.add_argument("--dry-run", action="store_true", help="ничего не делать, показать план")
```

В обработчике:

```python
if args.dry_run:
    log.info("[dry-run] проверил бы %d хостов", len(hosts))
    return 0
```

**Правило:** разрушительные подкоманды обязаны иметь `--dry-run`.

---

## 5. Частые ошибки новичков

1. **`print` для логов.** Ломает пайпы и не имеет уровней. Логи — в `logging`/stderr.
2. **`logging.basicConfig` в библиотеке.** Перебивает настройки приложения. Только в точке входа.
3. **`sys.exit` внутри функций/модулей.** Библиотеку нельзя использовать повторно. Возвращайте код/бросайте.
4. **Всегда `return 0`.** CI «зелёный», хотя проверка провалилась. Код должен отражать результат.
5. **`except Exception: pass`.** Ошибки исчезают, инциденты не разбираются.
6. **Логировать токены и заголовки `Authorization`.** Утечка в логи CI.
7. **Нет `--help` и подкоманд.** Пользователь не знает, как запускать.
8. **`type=str` для чисел/путей.** Ошибки ввода выявляются позже; используйте `type=int/float/Path`.
9. **Ретраи без backoff.** «Retry storm» — сервер и так перегружен.
10. **`-v` не работает после `--`.** Общие флаги нужно ставить до/в правильном месте (parents-парсер
    решает это).

---

## 6. Сломай и почини

### Поломка 1: инструмент «всегда успешен»

Поставьте `return 0` в конце `cmd_check` вместо условия по `ok`. Затем:

```bash
toolbox check --config config/hosts.yaml; echo "код: $?"   # 0, хотя проверка провалилась
```

В CI джоб будет зелёным при поломке. **Лечение:** код по результату (`1`, если есть failed) и явный
тест на это.

### Поломка 2: логи в stdout ломают `jq`

```bash
# добавьте print("проверяю...") перед выводом JSON
toolbox check --format json --config config/hosts.yaml | jq .
```

Получите `jq: parse error`. **Лечение:** всё диагностическое — в `log`/stderr, в stdout — только данные.

---

## 7. Контрольные вопросы

<details><summary>1. Зачем подкоманды вместо кучи флагов?</summary>

Интерфейс становится предсказуемым: `toolbox check`, `toolbox report`, у каждого свой `--help`
и свои аргументы. Легче расширять и документировать.
</details>

<details><summary>2. Какие коды возврата использовать?</summary>

0 успех, 1 проверка не прошла/runtime, 2 ошибка аргументов (argparse), 3+ свои. Код должен отражать
результат, иначе CI врёт.
</details>

<details><summary>3. Почему данные в stdout, а логи в stderr?</summary>

Чтобы результат можно было пайпить (`| jq`, `> report.json`), а диагностика не попадала в данные.
</details>

<details><summary>4. Почему `basicConfig` только в точке входа?</summary>

В библиотеке это переопределит настройки приложения. Библиотека настраивает логгеры, но не корневой
конфиг.
</details>

<details><summary>5. Зачем свои классы исключений?</summary>

Отделить «ожидаемые» ошибки (конфиг, недоступность) от багов; дать осмысленные сообщения и коды.
</details>

<details><summary>6. Почему нельзя `except Exception: pass`?</summary>

Ошибка исчезает: скрипт «успешен», а данные/система в неверном состоянии. Ловить конкретное, логировать.
</details>

<details><summary>7. Как сделать ретраи правильно?</summary>

Только для временных ошибок и идемпотентных операций; ограничение попыток; exponential backoff+jitter;
логирование попыток.
</details>

<details><summary>8. Что должен делать `--dry-run`?</summary>

Показать, что было бы сделано, ничего не меняя; в логах/выводе — план. Обязателен для разрушительных
операций.
</details>

<details><summary>9. Как `-v/-vv` связать с уровнями логирования?</summary>

`action="count"` даёт число; 0 → WARNING, 1 → INFO, 2+ → DEBUG. Настройка — один раз в `main`.
</details>

<details><summary>10. Почему `-q` не должен скрывать ошибки?</summary>

`--quiet` подавляет информационные сообщения, но ошибки нужны всегда: иначе тихий провал.
</details>

<details><summary>11. Как протестировать CLI-интерфейс?</summary>

Запускать `main([...])` в pytest с `capsys` и проверять код возврата/вывод; плюс subprocess-тест
на установленную команду.
</details>

<details><summary>12. Что делать с `KeyboardInterrupt`?</summary>

Ловить в `main`, логировать «прервано», возвращать 130 (стандартный код) — и не оставлять временных
файлов (см. 4.3).
</details>

---

## 8. Критерий готовности

- [ ] `toolbox check/report` с подкомандами и `--help`.
- [ ] `-v/-vv/-q` управляют уровнем, логи идут в stderr.
- [ ] `--format json` даёт чистый JSON, `| jq` работает.
- [ ] Коды возврата отражают результат (проверено `echo $?`).
- [ ] Свои исключения (`ConfigError`, `ToolboxError`) и понятные сообщения.
- [ ] `with_retry` с backoff и логированием попыток.
- [ ] `--dry-run` показывает план, ничего не меняя.
- [ ] Воспроизвёл «всегда 0» и «логи ломают jq», починил.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [4.8. Python: subprocess и безопасность](08-python-subprocess.md).
