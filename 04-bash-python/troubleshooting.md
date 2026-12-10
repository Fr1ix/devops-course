# М4. Troubleshooting: 12 проблем Bash и Python

Формат: **симптом → почему → что делать**.

---

## 1. `syntax error near unexpected token` / `unary operator expected`

**Симптом:** скрипт падает на строке с `[ ]`.

**Почему:** пустая переменная в `[ $x = y ]` даёт `[ = y ]`; либо отсутствует `then`/`fi`.

**Что делать:**

```bash
bash -n script.sh          # синтаксис
bash -x script.sh          # трассировка
```

Использовать `[[ "$x" = y ]]` (безопасно с пустыми значениями).

---

## 2. `Permission denied` при запуске скрипта

**Симптом:** `./script.sh: Permission denied`.

**Почему:** нет `x`; файл создан в Windows с CRLF; ФС смонтирована `noexec`.

**Что делать:**

```bash
ls -l script.sh
chmod +x script.sh
file script.sh                    # "with CRLF line terminators"?
sed -i 's/\r$//' script.sh
findmnt -no OPTIONS /tmp | grep noexec
```

---

## 3. `bad interpreter: /bin/bash^M`

**Симптом:** скрипт не запускается, в ошибке `^M`.

**Почему:** переводы строк CRLF после редактирования на Windows.

**Что делать:** `dos2unix script.sh` или `sed -i 's/\r$//'`, плюс `.gitattributes` (`*.sh text eol=lf`)
и настройка VS Code (`files.eol: "\n"`).

---

## 4. `unbound variable` под `set -u`

**Симптом:** скрипт падает с `line N: VAR: unbound variable`.

**Почему:** переменная не задана, а `set -u` включён.

**Что делать:** `${VAR:-}` / `${VAR:-default}` там, где пусто допустимо; либо инициализировать явно.
Не отключать `-u` — он ловит реальные баги.

---

## 5. Скрипт «успешен», но ничего не сделал

**Симптом:** код 0, результата нет.

**Почему:** ошибка проглочена (`|| true`, `2>/dev/null`, `except: pass`), либо `set -e` не сработал
в условии.

**Что делать:**

```bash
bash -x script.sh                # видеть выполняемые команды
set -o pipefail
# убрать глушение ошибок, логировать
```

Проверить, что команды в `if`/`&&` действительно обрабатывают ошибку, а не маскируют.

---

## 6. `Too many open files` в Python/скрипте

**Симптом:** `OSError: [Errno 24] Too many open files`.

**Почему:** не закрываются файлы (`open()` без `with`), утечка сокетов, низкий `ulimit`.

**Что делать:**

```bash
ls /proc/<pid>/fd | wc -l
ulimit -n
# в коде: with open(...) as f: ...
# для сервиса: LimitNOFILE в юните
```

---

## 7. `ModuleNotFoundError: No module named 'toolbox'`

**Симптом:** `python src/toolbox/cli.py` не находит пакет.

**Почему:** при запуске файла `sys.path[0]` — каталог файла, а не корень; пакет не установлен или
venv не активирован.

**Что делать:**

```bash
which python            # активирован ли venv
pip install -e .
python -m toolbox --help
```

---

## 8. `error: externally-managed-environment` (PEP 668)

**Симптом:** `pip install` отказывает в системе.

**Почему:** Ubuntu защищает системный Python от pip.

**Что делать:** venv (`python3 -m venv .venv`), `pipx` для CLI или `apt install python3-<pkg>`.
Не использовать `--break-system-packages`.

---

## 9. `requests` висит / падает по таймауту джобы

**Симптом:** скрипт «завис» на сетевом вызове.

**Почему:** нет `timeout=`; сервер не отвечает; DNS не резолвит.

**Что делать:**

```python
requests.get(url, timeout=(3, 10))
```

Плюс логировать URL и время; при необходимости — ретраи с backoff (4.6).

---

## 10. `jq: parse error` на выводе CLI

**Симптом:** `toolbox check --format json | jq .` падает.

**Почему:** в stdout попали логи/приветствие/прогресс.

**Что делать:** все сообщения — через `logging` в stderr; в stdout только данные. Тест:
`assert json.loads(capsys...out)`.

---

## 11. `subprocess.CalledProcessError` без понятной причины

**Симптом:** неясно, что именно вернула команда.

**Почему:** не смотрите `stderr`/код.

**Что делать:**

```python
try:
    subprocess.run([...], check=True, capture_output=True, text=True)
except subprocess.CalledProcessError as e:
    print(e.returncode, e.stdout, e.stderr)
```

Или `check=False` и явная обработка `returncode`.

---

## 12. `pytest` падает в CI, локально зелёный

**Симптом:** тесты проходят локально, в CI — ошибка.

**Почему:** различие среды: другой Python, нет зависимости (`[dev]`), тест зависит от времени/порядка/сети,
относительные пути.

**Что делать:**

- запустить локально в чистом venv: `python -m venv .venv-ci && source .venv-ci/bin/activate && pip install -e .[dev] && pytest -q`;
- читать лог CI по шагам;
- убрать зависимость от времени/сети (`tmp_path`, `monkeypatch`);
- проверить, что тесты не полагаются на порядок выполнения.

---

## Если ничего не помогло

1. `bash -x` / `python -X dev` / `pytest -vv -x` — включить подробность.
2. Минимальный воспроизводящий пример: сократить скрипт/тест до 5 строк.
3. Записать кейс в журнал: симптом, что проверяли, лечение.
