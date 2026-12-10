# 4.2. Bash: условия, циклы, функции, аргументы

**6 часов · язык, на котором пишутся все скрипты автоматизации**

---

## 1. Зачем это

Скрипт из одного `ls` бесполезен. Настоящая автоматизация — это «если сервис не запущен, запустить»,
«для каждого хоста проверить порт», «если аргумент `--dry-run`, ничего не делать, но показать план».

Этот урок — про управляющие конструкции. Здесь же — парсинг аргументов (`getopts`), потому что без
него скрипт нельзя нормально использовать: вместо `./backup.sh --path /data --keep 7` получается
`./backup.sh /data 7` и «а как передать dry-run?».

После урока вы сможете написать скрипт, у которого есть `--help`, флаги, проверки и циклы — то есть
инструмент, а не «набор команд в файле».

---

## 2. Теоретический базис

### `test`, `[` и `[[`

Три формы проверки:

```bash
test -f file          # POSIX
[ -f file ]           # POSIX, нужен пробел после [
[[ -f file ]]         # bash/ksh, безопаснее и мощнее
```

**Почему `[[ ]]` лучше:**

- не делает word splitting (безопасно с пустыми переменными);
- поддерживает `&&`, `||`, `!` внутри;
- поддерживает регулярки `=~`;
- понимает `=` с паттернами (`[[ $x == *.log ]]`).

Внутри `[[ ]]` кавычки не обязательны, но с `[ ]` — обязательны.

### Операторы, которые нужны чаще всего

| Проверка | Значение |
|---|---|
| `-e`, `-f`, `-d`, `-L` | существует / файл / каталог / симлинк |
| `-r`, `-w`, `-x`, `-s` | читаемый / записываемый / исполняемый / непустой |
| `-z "$x"`, `-n "$x"` | пустая / непустая строка |
| `"$a" = "$b"`, `"$a" != "$b"` | строки |
| `"$a" -eq "$b"`, `-ne -lt -le -gt -ge` | числа |
| `-eq` с нечислом | ошибка — проверяйте, что это число |
| `"$a" =~ ^[0-9]+$` | регулярка (только `[[ ]]`) |
| `-v VAR` | переменная определена (`[[ -v VAR ]]`) |

### Условия

```bash
if [[ -f "$f" ]]; then
  ...
elif [[ -d "$f" ]]; then
  ...
else
  ...
fi

case "$1" in
  start)  do_start ;;
  stop)   do_stop ;;
  *)      echo "usage: $0 {start|stop}" >&2; exit 2 ;;
esac
```

`case` лучше цепочки `if/elif`, когда вариантов больше двух.

### Циклы

```bash
# по списку слов
for h in host1 host2 host3; do echo "$h"; done

# по glob (правильно, без ls)
for f in /var/log/*.log; do echo "$f"; done

# C-style
for ((i = 0; i < 5; i++)); do echo "$i"; done

# по строкам файла — правильный способ
while IFS= read -r line; do
  echo "[$line]"
done < hosts.txt

# до выполнения условия
until ping -c1 -W1 "$host" > /dev/null 2>&1; do sleep 1; done
```

**Ключевое:** `while IFS= read -r line` — единственный надёжный способ читать файл построчно.
`for line in $(cat file)` ломается на пробелах и не читает последнюю строку без перевода строки.

### Функции

```bash
log() { printf '[%s] %s\n' "$(date +%T)" "$*" >&2; }

is_port_open() {
  local host="$1" port="$2"
  timeout 2 bash -c "</dev/tcp/$host/$port" 2>/dev/null
}

main() {
  local hosts=("$@")
  for h in "${hosts[@]}"; do
    if is_port_open "$h" 22; then log "ok $h"; else log "fail $h"; fi
  done
}

main "$@"
```

Правила:

- `local` для всех переменных внутри функции (иначе «протекают» наружу — источник странных багов);
- `return` возвращает **только код** 0–255, не значение; значение — через `echo`/`printf` и `$(...)`;
- `main "$@"` в конце — стандартный шаблон.

