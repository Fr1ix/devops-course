# 6.6. Сборка, скан, push

**8 часов · урок, в котором появляется артефакт: образ с тегом по SHA, проверенный сканером**

---

## 1. Зачем это

До сих пор пайплайн проверял код. Теперь он создаёт то, что поедет в прод, и появляются три вопроса с
собеседования: **как тегируется образ**, **почему сборка идёт 6 минут**, **что мешает запушить уязвимый
образ**.

Ответы простые и проверяемые: тег — commit SHA (иначе откат невозможен), кэш слоёв — в registry (иначе
каждая сборка с нуля), скан — гейт с `exit-code: 1` (иначе «просканировали» значит «посмотрели и забыли»).
Этот урок превращает пайплайн из «тесты прошли» в «артефакт готов и проверен».

---

## 2. Теоретический базис

### Тег, digest и неизменяемость

У образа два идентификатора: **тег** (изменяемый указатель) и **digest** (`sha256:...`, хеш содержимого).
`app:1.4.0` завтра может означать другое содержимое, `app@sha256:abc...` — никогда.

Правило: собираем `ghcr.io/org/app:<short-sha>`, деплоим по тегу, digest пишем в лог. Digest — единственное
доказательство «в проде тот образ, что прошёл скан»; в Kubernetes деплой по digest станет обязательным.

### Слои и кэш

Каждая инструкция `Dockerfile` создаёт слой; слой переиспользуется, если не изменились инструкция и
входные файлы. Отсюда: **порядок важен** (`COPY requirements.txt` → `RUN pip install` → `COPY app/`), а
`.dockerignore` обязателен, иначе `.git` и `node_modules` ломают кэш и раздувают контекст.

Локальный кэш раннера не переживает пересоздание машины и не виден другим: надёжный вариант —
**registry cache**, `buildx` выгружает слои в registry и забирает оттуда.

```yaml
cache-from: type=registry,ref=ghcr.io/org/app:buildcache
cache-to:   type=registry,ref=ghcr.io/org/app:buildcache,mode=max
```

`mode=max` кэширует все слои, включая промежуточные multi-stage; `mode=min` — только финальные. Плата за
`max` — размер и время выгрузки.

### Trivy как гейт

| Параметр | Значение для гейта | Почему |
|---|---|---|
| `exit-code` | `1` | без него сканер всегда «успешен» |
| `severity` | `CRITICAL` (реже `CRITICAL,HIGH`) | иначе пайплайн красный всегда |
| `ignore-unfixed` | `true` | исправимых версий нет — гейт не должен стоять вечно |

Скан ставится **после сборки и до push**: в registry не должен попадать образ, который мы забраковали.

### Push в GHCR

`docker/login-action@v3` с `registry: ghcr.io` и `password: ${{ secrets.GITHUB_TOKEN }}`. Нужны
`packages: write` и `contents: read`. Имя образа обязано быть в нижнем регистре: `github.repository`
приводим через `${GITHUB_REPOSITORY,,}`.

### Подпись (обзор)

`cosign` подписывает **digest**, а не тег. Keyless-режим использует OIDC-токен из 6.3: подпись привязана к
workflow и репозиторию, приватный ключ не хранится, а `cosign verify` на деплое проверяет, что образ
подписан ожидаемым workflow.

---
## 3. Команды и синтаксис

| Команда/параметр | Что делает | Когда использовать |
|---|---|---|
| `--cache-from/--cache-to type=registry` | кэш слоёв в registry | любой CI, где важна скорость |
| `docker push` | отправить образ в registry | после скана |
| `docker buildx imagetools inspect` | посмотреть digest в registry | проверка «что запушили» |
| `trivy image --severity CRITICAL` | скан по уровням | гейт качества |
| `trivy image --exit-code 1` | падать при находках | делает скан гейтом |
| `trivy image --ignore-unfixed` | не падать на неисправимом | стабильный пайплайн |
| `cosign sign --yes <ref>` | подпись digest (keyless) | цепочка поставки |

Сборка, скан и push в одном workflow (фрагмент с пояснениями):

```yaml
jobs:
  image:
    runs-on: [self-hosted, linux, deploy]     # 1. Docker уже есть на VM
    permissions:
      contents: read
      packages: write                         # 2. нужно для пуша в GHCR
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}       # 3. кто пушит
          password: ${{ secrets.GITHUB_TOKEN }}   # 4. токен, не PAT
      - id: img
        run: echo "name=ghcr.io/${GITHUB_REPOSITORY,,}" >> "$GITHUB_OUTPUT"  # 5. нижний регистр
      - uses: docker/build-push-action@v6
        with:
          context: .
          load: true                          # 6. образ в локальный docker для скана
          push: false                         # 7. пока не пушим
          tags: ${{ steps.img.outputs.name }}:${{ github.sha }}   # 8. тег по SHA
          cache-from: type=registry,ref=${{ steps.img.outputs.name }}:buildcache
          cache-to: type=registry,ref=${{ steps.img.outputs.name }}:buildcache,mode=max
      - uses: aquasecurity/trivy-action@0.24.0
        with:
          image-ref: ${{ steps.img.outputs.name }}:${{ github.sha }}
          severity: CRITICAL                  # 9. что считаем блокером
          exit-code: "1"                      # 10. находка → джоб красный
          ignore-unfixed: true
      - run: docker push ${{ steps.img.outputs.name }}:${{ github.sha }}   # 11. только после гейта
```

