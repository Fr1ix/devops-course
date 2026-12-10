# 5.3. Dockerfile: от «работает» до «правильно»

**7 часов · главный навык модуля: собрать образ, который не стыдно запушить**

---

## 1. Зачем это

Dockerfile — код в репозитории, который ревьюится. По нему видно уровень: `FROM ubuntu:latest`, `COPY . .`, запуск от root и `apt install` всего подряд — признак «собрал, чтобы работало». В проде такой образ даёт гигабайт трафика на каждый деплой, десятки CVE из базового слоя и процесс от root внутри контейнера.

Правильный Dockerfile решает три задачи сразу: маленький (быстрее пул и деплой), безопасный (меньше пакетов — меньше CVE, non-root), воспроизводимый (фиксированные версии). Multi-stage оставляет в финальном образе только то, что нужно для запуска: ни компилятора, ни заголовков, ни кэша пакетов.

На собеседовании просят собрать образ меньше 150 МБ и объяснить каждую инструкцию, а следом спрашивают «почему distroless, а не alpine». Ответ требует понимания libc, shell и цены отладки.

---

## 2. Теоретический базис

### Инструкции и их эффект

| Инструкция | Что делает | Типичная ошибка |
|---|---|---|
| `FROM` | базовый слой, `AS name` для этапа | `latest` вместо версии |
| `ARG` | переменная сборки, видна в `history` | хранить в `ARG` секреты |
| `ENV` | переменная в config, живёт в контейнере | пароль в `ENV` навсегда |
| `WORKDIR` | `cd` + создаёт каталог | забыть — файлы лягут в `/` |
| `RUN` | команда в новом слое | `apt update` отдельно от `install` |
| `COPY` | копирует из контекста или `--from=этап` | `COPY . .` до зависимостей |
| `USER` | UID/GID для следующих `RUN` и запуска | не указывать вовсе |
| `HEALTHCHECK` | команда проверки, статус в `inspect` | `curl`, которого нет в образе |
| `CMD` | аргументы по умолчанию, перекрываются | shell-форма (см. 5.4) |
| `ENTRYPOINT` | исполняемый файл, не перекрывается | путать с `CMD` |

### ARG, ENV и секреты

`ARG` существует только при сборке и **не попадает** в контейнер, но попадает в `docker history` — секрет там виден. `ENV` попадает в config и переживает запуск, его видно в `docker inspect`. Секреты не передаются ни так, ни так: для них есть BuildKit secrets (`RUN --mount=type=secret,id=netrc`).

### Shell-форма и exec-форма

```dockerfile
RUN apt-get install -y curl                # shell: /bin/sh -c "..."
RUN ["apt-get", "install", "-y", "curl"]   # exec: без оболочки
```

Для `RUN` разница мала, для `CMD`/`ENTRYPOINT` критична: shell-форма делает PID 1 оболочкой, и приложение не получает SIGTERM. Подробно в 5.4.

### Multi-stage

```dockerfile
FROM python:3.12-slim AS build
COPY requirements.txt .
RUN pip wheel --no-cache-dir -r requirements.txt -w /wheels

FROM python:3.12-slim
COPY --from=build /wheels /wheels
RUN pip install --no-index --find-links=/wheels requests && rm -rf /wheels
COPY app.py .
USER 10001
CMD ["python", "app.py"]
```

В финальный образ попадает только второй этап. Первый остаётся в кэше и доступен через `--target build`, но в образ не входит. Для компилируемых языков выигрыш больше: gcc, headers и devDependencies остаются снаружи.

### Базовые образы

| База | Размер | libc | Shell | Отладка |
|---|---|---|---|---|
| `ubuntu:24.04` | ~78 МБ | glibc | есть | просто |
| `python:3.12-slim` | ~130 МБ | glibc | есть | просто |
| `alpine:3.20` | ~7 МБ | musl | busybox | средняя |
| `gcr.io/distroless/python3` | ~50 МБ | glibc | **нет** | через копию/`docker debug` |
| `scratch` | 0 | нет | нет | почти никак |

- **alpine** — мал и с shell, но musl: бинарники под glibc не работают, `pip` иногда требует сборки.
- **distroless** — нет shell и пакетного менеджера, есть nonroot-тег; атаковать нечем, но `docker exec sh` не сработает.
- **scratch** — для статических бинарников (Go, Rust); сертификаты и `tzdata` копируются вручную.

### Non-root и HEALTHCHECK

```dockerfile
RUN groupadd -r app && useradd -r -g app -u 10001 app
USER 10001
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/')"
```

