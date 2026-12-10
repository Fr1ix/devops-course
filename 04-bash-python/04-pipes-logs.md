# 4.4. Пайпы, find/xargs и разбор логов

**6 часов · как обработать тысячи файлов и миллионы строк, не написав «монстра»**

---

## 1. Зачем это

Реальные задачи автоматизации выглядят так:

- «найди все логи старше 7 дней, сожми и удали лишнее»;
- «проверь 200 хостов параллельно и собери отчёт»;
- «разбери access.log за сутки: топ ошибок, топ медленных запросов, кто флудит»;
- «пройди по всем манифестам и найди те, где нет `resources`».

Всё это — комбинации `find`, `xargs`, пайпов и нескольких фильтров. Причём главная проблема не
«придумать команду», а **не сломаться на пробелах в именах и на миллионах файлов**.

---

## 2. Теоретический базис

### Почему `find | xargs` ломается

Классика:

```bash
find . -name "*.log" | xargs rm        # имена с пробелами развалятся на части
```

`xargs` по умолчанию режет вход по пробелам/переводам строк. Файл `my log.log` превратится в два
аргумента `my` и `log.log` — и `rm` удалит не то (или ничего).

Правильно — NUL-разделённые имена:

```bash
find . -name "*.log" -print0 | xargs -0 rm -f
```

NUL (`\0`) не может встречаться в имени файла, поэтому это единственный безопасный разделитель.

### `find`: минимум, который нужен

| Опция | Значение |
|---|---|
| `-name "*.log"` | по имени (кавычки обязательны!) |
| `-type f` / `-type d` | файл/каталог |
| `-maxdepth 2` | не глубже |
| `-size +100M` | больше 100 МБ |
| `-mtime +7` | изменён старше 7 дней (`-mtime -1` — за сутки) |
| `-newer file` | новее указанного файла |
| `-perm -4000` | SUID |
| `-print0` | вывод через NUL |
| `-exec cmd {} +` | выполнить команду пачкой (быстро) |
| `-exec cmd {} \;` | по одному файлу (медленнее) |
| `-delete` | удалить (осторожно, только после проверки без него!) |
| `-xdev` | не уходить на другие ФС |

**Правило:** сначала выполните `find ... -print | head`, убедитесь, что список правильный, и только
потом добавляйте `-delete`/`-exec rm`.

### `xargs`: полезные флаги

| Флаг | Что делает |
|---|---|
| `-0` | разделитель NUL (с `-print0`) |
| `-n 1` | по одному аргументу на команду |
| `-P 4` | 4 параллельных процесса |
| `-I{}` | подстановка в произвольное место |
| `-r` | не запускать, если вход пуст (GNU) |
| `-t` | печатать команду (отладка) |

### Process substitution

```bash
diff <(sort a.txt) <(sort b.txt)          # сравнить отсортированные версии
while read -r line; do ...; done < <(cmd) # цикл без потери переменных (не в пайпе!)
```

`<(cmd)` создаёт временный файл/FIFO с выводом — удобно, когда нужен файл, а есть команда.

### Разбор логов: рабочие шаблоны

Для nginx combined:

```bash
# топ-10 IP
awk '{print $1}' access.log | sort | uniq -c | sort -rn | head -10

# доля 5xx
awk '$9 ~ /^5/ {c++} END {print c+0}' access.log

# 5xx по минутам
awk '$9 ~ /^5/ {print substr($4, 2, 17)}' access.log | sort | uniq -c

# самые медленные запросы (если есть $request_time)
awk '{print $NF, $7}' access.log | sort -rn | head -10
```

Для JSON-логов — `jq`:

```bash
jq -r 'select(.level=="error") | "\(.ts) \(.msg)"' app.jsonl | head
jq -r '.status' app.jsonl | sort | uniq -c | sort -rn
```

Ротированные логи — `zgrep`/`zcat`:

```bash
zcat access.log.*.gz | awk '{print $1}' | sort | uniq -c | sort -rn | head
```

