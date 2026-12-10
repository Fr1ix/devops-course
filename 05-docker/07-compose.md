# 5.7. Docker Compose: стек из четырёх сервисов

**7 часов · один файл вместо десяти команд `docker run`**

---

## 1. Зачем это

Реальный сервис — это не один контейнер: приложение, база, кэш, прокси, иногда воркер. Собирать это десятком `docker run` с длинными флагами бессмысленно: забыли `--network`, перепутали том, потеряли переменную — и «у меня не работает» не воспроизводится ни у кого. Compose превращает стек в файл, который лежит в репозитории, ревьюится и поднимается одной командой на любой машине.

Compose — не «инструмент для локальной разработки», а описание зависимостей: какие сервисы, какие тома, какие сети, кто кого ждёт. Его читают на собеседовании и в реальном ревью: по `depends_on` с `condition: service_healthy` сразу видно, понимает ли человек разницу между «контейнер запущен» и «сервис готов принимать соединения».

Дальше этот же файл станет основой для CI (5.8), а в М9 те же идеи повторятся в Kubernetes.

---

## 2. Теоретический базис

### Что такое проект

`docker compose up` создаёт **проект**: набор контейнеров, сеть и тома с префиксом имени проекта (по умолчанию — имя каталога). Всё помечается метками `com.docker.compose.project`, поэтому `docker compose down` убирает только своё.

`docker compose` (v2) — плагин к CLI, отдельного бинарника `docker-compose` нет. Файл по умолчанию — `compose.yaml`, рядом автоматически подхватывается `compose.override.yaml`.

### Структура файла

```yaml
services:
  app:
    build: .
    environment:
      REDIS_HOST: redis
    depends_on:
      redis:
        condition: service_healthy
  redis:
    image: redis:7
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5
    volumes:
      - redisdata:/data
volumes:
  redisdata:
```

Верхнеуровневые ключи: `services`, `networks`, `volumes`, `secrets`, `configs`, `name`. Ключ `version` устарел и игнорируется — если видите его в туториале, туториал старый.

### depends_on: порядок и готовность

| Форма | Что гарантирует |
|---|---|
| `depends_on: [db]` | только порядок **запуска**: db создан раньше app |
| `condition: service_started` | то же, явно |
| `condition: service_healthy` | ждёт успешного `healthcheck` |
| `condition: service_completed_successfully` | ждёт контейнер, который должен завершиться (миграции) |

Важно: `service_started` не значит «база готова принимать соединения». Postgres стартует секунды и в это время отказывает. Без `healthcheck` приложение получит `connection refused` и уйдёт в цикл перезапуска.

### Переменные и секреты

| Способ | Откуда берётся |
|---|---|
| `environment: KEY: value` | значение прямо в файле (плохо для паролей) |
| `env_file: .env.app` | файл `KEY=value`, по строке |
| `${VAR}` в файле | подстановка из окружения и `.env` проекта |
| `${VAR:-default}` | значение по умолчанию |
| `secrets:` | файл, смонтированный в `/run/secrets` |

`.env` рядом с `compose.yaml` читается автоматически. Проверка подстановки — `docker compose config`: он печатает итоговый YAML, где все `${...}` уже раскрыты. Это первая команда при «переменная не применилась».

### Профили

Сервис с `profiles: [debug]` не поднимается по умолчанию, только с `--profile debug`: удобно для админок и миграций.

### Команды, которые нужны каждый день

| Команда | Что делает |
|---|---|
| `docker compose up -d` | создаёт/запускает всё, ждёт в фоне |
| `docker compose up -d --build` | пересобирает образы перед запуском |
| `docker compose up -d --wait` | ждёт `healthy` у всех сервисов с healthcheck |
| `docker compose logs -f app` | логи одного сервиса |
| `docker compose exec app sh` | команда в запущенном контейнере |
| `docker compose config` | итоговый конфиг после подстановок |
| `docker compose down` | останавливает и удаляет контейнеры и сеть, тома остаются |
| `docker compose down -v` | **удаляет и тома** — данные пропадут |

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker compose up -d` | создаёт сеть проекта, тома, контейнеры в порядке `depends_on` |
| `docker compose up -d --wait` | ждёт `healthy`; код возврата ненулевой при провале |
| `docker compose ps --format json` | состояние и health сервисов в машинном виде |
| `docker compose logs -f --tail=50 svc` | подключается к логам контейнера через демон |
| `docker compose exec -T svc cmd` | выполняет команду без TTY (для скриптов и CI) |
| `docker compose config` | подставляет переменные и печатает итоговый YAML |
| `docker compose --profile debug up -d` | поднимает ещё и сервисы с этим профилем |
| `docker compose down --remove-orphans` | убирает контейнеры удалённых из файла сервисов |
| `docker compose down -v` | удаляет тома проекта: данные БД исчезнут |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/compose && cd ~/lab/compose
```

