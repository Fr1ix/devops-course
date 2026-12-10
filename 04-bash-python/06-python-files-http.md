# 4.6. Python: файлы, JSON/YAML, HTTP и API

**7 часов · то, чем реально занимается автоматизация: читать конфиги, ходить в API, писать отчёты**

---

## 1. Зачем это

Почти любой DevOps-инструмент делает три вещи:

1. **Читает конфиг** (YAML/JSON) — список хостов, параметры окружения, настройки.
2. **Ходит во внешние системы** — API облака, GitHub, Kubernetes, мониторинга.
3. **Пишет результат** — отчёт, JSON для другого инструмента, Markdown для человека.

Всё это — `pathlib`, `json`, `yaml`, `requests`. Здесь же живут самые дорогие ошибки: нет таймаута
(скрипт висит), нет проверки статуса (молча «успешно»), нет ретраев (падает на первом 502),
небезопасный `yaml.load` (выполнение кода).

---

## 2. Теоретический базис

### `pathlib` вместо `os.path`

```python
from pathlib import Path

base = Path("/srv/app")
conf = base / "config" / "app.yaml"       # склейка путей через /
text = conf.read_text(encoding="utf-8")
(Path("out") / "report.md").write_text(text, encoding="utf-8")

for p in base.rglob("*.log"):              # рекурсивный glob
    print(p, p.stat().st_size)
```

Плюсы: объект вместо строк, `/` вместо `os.path.join`, методы `exists()`, `mkdir(parents=True,
exist_ok=True)`, `resolve()`, `glob()`/`rglob()`.

**Всегда указывайте `encoding="utf-8"`** при чтении/записи текста: иначе на разных системах
поведение зависит от локали.

### JSON

```python
import json

data = json.loads(text)         # строка → объект
text = json.dumps(data, indent=2, ensure_ascii=False)
```

- `ensure_ascii=False` — чтобы кириллица не превращалась в `\uXXXX`.
- `sort_keys=True` — стабильный diff.
- Ошибки: `json.JSONDecodeError` — ловить явно и сообщать, какой файл сломан.
- **JSONL** (по объекту на строку) — удобно для логов: читать построчно, не грузя файл целиком.

### YAML

```python
import yaml

with open("config.yaml", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)          # ТОЛЬКО safe_load
```

**Почему `safe_load`, а не `load`:** `yaml.load` без `Loader` может создавать произвольные Python-объекты
и выполнять код из файла. `safe_load` — только данные.

YAML удобнее JSON для конфигов (комментарии, читаемость), но коварнее: отступы, `yes/no` как булевы
значения (`on`, `off`, `yes`, `no`), `:` в строках, дубликаты ключей (последний выигрывает молча).

### HTTP: `requests`

```python
import requests

try:
    r = requests.get(url, timeout=(3, 10), headers={"Accept": "application/json"})
    r.raise_for_status()
    data = r.json()
except requests.Timeout:
    ...   # сервер не ответил
except requests.ConnectionError:
    ...   # нет сети/отказ
except requests.HTTPError as e:
    ...   # 4xx/5xx
```

Обязательные вещи:

| Практика | Зачем |
|---|---|
| `timeout=(connect, read)` | без него запрос может висеть бесконечно |
| `raise_for_status()` | иначе 500 обработается как успех |
| `Session()` | переиспользование соединения, общие заголовки, cookie |
| ретраи с backoff | 502/503/429 — временные |
| пагинация | API отдают по 100 записей |
| лимиты (`Retry-After`) | не долбить сервер |
| секреты из env | не в коде и не в Git |

Ретраи — вручную или через `urllib3.util.retry.Retry`:

```python
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

s = requests.Session()
s.mount("https://", HTTPAdapter(max_retries=Retry(
    total=4, backoff_factor=0.5, status_forcelist=[429, 502, 503, 504],
)))
```

**Важно:** ретраить только идемпотентные запросы (GET/PUT/DELETE). Повторный `POST` может создать
второй заказ.

---

## 3. Команды и синтаксис

