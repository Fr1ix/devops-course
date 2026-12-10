# 4.9. Тесты и качество: pytest, ruff, CI

**6 часов · последний урок модуля: как менять код, не боясь его сломать**

---

## 1. Зачем это

Скрипт без тестов можно менять только «на удачу». Через месяц вы не помните, почему там `if` с
таким-то условием; через два — боитесь тронуть. Тесты меняют это: они фиксируют **поведение**,
и любое изменение либо проходит, либо явно показывает, что сломалось.

Плюс тесты — это единственный способ проверить что-то в CI на каждый PR. Без них «зелёный пайплайн»
означает только, что код синтаксически корректен.

После урока: `pytest` с фикстурами, `ruff` без замечаний, `shellcheck` для bash и GitHub Actions,
который это проверяет.

---

## 2. Теоретический базис

### Что тестировать в DevOps-инструменте

| Тестируем | Не тестируем |
|---|---|
| парсинг конфига (валидный/битый) | «работает ли сам Python» |
| форматирование отчёта | внешние API напрямую (сеть) |
| коды возврата CLI | вывод целиком посимвольно |
| бизнес-логику (что считается «ok») | сторонние библиотеки |
| обработку ошибок (таймаут, 404) | точные тексты внешних ошибок |

Пирамида: много unit (быстрые), немного integration (локальный сервер/временные файлы), почти без e2e.

### `pytest`: минимум

```python
import pytest

def test_simple():
    assert 1 + 1 == 2

@pytest.mark.parametrize("value,expected", [(2, 4), (3, 9)])
def test_square(value, expected):
    assert value ** 2 == expected

def test_raises():
    with pytest.raises(ValueError, match="нет hosts"):
        ...
```

Фикстуры — общие подготовки:

```python
@pytest.fixture
def config_file(tmp_path):
    p = tmp_path / "hosts.yaml"
    p.write_text("hosts:\n  - name: local\n    address: 127.0.0.1\n", encoding="utf-8")
    return p
```

Полезные встроенные фикстуры:

| Фикстура | Для чего |
|---|---|
| `tmp_path` | временный каталог (не `/tmp/фикс`) |
| `monkeypatch` | подменить env/функцию/атрибут |
| `capsys` | перехватить stdout/stderr |
| `caplog` | перехватить логи |
| `tmp_path_factory` | каталог на сессию |

### Тестирование CLI

```python
from toolbox.cli import main

def test_check_ok(config_file, capsys):
    code = main(["check", "--config", str(config_file)])
    out = capsys.readouterr().out
    assert code == 0
    assert "OK" in out
```

Проверяются: код возврата, наличие данных в stdout, отсутствие логов в stdout (данные!), понятность
ошибки.

### Сеть в тестах

**Никогда** не ходите в интернет из unit-тестов. Варианты:

1. **Fake-сервер** на `http.server` в потоке (как в 4.6) — реалистично и без сети.
2. **`monkeypatch`** — подменить метод сессии:

```python
def test_http_error(monkeypatch):
    class FakeResp:
        status_code = 404
        def raise_for_status(self):
            raise requests.HTTPError("404")
    monkeypatch.setattr(requests.Session, "get", lambda self, *a, **k: FakeResp())
```

3. `responses`/`respx` — библиотеки для моков HTTP (опционально).

### Детерминизм

- Время: не «сейчас», а переданное/подменённое (`monkeypatch` на `datetime` или параметр).
- Случайность: `random.seed(...)` или фиксированные данные.
- Сортировка: не полагайтесь на порядок `dict`/файлов, если он не задан.
- Файлы: `tmp_path`, не `/tmp/fixed`.
- Сеть: не использовать.

### `ruff`

```toml
[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]     # ошибки, импорты, modernize, bugbear
ignore = ["E501"]                        # если длина не критична
```

```bash
ruff check . --fix
ruff format .
```

`ruff` заменяет flake8/isort/black — один инструмент, быстрый.

### `shellcheck` для Bash

```bash
shellcheck backup.sh
# в pre-commit уже настроен; в CI — отдельный шаг
```

### CI

