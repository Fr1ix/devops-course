# М5. Проект модуля: `docker-lab`

**Артефакт: образ < 150 МБ от non-root, стек из четырёх сервисов, CI с пушем в GHCR и README с разбором падений**

---

## Что сдаётся

Репозиторий `docker-lab` в вашем `devops-journey`:

```text
docker-lab/
  Dockerfile
  .dockerignore
  compose.yaml
  .env.example
  app/
    app.py
    requirements.txt
  nginx/
    default.conf
  .github/workflows/ci.yaml
  README.md
  notes/
    dockerfile-review.md
    incidents.md
```

Приложение — простое: HTTP-сервис на Python, который считает запросы в Redis и пишет событие в PostgreSQL. Этого достаточно, чтобы стек был настоящим: кэш, база, прокси, приложение.

| Маршрут | Что делает |
|---|---|
| `GET /` | инкремент счётчика в Redis, ответ с числом |
| `GET /health` | `200`, если процесс жив |
| `GET /ready` | `200`, если доступны и Redis, и PostgreSQL |
| `GET /events` | последние 10 событий из PostgreSQL |

---

## 1. Образ: требования

| # | Требование | Как проверяется |
|---|---|---|
| 1 | Multi-stage: сборка зависимостей отдельно от рантайма | `docker history` показывает этап `AS build` |
| 2 | База фиксирована по версии (digest — плюс) | `FROM python:3.12-slim` в первой строке |
| 3 | Зависимости ставятся до `COPY . .` | изменение `app.py` не пересобирает `pip install` |
| 4 | `USER 10001` (или `nonroot`) | `docker run --rm docker-lab:local id` |
| 5 | Размер < 150 МБ | `docker image inspect -f '{{.Size}}'` < `157286400` |
| 6 | `HEALTHCHECK` на `/health` | `docker inspect -f '{{.State.Health.Status}}'` = `healthy` |
| 7 | Нет компилятора, git, curl в финальном слое | `docker run --rm ... sh -c 'command -v gcc git curl'` |
| 8 | Секретов нет в слоях и config | `docker history --no-trunc` + `docker inspect` |
| 9 | `.dockerignore` исключает `.git`, `.venv`, `tests`, `.env` | размер контекста в `--progress=plain` |
| 10 | Порт 8000, запуск через exec-форму `CMD` | `docker run -p 8080:8000 docker-lab:local` |

**Проверка размера и пользователя:**

```bash
docker build -t docker-lab:local .
docker image inspect -f '{{.Size}}' docker-lab:local
docker run --rm docker-lab:local id
```

150 МБ — это потолок, а не цель. Хороший результат для Python-сервиса — 130–150 МБ; если больше, ищите, что попало в слой (кэш pip, `gcc`, тесты).

---

## 2. Compose-стек: требования

| Сервис | Образ | Особенности |
|---|---|---|
| `app` | собирается из `Dockerfile` | `depends_on` с `service_healthy` для БД и Redis |
| `postgres` | `postgres:16` | том `pgdata`, `healthcheck` через `pg_isready` |
| `redis` | `redis:7` | том `redisdata`, `healthcheck` через `redis-cli ping` |
| `nginx` | `nginx:1.27-alpine` | проксирует на `app:8000`, публикуется только он |

Обязательные условия:

- [ ] Наружу опубликован **только** nginx: `127.0.0.1:8080:80`; порты БД и Redis не публикуются.
- [ ] `postgres` и `redis` имеют healthcheck; `app` ждёт `service_healthy`.
- [ ] Пароли — из `.env` (в git только `.env.example`), не в `compose.yaml`.
- [ ] Тома `pgdata` и `redisdata` объявлены в `volumes:`.
- [ ] `restart: unless-stopped` у долгоживущих сервисов.
- [ ] `nginx/default.conf` проксирует `/` и `/api/` на `app:8000` с заголовками `Host` и `X-Forwarded-For`.
- [ ] `docker compose up -d --wait` возвращает 0.

**Проверка стека:**

```bash
docker compose config >/dev/null && echo "конфиг валиден"
docker compose up -d --wait; echo "код: $?"
docker compose ps
curl -s http://127.0.0.1:8080/health; echo
curl -s http://127.0.0.1:8080/ | head -2
```

**Проверка персистентности (главный пункт приёмки):**

```bash
curl -s http://127.0.0.1:8080/ > /dev/null
docker compose exec -T postgres psql -U app -d app -c 'select count(*) from events;'
docker compose down
docker compose up -d --wait
docker compose exec -T postgres psql -U app -d app -c 'select count(*) from events;'
```

Число событий не должно обнулиться. `down -v` на этом стенде — только осознанно и с предупреждением в README.

---

## 3. CI: сборка, скан, пуш в GHCR

`.github/workflows/ci.yaml` — минимальный, но полный: тесты, сборка, скан с порогом, пуш по SHA.