| Что | Как |
|---|---|
| путь | `Path("a") / "b"`, `.read_text()`, `.write_text()` |
| каталог | `mkdir(parents=True, exist_ok=True)` |
| поиск файлов | `.glob("*.yaml")`, `.rglob("*.log")` |
| JSON | `json.loads/dumps`, `json.load/dump` |
| JSONL | читать построчно, `json.loads(line)` |
| YAML | `yaml.safe_load`, `yaml.safe_dump` |
| CSV | `csv.DictReader` |
| HTTP | `requests.get(..., timeout=...)`, `raise_for_status()` |
| сессия | `requests.Session()` |
| ретраи | `HTTPAdapter(max_retries=Retry(...))` |
| секрет | `os.environ["TOKEN"]` / `os.getenv("TOKEN")` |
| файл построчно | `for line in Path(f).read_text().splitlines()` (для больших — `open()` итератор) |

---

## 4. Лабораторная работа

```bash
cd ~/projects/devops-toolbox
source .venv/bin/activate
pip install requests pyyaml
```

### Шаг 1. Конфиг: чтение, значения по умолчанию, валидация

```bash
mkdir -p config
cat > config/hosts.yaml <<'EOF'
defaults:
  port: 22
  timeout: 2
hosts:
  - name: local
    address: 127.0.0.1
  - name: remote
    address: 192.0.2.10
    port: 2222
EOF

cat > src/toolbox/config.py <<'EOF'
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Host:
    name: str
    address: str
    port: int
    timeout: float


def load_hosts(path: str | Path) -> list[Host]:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"конфиг не найден: {p}")

    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    defaults = raw.get("defaults", {})
    items = raw.get("hosts") or []
    if not items:
        raise ValueError("в конфиге нет hosts")

    result: list[Host] = []
    for item in items:
        if "name" not in item or "address" not in item:
            raise ValueError(f"у хоста нет name/address: {item}")
        result.append(
            Host(
                name=str(item["name"]),
                address=str(item["address"]),
                port=int(item.get("port", defaults.get("port", 22))),
                timeout=float(item.get("timeout", defaults.get("timeout", 2))),
            )
        )
    return result
EOF
```

Проверка:

```bash
python - <<'PY'
from toolbox.config import load_hosts
for h in load_hosts("config/hosts.yaml"):
    print(h)
PY
```

**Обратите внимание:** значения по умолчанию (port/timeout) берутся из `defaults`, значения хоста
их перекрывают. Ошибки формулируются так, чтобы было понятно, что не так.

### Шаг 2. Отчёт: JSONL и Markdown

```bash
cat > src/toolbox/report.py <<'EOF'
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any


def write_jsonl(path: str | Path, rows: list[dict[str, Any]]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_markdown(path: str | Path, rows: list[dict[str, Any]], title: str = "Отчёт") -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {title}", "", "| " + " | ".join(rows[0].keys()) + " |" if rows else "| — |"]
    if rows:
        lines.append("|" + "---|" * len(rows[0]))
        for r in rows:
            lines.append("| " + " | ".join(str(v) for v in r.values()) + " |")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
EOF
```

Проверка:

```bash
python - <<'PY'
from toolbox.report import write_jsonl, write_markdown
rows = [{"host": "local", "port": 22, "ok": True}, {"host": "remote", "port": 2222, "ok": False}]
write_jsonl("out/report.jsonl", rows)
write_markdown("out/report.md", rows, "Проверка хостов")
print(open("out/report.md").read())
PY
```

### Шаг 3. HTTP с таймаутом, статусом и ретраями

```bash
cat > src/toolbox/http.py <<'EOF'
from __future__ import annotations

import logging
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)


def make_session(retries: int = 3) -> requests.Session:
    s = requests.Session()
    s.headers.update({"Accept": "application/json", "User-Agent": "devops-toolbox/0.1"})
    s.mount(
        "http://",
        HTTPAdapter(max_retries=Retry(total=retries, backoff_factor=0.3,
                                      status_forcelist=[429, 502, 503, 504], allowed_methods=["GET"])),
    )
    s.mount(
        "https://",
        HTTPAdapter(max_retries=Retry(total=retries, backoff_factor=0.3,
                                      status_forcelist=[429, 502, 503, 504], allowed_methods=["GET"])),
    )
    return s


def get_json(session: requests.Session, url: str, timeout: tuple[float, float] = (3.0, 10.0)) -> Any:
    log.debug("GET %s", url)
    r = session.get(url, timeout=timeout)
    r.raise_for_status()
    return r.json()
EOF
```