---

## 4. Лабораторная работа

На VM, раннер `[self-hosted, linux, deploy]` из 6.4 уже стоит. Перед лабой — снапшот.

### Шаг 1. Локальная сборка: тег и digest

```bash
cd ~/lab/app-delivery
SHA=$(git rev-parse --short HEAD)
docker build -t "app:$SHA" .
docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep '^app:'
docker inspect -f '{{index .RepoDigests 0}}' "app:$SHA" 2>/dev/null || echo "digest появится после push"
```

Запишите тег и digest в `metrics.md`: дальше вы будете сверять их после каждого деплоя.

### Шаг 2. Кэш слоёв в registry

```bash
REPO="ghcr.io/$OWNER/app"           # OWNER — логин в нижнем регистре
echo "$GHCR_TOKEN" | docker login ghcr.io -u "$OWNER" --password-stdin
CACHE="--cache-to type=registry,ref=$REPO:buildcache,mode=max --cache-from type=registry,ref=$REPO:buildcache"
/usr/bin/time -f "первая сборка: %es" docker buildx build $CACHE -t "$REPO:$SHA" --push .
/usr/bin/time -f "вторая сборка: %es" docker buildx build $CACHE -t "$REPO:$SHA" --push .
```

Первый запуск — с нуля, второй — `CACHED` почти на всех слоях: это и есть ответ про «6 минут».

### Шаг 3. Workflow: сборка, гейт, push

```bash
cat > .github/workflows/image.yml <<'EOF'
name: image
on:
  push:
    branches: [main]
permissions:
  contents: read
  packages: write                        # нужно для пуша в GHCR
jobs:
  image:
    runs-on: [self-hosted, linux, deploy]
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - id: img
        run: echo "name=ghcr.io/${GITHUB_REPOSITORY,,}" >> "$GITHUB_OUTPUT"
      - uses: docker/build-push-action@v6
        with:
          context: .
          load: true                     # образ в локальный docker для скана
          push: false                    # пока не пушим
          tags: ${{ steps.img.outputs.name }}:${{ github.sha }}
          cache-from: type=registry,ref=${{ steps.img.outputs.name }}:buildcache
          cache-to: type=registry,ref=${{ steps.img.outputs.name }}:buildcache,mode=max
      - uses: aquasecurity/trivy-action@0.24.0
        with:
          image-ref: ${{ steps.img.outputs.name }}:${{ github.sha }}
          severity: CRITICAL
          exit-code: "1"                 # находка → джоб красный
          ignore-unfixed: true
      - run: docker push ${{ steps.img.outputs.name }}:${{ github.sha }}
EOF
git add . && git commit -m "ci: build + scan + push" && git push
```

Порядок: собрали → просканировали → запушили. Проверьте пакет в профиле GitHub (`Packages`): тег равен SHA.

### Шаг 4. Убедиться, что гейт настоящий

```bash
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  aquasec/trivy:latest image --severity CRITICAL --exit-code 1 python:3.8-slim
echo "код на старом образе: $?"        # ожидаем 1
```

Затем в workflow поставьте `exit-code: "0"` и запустите повторно: пайплайн станет зелёным даже с находками.
Это и есть «скан без гейта» — самая частая причина, по которой сканирование не помогает. Верните `"1"`.

### Шаг 5. Digest и (обзорно) подпись

```bash
docker buildx imagetools inspect "ghcr.io/$OWNER/app:$SHA" | grep -i digest
cosign sign --yes "ghcr.io/$OWNER/app@sha256:<digest>"
cosign verify --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity-regexp "github.com/$OWNER/app" "ghcr.io/$OWNER/app@sha256:<digest>"
```

Подпись ставится на digest и проверяется по ожидаемому workflow: «запускаем только подписанное».

---
## 5. Частые ошибки новичков

1. **`COPY . .` до установки зависимостей.** Кэш не работает: каждый коммит пересобирает всё.
2. **Кэш только локальный.** На self-hosted он есть, но пропадает при пересоздании VM и не помогает
   облачным раннерам — нужен `type=registry`.
3. **`mode=min` и надежда на полный кэш.** Промежуточные слои multi-stage не кэшируются, сборка «то
   быстрая, то нет».
4. **Скан после push.** Заблокированный образ уже в registry и доступен для деплоя.
5. **`exit-code: 0`.** Скан всегда успешен — гейта нет.
6. **`severity: HIGH` без `ignore-unfixed`.** Пайплайн красный на неисправимых CVE и стоит неделю.
7. **Заглавные буквы в имени образа.** `ghcr.io/User/App` — push падает; имя приводится к нижнему регистру.
8. **`GITHUB_TOKEN` без `packages: write`.** `denied: permission_denied` при push, при зелёных тестах.
9. **Тег `latest` как единственный.** Откат невозможен, digest не сохранён.