`USER` ставят после установки пакетов: иначе `pip` не запишет в системные каталоги. Порт ниже 1024 non-root недоступен — приложение слушает 8000, публикуется `-p 8080:8000`. `HEALTHCHECK` ничего не перезапускает, он только выставляет статус, по которому решают Compose и оркестратор; команда должна быть в образе.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker build -t app:1 .` | BuildKit исполняет этапы; финальный образ — последний этап |
| `docker build --target build -t app:build .` | собирает только указанный этап |
| `docker build --build-arg V=1.2 .` | подставляет `ARG`; значение остаётся в `history` |
| `docker build -f Dockerfile.prod .` | другой файл, тот же контекст |
| `docker run --rm app:1 id` | проверяет, от какого UID работает процесс |
| `docker inspect --format '{{.Config.User}}' app:1` | пользователь из config |
| `docker inspect --format '{{json .Config.Healthcheck}}' app:1` | попал ли `HEALTHCHECK` в образ |
| `docker buildx build --platform linux/amd64,linux/arm64 --push .` | multi-arch манифест (buildx + qemu) |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/dockerfile && cd ~/lab/dockerfile
```

### Шаг 1. Приложение

```bash
cat > app.py <<'EOF'
import os, http.server, socketserver
class H(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        body = f"uid={os.getuid()}\n".encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
socketserver.TCPServer(("0.0.0.0", 8000), H).serve_forever()
EOF
printf 'requests==2.32.3\n' > requirements.txt
```

### Шаг 2. «Плохой» образ

```dockerfile
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y python3 python3-pip curl
COPY . /app
WORKDIR /app
RUN pip3 install --break-system-packages -r requirements.txt
CMD python3 app.py
```

```bash
docker build -t app:fat . && docker image ls app:fat
docker run --rm app:fat id
```

**Проверка:** размер 500+ МБ, `uid=0(root)`, в образе `apt`, `curl` и компилятор — лишние CVE.

### Шаг 3. Multi-stage, фиксированная база, non-root

```dockerfile
FROM python:3.12-slim AS build
WORKDIR /src
COPY requirements.txt .
RUN pip wheel --no-cache-dir -r requirements.txt -w /wheels

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels requests && rm -rf /wheels
COPY app.py .
RUN groupadd -r app && useradd -r -g app -u 10001 app && chown -R app:app /app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/')"
CMD ["python", "app.py"]
```

```bash
docker build -t app:slim . && docker image ls app:slim
docker run -d --name slimcheck -p 8080:8000 app:slim
sleep 5 && curl -s http://127.0.0.1:8080/
```

**Проверка:** ~150 МБ, в ответе `uid=10001`, снаружи через проброс `127.0.0.1:8080` приходит ответ.

### Шаг 4. Healthcheck и состав образа

```bash
docker inspect --format '{{.State.Health.Status}}' slimcheck
docker inspect --format '{{.Config.User}}' app:slim
docker exec slimcheck sh -c 'command -v curl gcc; ls /app'
```

**Проверка:** `healthy`, `10001`, `curl` и `gcc` не найдены, в `/app` только `app.py`.

### Шаг 5. Alpine и его цена

```bash
printf 'FROM python:3.12-alpine\nWORKDIR /app\nCOPY app.py .\nUSER 10001:10001\nCMD ["python","app.py"]\n' > Dockerfile.alpine
docker build -f Dockerfile.alpine -t app:alpine .
docker run -d --name alpinecheck -p 8081:8000 app:alpine && sleep 2
docker exec alpinecheck ls /bin | wc -l
```

**Проверка:** образ ~50 МБ; shell есть (busybox), но `pip install` под musl потребует сборки.

### Шаг 6. Сравнить и убрать

```bash
docker image ls | grep -E "app:(fat|slim|alpine)"
docker rm -f slimcheck alpinecheck
docker image rm app:fat
```

**Проверка:** таблица «образ — размер — uid» заполнена, `app:fat` удалён, вывод — в `notes/05-docker/dockerfile.md`.

---

## 5. Частые ошибки новичков

1. **`FROM ubuntu:latest`.** Каждая сборка может принести новую версию: 500 МБ и CVE из ненужных пакетов.
2. **`COPY . .` в начале.** Пересобираются зависимости, в образ едут `.git`, тесты и `.env`.
3. **Нет `USER`.** Процесс от root: при пробитии приложения атакующий получает root в контейнере.
4. **`USER` до `pip install`.** Установка падает на правах, и новичок возвращает root вместо переноса установки выше.
5. **`EXPOSE` вместо `-p`.** Порт не публикуется, и это выглядит как «контейнер не работает».
6. **Секрет в `ARG` или `ENV`.** Остаётся в `history`/config навсегда и виден любому, кто скачал образ.
7. **`--break-system-packages`.** Ломает системный Python; нужен venv или установка в отдельный префикс.
8. **`HEALTHCHECK` с `curl` в distroless.** Команды нет — статус `unhealthy` при живом приложении.
9. **`alpine` для бинарника под glibc.** `not found`: musl не находит `ld-linux`; нужна сборка под musl или distroless.