### Аргументы: `getopts`

```bash
usage() { echo "usage: $0 -p PATH -k N [-n] [-h]"; }

keep=7; dry_run=0; path=""
while getopts ":p:k:nh" opt; do
  case "$opt" in
    p) path="$OPTARG" ;;
    k) keep="$OPTARG" ;;
    n) dry_run=1 ;;
    h) usage; exit 0 ;;
    :) echo "нужен аргумент для -$OPTARG" >&2; usage; exit 2 ;;
    *) echo "неизвестный флаг -$OPTARG" >&2; usage; exit 2 ;;
  esac
done
shift $((OPTIND - 1))
```

`getopts` — POSIX, короткие флаги. Длинные (`--dry-run`) `getopts` не поддерживает: их парсят вручную
или используют `getopt` (GNU). Для скриптов курса достаточно коротких + документированный `--help`.

### Массивы

```bash
arr=(one "two words" three)
echo "${#arr[@]}"        # количество
echo "${arr[0]}"          # первый
for x in "${arr[@]}"; do ...; done   # все, с кавычками
mapfile -t lines < file   # файл в массив строк
declare -A count          # ассоциативный массив
count[key]=1
```

---

## 3. Команды и синтаксис

| Конструкция | Что делает |
|---|---|
| `[[ ... ]]` | проверка (безопасная) |
| `[[ "$x" =~ regex ]]` | регулярка |
| `case ... esac` | выбор по образцу |
| `for x in ...; do ...; done` | цикл по списку/glob |
| `for ((...)); do` | C-style |
| `while IFS= read -r line; do ...; done < file` | построчное чтение |
| `until cmd; do ...; done` | цикл до успеха |
| `break` / `continue` | прервать / перейти к следующей итерации |
| `func() { ...; }` | функция |
| `local x` | локальная переменная функции |
| `return N` | код возврата функции |
| `getopts ":a:b" opt` | парсинг флагов |
| `$OPTARG`, `$OPTIND` | значение флага, индекс |
| `shift $((OPTIND-1))` | убрать обработанные флаги |
| `"${arr[@]}"` | все элементы массива |
| `declare -A map` | ассоциативный массив |
| `mapfile -t arr < file` | файл → массив |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/bash2 && cd ~/lab/bash2
```

### Шаг 1. Скрипт с флагами и `case`

```bash
cat > service.sh <<'EOF'
#!/usr/bin/env bash
set -u

usage() {
  cat <<'USAGE'
usage: service.sh <command> [-n name]

commands:
  start   запустить сервис
  stop    остановить сервис
  status  показать статус
USAGE
}

name="demo"

while getopts ":n:h" opt; do
  case "$opt" in
    n) name="$OPTARG" ;;
    h) usage; exit 0 ;;
    *) usage; exit 2 ;;
  esac
done
shift $((OPTIND - 1))

cmd="${1:-}"
case "$cmd" in
  start)  echo "start $name" ;;
  stop)   echo "stop $name" ;;
  status) echo "status $name" ;;
  "")     usage; exit 2 ;;
  *)      echo "неизвестная команда: $cmd" >&2; usage; exit 2 ;;
esac
EOF
chmod +x service.sh

./service.sh start
./service.sh -n prod status
./service.sh -h
./service.sh nope; echo "код: $?"
```

Прочитайте вывод и убедитесь, что каждый путь даёт ожидаемый код.

### Шаг 2. Построчное чтение файла

```bash
printf 'host1\nhost 2\nhost3\n' > hosts.txt

cat > read_hosts.sh <<'EOF'
#!/usr/bin/env bash
while IFS= read -r line; do
  [[ -z "$line" ]] && continue
  printf 'хост: [%s]\n' "$line"