```yaml
name: ci
on:
  push:
    branches: [main]
  pull_request:

jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - name: build
        run: docker build -t docker-lab:${{ github.sha }} .
      - name: trivy
        uses: aquasecurity/trivy-action@0.28.0
        with:
          image-ref: docker-lab:${{ github.sha }}
          severity: HIGH,CRITICAL
          exit-code: "1"
      - name: login
        if: github.event_name == 'push'
        run: echo "${{ secrets.GITHUB_TOKEN }}" | docker login ghcr.io -u ${{ github.actor }} --password-stdin
      - name: push
        if: github.event_name == 'push'
        run: |
          IMG=ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/docker-lab
          docker tag docker-lab:${{ github.sha }} "$IMG:sha-${GITHUB_SHA::7}"
          docker push "$IMG:sha-${GITHUB_SHA::7}"
          docker inspect -f '{{index .RepoDigests 0}}' "$IMG:sha-${GITHUB_SHA::7}" | tee digest.txt
      - uses: actions/upload-artifact@v4
        with:
          name: digest
          path: digest.txt
```

Требования к пайплайну:

- [ ] `permissions: packages: write` — иначе пуш вернёт `denied`.
- [ ] Тег — `sha-<7 символов>`, владелец в нижнем регистре (`${OWNER,,}`).
- [ ] Trivy с `exit-code: 1` и severity `HIGH,CRITICAL`.
- [ ] Digest сохранён артефактом и указан в README.
- [ ] Секретов в workflow нет: используется `GITHUB_TOKEN`.

---

## 4. README: что в нём обязательно

```markdown
# docker-lab

Одна фраза: что это.

## Архитектура
схема app → redis/postgres, nginx → app

## Запуск
cp .env.example .env && docker compose up -d --wait

## Эндпоинты
таблица маршрутов и коды

## Образ
размер, uid, база, как проверялся

## CI
что делает пайплайн, ссылка на зелёный run, digest

## Почему контейнер упал
три реальных разбора

## Ограничения
чего не делает, что не проверено
```

### Раздел «Почему контейнер упал» — три разбора

Каждый по схеме: **симптом → что показала диагностика → причина → лечение → как не повторить**. Обязательные темы:

1. **Контейнер сразу завершился** — приведите `docker ps -a`, код выхода, `docker logs`, `docker inspect`. Пример: приложение стартовало раньше `postgres` и упало на `connection refused`; лечение — `condition: service_healthy` плюс ретраи в коде.
2. **Код 137** — покажите `OOMKilled`/`memory.events` или истёкший `stop-timeout`; объясните, как отличили одно от другого.
3. **`permission denied` на томе** — покажите `ls -ln`, `docker exec id` и объясните несовпадение UID; лечение — `chown` под UID контейнера, а не `chmod 777`.

Без трёх разборов с реальными выводами проект не принимается: именно этот раздел показывает, что вы умеете диагностировать, а не только собирать.

---

## 5. Критерии приёмки

```bash
cd ~/docker-lab

# 1. образ
docker build -t docker-lab:local .
test "$(docker image inspect -f '{{.Size}}' docker-lab:local)" -lt 157286400 && echo "размер ок"
docker run --rm docker-lab:local id | grep -q '10001' && echo "non-root ок"

# 2. стек
docker compose config >/dev/null && docker compose up -d --wait; echo "up: $?"
docker compose ps --format 'table {{.Name}}\t{{.Status}}'
curl -fsS http://127.0.0.1:8080/health && echo "health ок"

# 3. данные
docker compose exec -T postgres psql -U app -d app -c 'select count(*) from events;'
docker compose down && docker compose up -d --wait
docker compose exec -T postgres psql -U app -d app -c 'select count(*) from events;'

# 4. безопасность
trivy image --severity HIGH,CRITICAL --exit-code 1 docker-lab:local; echo "trivy: $?"
docker history --no-trunc docker-lab:local | grep -iE "password|token"; echo "секреты: $?"

# 5. registry
docker image inspect -f '{{index .RepoDigests 0}}' ghcr.io/<owner>/docker-lab:sha-<sha>
```

- [ ] Образ < 150 МБ, non-root, `healthy`, без компилятора в финальном слое.
- [ ] Стек поднимается `--wait` с кодом 0; снаружи доступен только nginx.
- [ ] Данные PostgreSQL переживают `down` + `up`.
- [ ] Trivy: нет CRITICAL, по HIGH есть запись в журнале.
- [ ] Образ в GHCR с тегом по SHA, digest в README и в артефакте CI.
- [ ] В README три разбора падений с реальными выводами.
- [ ] `.env` не в git, `.env.example` — в git.
- [ ] `notes/dockerfile-review.md`: разбор каждой инструкции своего Dockerfile.

---

## 6. Как это звучит на собеседовании

**Вопрос:** «Расскажи про свой контейнерный проект».

**Плохо:** «Собрал Dockerfile и compose из четырёх сервисов по курсу».

**Хорошо:** «Сервис на Python, образ multi-stage: зависимости собираются в отдельном этапе, в рантайм уезжает только готовый venv на `python:3.12-slim`. Финальный образ 142 МБ, запуск от UID 10001, `HEALTHCHECK` на `/health`. В compose четыре сервиса, наружу опубликован только nginx на `127.0.0.1:8080`, база и Redis — по именам во внутренней сети, `depends_on` с `service_healthy`, тома для данных; проверил, что `down` + `up` не теряет строки в PostgreSQL. В CI сборка, Trivy с `exit-code 1` на HIGH/CRITICAL и пуш в GHCR по commit SHA, digest в артефакте. В README разобрал три падения: гонку старта с Postgres, `137` из-за таймаута остановки и `permission denied` на томе из-за UID 10001 — в каждом случае привёл вывод `inspect`, а не только выводы».

Такой ответ закрывает сразу Docker, CI и диагностику — три пункта из пяти обязательных в junior-вакансии.
