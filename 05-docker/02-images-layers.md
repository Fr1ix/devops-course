# 5.2. Образы, слои и кэш сборки

**5 часов · почему образ весит 1.2 ГБ и почему кэш «не видит» изменений**

---

## 1. Зачем это

Образ — артефакт, который уходит дальше: в registry, в CI, в Kubernetes. Поэтому «почему он такой большой», «почему сборка идёт 8 минут» и «почему на проде не тот код» — ежедневная работа, а не косметика. Почти всегда причина в слоях: их порядке, содержимом и в том, что попало в контекст сборки.

Вторая половина проблемы — теги. `latest` не значит «последний»: это имя, которое перезаписывается при каждом пуше. Неизменяемый идентификатор образа один — digest. Пока это не прочувствовано, «на проде старый образ» будет повторяться.

На собеседовании спрашивают: что такое слой, как работает кэш, чем тег отличается от digest, почему `rm` в следующем слое не уменьшает образ. Ответы ниже добываются руками.

---

## 2. Теоретический базис

### Из чего состоит образ

Образ — набор объектов в хранилище:

| Объект | Что внутри |
|---|---|
| манифест | слои (digest + size) и ссылка на config |
| config | `Env`, `Cmd`, `Entrypoint`, `WorkingDir`, `User`, `history` |
| слои | по одному tar (обычно gzip) на инструкцию, меняющую ФС |

**Digest** — sha256 от манифеста. Считается по содержимому: одинаковый образ в двух registry имеет один digest, а перезаписанный тег — новый.

### Слой и diff

Каждая `RUN`, `COPY`, `ADD` создаёт слой — diff ФС относительно предыдущего. `ENV`, `CMD`, `LABEL`, `EXPOSE` слоя не создают: меняют только config.

```bash
docker history python:3.12-slim
docker image inspect python:3.12-slim --format '{{len .RootFS.Layers}}'
```

Часть строк в `history` будет `<missing>` — слои базового образа без локальных метаданных. Точные digest — в `RootFS.Layers`.

### Copy-on-write и overlay2

Слои read-only, монтируются вместе: нижние — `lowerdir`, записываемый слой контейнера — `upperdir`. Первое изменение копирует файл наверх целиком, даже если правится один байт в 500-МБ файле. Удаление создаёт whiteout: файл скрыт, но байты в нижнем слое остались.

Отсюда правило: **удаление файла в следующем слое не уменьшает образ**. Уменьшает только то, что не появлялось раньше.

### Кэш сборки

BuildKit кэширует шаг по ключу «содержимое инструкции + digest родительского слоя». Следствия: изменили `COPY` — пересобираются все последующие шаги; если шаг и родители те же, шаг берётся мгновенно; порядок в файле — единственное, что влияет.

Поэтому зависимости ставят **до** копирования кода: `COPY requirements.txt` → `RUN pip install` → `COPY . .`. Тогда правка кода не переустанавливает пакеты.

### Контекст и `.dockerignore`

`docker build .` отправляет в BuildKit весь каталог, кроме исключений. Контекст в 2 ГБ — это 2 ГБ передачи и медленный старт, даже если в образ попадёт один файл. Плюс `COPY . .` приносит `.git`, `node_modules`, `.env`: мегабайты и секреты.

`.dockerignore` похож на `.gitignore`, но `.gitignore` не читает. Порядок строк важен.

```text
.git
.venv
__pycache__
*.log
.env
node_modules
```

### Теги и digest

| Ссылка | Изменяемость | Где использовать |
|---|---|---|
| `nginx:1.27-alpine` | может перезаписаться владельцем | база в Dockerfile, dev |
| `myapp:sha-3f2a1c` | не перезаписывается по договорённости | CI, деплой |
| `myapp@sha256:...` | неизменяем | прод, аудит, воспроизводимость |

Тег — удобная метка, digest — факт. В проде фиксируют digest или тег, который registry запрещает перезаписывать.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker build -t app:1.0 .` | контекст пакуется в tar, BuildKit выполняет шаги, слои пишутся в хранилище |
| `docker build --progress=plain .` | печатает каждый шаг, отметку `CACHED` и время вместо «красивого» вывода |
| `docker build --no-cache .` | кэш игнорируется, все слои пересобираются |
| `docker build --target build .` | собирает только до этапа multi-stage — отладка промежуточного образа |
| `docker buildx build --cache-to type=local,dest=/tmp/cache .` | выгружает кэш на диск, чтобы переиспользовать в другой сборке |
| `docker history app:1.0` | слои по порядку: `CREATED BY`, размер, дата |
| `docker image inspect app:1.0 --format '{{json .RootFS.Layers}}'` | точные digest слоёв |
| `docker image inspect app:1.0 --format '{{.Size}}'` | суммарный размер в байтах без сжатия |
| `docker pull nginx@sha256:...` | тянет конкретный манифест, игнорируя тег |
| `docker image ls --digests` | digest для каждого тега |
| `docker system df -v` | что занимает место: образы, контейнеры, кэш, тома |
| `docker builder prune` | удаляет кэш сборки (`--all` — вместе с неиспользуемыми слоями) |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/layers && cd ~/lab/layers
```