### Потоковость и ресурсы

- Не читайте гигабайты в память: `sort` может съесть RAM. Для больших файлов — `sort -S 1G`,
  предварительная агрегация через `awk`, или разбиение (`split`).
- `LC_ALL=C` ускоряет `sort`/`grep` в разы.
- `cat file | grep` — лишний процесс: `grep pattern file` (или `< file grep` в цикле).

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `find . -name "*.log" -print0 \| xargs -0 rm -f` | безопасное массовое удаление |
| `find . -type f -mtime +7 -print0 \| xargs -0 gzip` | сжать старое |
| `find . -type f -size +100M -print0 \| xargs -0 du -h` | большие файлы |
| `find . -name "*.yaml" -exec grep -L 'resources:' {} +` | без нужного поля |
| `xargs -P 8 -n 1 -I{} curl -s -o /dev/null -w "%{http_code} {}\n" {}` | параллельные проверки |
| `ls | xargs -r -n1 echo` | по одному |
| `diff <(sort a) <(sort b)` | сравнение |
| `while IFS= read -r l; do ...; done < <(cmd)` | цикл по выводу без потери переменных |
| `zgrep -c ERROR access.log.*.gz` | поиск в архивах |
| `awk '...' file \| sort \| uniq -c \| sort -rn \| head` | агрегация |
| `jq -r ... file.jsonl` | JSON |
| `split -l 1000000 big.log part_` | разбить на части |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/bash-pipes && cd ~/lab/bash-pipes
```

### Шаг 1. Пробелы в именах — и как с ними жить

```bash
mkdir -p data
touch "data/my log.log" "data/another log.log" "data/plain.log"
ls data

# как делает большинство (ломается)
find data -name "*.log" | xargs rm -f 2>/dev/null && echo "выполнено"
ls data        # часть файлов осталась / удалены не те

# пересоздадим и сделаем правильно
touch "data/my log.log" "data/another log.log" "data/plain.log"
find data -name "*.log" -print0 | xargs -0 -r echo "УДАЛИЛ БЫ:"
find data -name "*.log" -print0 | xargs -0 -r rm -f
ls data
```

### Шаг 2. Очистка с `-delete` (по правилам)

```bash
mkdir -p logs/{old,new}
touch -d "10 days ago" logs/old/a.log logs/old/b.log
touch logs/new/c.log

# 1) сначала посмотреть
find logs -type f -name "*.log" -mtime +7 -print

# 2) потом удалить
find logs -type f -name "*.log" -mtime +7 -delete
find logs -type f -name "*.log" -print
```

**Правило:** `-delete`/`rm` — только после «сухого» прогона с `-print`.

### Шаг 3. Параллельные проверки через `xargs -P`

```bash
cat > hosts.txt <<'EOF'
127.0.0.1
192.0.2.1
192.0.2.2
EOF

cat > check_one.sh <<'EOF'
#!/usr/bin/env bash
set -u
h="$1"
if timeout 1 bash -c "</dev/tcp/$h/22" 2>/dev/null; then
  printf '%-15s open\n' "$h"
else
  printf '%-15s closed\n' "$h"
fi
EOF
chmod +x check_one.sh

time xargs -n 1 -P 3 ./check_one.sh < hosts.txt
```

Сравните с последовательным запуском — для 3 хостов разница мала, для 200 будет заметна.

**Важно:** параллельный вывод перемешивается. Если нужен порядок — писать в отдельные файлы и собирать
после (`mktemp`), а не в общий stdout.

### Шаг 4. Разбор access.log: три задачи

Сгенерируйте лог (или возьмите из 1.4):

```bash
awk 'BEGIN{srand(7);
  split("200 200 200 404 500 502",c," ");
  for(i=1;i<=20000;i++){
    ip="10.0." int(rand()*3) "." int(rand()*255);
    p=(rand()<0.7)?"/api/orders":((rand()<0.5)?"/login":"/static/app.js");
    printf "%s - - [24/Nov/2026:%02d:%02d:%02d +0300] \"GET %s HTTP/1.1\" %s %d \"-\" \"curl\"\n",
      ip,int(rand()*24),int(rand()*60),int(rand()*60),p,c[1+int(rand()*6)],100+int(rand()*3000);
  }}' > access.log