done < hosts.txt
EOF
chmod +x read_hosts.sh && ./read_hosts.sh
```

Сравните с `for h in $(cat hosts.txt)` — второй вариант развалит `host 2`.

### Шаг 3. Функция с возвратом кода

```bash
cat > check_port.sh <<'EOF'
#!/usr/bin/env bash
set -u

is_open() {
  local host="$1" port="$2"
  timeout 2 bash -c "</dev/tcp/$host/$port" 2>/dev/null
}

main() {
  local host="${1:-127.0.0.1}" port="${2:-8080}"
  if is_open "$host" "$port"; then
    echo "открыт: $host:$port"
    return 0
  else
    echo "закрыт: $host:$port" >&2
    return 1
  fi
}

main "$@"
EOF
chmod +x check_port.sh

./check_port.sh 127.0.0.1 22; echo "код: $?"
./check_port.sh 127.0.0.1 9099; echo "код: $?"
```

**Вывод:** функция возвращает код, а результат — через `echo`. Это две разные вещи.

### Шаг 4. Массив и ассоциативный массив

```bash
cat > count.sh <<'EOF'
#!/usr/bin/env bash
set -u

declare -A counts=()
mapfile -t lines < hosts.txt

for l in "${lines[@]}"; do
  [[ -z "$l" ]] && continue
  counts["$l"]=$(( ${counts["$l"]:-0} + 1 ))
done

for k in "${!counts[@]}"; do
  printf '%-10s %s\n' "$k" "${counts[$k]}"
done
EOF
chmod +x count.sh && ./count.sh
```

### Шаг 5. `while` с условием и `until`

```bash
cat > wait_http.sh <<'EOF'
#!/usr/bin/env bash
set -u
url="${1:-http://127.0.0.1:8080/}"
tries=0

until curl -sf -m 2 "$url" > /dev/null; do
  tries=$((tries + 1))
  if (( tries >= 5 )); then
    echo "не дождались: $url" >&2
    exit 1
  fi
  sleep 1
done
echo "доступен: $url"
EOF
chmod +x wait_http.sh

# запустим сервер и проверим
nohup python3 -m http.server 8080 > /tmp/h.log 2>&1 &
sleep 1
./wait_http.sh
kill %1 2>/dev/null || pkill -f "http.server 8080"
```

Этот шаблон («подожди, пока сервис поднимется») будете использовать в CI и деплое.

---

## 5. Частые ошибки новичков

1. **`[ $x = y ]` при пустом `x`.** Синтаксическая ошибка. `[[ ]]` или кавычки.
2. **`-eq` для нечисла.** `[[ "abc" -eq 1 ]]` — ошибка; проверяйте числовой формат.
3. **`for f in $(ls)`.** Ломается на пробелах. Используйте glob или `while read`.
4. **`while read` без `IFS=` и `-r`.** Теряются пробелы в начале, обратные слэши интерпретируются.
5. **`local` не используется.** Переменные функции «протекают» и ломают внешнюю логику.
6. **`return` со строкой.** `return` возвращает только код; значение — через stdout.
7. **`getopts` и длинные флаги.** `--dry-run` не работает: `getopts` — только короткие.
8. **Нет `shift $((OPTIND-1))`.** После флагов `$1` всё ещё флаг, а не команда.
9. **`case` без `*)`.** Незаданная команда молча проходит дальше.
10. **`while read` в пайпе.** Переменные не сохранятся после цикла (цикл в подоболочке): используйте
    `while ... done < file` или `process substitution`.

---

## 6. Сломай и почини

### Поломка 1: `while read` в пайпе

```bash
cat > pipe_while.sh <<'EOF'
#!/usr/bin/env bash
count=0
cat hosts.txt | while IFS= read -r line; do
  count=$((count + 1))