### Шаг 1. Приложение и Dockerfile

```bash
cat > app.py <<'EOF'
import os, redis
from http.server import BaseHTTPRequestHandler, HTTPServer
r = redis.Redis(host=os.environ["REDIS_HOST"], port=6379, socket_timeout=2)
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        r.incr("hits")
        body = f"hits={r.get('hits').decode()}\n".encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
HTTPServer(("0.0.0.0", 8000), H).serve_forever()
EOF
printf 'redis==5.2.0\n' > requirements.txt
printf 'FROM python:3.12-slim\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\nCOPY app.py .\nUSER 10001\nCMD ["python","app.py"]\n' > Dockerfile
```

### Шаг 2. `compose.yaml` с healthcheck

```yaml
services:
  app:
    build: .
    environment:
      REDIS_HOST: redis
    depends_on:
      redis:
        condition: service_healthy
    ports:
      - "127.0.0.1:8080:8000"
    restart: unless-stopped

  redis:
    image: redis:7
    command: ["redis-server", "--appendonly", "yes"]
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 5
    volumes:
      - redisdata:/data

  admin:
    image: redis:7
    profiles: ["debug"]
    entrypoint: ["sleep", "infinity"]

volumes:
  redisdata:
```

```bash
docker compose config | head -30
docker compose up -d --wait
docker compose ps
```

**Проверка:** все сервисы `running`, у `redis` — `healthy`; `admin` не создан, потому что профиль не включён.

### Шаг 3. Проверить работу и DNS

```bash
curl -s http://127.0.0.1:8080/; curl -s http://127.0.0.1:8080/
docker compose exec app getent hosts redis
docker compose logs --tail=5 app
```

**Проверка:** счётчик растёт (`hits=1`, `hits=2`), имя `redis` резолвится — сервисы в общей сети проекта.

### Шаг 4. Профиль и разовые команды

```bash
docker compose --profile debug up -d
docker compose ps --format 'table {{.Name}}\t{{.Status}}'
docker compose run --rm admin redis-cli -h redis ping
```

**Проверка:** появился контейнер `admin`, `redis-cli` отвечает `PONG`, а после `run --rm` контейнер удалён.

### Шаг 5. Данные переживают `down`

```bash
docker compose down
docker compose up -d --wait
curl -s http://127.0.0.1:8080/
```

**Проверка:** счётчик не начался с нуля — том `redisdata` остался. Не запускайте на этом стенде `down -v`.

### Шаг 6. Уборка

```bash
docker compose down --remove-orphans
docker volume rm compose_redisdata 2>/dev/null || docker volume ls | grep redisdata
```

---

## 5. Частые ошибки новичков

1. **Пароль в `compose.yaml`.** Уезжает в git; для локальной лабы — `.env`, для прода — секреты платформы.
2. **`depends_on` без `healthcheck`.** Приложение стартует раньше базы, получает `connection refused` и падает в рестарт.
3. **`depends_on` как гарантия готовности.** Даже `service_healthy` не отменяет ретраи в приложении: база может перезапуститься позже.
4. **`docker compose down -v` «чтобы начисто».** Флаг удаляет тома: база, кэш и uploads исчезают.
5. **Ключ `version: "3"`.** Устарел и игнорируется; в новых файлах его нет.
6. **`container_name`.** Жёстко фиксирует имя и ломает масштабирование и параллельные проекты.
7. **Bind mount `.:/app` в проде.** Локальный код перекрывает образ; в контейнере оказывается то, чего нет в git.
8. **Запуск из другого каталога.** Имя проекта берётся из каталога, и `up` создаёт второй комплект контейнеров.
9. **`ports` для базы.** Postgres/Redis становятся доступны всей сети; внутри проекта они и так видны по имени.

---

## 6. Сломай и почини

### Поломка 1: приложение падает до готовности базы

```bash
docker compose down -v
cat > compose.broken.yaml <<'EOF'
services:
  app:
    build: .
    environment:
      REDIS_HOST: redis
    depends_on: [redis]
  redis:
    image: redis:7
EOF
docker compose -f compose.broken.yaml up -d
docker compose -f compose.broken.yaml logs app | tail -5
```

