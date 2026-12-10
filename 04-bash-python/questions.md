# М4. Вопросы модуля — 40 вопросов с ответами

**Как проверять:** ответить вслух, потом открыть спойлер. Меньше 32 из 40 — модуль не закрыт.

---

## Bash (4.1–4.4)

1. Почему переменные почти всегда берут в кавычки?
2. Чем `$@` отличается от `"$@"` и от `$*`?
3. Что означает код возврата 0 и как проверить успех?
4. Почему `$?` после пайпа может врать?
5. Чем `source` отличается от запуска скрипта?
6. Зачем shebang `/usr/bin/env bash`?
7. Чем `printf` лучше `echo`?
8. Почему `[[ ]]` предпочтительнее `[ ]`?
9. Почему `while read` пишут как `while IFS= read -r line`?
10. Почему переменная из `while` в пайпе не сохраняется?
11. Что возвращает функция и как вернуть значение?
12. Зачем `local` в функциях?
13. Что делает `getopts` и чего не умеет?
14. Зачем `shift $((OPTIND-1))`?
15. Почему `for f in $(ls)` — плохо?

## Надёжность bash (4.3–4.4)

16. Что делают `-e`, `-u` и `pipefail`?
17. Когда `set -e` не срабатывает?
18. Как правильно обработать завершение скрипта?
19. Зачем `mktemp -d`?
20. Как защититься от параллельного запуска?
21. Что такое идемпотентность и пример?
22. Зачем `--dry-run`?
23. Почему `find | xargs` опасен и как исправить?
24. Чем `-exec {} +` отличается от `{} \;`?
25. Что такое SIGPIPE в конвейере и как с ним жить?

## Python: окружение и код (4.5–4.8)

26. Почему в Ubuntu 24.04 нельзя `pip install` в системный Python?
27. Что делает `python3 -m venv` и как он «включается»?
28. Чем `requirements.txt` отличается от `pyproject.toml`?
29. Что делает `pip install -e .`?
30. Зачем src-layout?
31. Чем `requests` требует `timeout` и что означают два числа?
32. Что делает `raise_for_status()`?
33. Чем `yaml.safe_load` безопаснее `yaml.load`?
34. Почему данные в stdout, а логи в stderr?
35. Зачем свои классы исключений?
36. Что должен делать `--dry-run`?
37. Почему `shell=True` с вводом пользователя опасен?
38. Как безопасно запустить команду с таймаутом?

## Тесты (4.9)

39. Что тестировать в CLI в первую очередь?
40. Почему тесты не должны ходить в интернет и что делать вместо этого?

---

## Ответы

<details><summary>1. Кавычки</summary>

Без кавычек bash разбивает значение по `IFS` и раскрывает globs: `my file.txt` станет двумя словами,
пустая переменная — ничем.
</details>

<details><summary>2. `$@`, `"$@"`, `$*`</summary>

`"$@"` — каждый аргумент отдельное слово; `$@` без кавычек разбивается повторно; `"$*"` — одна строка
через `IFS`.
</details>

<details><summary>3. Код возврата</summary>

0 — успех. Проверять `if cmd; then`, `cmd && next`, `$?` сразу после команды.
</details>

<details><summary>4. `$?` и пайп</summary>

Берётся код последней команды конвейера. Для честного результата — `set -o pipefail`.
</details>

<details><summary>5. source и запуск</summary>

`source` выполняет в текущей оболочке (переменные и `exit` влияют на вашу сессию); запуск — в отдельном
процессе.
</details>

<details><summary>6. Shebang</summary>

Указывает интерпретатор; `env bash` ищет `bash` в `PATH` — переносимее жёсткого `/bin/bash`.
</details>

<details><summary>7. printf</summary>

Предсказуемое форматирование; `echo -e/-n` ведёт себя по-разному в разных оболочках.
</details>

<details><summary>8. `[[ ]]`</summary>

Без word splitting, поддерживает `&&`/`||`/`!`, `=~`, паттерны; безопасно с пустыми переменными.
</details>

<details><summary>9. `while IFS= read -r`</summary>

`IFS=` сохраняет пробелы, `-r` отключает интерпретацию обратных слэшей.
</details>

<details><summary>10. Переменная в пайпе</summary>

Каждая часть пайпа — в подоболочке; изменения не выходят. Лечение: `done < file` или `mapfile`.
</details>

<details><summary>11. Возврат из функции</summary>

`return N` — только код; значение через stdout и `$(...)`.
</details>

<details><summary>12. `local`</summary>

Чтобы переменные не «протекали» в глобальную область.
</details>

<details><summary>13. getopts</summary>

Парсит короткие флаги (`-p val`, `-n`), `$OPTARG`, `$OPTIND`. Длинные `--flags` — нет.
</details>

<details><summary>14. shift</summary>

