# 5.8. Registry: теги, digest, GHCR

**4 часа · как образ попадает из вашей VM на сервер и почему «тот же тег» — не тот же образ**

---

## 1. Зачем это

Собранный образ лежит только на вашей машине. Чтобы его увидел CI, тестовый стенд или прод, он должен попасть в **registry** — хранилище образов с адресуемыми блобами. Дальше все участники тянут его оттуда: сервер, Kubernetes, коллега.

Именно здесь новичок впервые встречает `unauthorized`, `denied` и `http: server gave HTTP response to HTTPS client`, а также узнаёт, что `docker push app:latest` дважды в день — это два разных образа под одним именем. В CI вы будете пушить по commit SHA, а прод — тянуть по digest; это разные привычки, и вторая спасает от «на проде не тот код».

На собеседовании спрашивают: «как хранятся образы», «что такое digest и зачем его фиксировать», «как настроить приватный registry». В М6 это станет шагом пайплайна, а в М9 — `imagePullPolicy`.

---

## 2. Теоретический базис

### Что такое registry

Registry — HTTP-сервис, реализующий OCI distribution API: `GET /v2/`, манифесты и блобы по digest. Внутри нет «образов» как файлов: есть content-addressed хранилище, где манифест ссылается на слои, а слои хранятся по sha256.

Полное имя образа раскладывается на части:

```text
ghcr.io/ivanov/docker-lab:sha-3f2a1c
└──┬──┘ └────┬────┘ └────┬───┘ └───┬───┘
registry  namespace   repository  tag
```

Если registry не указан, используется `docker.io` и namespace `library`. Поэтому `nginx` = `docker.io/library/nginx:latest`.

### Push и pull по слоям

`docker push` сравнивает digest слоёв с тем, что уже есть в registry, и загружает только отсутствующие. Второй пуш того же образа с другим тегом — почти мгновенный: слои уже там, добавляется только манифест. `docker pull` работает так же: существующие слои не скачиваются повторно.

Отсюда практическое следствие: пересборка базового образа меняет digest базы и всех производных слоёв, и registry получает новый комплект.

### Тег и digest

| Ссылка | Что это | Поведение |
|---|---|---|
| `app:latest` | тег — изменяемая строка | перезаписывается пушем |
| `app:sha-3f2a1c` | тег по конвенции CI | не перезаписывается, если договорились |
| `app@sha256:9f2a...` | digest манифеста | неизменяем, проверяется клиентом |

Digest виден после пуша в выводе `docker push` и в `docker inspect --format '{{index .RepoDigests 0}}'`. Тянуть по digest — единственный способ гарантировать, что на двух серверах один и тот же код.

### Аутентификация

`docker login` сохраняет креды в `~/.docker/config.json` (в base64, не шифрование) или в credential helper. Дальше CLI получает токен с правами на конкретный repository и подставляет его в запросы.

| Registry | Логин | Права |
|---|---|---|
| Docker Hub | `docker login` | аккаунт или PAT |
| GHCR | `docker login ghcr.io -u USER --password-stdin` | PAT с `write:packages`, `read:packages` |
| локальный | обычно без логина | настраивается отдельно |

В GitHub Actions вместо PAT используют `GITHUB_TOKEN` с `permissions: packages: write` — но только для образов этого же репозитория.

### GHCR

Имя образа: `ghcr.io/<owner>/<image>:<tag>`. Владелец — **в нижнем регистре**, иначе `invalid reference format`. Пакет по умолчанию приватный, публикуется отдельной настройкой. Тег `sha-<short>` — стандарт де-факто для CI, а `latest` можно обновлять только вместе с ним.

### Приватный registry локально

```bash
docker run -d -p 5000:5000 --name registry registry:2
docker tag app:good localhost:5000/app:good
docker push localhost:5000/app:good
curl -s localhost:5000/v2/_catalog
```

Docker считает `localhost:5000` небезопасным и по умолчанию откажется — нужен `/etc/docker/daemon.json`:

```json
{ "insecure-registries": ["localhost:5000"] }
```

и перезапустить демон. Для `127.0.0.1` Docker делает исключение, но для `192.168.x.x:5000` — уже нет.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker login ghcr.io -u USER --password-stdin` | обменивает креды на токен и пишет их в `~/.docker/config.json` |
| `docker tag app:good ghcr.io/u/app:sha-abc` | создаёт второе имя для того же образа, новых слоёв нет |
| `docker push ghcr.io/u/app:sha-abc` | загружает отсутствующие блобы, затем манифест и тег |
| `docker pull ghcr.io/u/app@sha256:...` | тянет конкретный манифест, игнорируя тег |
| `docker image inspect --format '{{index .RepoDigests 0}}'` | digest, полученный после пуша |
| `docker manifest inspect ghcr.io/u/app:sha-abc` | манифест без скачивания слоёв: платформы, digest |
| `docker buildx build --push -t ghcr.io/u/app:sha-abc .` | собирает и сразу пушит, минуя локальный `docker tag` |
| `curl -s localhost:5000/v2/_catalog` | список репозиториев локального registry |
| `curl -s localhost:5000/v2/app/tags/list` | список тегов репозитория |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/registry && cd ~/lab/registry
```