done
echo "строк: $count"    # 0 — переменная потерялась в подоболочке
EOF
chmod +x pipe_while.sh && ./pipe_while.sh
```

**Лечение:** читать из файла, а не из пайпа:

```bash
while IFS= read -r line; do count=$((count+1)); done < hosts.txt
```

Или `mapfile -t lines < hosts.txt; count=${#lines[@]}`.

### Поломка 2: парсинг флагов «на глаз»

```bash
cat > bad_args.sh <<'EOF'
#!/usr/bin/env bash
path="$1"; keep="$2"
echo "path=$path keep=$keep"
EOF
chmod +x bad_args.sh
./bad_args.sh --path /data --keep 7     # всё разъехалось
```

**Лечение:** `getopts` (шаг 1) + `usage()` + коды ошибок. Аргументы — часть интерфейса инструмента,
их нельзя «как-нибудь».

---

## 7. Контрольные вопросы

<details><summary>1. Почему `[[ ]]` предпочтительнее `[ ]`?</summary>

Не делает word splitting (безопасно с пустыми переменными), поддерживает `&&`/`||`/`!`, регулярки `=~`
и паттерны.
</details>

<details><summary>2. Как проверить, что переменная — число?</summary>

`[[ "$x" =~ ^[0-9]+$ ]]`. Иначе `-eq` с нечислом даст ошибку.
</details>

<details><summary>3. Чем `for` по glob отличается от `for f in $(ls)`?</summary>

Glob (`for f in /var/log/*.log`) не ломается на пробелах и не запускает лишний процесс; подстановка
`$(ls)` разбивается по `IFS`.
</details>

<details><summary>4. Почему `while read` нужно писать как `while IFS= read -r line`?</summary>

`IFS=` сохраняет ведущие/хвостовые пробелы, `-r` отключает интерпретацию обратных слэшей.
</details>

<details><summary>5. Почему переменная из `while` в пайпе не сохраняется?</summary>

Каждая часть пайпа выполняется в подоболочке; изменения переменных не выходят наружу. Лечение:
перенаправить файл в цикл (`done < file`) или использовать `mapfile`.
</details>

<details><summary>6. Что возвращает функция и как вернуть значение?</summary>

`return N` — только код (0–255). Значение возвращается через stdout (`echo`/`printf`) и `$(...)`.
</details>

<details><summary>7. Зачем `local` в функциях?</summary>

Чтобы переменные не «протекали» в глобальную область и не ломали внешнюю логику.
</details>

<details><summary>8. Что делает `getopts` и чего он не умеет?</summary>

Парсит короткие флаги (`-p val`, `-n`), кладёт аргумент в `$OPTARG`, индекс — в `$OPTIND`. Длинные
`--flags` не поддерживает.
</details>

<details><summary>9. Зачем `shift $((OPTIND-1))`?</summary>

Убрать обработанные флаги, чтобы `$1` стал первой позиционной командой (`start`/`stop`).
</details>

<details><summary>10. Как организовать «подожди, пока сервис поднимется»?</summary>

Цикл `until curl -sf ...; do sleep 1; ... done` с ограничением попыток и кодом ошибки по исчерпанию.
</details>

<details><summary>11. Что такое ассоциативный массив и как его объявить?</summary>

Массив со строковыми ключами: `declare -A map; map[key]=value`. Итерация: `"${!map[@]}"`.
</details>

<details><summary>12. Почему `case` лучше `if/elif` для команд?</summary>

Читаемее при 3+ вариантах, поддерживает паттерны (`*.log`), явный `*)` ловит неизвестное.
</details>

---

## 8. Критерий готовности

- [ ] Скрипт с `getopts`, `usage()` и кодами возврата (0/1/2).
- [ ] `case` для команд, `*)` обрабатывает неизвестное.
- [ ] Читаю файл через `while IFS= read -r`, объяснил, почему не `for $(cat)`.
- [ ] Функция с `local`, возвращает код, значение — через stdout.
- [ ] Использую массив и ассоциативный массив.
- [ ] Написал `until curl` с ограничением попыток.
- [ ] Воспроизвёл потерю переменной в `while` через пайп и починил.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [4.3. Надёжные скрипты: `set -euo pipefail`, `trap`, shellcheck](03-bash-robust.md).