---

## 6. Сломай и почини

### Поломка 1: кэш не работает

```bash
cat > Dockerfile.bad <<'EOF'
FROM python:3.12-slim
WORKDIR /app
COPY . .                      # всё сразу — кэш обнуляется на каждом коммите
RUN pip install -r requirements.txt
CMD ["python", "-m", "app.main"]
EOF
time docker build -f Dockerfile.bad -t app:bad .
echo "# touch" >> app/main.py
time docker build -f Dockerfile.bad -t app:bad .
```

Второй раз время не падает: слой `COPY . .` изменился, значит `pip install` выполняется заново.

**Разбор.** Кэш инвалидируется по изменению входа инструкции, а `COPY . .` зависит от всего контекста —
любая правка кода сбрасывает установку зависимостей.

**Лечение.** Сначала зависимости, потом код:

```dockerfile
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app/ ./app/
```

Плюс `.dockerignore` и registry cache. Проверьте: правка `app/main.py` больше не пересобирает зависимости.

### Поломка 2: гейт Trivy не срабатывает

```bash
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  aquasec/trivy:latest image --severity CRITICAL --exit-code 0 python:3.8-slim
echo "код: $?"        # 0, хотя уязвимости есть
```

**Разбор.** `--exit-code 0` — сканер отчитывается, но никогда не падает. Вторая причина: `severity: HIGH`
при реальных `CRITICAL` — фильтр не пропускает находки в гейт.

**Лечение.** `exit-code: 1`, `severity: CRITICAL`, `ignore-unfixed: true` и скан **до** push. Проверьте на
старом образе, что джоб краснеет, и только потом возвращайтесь к своему.

---
## 7. Контрольные вопросы

<details><summary>1. Чем тег отличается от digest?</summary>

Тег — изменяемый указатель, digest — хеш содержимого. `app:1.4` завтра может означать другое, `app@sha256:...`
никогда, поэтому digest и есть доказательство «тот самый образ».
</details>

<details><summary>2. Почему образ тегируют по commit SHA?</summary>

SHA связывает артефакт с кодом: видно, из какого коммита собрано, и есть куда откатиться. `latest`
перезаписывается и откат делает невозможным.
</details>

<details><summary>3. Как работает кэш слоёв?</summary>

Слой переиспользуется, если не изменились инструкция и входные файлы. Поэтому `COPY` зависимостей и
`pip install` ставят до `COPY` кода.
</details>

<details><summary>4. Зачем registry cache и чем `mode=max` отличается от `min`?</summary>

Кэш в registry виден любому раннеру и переживает пересоздание VM. `max` кэширует все слои, включая
промежуточные multi-stage; `min` — только финальные.
</details>

<details><summary>5. Почему скан ставят до push?</summary>

Чтобы забракованный образ не попал в registry: оттуда его можно задеплоить, а удаление тега не отменит
уже скачанные копии.
</details>

<details><summary>6. Зачем `ignore-unfixed`?</summary>

Не падать на уязвимостях без исправленной версии, иначе гейт красный всегда и его отключат. Риск
принимается осознанно.
</details>

<details><summary>7. Какие права нужны для push в GHCR?</summary>

`packages: write` и `contents: read`; логин через `docker/login-action@v3` с `GITHUB_TOKEN`.
</details>

<details><summary>8. Почему имя образа пишут в нижнем регистре?</summary>

Registry требует нижний регистр, а `github.repository` может содержать заглавные: имя приводят через
`${GITHUB_REPOSITORY,,}`.
</details>

<details><summary>9. Что подписывает cosign и зачем?</summary>

Digest образа: подпись привязывает артефакт к workflow через OIDC, а деплой проверяет её и не запускает
неподписанное.
</details>

<details><summary>10. Сборка идёт 8 минут. С чего начать?</summary>

С локального `docker build` и просмотра `CACHED`: виноват `COPY . .` до установки зависимостей, отсутствие
`.dockerignore` или локальный кэш вместо registry.
</details>

---
## 8. Критерий готовности

- [ ] Образ тегируется по SHA, digest сверяется после деплоя.
- [ ] Кэш слоёв работает: вторая сборка заметно быстрее первой (цифры в `metrics.md`).
- [ ] Образ пушится в GHCR с `packages: write`, пакет виден в профиле.
- [ ] Trivy стоит **до** push и валит джоб при `CRITICAL`.
- [ ] Проверил оба состояния гейта: `exit-code: 1` (красный) и `0` (зелёный без гейта).
- [ ] Знаю, что подписывается digest, и могу назвать команды `cosign sign`/`verify`.
- [ ] `.dockerignore` есть, `COPY` зависимостей стоит раньше `COPY` кода.
- [ ] Секретов в `--build-arg` и в слоях образа нет.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.7. Деплой и откат](07-deploy-rollback.md).