### Шаг 4. Проверить на локальном сервере

Нужен HTTP-сервер с эндпоинтами. Сделаем минимальный:

```bash
cat > /tmp/api_server.py <<'EOF'
import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/ok"):
            body = json.dumps({"status": "ok"}).encode()
            self.send_response(200)
        elif self.path.startswith("/slow"):
            import time; time.sleep(5)
            body = b'{"slow": true}'
            self.send_response(200)
        elif self.path.startswith("/flaky"):
            body = b'{"err": "boom"}'
            self.send_response(503)
        else:
            body = b'{"err": "not found"}'
            self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


HTTPServer(("127.0.0.1", 8099), H).serve_forever()
EOF
nohup python3 /tmp/api_server.py > /tmp/api.log 2>&1 &
sleep 1
```

Проверка:

```bash
python - <<'PY'
import logging
from toolbox.http import get_json, make_session

logging.basicConfig(level=logging.DEBUG)
s = make_session()

print(get_json(s, "http://127.0.0.1:8099/ok"))

for url in ("http://127.0.0.1:8099/missing", "http://127.0.0.1:8099/flaky"):
    try:
        get_json(s, url)
    except Exception as e:
        print(type(e).__name__, e)
PY
```

**Разбор:** 404 даёт `HTTPError`, 503 — ретраи и потом `HTTPError` (с задержками), `/slow` с таймаутом
`(3,10)` успеет, а с `(1,1)` — `Timeout`.

### Шаг 5. Пагинация (типовой API)

```bash
cat > /tmp/api_pages.py <<'EOF'
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

ITEMS = [{"id": i} for i in range(1, 26)]


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(self.path).query)
        page = int(q.get("page", ["1"])[0])
        size = int(q.get("size", ["10"])[0])
        chunk = ITEMS[(page - 1) * size: page * size]
        body = json.dumps({"items": chunk, "page": page, "total": len(ITEMS)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


HTTPServer(("127.0.0.1", 8098), H).serve_forever()
EOF
nohup python3 /tmp/api_pages.py > /tmp/pages.log 2>&1 &
sleep 1

python - <<'PY'
import requests

s = requests.Session()
items, page = [], 1
while True:
    r = s.get("http://127.0.0.1:8098/items", params={"page": page, "size": 10}, timeout=5)
    r.raise_for_status()
    data = r.json()
    items.extend(data["items"])
    if len(data["items"]) < 10:
        break
    page += 1

print("всего:", len(items), "страниц:", page)
PY
```

### Шаг 6. Секреты из окружения

```bash
python - <<'PY'
import os

token = os.environ.get("API_TOKEN")
if not token:
    print("API_TOKEN не задан — работаем без авторизации (для локального сервера ок)")
else:
    print("токен задан, длина:", len(token))
PY

API_TOKEN=dummy python - <<'PY'
import os
print("токен:", os.environ["API_TOKEN"])
PY
```

**Правило:** токены — в переменные окружения или файл вне Git; в коде — только `os.environ`.

---

## 5. Частые ошибки новичков

1. **`yaml.load`.** Может выполнить код из файла. Только `safe_load`.
2. **Нет `timeout` в `requests`.** Скрипт висит навсегда; в CI — таймаут джобы спустя час.
3. **Нет `raise_for_status()`.** 500-й ответ парсится как успешный, потом «странные» ошибки ниже.
4. **Ретраи на `POST`.** Дубли заказов/ресурсов. Ретраить только идемпотентное.
5. **Хардкод токена в коде.** Утечка при первом коммите.
6. **Нет `encoding="utf-8"`.** На разных системах — разные кодировки, «кракозябры» в отчётах.
7. **Чтение файла целиком.** Для логов на гигабайты — итератор по строкам.
8. **Молчаливый `except Exception: pass`.** Ошибки исчезают. Ловите конкретное и логируйте.
9. **Предположение о форме JSON.** `data["items"][0]["id"]` — падает на пустом списке. Проверяйте.
10. **Нет пагинации.** Получаете первые 100 из 5000 и думаете, что всё.

---

## 6. Сломай и почини

### Поломка 1: без таймаута