**Симптом:** `ConnectionError: Error connecting to redis` и цикл перезапусков, хотя `redis` через пару секунд жив.

**Разбор:** `depends_on: [redis]` гарантирует лишь то, что контейнер создан раньше. Redis стартует не мгновенно.

**Лечение:** добавить `healthcheck` и `condition: service_healthy`. Проверка: `docker compose up -d --wait` возвращает 0, `docker compose ps` — `healthy`.

### Поломка 2: переменная пустая

```bash
docker compose down
printf 'services:\n  app:\n    image: alpine\n    environment:\n      DB_PASS: ${DB_PASS}\n    command: ["sh","-c","echo пароль=[$DB_PASS]"]\n' > /tmp/envtest.yaml
docker compose -f /tmp/envtest.yaml run --rm app
```

**Симптом:** `пароль=[]` — приложение стартует с пустым паролем и падает на аутентификации.

**Разбор:** `${DB_PASS}` подставляется из окружения и `.env` **каталога проекта**. Переменной нет — Compose подставляет пустую строку и не предупреждает; файл в `/tmp` читает `.env` из `/tmp`, а не из `~/lab/compose`.

**Лечение:** `docker compose config` показывает итог; задать переменную в `.env` рядом с файлом или в окружении, использовать `${DB_PASS:?DB_PASS не задан}` — тогда Compose упадёт с понятной ошибкой вместо тихой пустой строки.

**Проверка:** `DB_PASS=secret docker compose -f /tmp/envtest.yaml run --rm app` печатает `пароль=[secret]`.

---

## 7. Контрольные вопросы

<details><summary>1. Что создаёт `docker compose up`?</summary>

Проект: сеть, тома, контейнеры с префиксом имени проекта и метками. `down` удаляет ровно этот набор, не задевая чужие.
</details>

<details><summary>2. Чем `depends_on` отличается от готовности сервиса?</summary>

Он задаёт порядок запуска. Готовность к соединениям проверяет `healthcheck` с `condition: service_healthy`, и то лишь на старте.
</details>

<details><summary>3. Зачем `condition: service_healthy`?</summary>

Compose ждёт успешной проверки, прежде чем запускать зависимый сервис. Без неё приложение стартует раньше базы и падает с `connection refused`.
</details>

<details><summary>4. Как посмотреть итоговый конфиг с переменными?</summary>

`docker compose config` — печатает раскрытый YAML. Первая команда при «переменная не подставилась».
</details>

<details><summary>5. Откуда берутся значения `${VAR}`?</summary>

Из окружения процесса и файла `.env` в каталоге проекта. Если переменной нет — подставляется пустая строка без предупреждения.
</details>

<details><summary>6. Что делают профили?</summary>

Помечают сервисы, которые не поднимаются по умолчанию. `--profile debug` включает их: удобно для админок и миграций.
</details>

<details><summary>7. Чем `down` отличается от `down -v`?</summary>

`down` удаляет контейнеры и сеть, тома остаются. `down -v` удаляет и тома, то есть данные БД и кэша.
</details>

<details><summary>8. Почему сервисы видят друг друга по имени?</summary>

Compose создаёт пользовательскую сеть проекта, где работает встроенный DNS. Имя сервиса становится DNS-именем контейнера.
</details>

<details><summary>9. Зачем `--wait` и `--remove-orphans`?</summary>

`--wait` ждёт `healthy` и возвращает ненулевой код при провале — важно в CI. `--remove-orphans` убирает контейнеры удалённых сервисов.
</details>

<details><summary>10. Почему `container_name` мешает?</summary>

Фиксирует имя, из-за чего нельзя масштабировать сервис, запускать параллельные проекты и поднимать второй стенд рядом.
</details>

---

## 8. Критерий готовности

- [ ] Поднял стек из трёх сервисов одной командой, `docker compose ps` показывает `healthy`.
- [ ] Показал, что `depends_on` без healthcheck приводит к падению приложения.
- [ ] Починил через `condition: service_healthy` и убедился в `--wait`.
- [ ] Проверил DNS между сервисами через `getent hosts`.
- [ ] Убедился, что данные переживают `down` и теряются при `down -v`.
- [ ] Включил профиль и выполнил разовую команду через `run --rm`.
- [ ] Нашёл пустую переменную через `docker compose config` и объяснил причину.
- [ ] Убрал стек и том, не затронув другие проекты.

**Дальше:** [5.8. Registry: теги, digest и GHCR](08-registry.md).