```yaml
name: ci
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip
      - run: pip install -e .[dev]
      - run: ruff check .
      - run: pytest -q
      - run: shellcheck scripts/*.sh
```

`[dev]` — extra с инструментами:

```toml
[project.optional-dependencies]
dev = ["pytest>=8", "pytest-cov>=5", "ruff>=0.6"]
```

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `pytest -q` | запустить тесты |
| `pytest -k check -x` | только по имени, остановиться на первой ошибке |
| `pytest --cov=toolbox --cov-report=term-missing` | покрытие |
| `pytest -vv` | подробно |
| `pytest --lf` | только упавшие в прошлый раз |
| `ruff check . --fix` | линт с автоисправлением |
| `ruff format .` | формат |
| `shellcheck scripts/*.sh` | линт bash |
| `pip install -e .[dev]` | установить с dev-зависимостями |
| `python -m pytest` | запуск без активации entry point |

---

## 4. Лабораторная работа

```bash
cd ~/projects/devops-toolbox
source .venv/bin/activate
pip install pytest pytest-cov
```

Добавьте в `pyproject.toml`:

```toml
[project.optional-dependencies]
dev = ["pytest>=8", "pytest-cov>=5", "ruff>=0.6"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
```

### Шаг 1. Тесты конфига

```bash
cat > tests/test_config.py <<'EOF'
from __future__ import annotations

import pytest

from toolbox.config import load_hosts
from toolbox.errors import ConfigError


VALID = """
defaults:
  port: 22
  timeout: 2
hosts:
  - name: local
    address: 127.0.0.1
  - name: remote
    address: 192.0.2.10
    port: 2222
"""


def test_valid_config(tmp_path):
    p = tmp_path / "hosts.yaml"
    p.write_text(VALID, encoding="utf-8")

    hosts = load_hosts(p)

    assert [h.name for h in hosts] == ["local", "remote"]
    assert hosts[0].port == 22          # из defaults
    assert hosts[1].port == 2222         # переопределён


def test_missing_file():
    with pytest.raises(FileNotFoundError):
        load_hosts("/nonexistent/hosts.yaml")


def test_empty_hosts(tmp_path):
    p = tmp_path / "hosts.yaml"
    p.write_text("hosts: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="нет hosts"):
        load_hosts(p)


def test_broken_host(tmp_path):
    p = tmp_path / "hosts.yaml"
    p.write_text("hosts:\n  - name: broken\n", encoding="utf-8")
    with pytest.raises(ValueError, match="name/address"):
        load_hosts(p)
EOF
```

Запустите:

```bash
pytest -q
```

### Шаг 2. Тесты отчёта и CLI

```bash
cat > tests/test_report.py <<'EOF'
from __future__ import annotations

import json

from toolbox.report import write_jsonl, write_markdown


def test_jsonl(tmp_path):
    out = tmp_path / "r.jsonl"
    rows = [{"host": "a", "ok": True}, {"host": "b", "ok": False}]
    write_jsonl(out, rows)

    lines = out.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["host"] == "a"


def test_markdown(tmp_path):
    out = tmp_path / "r.md"
    write_markdown(out, [{"host": "a", "ok": True}], title="Тест")
    text = out.read_text(encoding="utf-8")
    assert "# Тест" in text
    assert "| host | ok |" in text
EOF

cat > tests/test_cli.py <<'EOF'
from __future__ import annotations

import json

import pytest

from toolbox.cli import main


VALID = "hosts:\n  - name: local\n    address: 127.0.0.1\n"


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "hosts.yaml"
    p.write_text(VALID, encoding="utf-8")
    return p


def test_check_table(cfg, capsys):
    assert main(["check", "--config", str(cfg)]) == 0
    out = capsys.readouterr().out
    assert "local" in out


def test_check_json_is_pure(cfg, capsys):
    assert main(["check", "--config", str(cfg), "--format", "json"]) == 0
    out = capsys.readouterr().out
    data = json.loads(out)              # если логи попадут в stdout — тест упадёт
    assert data[0]["host"] == "local"


def test_check_missing_config(tmp_path, capsys):
    code = main(["check", "--config", str(tmp_path / "nope.yaml")])
    assert code == 2
    err = capsys.readouterr().err
    assert "не найден" in err


def test_unknown_command_exits_2():
    with pytest.raises(SystemExit) as exc:
        main(["nope"])
    assert exc.value.code == 2
EOF
```