```bash
python - <<'PY'
import requests, time
start = time.time()
try:
    requests.get("http://127.0.0.1:8099/slow")   # без timeout — висит
except Exception as e:
    print("ошибка:", e)
print("прошло:", round(time.time() - start, 1))
PY
```

Уберите `Ctrl+C` и повторите с `timeout=(1, 1)` — получите `Timeout` за ~1 секунду.

**Вывод:** таймаут — не «для красоты», а обязательный параметр любого сетевого вызова.

### Поломка 2: `yaml.load` и «данные с сюрпризом»

```bash
cat > /tmp/evil.yaml <<'EOF'
!!python/object/apply:os.system ["echo 'выполнился код из yaml'"]
EOF

python - <<'PY'
import yaml
try:
    data = yaml.load(open("/tmp/evil.yaml"), Loader=yaml.UnsafeLoader)
    print("загружено:", data)
except Exception as e:
    print("ошибка:", type(e).__name__, e)
PY
```

Если код выполнился — вы только что увидели, почему `safe_load` обязателен. В `safe_load` та же строка
даст `ConstructorError`.

---

## 7. Контрольные вопросы

<details><summary>1. Почему `yaml.safe_load`, а не `yaml.load`?</summary>

`safe_load` создаёт только данные. `load` с небезопасным загрузчиком может создавать произвольные
объекты и выполнять код из файла.
</details>

<details><summary>2. Зачем `timeout` в `requests` и что означают два значения?</summary>

Чтобы не висеть бесконечно. `(connect, read)`: время на установку соединения и время на чтение ответа.
</details>

<details><summary>3. Что делает `raise_for_status()`?</summary>

Бросает `HTTPError` на 4xx/5xx. Без него ошибка сервера притворяется успехом.
</details>

<details><summary>4. Почему ретраи только для идемпотентных методов?</summary>

Повторный `POST` создаёт дубликат (второй заказ). GET/PUT/DELETE можно повторять безопасно
(при корректной реализации).
</details>

<details><summary>5. Что такое пагинация и как её обрабатывать?</summary>

API отдаёт данные порциями. Цикл: запрос → накопление → проверка, что пришло меньше страницы/есть
`next` → остановка.
</details>

<details><summary>6. Чем `pathlib` удобнее `os.path`?</summary>

Объект пути с методами (`read_text`, `glob`, `stat`), `/` для склейки, единый API для Windows/Linux.
</details>

<details><summary>7. Зачем `ensure_ascii=False` в `json.dumps`?</summary>

Чтобы кириллица оставалась читаемой, а не `\uXXXX`. Удобно для отчётов и diff.
</details>

<details><summary>8. Что такое JSONL и зачем он?</summary>

Один JSON-объект на строку. Удобно для логов и потоковой обработки: можно читать/писать построчно.
</details>

<details><summary>9. Как хранить токены?</summary>

В переменных окружения (`os.environ`) или файле вне Git; в CI — секреты пайплайна. Никогда в коде.
</details>

<details><summary>10. Что делать с `429 Too Many Requests`?</summary>

Уважать `Retry-After`, добавить backoff и лимит попыток, снизить параллелизм. Не «долбить» повторно
сразу.
</details>

<details><summary>11. Почему нельзя читать большой лог через `read_text().splitlines()`?</summary>

Файл целиком попадёт в память. Итерируйте по файлу: `with open(...) as f: for line in f:`.
</details>

<details><summary>12. Как сделать отчёт, который можно пайпить в `jq`?</summary>

Выводить JSON в `stdout` (`--format json`), а логи/диагностику — в `stderr`. Тогда `toolbox report
--format json | jq` работает.
</details>

---

## 8. Критерий готовности

- [ ] Читаю YAML-конфиг через `safe_load`, с значениями по умолчанию и валидацией.
- [ ] Пишу отчёт в JSONL и Markdown через `pathlib` с `encoding="utf-8"`.
- [ ] HTTP-запрос с таймаутом, `raise_for_status`, сессией и ретраями.
- [ ] Обрабатываю 404/503/timeout разными исключениями.
- [ ] Сделал пагинацию и собрал все элементы.
- [ ] Секреты читаю из переменных окружения.
- [ ] Воспроизвёл зависание без таймаута и «код из yaml» — объяснил оба.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [4.7. Python: CLI, логирование, ошибки, ретраи](07-python-cli-logging.md).