### Шаг 1. «Плохой» образ

```bash
printf 'import http.server,socketserver\nsocketserver.TCPServer(("0.0.0.0",8000),http.server.SimpleHTTPRequestHandler).serve_forever()\n' > app.py
printf 'requests==2.32.3\n' > requirements.txt
printf 'FROM python:3.12-slim\nWORKDIR /app\nCOPY . .\nRUN pip install --no-cache-dir -r requirements.txt\nCMD ["python","app.py"]\n' > Dockerfile
docker build -t app:bad . && docker image ls app:bad
```

**Проверка:** размер 150–170 МБ (база `python:3.12-slim` уже ~130 МБ) — запишите число.

### Шаг 2. Слои

```bash
docker history app:bad
docker image inspect app:bad --format '{{len .RootFS.Layers}} слоёв'
```

**Проверка:** `COPY . .` и `RUN pip install` — отдельные слои.

### Шаг 3. Кэш ломается от правки кода

```bash
printf '\n# v2\n' >> app.py
docker build --progress=plain -t app:bad . 2>&1 | grep -E "CACHED|pip install"
```

**Проверка:** `pip install` выполняется заново, хотя зависимости не менялись — родительский слой `COPY` другой.

### Шаг 4. Порядок исправляет

```bash
printf 'FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\nCOPY . .\nCMD ["python","app.py"]\n' > Dockerfile
docker build -t app:good .
printf '\n# v3\n' >> app.py
docker build --progress=plain -t app:good . 2>&1 | grep -E "CACHED|pip install"
```

**Проверка:** `RUN pip install` помечен `CACHED`, пересобрался только `COPY . .`.

### Шаг 5. Контекст и `.dockerignore`

```bash
dd if=/dev/urandom of=big.bin bs=1M count=300 status=none
time docker build -t app:ctx . >/dev/null
printf '.git\n.venv\n__pycache__\n*.log\nbig.bin\n' > .dockerignore
time docker build -t app:ctx2 . >/dev/null
```

**Проверка:** вторая сборка быстрее; в `--progress=plain` видно `transferring context: 300MB` против единиц килобайт.

### Шаг 6. Теги, digest, уборка

```bash
docker tag app:good app:1.0
docker image ls --digests app
docker image inspect app:good --format '{{.Id}}'
docker system df -v | head -15
docker builder prune -f && docker image rm app:bad app:ctx app:ctx2
```

**Проверка:** `RepoDigest` локально пуст — он появляется после пуша в registry; `Id` есть всегда, его и фиксируйте. После `prune` кэш не занимает места.

---

## 5. Частые ошибки новичков

1. **`COPY . .` до установки зависимостей.** Правка строки кода пересобирает все пакеты: 20 секунд превращаются в 3 минуты.
2. **Нет `.dockerignore`.** В контекст уезжают `.git`, `node_modules`, `.env`; сборка тормозит, а в образ иногда попадают секреты.
3. **`RUN rm` «чтобы уменьшить».** Файл остаётся в нижнем слое: размер не меняется, слой добавляется.
4. **`apt upgrade` в образе.** Обновляется всё, сборка невоспроизводима, размер растёт; нужен точечный `apt install`.
5. **`ADD` вместо `COPY`.** `ADD` сам распаковывает архивы и тянет URL — неожиданные слои и поведение.
6. **`latest` в проде.** Тег перезаписывается, «тот же образ» через неделю другой, откатиться точно некуда.
7. **Раздельные `RUN apt update` и `RUN apt install`.** Кэш `update` протухает, установка падает на 404; нужен один `RUN`.
8. **`--no-cache` как лечение.** Прячет причину — неверный порядок шагов или забытый `.dockerignore`.
9. **Сборка из `~`.** Контекст — весь домашний каталог: гигабайты и случайные файлы.
10. **Вера, что `docker history` показывает всё.** `<missing>` скрывает слои базы; размер — в `RootFS.Layers`.

---

## 6. Сломай и почини