```bash
pytest -q
pytest --cov=toolbox --cov-report=term-missing
```

Обратите внимание на `test_check_json_is_pure`: он падает, если кто-то добавит `print` в stdout —
это и есть тест на контракт.

### Шаг 3. Тест «проверка провалилась → код 1»

Сейчас `cmd_check` всегда возвращает 0 (заглушка). Добавьте «провал» по флагу, например
`--fail-if-down`, и тест:

```python
def test_check_returns_1_on_failure(cfg, capsys):
    code = main(["check", "--config", str(cfg), "--fail-if-down"])
    assert code == 1
```

**Смысл:** код возврата — часть контракта, его нужно тестировать. Иначе CI «зелёный» при поломке.

### Шаг 4. `ruff` в pre-commit

```bash
cat > .pre-commit-config.yaml <<'EOF'
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.6.9
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
  - repo: https://github.com/shellcheck-py/shellcheck-py
    rev: v0.10.0.1
    hooks:
      - id: shellcheck
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.21.2
    hooks:
      - id: gitleaks
EOF

pre-commit install
pre-commit run --all-files
```

### Шаг 5. CI-workflow

```bash
mkdir -p .github/workflows
cat > .github/workflows/ci.yml <<'EOF'
name: ci
on:
  push:
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -e .[dev]
      - run: ruff check .
      - run: pytest -q --cov=toolbox --cov-report=term-missing
      - name: shellcheck
        run: |
          sudo apt-get update && sudo apt-get install -y shellcheck
          shellcheck scripts/*.sh || true
EOF

git add -A && git commit -m "ci: add tests, ruff and workflow"
git push
```

Проверьте: в PR появится джоб `ci`, и он должен быть зелёным.

### Шаг 6. Тест на обработку сети без интернета

```bash
cat > tests/test_http.py <<'EOF'
from __future__ import annotations

import pytest
import requests

from toolbox.http import get_json


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"status {self.status_code}")

    def json(self):
        return self._payload


def test_get_json_ok(monkeypatch):
    monkeypatch.setattr(requests.Session, "get", lambda self, url, timeout=None: FakeResponse({"a": 1}))
    assert get_json(requests.Session(), "http://example.invalid/") == {"a": 1}


def test_get_json_404(monkeypatch):
    monkeypatch.setattr(requests.Session, "get", lambda self, url, timeout=None: FakeResponse({}, 404))
    with pytest.raises(requests.HTTPError):
        get_json(requests.Session(), "http://example.invalid/")
EOF

pytest -q
```

**Важно:** сеть не используется вообще — тесты быстрые и не флапают.

---

## 5. Частые ошибки новичков

1. **Тесты ходят в интернет.** Медленно, флапают, падают без сети. Мокайте/поднимайте fake-сервер.
2. **Тесты зависят от текущего времени.** «Завтра» упадут. Подменяйте время/передавайте параметром.
3. **`assert` на весь текст сообщения.** Любая правка формулировки ломает тест. Проверяйте смысл
   (`match=` в `pytest.raises`).
4. **Нет теста на коды возврата.** Главный контракт CLI остаётся непроверенным.
5. **Мокать всё подряд.** Получаются тесты моков, а не кода. Мокайте границы (сеть, время).
6. **Фиксированные пути в `/tmp`.** Параллельные тесты конфликтуют; используйте `tmp_path`.
7. **Медленные тесты (sleep).** Через месяц их перестают запускать. Уменьшайте сон/используйте
   события.
8. **100% покрытие как цель.** Покрытие — индикатор, а не цель; важные ветки важнее процента.
9. **`ruff` с отключёнными правилами без причин.** Линтер становится бесполезным.
10. **Флейки игнорируют.** «Иногда падает» = «иногда неправильно работает». Лечить, а не перезапускать.

---

## 6. Сломай и почини

### Поломка 1: тест с временем

