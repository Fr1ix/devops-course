# 4.8. Python: subprocess и безопасность

**6 часов · как запускать внешние команды и не выстрелить себе в ногу**

---

## 1. Зачем это

Python-инструмент почти всегда дергает внешние команды: `kubectl`, `docker`, `git`, `ssh`, `systemctl`,
`openssl`. Это нормально — но именно здесь появляются две классические уязвимости:

1. **Инъекция команд** — когда пользовательский ввод попадает в строку, которая передаётся оболочке.
2. **Зависание** — команда ждёт ввода или работает вечно, а скрипт ждёт её.

Плюс «мелочи», которые ломают инструмент в проде: нет таймаута, не проверяется код возврата,
вывод в память целиком, секреты попадают в `argv` и видны в `ps`.

После урока вы будете запускать команды так, чтобы это было безопасно и предсказуемо.

---

## 2. Теоретический базис

### `subprocess.run` — базовый инструмент

```python
import subprocess

result = subprocess.run(
    ["git", "status", "--porcelain"],     # список аргументов, НЕ строка
    capture_output=True,
    text=True,                            # str вместо bytes
    timeout=10,
    check=False,
    cwd="/path/to/repo",
    env={"PATH": "/usr/bin:/bin"},        # аккуратное окружение
)
print(result.returncode)
print(result.stdout)
print(result.stderr)
```

Ключевые параметры:

| Параметр | Зачем |
|---|---|
| список аргументов | исключает разбор оболочкой |
| `capture_output=True` | забрать stdout/stderr |
| `text=True` | строки вместо байтов |
| `timeout=N` | не висеть вечно (`TimeoutExpired`) |
| `check=True` | бросить `CalledProcessError` на ненулевом коде |
| `cwd=...` | рабочая директория |
| `env=...` | контролируемое окружение |
| `input=...` | передать stdin |

### Почему `shell=True` опасен

```python
# ПЛОХО: подставляем ввод в строку оболочки
name = input("имя файла: ")
subprocess.run(f"ls -l {name}", shell=True)
```

Если ввести `; rm -rf ~`, оболочка выполнит **две** команды. Это инъекция команд — тот же класс, что
SQL-инъекция.

`shell=True` нужен, когда вы **сознательно** используете shell-функции (`|`, `>`, `&&`, glob), и
строка при этом собрана из констант, а не из ввода.

Правильно — список аргументов:

```python
subprocess.run(["ls", "-l", name])     # name — один аргумент, никакой оболочки
```

Даже если `name` содержит `;` и пробелы, это будет один аргумент.

### Коды возврата и ошибки

```python
try:
    subprocess.run(["systemctl", "is-active", "nginx"], check=True, capture_output=True, text=True)
except subprocess.CalledProcessError as e:
    print("код:", e.returncode, "stderr:", e.stderr.strip())
except subprocess.TimeoutExpired:
    print("команда не уложилась в таймаут")
except FileNotFoundError:
    print("команда не найдена")
```

`check=True` — удобно, но тогда нужно ловить `CalledProcessError` и решать, что делать (сообщить?
вернуть код? повторить?).

### Конвейеры

`subprocess` не поддерживает `|` в списке аргументов. Варианты:

1. Собрать пайплайн через `Popen` (несколько процессов), но это громоздко.
2. Сознательно вызвать `bash -c` с `set -o pipefail`:

```python
subprocess.run(
    ["bash", "-o", "pipefail", "-c", "journalctl -u nginx --no-pager | tail -50"],
    capture_output=True, text=True, timeout=20,
)
```

Важно: строка здесь — **константа**, без пользовательского ввода. Иначе — снова инъекция.

### Большой вывод и потоковость

`capture_output=True` держит весь вывод в памяти. Для `kubectl logs` на гигабайт это плохо. Тогда:

```python
proc = subprocess.Popen(["tail", "-f", "/var/log/syslog"], stdout=subprocess.PIPE, text=True)
try:
    for line in proc.stdout:      # построчно
        if "ERROR" in line:
            print(line.rstrip())
finally:
    proc.terminate()
```