Убрать обработанные флаги, чтобы `$1` стал первой позиционной командой.
</details>

<details><summary>15. `for in $(ls)`</summary>

Разбиение по пробелам, спецсимволы, переполнение аргументов. Используйте glob или `find -print0`.
</details>

<details><summary>16. Строгий режим</summary>

`-e` — выход при ошибке, `-u` — ошибка на неинициализированную переменную, `pipefail` — код конвейера
по первой упавшей команде.
</details>

<details><summary>17. Когда `-e` не работает</summary>

В условиях (`if`/`while`/`until`), в `&&`/`||`, при `!`, иногда в `$( )`.
</details>

<details><summary>18. Обработка завершения</summary>

`trap cleanup EXIT INT TERM`, где `cleanup` сохраняет `$?`, освобождает ресурсы, выходит с кодом.
</details>

<details><summary>19. mktemp</summary>

Уникальный временный каталог: нет коллизий между запусками и мусора в `/tmp`.
</details>

<details><summary>20. Параллельный запуск</summary>

`flock -n` на файле блокировки; второй запуск сразу выходит.
</details>

<details><summary>21. Идемпотентность</summary>

Повторный запуск даёт тот же результат: `mkdir -p`, `ln -sfn`, проверка `id -u` перед `useradd`.
</details>

<details><summary>22. `--dry-run`</summary>

Показать план, ничего не меняя. Обязателен для разрушительных операций.
</details>

<details><summary>23. `find | xargs`</summary>

`xargs` режет по пробелам. Нужно `-print0 | xargs -0`.
</details>

<details><summary>24. `-exec +` и `\;`</summary>

`+` — пачками (быстро), `\;` — по одному процессу на файл (медленно).
</details>

<details><summary>25. SIGPIPE</summary>

`head` закрыл вход — левая команда получила SIGPIPE (141). С `pipefail` это уронит скрипт; иногда нужно
`|| true`.
</details>

<details><summary>26. PEP 668</summary>

Системный Python помечен externally-managed, чтобы pip-пакеты не конфликтовали с apt. Нужен venv/pipx.
</details>

<details><summary>27. venv</summary>

Создаёт изолированное окружение; «включается» активацией (`source .venv/bin/activate`) — меняет PATH
в текущей оболочке.
</details>

<details><summary>28. requirements и pyproject</summary>

`requirements.txt` — список зависимостей; `pyproject.toml` — метаданные проекта, зависимости, команды,
сборка.
</details>

<details><summary>29. `pip install -e .`</summary>

Editable-установка: код доступен без переустановки, консольные команды появляются в окружении.
</details>

<details><summary>30. src-layout</summary>

Пакет не импортируется случайно из корня: либо установлен, либо нет. Ловит ошибки упаковки.
</details>

<details><summary>31. requests timeout</summary>

Без него запрос может висеть бесконечно. `(connect, read)` — время на соединение и на чтение.
</details>

<details><summary>32. raise_for_status</summary>

Бросает `HTTPError` на 4xx/5xx. Без него ошибка сервера выглядит как успех.
</details>

<details><summary>33. safe_load</summary>

`safe_load` создаёт только данные; `load` с небезопасным загрузчиком может выполнять код из файла.
</details>

<details><summary>34. stdout и stderr</summary>

Данные в stdout (можно пайпить в `jq`), диагностика/логи в stderr.
</details>

<details><summary>35. Свои исключения</summary>

Отделяют ожидаемые ошибки (конфиг, недоступность) от багов, дают понятные сообщения и коды.
</details>

<details><summary>36. `--dry-run` в CLI</summary>

Показать, что было бы сделано, ничего не меняя; логи/план — в stderr.
</details>

<details><summary>37. `shell=True`</summary>

Ввод попадает в оболочку: `; rm -rf` выполнится как команда. Инъекция. Нужен список аргументов.
</details>

<details><summary>38. Безопасный запуск</summary>

`subprocess.run([...], capture_output=True, text=True, timeout=N, stdin=DEVNULL)` + проверка
`returncode`/`check=True`.
</details>

<details><summary>39. Что тестировать в CLI</summary>

Парсинг конфига, логику, формат вывода, коды возврата, обработку ошибок (404/timeout).
</details>

<details><summary>40. Сеть в тестах</summary>

Тесты должны быть быстрыми и детерминированными: `monkeypatch` на `requests.Session.get` или локальный
fake-сервер.
</details>

---

## Ориентир

| Балл | Что делать |
|---|---|
| 0–20 | перечитать 4.1, 4.3, 4.7 и повторить лабы |
| 21–31 | закрыть пробелы, пересдать через 2–3 дня |
| 32–36 | норма для перехода к М5 |
| 37–40 | отлично |

Правило: на каждый ответ — пример из своей лабы («у меня ломалось так-то»).