wc -l access.log
```

Задача 1 — топ IP:

```bash
awk '{print $1}' access.log | sort | uniq -c | sort -rn | head -5
```

Задача 2 — 5xx по часам:

```bash
awk '$9 ~ /^5/ { split($4, a, ":"); print a[2] }' access.log | sort | uniq -c
```

Задача 3 — самые «дорогие» эндпоинты (по числу 5xx):

```bash
awk '$9 ~ /^5/ {print $7}' access.log | sort | uniq -c | sort -rn | head
```

Задача 4 — доля ошибок:

```bash
total=$(wc -l < access.log)
err=$(awk '$9 ~ /^5/' access.log | wc -l)
awk -v t="$total" -v e="$err" 'BEGIN{printf "5xx: %d/%d = %.2f%%\n", e, t, e*100/t}'
```

### Шаг 5. JSON-логи

```bash
cat > app.jsonl <<'EOF'
{"ts":"2026-11-24T10:00:01Z","level":"info","msg":"start","status":200}
{"ts":"2026-11-24T10:00:02Z","level":"error","msg":"db timeout","status":500}
{"ts":"2026-11-24T10:00:03Z","level":"info","msg":"ok","status":200}
{"ts":"2026-11-24T10:00:04Z","level":"error","msg":"db timeout","status":500}
EOF