Плюс `timeout` для `communicate()` и явное `terminate()`/`kill()`.

### Безопасность: что проверять

| Риск | Мера |
|---|---|
| инъекция через shell | список аргументов, `shell=False` |
| подстановка пути из конфига | валидация/allowlist, `Path.resolve()` внутри базового каталога |
| команды из конфига | allowlist допустимых бинарников и подкоманд |
| секреты в `argv` | видны в `ps`; передавать через `env`/`stdin`/файл с правами 600 |
| `env` целиком | передавать минимальный набор (`PATH`), чтобы не утащить лишние токены |
| чтение вывода целиком | потоково, с лимитом |
| отсутствие таймаута | всегда `timeout` |

### Когда внешняя команда не нужна

Часто проще библиотека: `requests` вместо `curl`, `docker` SDK вместо `docker ...`, `kubernetes`
клиент вместо `kubectl -o json`, `psutil` вместо `ps`. Правило: если есть стабильный API — используйте
его; CLI — когда API нет или команда проще.

---

## 3. Команды и синтаксис

| Что | Как |
|---|---|
| запуск | `subprocess.run([...], capture_output=True, text=True, timeout=..)` |
| проверка кода | `check=True` + `except CalledProcessError` |
| таймаут | `timeout=` + `except TimeoutExpired` |
| не найдено | `except FileNotFoundError` |
| пайплайн | `["bash","-o","pipefail","-c", CONST_CMD]` |
| потоково | `Popen(..., stdout=PIPE)`, `for line in proc.stdout` |
| stdin | `input="..."` или `stdin=subprocess.DEVNULL` |
| окружение | `env={"PATH": ...}` |
| проверка наличия | `shutil.which("kubectl")` |
| путь | `Path(x).resolve()` и проверка `is_relative_to(base)` |

---

## 4. Лабораторная работа

```bash
cd ~/projects/devops-toolbox
source .venv/bin/activate
```

### Шаг 1. Обёртка над внешними командами

```bash
cat > src/toolbox/shell.py <<'EOF'
from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass

from toolbox.errors import ToolboxError

log = logging.getLogger(__name__)


@dataclass
class CmdResult:
    argv: list[str]
    returncode: int
    stdout: str
    stderr: str


def run_cmd(
    argv: list[str],
    *,
    timeout: float = 10.0,
    check: bool = False,
    cwd: str | None = None,
) -> CmdResult:
    """Запустить команду безопасно: без shell, с таймаутом и проверкой наличия."""
    if not argv:
        raise ToolboxError("пустая команда")

    exe = argv[0]
    if shutil.which(exe) is None:
        raise ToolboxError(f"команда не найдена: {exe}")

    log.debug("run: %s", " ".join(argv))
    try:
        p = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
            stdin=subprocess.DEVNULL,      # чтобы ничего не ждало ввода
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise ToolboxError(f"таймаут {timeout}s: {exe}") from e

    result = CmdResult(argv=argv, returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
    if check and p.returncode != 0:
        raise ToolboxError(f"{exe} вернул {p.returncode}: {p.stderr.strip()}")
    return result
EOF
```

Проверка:

```bash
python - <<'PY'
from toolbox.shell import run_cmd
r = run_cmd(["uname", "-a"])
print(r.returncode, r.stdout.strip())

r = run_cmd(["bash", "-c", "exit 3"])
print("код:", r.returncode)

try:
    run_cmd(["no-such-command-xyz"])
except Exception as e:
    print("ошибка:", e)
PY
```

### Шаг 2. Убедиться, что инъекция невозможна

```bash
python - <<'PY'
from toolbox.shell import run_cmd

evil = "x; echo ВЗЛОМ"
r = run_cmd(["echo", evil])          # один аргумент, оболочки нет
print(r.stdout.strip())

# а теперь "как обычно делают" — и что получается
import subprocess
r = subprocess.run(f"echo {evil}", shell=True, capture_output=True, text=True)
print(r.stdout.strip())
PY
```

