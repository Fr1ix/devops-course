# Гейт М4 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой.

---

## 1. Уроки и конспекты

- [ ] Все 9 уроков пройдены, лабы сделаны.
- [ ] В `notes/04-bash-python/` конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40.

---

## 2. Bash: основы

```bash
cd ~/lab/bash && ./hello.sh one "two words" three
```

- [ ] Аргументы с пробелами не разваливаются (`"$@"`).
- [ ] Воспроизвёл баг с `ls $dir` и починил кавычками.
- [ ] Объясняю `$@` / `$*` / `"$@"`.
- [ ] Коды возврата через `if`/`&&`/`||`, `exit N`.

---

## 3. Bash: управление

```bash
cd ~/lab/bash2 && ./service.sh -n prod status && ./service.sh -h
```

- [ ] Скрипт с `getopts`, `usage()`, `case` и кодами 0/1/2.
- [ ] Чтение файла через `while IFS= read -r` (и объяснение, почему не `for $(cat)`).
- [ ] Функция с `local`, возвращает код, значение через stdout.
- [ ] Массив и ассоциативный массив используются.
- [ ] `until curl` с ограничением попыток.

---

## 4. Bash: надёжность

```bash
cd ~/lab/bash-robust && shellcheck *.sh
```

- [ ] Все скрипты с `set -euo pipefail`.
- [ ] `trap` освобождает ресурсы при `EXIT` и `INT` (проверено).
- [ ] `ERR`-trap показывает файл/строку/команду.
- [ ] `flock` блокирует второй запуск.
- [ ] Идемпотентная настройка (повторный запуск без ошибок).
- [ ] `--dry-run` работает.
- [ ] `shellcheck` чистый.

---

## 5. Пайпы и логи

```bash
cd ~/lab/bash-pipes && find data -name "*.log" -print0 | xargs -0 -r wc -l
```

- [ ] `-print0`/`xargs -0` вместо `| xargs`.
- [ ] Очистка по `-mtime +7` с предварительным `-print`.
- [ ] Параллельные проверки через `xargs -P`.
- [ ] Разбор access.log: топ IP, 5xx по часам, топ эндпоинтов, доля ошибок.
- [ ] JSON-логи через `jq`; `.gz` через `zgrep`/`zcat`.
- [ ] Воспроизвёл SIGPIPE под `pipefail`.

---

## 6. Python: окружение

```bash
cd ~/projects/devops-toolbox && source .venv/bin/activate
which python && pip install -e . >/dev/null && toolbox --version
```

- [ ] venv, `pip install -e .`, команда `toolbox` работает.
- [ ] `pyproject.toml` с зависимостями и `[project.scripts]`.
- [ ] Структура `src/toolbox/` (`__init__`, `__main__`, `cli`).
- [ ] `.gitignore` исключает `.venv/`, кэши, `dist/`.
- [ ] `ruff check .` проходит.
- [ ] Проект поднимается из чистого venv по README.

---

## 7. Python: файлы, HTTP

```bash
python - <<'PY'
from toolbox.config import load_hosts
print(load_hosts("config/hosts.yaml")[0])
PY
```

- [ ] YAML через `safe_load`, значения по умолчанию, валидация.
- [ ] Отчёты JSONL + Markdown через `pathlib` с `encoding="utf-8"`.
- [ ] HTTP с `timeout`, `raise_for_status`, сессией, ретраями.
- [ ] Разные исключения на 404 / 503 / timeout.
- [ ] Пагинация реализована.
- [ ] Секреты из env.

---

## 8. Python: CLI и качество кода

```bash
toolbox check --config config/hosts.yaml; echo "код:$?"
toolbox check --format json --config config/hosts.yaml | jq -e '.[0].host' >/dev/null && echo "json ok"
```

- [ ] Подкоманды и `--help`.
- [ ] `-v/-vv/-q`, логи в stderr.
- [ ] JSON чистый (пайп в `jq` работает).
- [ ] Коды возврата отражают результат.
- [ ] Свои исключения и понятные сообщения.
- [ ] Ретраи с backoff и логированием.
- [ ] `--dry-run` есть у разрушительных подкоманд.

---

## 9. subprocess

```bash
python - <<'PY'
from toolbox.shell import run_cmd
print(run_cmd(["uname", "-s"]).stdout)
PY
```

- [ ] `run_cmd` с `timeout`, `stdin=DEVNULL`, проверкой наличия.
- [ ] Инъекция невозможна со списком аргументов (показал разницу с `shell=True`).
- [ ] Пайплайн через `bash -o pipefail -c`, сравнил коды.
- [ ] Потоковое чтение через `Popen`.
- [ ] Allowlist команд.

---

## 10. Тесты и CI

```bash
pytest -q --cov=toolbox --cov-report=term-missing
ruff check .
```

- [ ] Тесты конфига/отчёта/CLI/HTTP.
- [ ] Тест «JSON чистый» и тест «код 1 при провале».
- [ ] `pytest` зелёный; покрытие смотрится.
- [ ] `ruff` и `shellcheck` в pre-commit.
- [ ] CI-workflow (ruff + pytest) зелёный в PR.

---

## 11. Проект

```bash
cd ~/devops-journey/projects/linux-baseline
shellcheck backup.sh && echo "bash ok"
cd ../devops-toolbox && source .venv/bin/activate && pytest -q && echo "py ok"
```

- [ ] `devops-toolbox`: все требования из project.md.
- [ ] `backup.sh`: flock, trap, mktemp, проверка архива, ротация, dry-run.
- [ ] Restore проверен (`diff -r`).
- [ ] README с примерами и ограничениями.
- [ ] Секретов нет.

---

## 12. Журнал ошибок

- [ ] ≥ 6 записей за модуль.
- [ ] В каждой — «как не повторить».

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки | ☐ | |
| 2. Bash: основы | ☐ | |
| 3. Bash: управление | ☐ | |
| 4. Bash: надёжность | ☐ | |
| 5. Пайпы и логи | ☐ | |
| 6. Python: окружение | ☐ | |
| 7. Python: файлы/HTTP | ☐ | |
| 8. CLI и качество | ☐ | |
| 9. subprocess | ☐ | |
| 10. Тесты и CI | ☐ | |
| 11. Проект | ☐ | |
| 12. Журнал | ☐ | |

Все 12 — гейт М4 сдан. Дальше — М5 (Docker).