```python
# tests/test_report_bad.py
from datetime import datetime

def test_report_has_today():
    assert datetime.now().strftime("%Y-%m-%d") in "отчёт"
```

Упадёт всегда (или завтра). **Лечение:** передавать дату параметром/подменять (`monkeypatch`) и
проверять формат, а не «сегодня».

### Поломка 2: «зелёный» CI при сломанной проверке

1. Уберите тест `test_check_returns_1_on_failure` и заставьте `cmd_check` всегда возвращать 0.
2. CI зелёный, хотя проверка не работает.

**Вывод:** код возврата и «данные в stdout» — часть контракта, их надо тестировать явно.

---

## 7. Контрольные вопросы

<details><summary>1. Что тестировать в CLI-инструменте в первую очередь?</summary>

Парсинг конфига (валидный/битый), логику (что считается ok), форматирование отчёта, коды возврата,
обработку ошибок (404/timeout).
</details>

<details><summary>2. Зачем `tmp_path` вместо `/tmp/fixed`?</summary>

Изоляция и параллельность: каждый тест получает свой каталог, нет конфликтов и «мусора».
</details>

<details><summary>3. Чем `monkeypatch` лучше ручного мока?</summary>

Встроен в pytest, автоматически откатывает изменения после теста, не требует библиотек.
</details>

<details><summary>4. Почему нельзя ходить в интернет из unit-тестов?</summary>

Медленно, нестабильно, зависит от внешних сервисов. Мокайте или поднимайте локальный fake-сервер.
</details>

<details><summary>5. Как проверить, что CLI пишет данные в stdout, а не логи?</summary>

Тест с `json.loads(capsys.readouterr().out)` — если логи попали в stdout, парсинг упадёт.
</details>

<details><summary>6. Зачем тестировать код возврата?</summary>

Это контракт для CI/скриптов: 0 — успех, 1 — провал проверки, 2 — ошибка аргументов. Без теста баг
«всегда 0» проходит незаметно.
</details>

<details><summary>7. Что делает `pytest.raises(..., match=...)`?</summary>

Проверяет, что исключение брошено и его текст соответствует регулярке. Не привязывает тест к полной
формулировке.
</details>

<details><summary>8. Зачем `[dev]` extra в `pyproject.toml`?</summary>

Отделить тестовые зависимости от рантайма: `pip install -e .[dev]` для разработки, `pip install .`
для использования.
</details>

<details><summary>9. Что делает `ruff check --fix` и когда его запускать?</summary>

Автоисправление безопасных замечаний (импорты, форматирование). В pre-commit — на каждый коммит,
в CI — проверка без `--fix`.
</details>

<details><summary>10. Что такое flaky-тест и что с ним делать?</summary>

Иногда проходит, иногда нет (время, порядок, сеть, гонки). Лечить: детерминизм, изоляция, ожидание
событий вместо sleep.
</details>

<details><summary>11. Зачем `shellcheck` в pre-commit, если есть `ruff`?</summary>

`ruff` не проверяет bash. `shellcheck` ловит кавычки, `$?`, `cd` и прочие bash-грабли.
</details>

<details><summary>12. Как связать тесты с гейтом модуля?</summary>

CI-джоб `test` обязателен в настройках репозитория: PR без зелёных тестов не мержится (М3, защита
веток).
</details>

---

## 8. Критерий готовности

- [ ] Тесты на конфиг (валидный, отсутствующий, пустой, битый).
- [ ] Тесты на отчёт с `tmp_path`.
- [ ] Тесты CLI: коды 0/1/2, данные в stdout, ошибки в stderr.
- [ ] Тест на «JSON чистый» (логи не в stdout).
- [ ] Тест HTTP без сети (monkeypatch).
- [ ] `pytest -q` зелёный, покрытие смотрится (`--cov`).
- [ ] `ruff check .` чистый, `shellcheck` в pre-commit.
- [ ] CI-workflow запускает ruff + pytest и зелёный в PR.
- [ ] Воспроизвёл «зелёный CI при сломанной проверке» и починил тестом.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [вопросы модуля М4](questions.md) → [чек-лист](checklist.md) → проект → М5 (Docker).