Ожидаемо: в первом случае печатается буквально `x; echo ВЗЛОМ`, во втором — появляется `ВЗЛОМ`
(команда выполнилась).

**Вывод:** разница между «аргумент» и «код на shell» — и есть безопасность.

### Шаг 3. Таймаут

```bash
python - <<'PY'
import time
from toolbox.shell import run_cmd

start = time.time()
try:
    run_cmd(["bash", "-c", "sleep 30"], timeout=2)
except Exception as e:
    print("ошибка:", e)
print("прошло:", round(time.time() - start, 1), "сек")
PY
```

Ожидаемо: ~2 секунды и `ToolboxError: таймаут`.

### Шаг 4. Пайплайн с `pipefail`

```bash
python - <<'PY'
from toolbox.shell import run_cmd

# без pipefail падение tar «спрячется» за успехом tail
r = run_cmd(["bash", "-c", "tar -czf /tmp/x.tgz /nonexistent 2>/dev/null | tail -1"])
print("без pipefail, код:", r.returncode)

r = run_cmd(["bash", "-o", "pipefail", "-c", "tar -czf /tmp/x.tgz /nonexistent 2>/dev/null | tail -1"])
print("с pipefail, код:", r.returncode)
PY
```

### Шаг 5. Потоковый вывод (как `tail -f`)

```bash
python - <<'PY'
import subprocess

proc = subprocess.Popen(["bash", "-c", "for i in 1 2 3; do echo line$i; sleep 0.3; done"],
                        stdout=subprocess.PIPE, text=True)
try:
    for line in proc.stdout:
        print("поймал:", line.strip())
finally:
    proc.wait(timeout=5)
print("код:", proc.returncode)
PY
```

Так же читаются логи, где нужен только поток, а не «весь вывод целиком».

### Шаг 6. Allowlist команд из конфига

Опасно: конфиг может содержать произвольную команду. Безопасно: список разрешённых.

```bash
cat > src/toolbox/runner.py <<'EOF'
from __future__ import annotations

from toolbox.errors import ToolboxError
from toolbox.shell import CmdResult, run_cmd

ALLOWED: dict[str, list[str]] = {
    "uptime": ["uptime"],
    "disk": ["df", "-h"],
    "ss": ["ss", "-tulpn"],
}


def run_named(name: str) -> CmdResult:
    argv = ALLOWED.get(name)
    if argv is None:
        raise ToolboxError(f"команда не разрешена: {name} (доступно: {', '.join(ALLOWED)})")
    return run_cmd(argv, timeout=5)
EOF

python - <<'PY'
from toolbox.runner import run_named
for name in ("uptime", "disk"):
    r = run_named(name)
    print(f"== {name}: код {r.returncode}")
    print(r.stdout.splitlines()[0])

try:
    run_named("rm -rf /")
except Exception as e:
    print("заблокировано:", e)
PY
```

**Идея:** пользователь выбирает **имя** действия, а не команду. Это резко сокращает поверхность атаки.

---

## 5. Частые ошибки новичков

1. **`shell=True` с пользовательским вводом.** Инъекция команд — реальная уязвимость.
2. **f-строки в командах.** `f"ls {path}"` — тот же shell-инъекционный риск при `shell=True`
   и пробелы/glob при `shell=False` без списка.
3. **Нет `timeout`.** Команда ждёт ввода или висит; скрипт тоже.
4. **Игнорирование `returncode`.** «Успех», хотя `kubectl` вернул ошибку.
5. **`capture_output` на огромном выводе.** Память кончается; используйте поток.
6. **Секреты в `argv`.** Видны в `ps aux` и в логах. Через `env`/`stdin`/файл.
7. **Передавать всё окружение.** Токены из shell утекают в дочерний процесс; контролируйте `env`.
8. **Ожидать интерактивности.** `stdin=DEVNULL` или явный ввод; иначе «висит».
9. **Парсить «человеческий» вывод CLI.** Лучше `-o json`, если есть.
10. **Писать парсер на `kubectl` вместо клиента.** Если есть библиотека — берите её.