---

## 6. Сломай и почини

### Поломка 1: multi-stage потерял зависимость

```dockerfile
FROM python:3.12-slim AS build
RUN apt-get update && apt-get install -y libpq-dev gcc

FROM python:3.12-slim
COPY --from=build /usr/bin/gcc /usr/bin/gcc
COPY app.py .
CMD ["python", "app.py"]
```

```bash
docker build -t broken:stage . && docker run --rm broken:stage
```

**Симптом:** контейнер падает с кодом 1 или `exec: "gcc": executable file not found`.

**Разбор:** `COPY --from` копирует файлы, а не зависимости. Динамически слинкованному бинарнику нужны `libpq.so`, `libstdc++` и остальное из того же этапа.

**Лечение:** копировать результат, а не компилятор, либо ставить runtime-зависимости во втором этапе:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 && rm -rf /var/lib/apt/lists/*
```

**Проверка:** `ldd /usr/local/bin/python` внутри образа не показывает `not found`.

### Поломка 2: `exec format error`

```bash
docker buildx build --platform linux/arm64 -t app:arm64 . --load
docker run --rm app:arm64
```

**Симптом:** `exec format error` на x86-хосте.

**Разбор:** образ собран под ARM, ядро хоста x86_64. Ядро общее, но бинарники в слоях — под другую архитектуру.

**Лечение:** собрать под нужную платформу (`--platform linux/amd64`) или использовать multi-arch базу и `buildx` с qemu. Проверка: `docker image inspect --format '{{.Architecture}}'`.

---

## 7. Контрольные вопросы

<details><summary>1. Зачем multi-stage?</summary>

В финальный образ попадает только результат: без компиляторов, заголовков и кэша пакетов. Размер падает, CVE меньше, сборка воспроизводимее.
</details>

<details><summary>2. Чем `ARG` отличается от `ENV`?</summary>

`ARG` живёт только при сборке и виден в `history`. `ENV` попадает в config и остаётся в контейнере. Секреты нельзя ни туда, ни туда.
</details>

<details><summary>3. Почему `USER` ставят после установки пакетов?</summary>

`pip` и `apt` пишут в системные каталоги, куда non-root не может. Сначала ставим от root, затем переключаемся на непривилегированный UID.
</details>

<details><summary>4. Что реально делает `EXPOSE 8000`?</summary>

Документирует порт в метаданных. Публикует его `-p 8080:8000` или `ports:` в Compose; без них порт снаружи недоступен.
</details>

<details><summary>5. Когда alpine, а когда distroless?</summary>

Alpine — нужен shell и маленький размер, зависимости собираются под musl. Distroless — shell не нужен и важна минимальная поверхность атаки.
</details>

<details><summary>6. Зачем `--no-install-recommends` и `rm -rf /var/lib/apt/lists/*`?</summary>

Первый не тянет необязательные пакеты, второй удаляет индексы apt в том же слое. Вместе экономят десятки мегабайт и CVE.
</details>

<details><summary>7. Почему `HEALTHCHECK` не перезапускает контейнер?</summary>

Он только выставляет статус в `docker inspect`. Перезапуск — решение Compose или оркестратора.
</details>

<details><summary>8. Почему `COPY --from` может сломать приложение?</summary>

Копируются файлы, а не зависимости. Слинкованному бинарнику нужны библиотеки: их либо копируют, либо ставят в финальном этапе.
</details>

<details><summary>9. Что не так с запуском от root?</summary>

При пробитии приложения атакующий получает root в контейнере, а дальше — монтирования, capabilities и возможный выход на хост.
</details>

<details><summary>10. Как проверить, что образ non-root?</summary>

`docker run --rm app id` и `docker inspect --format '{{.Config.User}}' app`. Проверять запуск, а не строку в Dockerfile: `USER` могли перекрыть.
</details>

---

## 8. Критерий готовности

- [ ] Собрал «плохой» образ на `ubuntu:24.04`, зафиксировал размер и uid.
- [ ] Собрал multi-stage вариант меньше 150 МБ, работающий от UID 10001.
- [ ] Объяснил каждую инструкцию своего Dockerfile.
- [ ] Проверил `HEALTHCHECK` и увидел `healthy`.
- [ ] Сравнил alpine и slim по размеру, shell и совместимости зависимостей.
- [ ] Показал, почему секрет в `ARG`/`ENV` виден снаружи.
- [ ] Воспроизвёл потерю зависимости при `COPY --from` и починил.
- [ ] Записал разбор Dockerfile в `notes/05-docker/dockerfile.md`.

**Дальше:** [5.4. CMD, ENTRYPOINT, PID 1 и сигналы](04-cmd-entrypoint-signals.md).