### Шаг 1. Локальный registry

```bash
docker run -d -p 5000:5000 --name registry -v registrydata:/var/lib/registry registry:2
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5000/v2/
```

**Проверка:** `200` — API отвечает, хранилище в томе `registrydata`.

### Шаг 2. Собрать и запушить

```bash
printf 'FROM nginx:1.27-alpine\nRUN echo "v1" > /usr/share/nginx/html/index.html\n' > Dockerfile
docker build -t app:v1 .
docker tag app:v1 localhost:5000/app:v1
docker push localhost:5000/app:v1
```

**Проверка:** если появилась ошибка `http: server gave HTTP response to HTTPS client` — это ожидаемо и разобрано в разделе 6. Иначе пуш прошёл.

### Шаг 3. Проверить содержимое registry

```bash
curl -s localhost:5000/v2/_catalog
curl -s localhost:5000/v2/app/tags/list
curl -s localhost:5000/v2/app/manifests/v1 \
  -H 'Accept: application/vnd.docker.distribution.manifest.v2+json' | head -20
```

**Проверка:** в каталоге `{"repositories":["app"]}`, в тегах `v1`, в манифесте — digest слоёв.

### Шаг 4. Тег и digest

```bash
docker image inspect --format '{{index .RepoDigests 0}}' localhost:5000/app:v1
docker rmi localhost:5000/app:v1
docker pull localhost:5000/app:v1
docker run --rm localhost:5000/app:v1 cat /usr/share/nginx/html/index.html
```

**Проверка:** `v1` внутри контейнера, образ вернулся из registry, а не из локального кэша.

### Шаг 5. Перезапись тега

```bash
printf 'FROM nginx:1.27-alpine\nRUN echo "v2" > /usr/share/nginx/html/index.html\n' > Dockerfile
docker build -t app:v2 . && docker tag app:v2 localhost:5000/app:v1
docker push localhost:5000/app:v1
docker pull localhost:5000/app:v1
docker run --rm localhost:5000/app:v1 cat /usr/share/nginx/html/index.html
```

**Проверка:** тег `v1` теперь отдаёт `v2` — тег перезаписан, старый образ остался только по digest.

### Шаг 6. Публикация в GHCR

```bash
export GH_USER=<ваш-github-логин>
export TAG="sha-$(git rev-parse --short HEAD 2>/dev/null || echo manual)"
echo "$GH_PAT" | docker login ghcr.io -u "$GH_USER" --password-stdin
docker tag app:v2 "ghcr.io/${GH_USER,,}/docker-lab:$TAG"
docker push "ghcr.io/${GH_USER,,}/docker-lab:$TAG"
docker manifest inspect "ghcr.io/${GH_USER,,}/docker-lab:$TAG" | head -10
```

**Проверка:** в списке пакетов GitHub появился `docker-lab`; `manifest inspect` показывает digest и слои. Без аккаунта GHCR шаг пропускается, но тогда в проекте (5.10) его придётся выполнить.

### Шаг 7. Уборка

```bash
docker rm -f registry && docker volume rm registrydata
```

---

## 5. Частые ошибки новичков

1. **Только `latest`.** Через неделю невозможно понять, что развёрнуто, и откатиться на предыдущую версию.
2. **Пуш без тега.** `docker push app` уходит как `app:latest` и перезаписывает предыдущий `latest`.
3. **Верхний регистр в имени GHCR.** `ghcr.io/Ivanov/app` → `invalid reference format`; владелец только строчными.
4. **Пароль вместо PAT.** GitHub не принимает пароль для `docker login`; нужен токен с `write:packages`.
5. **Креды в репозитории.** `~/.docker/config.json` не коммитится: в base64 лежит токен, и это не шифрование.
6. **Вера, что удаление тега удаляет образ.** Слои остаются, пока их не соберёт garbage collector; место не освобождается.
7. **`--pull` не указан.** Локальный кэш отдаёт старый образ, хотя в registry уже новый; для проверки — `docker pull` явно.
8. **Пуш «на глаз» без проверки digest.** В логе CI нужен digest, иначе непонятно, что именно уехало.

---

## 6. Сломай и почини

### Поломка 1: registry по HTTP

```bash
docker run -d -p 5000:5000 --name registry registry:2
docker build -t app:local .
docker tag app:local localhost:5000/app:local
docker push localhost:5000/app:local
```