---

## 6. Сломай и почини

### Поломка 1: инъекция через имя файла

1. Скрипт: `subprocess.run(f"wc -l {user_input}", shell=True)`.
2. Ввод: `/etc/hostname; id; #` → выполнится `id`.
3. Лечение: `subprocess.run(["wc", "-l", user_input])`.

**Вывод:** «внутренний инструмент» тоже атакуют — через конфиг, имя файла, параметр API.

### Поломка 2: зависание на команде

1. `run_cmd(["bash","-c","read -p 'нажми' x"])` без `timeout` и без `stdin=DEVNULL` — повиснет.
2. С обёрткой из шага 1 (`stdin=DEVNULL`, `timeout=10`) — либо сразу EOF, либо `TimeoutExpired`.

**Вывод:** `stdin=DEVNULL` + `timeout` — два параметра, которые убирают 90% «зависаний».

---

## 7. Контрольные вопросы

<details><summary>1. Почему список аргументов безопаснее строки?</summary>

Список не проходит через оболочку: `;`, пробелы, `$()` не интерпретируются. Строка с `shell=True`
выполняется shell, и ввод может стать командой.
</details>

<details><summary>2. Когда `shell=True` допустим?</summary>

Когда нужны shell-конструкции (`|`, `>`, `&&`) и строка собрана из констант, без пользовательского
ввода.
</details>

<details><summary>3. Что делают `capture_output`, `text`, `timeout`?</summary>

Забрать stdout/stderr, вернуть строки вместо байтов, ограничить время выполнения.
</details>

<details><summary>4. Как узнать, что команда упала?</summary>

`result.returncode != 0` или `check=True` + `except CalledProcessError`.
</details>

<details><summary>5. Как запустить пайплайн?</summary>

Через `bash -o pipefail -c "<константа>"` или несколько `Popen`. В списке аргументов `|` не работает.
</details>

<details><summary>6. Почему нельзя передавать секреты в аргументах?</summary>

Они видны в `ps aux`, в истории shell и в логах процессов. Используйте `env`, `stdin` или файл с
правами 600.
</details>

<details><summary>7. Как читать большой вывод?</summary>

`Popen` с `stdout=PIPE` и построчным чтением; не `capture_output` целиком.
</details>

<details><summary>8. Что делает `stdin=subprocess.DEVNULL`?</summary>

Не даёт команде ждать ввода: чтение сразу получает EOF. Убирает зависания на интерактивных командах.
</details>

<details><summary>9. Как безопасно выполнять команды из конфига?</summary>

Allowlist: конфиг содержит имя действия, код отображает его в фиксированный `argv`. Никакой сборки
команд из строк конфига.
</details>

<details><summary>10. Что лучше: `subprocess` + `curl` или `requests`?</summary>

`requests` — если есть HTTP API: контроль таймаутов, статусов, ретраев, никакой зависимости от версии
`curl`.
</details>

<details><summary>11. Как проверить, что бинарник есть?</summary>

`shutil.which("kubectl")` — вернёт путь или None. Иначе `FileNotFoundError` в неожиданный момент.
</details>

<details><summary>12. Чем опасен `env` от родителя?</summary>

В нём могут быть токены и настройки, которые дочерний процесс (или плагин) прочитает. Передавайте
минимальный набор переменных.
</details>

---

## 8. Критерий готовности

- [ ] Написал `run_cmd` с `timeout`, `stdin=DEVNULL`, проверкой наличия команды.
- [ ] Показал, что инъекция невозможна при списке аргументов, и возможна при `shell=True`.
- [ ] Воспроизвёл таймаут и объяснил, какой код ошибки.
- [ ] Сделал пайплайн через `bash -o pipefail -c` и сравнил коды.
- [ ] Прочитал потоковый вывод через `Popen`.
- [ ] Сделал allowlist команд из конфига.
- [ ] Объясняю, почему секреты не передают в `argv`.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [4.9. Тесты и качество: pytest, ruff, CI](09-tests-quality.md).