jq -r 'select(.level=="error") | "\(.ts) \(.msg)"' app.jsonl
jq -r '.status' app.jsonl | sort | uniq -c | sort -rn
jq -r '.msg' app.jsonl | sort | uniq -c | sort -rn
```

### Шаг 6. Ротированные логи

```bash
cp access.log access.log.1
gzip -k access.log.1        # access.log.1.gz
zgrep -c '" 5' access.log.1.gz
zcat access.log.1.gz | awk '{print $1}' | sort | uniq -c | sort -rn | head -3
```

---

## 5. Частые ошибки новичков

1. **`find | xargs` без `-0`.** Ломается на пробелах/переносах строк. Всегда `-print0 | xargs -0`.
2. **`-delete` без предварительного `-print`.** Удаляет не то, что вы думали.
3. **`-name *.log` без кавычек.** Оболочка раскроет glob в текущем каталоге до запуска `find`.
4. **`-exec {} \;` на тысячах файлов.** Медленно (процесс на файл). Используйте `{} +`.
5. **`cat file | grep`.** Лишний процесс; `grep pattern file`.
6. **`grep -r` без `--include`.** Сканирует бинарники и `.git`, тормозит.
7. **`xargs` без `-r`.** На пустом входе команда запустится без аргументов (и `rm` без пути).
8. **Параллельный вывод в общий stdout.** Перемешивание; писать в отдельные файлы.
9. **`sort` на гигабайтах без `-S`.** OOM или подкачка. Агрегируйте заранее.
10. **`wc -l` на бинарнике/gzip.** Бессмысленный результат; для `.gz` — `zcat | wc -l`.

---

## 6. Сломай и почини

### Поломка 1: `xargs` и пробелы

См. шаг 1. Дополните крайним случаем — имя с переводом строки:

```bash
touch "data/line1
line2.log"
find data -name "*.log" | xargs -r -n1 echo "файл:"
find data -name "*.log" -print0 | xargs -0 -r -n1 printf 'файл: %q\n'
```

`%q` в `printf` показывает экранирование — видно, что имя осталось одним аргументом.

### Поломка 2: `pipefail` + `head` = SIGPIPE

```bash
cat > sigpipe.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
seq 1 100000 | head -3
echo "после пайпа"
EOF
chmod +x sigpipe.sh && ./sigpipe.sh; echo "код: $?"
```

**Разбор:** `head` закрыл вход, `seq` получил `SIGPIPE` (код 141), `pipefail` это увидел и уронил скрипт.
Иногда это желаемо, иногда нет.

**Лечение (если падение не нужно):**

```bash
seq 1 100000 | head -3 || true
# или
{ seq 1 100000 || true; } | head -3
```

**Вывод:** `pipefail` делает скрипты честнее, но требует понимать, какие «ошибки» — норма (SIGPIPE,
`grep` без совпадений).

---

## 7. Контрольные вопросы

<details><summary>1. Почему `find | xargs` опасен и как это исправить?</summary>

`xargs` режет вход по пробелам/переводам строк: имена с пробелами разваливаются. Нужно
`-print0 | xargs -0` (NUL-разделитель).
</details>

<details><summary>2. Чем `-exec {} +` отличается от `{} \;`?</summary>

`+` запускает команду пачками (быстро), `\;` — по одному файлу (медленно, но иногда нужно).
</details>

<details><summary>3. Зачем `find ... -print` перед `-delete`?</summary>

Проверить список «всухую». Ошибка в выражении `find` иначе удалит не то.
</details>

<details><summary>4. Что делает `xargs -P 4` и какие подводные камни?</summary>

Запускает до 4 процессов параллельно. Вывод перемешивается, порядок не гарантирован, общие ресурсы
могут конфликтовать.
</details>

<details><summary>5. Почему `grep -r` без `--include` медленный?</summary>

Сканирует всё, включая бинарники, `.git`, `node_modules`. Ограничивайте типы файлов и исключайте
каталоги (`--exclude-dir`).
</details>

<details><summary>6. Как посчитать долю 5xx?</summary>

`awk '$9 ~ /^5/ {e++} {t++} END {printf "%.2f%%\n", e*100/t}' access.log`.
</details>

<details><summary>7. Как разобрать ротированные логи?</summary>

`zgrep`/`zcat` для `.gz`, `xzcat` для `.xz`. Например, `zcat access.log.*.gz | awk ...`.
</details>

<details><summary>8. Что такое SIGPIPE в конвейере и как с ним жить?</summary>

`head`/`grep -q` закрывают вход, левая команда получает SIGPIPE (141). С `pipefail` это уронит скрипт;
иногда нужно явно `|| true`.
</details>

<details><summary>9. Как ускорить обработку больших логов?</summary>

`LC_ALL=C`, предварительная агрегация в `awk`, `sort -S`, `split`, не читать в память целиком.
</details>

<details><summary>10. Зачем process substitution `<(...)`?</summary>

Передать вывод команды туда, где ожидается файл (`diff <(a) <(b)`), и избежать подоболочки в циклах.
</details>

<details><summary>11. Почему `xargs` без `-r` на пустом входе опасен?</summary>

Команда запустится без аргументов: `rm` без путей (ошибка), `curl` без URL, `chmod` без файла —
поведение зависит от команды.
</details>

<details><summary>12. Как проверить 200 хостов параллельно и собрать порядок?</summary>

`xargs -P 16 -n1` + каждый процесс пишет в свой файл (`mktemp`) или в `stdout` с блокировкой; затем
собрать отсортированный отчёт.
</details>

---

## 8. Критерий готовности

- [ ] Воспроизвёл поломку `find | xargs` на пробелах и починил через `-print0`/`-0`.
- [ ] Сделал очистку по `-mtime +7` с предварительным `-print`.
- [ ] Запустил параллельные проверки через `xargs -P`.
- [ ] Разобрал `access.log`: топ IP, 5xx по часам, топ эндпоинтов, доля ошибок.
- [ ] Разобрал JSON-логи через `jq`.
- [ ] Работал с `.gz` через `zgrep`/`zcat`.
- [ ] Воспроизвёл SIGPIPE под `pipefail` и понимаю, когда нужно `|| true`.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [4.5. Python: окружение и структура проекта](05-python-env.md).