**Симптом:** `http: server gave HTTP response to HTTPS client` или `Get "https://localhost:5000/v2/": dial tcp ... connect: connection refused`.

**Разбор:** Docker по умолчанию говорит с registry только по HTTPS. Локальный `registry:2` отдаёт HTTP, а в `daemon.json` адрес не помечен как небезопасный — либо помечен, но демон не перезапущен.

**Лечение:**

```bash
sudo tee /etc/docker/daemon.json > /dev/null <<'EOF'
{ "insecure-registries": ["localhost:5000"] }
EOF
sudo systemctl restart docker
docker info | grep -A2 "Insecure Registries"
```

**Проверка:** `Insecure Registries: localhost:5000` и пуш проходит. Для боевого registry так делать нельзя — только TLS.

### Поломка 2: «на проде не тот образ»

```bash
docker build -t app:prod - <<'EOF'
FROM nginx:1.27-alpine
RUN echo "release-1" > /usr/share/nginx/html/index.html
EOF
docker push localhost:5000/app:prod
docker run -d --name pod1 localhost:5000/app:prod
docker build -t app:prod - <<'EOF'
FROM nginx:1.27-alpine
RUN echo "release-2" > /usr/share/nginx/html/index.html
EOF
docker push localhost:5000/app:prod
docker run -d --name pod2 localhost:5000/app:prod
docker exec pod1 cat /usr/share/nginx/html/index.html
docker exec pod2 cat /usr/share/nginx/html/index.html
```

**Симптом:** два «одинаковых» контейнера показывают `release-1` и `release-2`.

**Разбор:** тег — изменяемая метка. Пока контейнер создавался, тег успел перезаписаться, и второй запуск взял другой манифест. В логах обоих — один и тот же тег.

**Лечение:** тегировать по commit SHA, деплоить по digest (`app@sha256:...`), а `latest` не использовать в проде. Проверка: `docker inspect --format '{{.Image}}' pod1 pod2` показывает разные ID.

---

## 7. Контрольные вопросы

<details><summary>1. Что такое registry по сути?</summary>

HTTP-сервис с OCI distribution API, хранящий блобы и манифесты по digest. Образ — это ссылки между ними, а не единый файл.
</details>

<details><summary>2. Почему второй пуш того же образа быстрый?</summary>

Docker сравнивает digest слоёв и загружает только отсутствующие. Существующие блобы не передаются, добавляется лишь манифест и тег.
</details>

<details><summary>3. Чем тег отличается от digest?</summary>

Тег — изменяемая строка, перезаписывается пушем. Digest — sha256 манифеста, зависит от содержимого, поэтому гарантирует конкретный образ.
</details>

<details><summary>4. Что делает `docker login`?</summary>

Получает токен у registry и сохраняет креды в `~/.docker/config.json` или credential helper. Без логина пуш в приватный репозиторий невозможен.
</details>

<details><summary>5. Какие права нужны для пуша в GHCR?</summary>

PAT с `write:packages` (и `read:packages` для пула) либо `GITHUB_TOKEN` в Actions с `permissions: packages: write`.
</details>

<details><summary>6. Почему `ghcr.io/Ivanov/app` не работает?</summary>

Имя в GHCR должно быть в нижнем регистре: Docker отвергает ссылку с `invalid reference format` ещё до обращения к registry.
</details>

<details><summary>7. Зачем `insecure-registries`?</summary>

Разрешает общение с registry по HTTP для конкретного адреса — нужно для локального `registry:2`. Для боевого registry используют TLS.
</details>

<details><summary>8. Удаление тега освобождает место?</summary>

Нет. Слои остаются, пока на них нет ссылок и не отработал garbage collector. Место освобождается отдельной операцией.
</details>

<details><summary>9. Как тянуть образ в прод?</summary>

По digest (`repo@sha256:...`) или по неизменяемому тегу, который CI создал из commit SHA. `latest` в проде не используют.
</details>

<details><summary>10. Что проверять в логе CI после пуша?</summary>

Digest загруженного манифеста и тег. По digest потом сверяют, что на стенде именно этот образ.
</details>

---

## 8. Критерий готовности

- [ ] Поднял локальный registry и запушил в него образ.
- [ ] Проверил каталог и теги через `/v2/_catalog` и `/v2/app/tags/list`.
- [ ] Получил digest после пуша и скачал образ по digest.
- [ ] Воспроизвёл ошибку HTTP registry и починил через `insecure-registries`.
- [ ] Показал перезапись тега и объяснил, чем это опасно в проде.
- [ ] Запушил образ в GHCR с тегом по SHA (или описал точный порядок, если аккаунта нет).
- [ ] Объяснил, почему креды из `config.json` нельзя коммитить.
- [ ] Сформулировал политику тегов для проекта модуля.

**Дальше:** [5.9. Rootless-контейнеры и Podman](09-rootless-podman.md).