### Поломка 1: изменили `requirements.txt`, а кэш «старый»

```bash
printf 'requests==2.31.0\n' > requirements.txt
docker build --progress=plain -t app:cache . 2>&1 | grep -A3 "pip install"
docker run --rm app:cache pip show requests | head -2
```

**Симптом:** в логе `CACHED`, в образе по-прежнему 2.32.3.

**Разбор:** BuildKit сравнивает содержимое шагов, и кэш валиден, только если изменился ровно тот слой, который вы ждёте. Частые причины: сборка запущена из другого каталога (`docker build /tmp` вместо `.`), файл попал в `.dockerignore`, или `requirements.txt` не скопирован до `RUN` (тогда `pip install` читает файл из старого слоя).

**Лечение:** проверить путь контекста в `--progress=plain` (`transferring context`), убедиться, что файла нет в `.dockerignore`, пересобрать с `--no-cache` один раз и сравнить `docker history`.

### Поломка 2: образ не уменьшается после удаления файла

```bash
printf 'FROM debian:12-slim\nRUN dd if=/dev/zero of=/tmp/junk.bin bs=1M count=300\nRUN rm -f /tmp/junk.bin\n' > Dockerfile.big
docker build -f Dockerfile.big -t big:bad . && docker image ls big:bad
```

**Симптом:** файла нет, а образ ~380 МБ.

**Разбор:** первый `RUN` записал 300 МБ в свой слой, второй создал whiteout в новом. Слои неизменяемы, поэтому байты остались.

**Лечение:** создание и удаление в одном `RUN`:

```dockerfile
RUN dd if=/dev/zero of=/tmp/junk.bin bs=1M count=300 && rm -f /tmp/junk.bin
```

**Проверка:** образ ~80 МБ, в `docker history` один слой вместо двух.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое слой и когда он создаётся?</summary>

Diff ФС относительно предыдущего состояния. Создаётся `RUN`, `COPY`, `ADD`; `ENV`, `CMD`, `LABEL` меняют только config.
</details>

<details><summary>2. Чем тег отличается от digest?</summary>

Тег — изменяемая метка, перезаписывается пушем. Digest — sha256 манифеста, зависит от содержимого и не меняется.
</details>

<details><summary>3. Почему `RUN rm` не уменьшает образ?</summary>

Слои read-only. Удаление создаёт whiteout в новом слое, а байты остаются в нижнем; размер — сумма всех слоёв.
</details>

<details><summary>4. По какому ключу кэшируется шаг?</summary>

Содержимое инструкции плюс digest родительского слоя. Изменение родителя инвалидирует все последующие шаги.
</details>

<details><summary>5. Зачем `.dockerignore`?</summary>

Уменьшает контекст и не пускает в образ лишнее: `.git`, `.env`, `node_modules`. На файлы, уже добавленные в контекст, не влияет.
</details>

<details><summary>6. Почему зависимости ставят до `COPY . .`?</summary>

Слой с пакетами не зависит от кода и берётся из кэша при каждой правке приложения — сборка ускоряется в разы.
</details>

<details><summary>7. Что такое copy-on-write при записи?</summary>

Файл из read-only слоя копируется в записываемый целиком, меняется копия. Правка байта в большом файле удваивает его размер.
</details>

<details><summary>8. Что означает `<missing>` в `docker history`?</summary>

Слой без локальных метаданных: обычно из базового образа, собранного другим драйвером. Размер — в `RootFS.Layers`.
</details>

<details><summary>9. Почему нельзя собирать из `~`?</summary>

Контекстом станет весь домашний каталог: гигабайты передачи, случайные файлы и секреты. Собирать нужно из каталога проекта.
</details>

<details><summary>10. Как сделать сборку воспроизводимой?</summary>

Фиксировать базу по digest, тегировать результат по commit SHA, выгружать кэш и не полагаться на `latest`.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил, из чего состоит образ и где лежит digest.
- [ ] Показал на `docker history`, какие инструкции создают слои.
- [ ] Воспроизвёл пересборку зависимостей из-за `COPY . .` и починил порядком.
- [ ] Сравнил сборку с `.dockerignore` и без, увидел размер контекста.
- [ ] Воспроизвёл «образ не уменьшается» и починил объединением в один `RUN`.
- [ ] Отличил локальный `Id` от `RepoDigest`.
- [ ] Почистил кэш и образы, проверил `docker system df`.
- [ ] Сформулировал три правила порядка инструкций.

**Дальше:** [5.3. Dockerfile: от «работает» до «правильно»](03-dockerfile.md).
