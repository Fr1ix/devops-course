# 6.9. Секреты и OIDC

**5 часов · урок про самую дорогую ошибку в CI/CD: токен, который увидели не те**

---

## 1. Зачем это

Утечка секрета в CI — единственный класс ошибок, который не чинится откатом: токен уже скопирован, и
«мы удалили коммит» не помогает — публичные секреты выгребают боты за минуты.

Здесь три темы, которые спрашивают вместе: **где хранить** секреты, **как не светить** их в логах и
**как не хранить вообще** — через OIDC с короткоживущим токеном.

---

## 2. Теоретический базис

### Где хранить

| Место | Годится | Почему |
|---|---|---|
| `secrets` CI | да | шифрование, маскировка, аудит |
| Vault / секрет-менеджер | да, для многих сред | ротация, версии, роли (М11) |
| `.env` в репозитории | нет | это публикация, а не хранение |
| `ARG`/`ENV` в `Dockerfile` | нет | `docker history` покажет любому |

Уровни в GitHub: repository → environment → organization. Environment-секреты выдаются только джобам с
`environment:` — способ не давать прод-секрет всем подряд. В GitLab аналог — `protected`-переменные.

### Маскировка — не защита

CI маскирует точное значение. Не спасёт от `echo "$SECRET" | base64`, `curl -v` с токеном в URL, `set -x`,
`--build-arg` (токен остаётся в слое) и выгрузки `.env` артефактом. Правило: секрет не проходит через
stdout/stderr ни в каком виде — читается из файла или окружения и передаётся через `--password-stdin`.

### OIDC: не хранить, а получать

Вместо статического ключа пайплайн просит у CI короткоживущий JWT и меняет его у облака на временные
credentials. Утверждения: `sub` (репозиторий + ветка/среда), `aud` (кому), `ref`, `event_name`. Облако
проверяет подпись и политику доверия: «токены от `repo:org/app:ref:refs/heads/main` — да, остальные нет».

Нужно ровно `permissions: id-token: write`. Приватный ключ не хранится, токен живёт минуты, а утечь ему
некуда: после истечения он бесполезен. Главная ошибка — широкий `sub`: `repo:org/app:*` доверяет любой
ветке, включая PR из форка.

### Ротация

У секрета должен быть владелец и срок (например, 90 дней) плюс немедленная ротация при утечке и уходе
человека. Порядок при инциденте всегда один: **сначала ротация**, потом удаление из логов и истории, потом
разбор. Удаление без ротации — смена замка после того, как ключ скопировали.

### Минимальные `permissions`

`GITHUB_TOKEN` по умолчанию имеет больше прав, чем нужно джобу. Начинаем с `contents: read` и добавляем по
одному праву, пока пайплайн не заработает; `write-all` гарантирует, что компрометация workflow даст доступ
ко всему.

---
## 3. Команды и синтаксис

| Команда/ключ | Что делает | Когда использовать |
|---|---|---|
| `permissions: contents: read` | минимум прав токену | всегда, первым делом |
| `permissions: packages: write` | пуш в registry | только в джобе сборки |
| `permissions: id-token: write` | выдать OIDC-токен | доступ к облаку |
| `environment: production` | ограничить выдачу секретов | прод-джобы |
| `${{ secrets.NAME }}` | подстановка секрета | только в `env`/`with`, не в `if` |
| `echo "::add-mask::$VAL"` | замаскировать значение в логе | динамические секреты |
| `--password-stdin` | передать пароль без аргументов | `docker login`, CLI |
| `gitleaks detect` | поиск секретов в истории | аудит и pre-commit (М3) |
| `gh secret set NAME` | создать секрет из CLI | автоматизация |
| `cosign sign`/`verify` | подпись артефакта (см. 6.6) | цепочка поставки |

Джоб с минимальными правами и OIDC:

```yaml
permissions:
  contents: read            # 1. по умолчанию — только чтение кода
  id-token: write           # 2. разрешаем получить OIDC-токен
jobs:
  deploy:
    runs-on: [self-hosted, linux, deploy]
    environment: production # 3. секреты среды только для этого джоба
    steps:
      - uses: actions/checkout@v4
      - id: token
        run: |
          TOKEN=$(curl -sS -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
            "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=my-cloud" \
            | python3 -c "import sys,json;print(json.load(sys.stdin)['value'])")
          echo "::add-mask::$TOKEN"                  # 4. на случай печати в лог
          echo "token=$TOKEN" >> "$GITHUB_OUTPUT"    # 5. передаём шагам, но не печатаем
      - run: ./deploy/exchange-token.sh "${{ steps.token.outputs.token }}"   # 6. обмен у облака
```

---

## 4. Лабораторная работа

На VM, репозиторий `app-delivery`. Все секреты в лабе **фейковые**: тренируемся на строках вида
`fake-token-do-not-use`, а не на реальных ключах.

### Шаг 1. Аудит на секреты

```bash
cd ~/lab/app-delivery
printf 'API_TOKEN=fake-token-do-not-use\n' > .env.example
git add .env.example && git commit -qm "chore: env example"
docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:latest detect --source /repo --no-banner
```

gitleaks находит «пример» секрета: даже `.env.example` с настоящим значением попадает в отчёт. Примеры
пишутся с плейсхолдерами.

### Шаг 2. Секрет, маскировка и ротация

```bash
gh secret set MY_SECRET --body "fake-super-secret-123"
cat > .github/workflows/secret-demo.yml <<'EOF'
name: secret-demo
on: [workflow_dispatch]
permissions:
  contents: read
jobs:
  demo:
    runs-on: ubuntu-latest
    steps:
      - run: echo "обычный вывод: $MY_SECRET"
        env:
          MY_SECRET: ${{ secrets.MY_SECRET }}
      - run: echo -n "$MY_SECRET" | base64
        env:
          MY_SECRET: ${{ secrets.MY_SECRET }}
EOF
git add . && git commit -m "ci: secret demo" && git push
```

Первый шаг в логе покажет `***`, второй — base64-строку целиком. Это главный вывод урока.

Ротация в правильном порядке:

```bash
gh secret set MY_SECRET --body "fake-rotated-secret-456"   # 1. новый
gh workflow run secret-demo.yml && sleep 20 && gh run list --limit 1   # 2. проверили
echo "старый fake-super-secret-123 отозван" >> docs/rotation.md        # 3. отозвали
```

### Шаг 3. Минимальные права как гейт

```bash
cat > .github/workflows/perm-demo.yml <<'EOF'
name: perm-demo
on: [workflow_dispatch]
permissions:
  contents: read
jobs:
  push:
    runs-on: ubuntu-latest
    steps:
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - run: |
          docker pull busybox
          docker tag busybox "ghcr.io/${GITHUB_REPOSITORY,,}:test"
          docker push "ghcr.io/${GITHUB_REPOSITORY,,}:test"
EOF
git add . && git commit -m "ci: perm gate" && git push
```

Джоб упадёт с `denied: permission_denied`. Добавьте `packages: write` — заработает. Так вы проверили, что
урезанные права действительно ограничивают.

### Шаг 4. OIDC: claims и политика доверия

```bash
cat > .github/workflows/oidc-claims.yml <<'EOF'
name: oidc-claims
on: [workflow_dispatch]
permissions:
  contents: read
  id-token: write
jobs:
  claims:
    runs-on: ubuntu-latest
    steps:
      - run: |
          TOKEN=$(curl -sS -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
            "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=my-cloud" \
            | python3 -c "import sys,json;print(json.load(sys.stdin)['value'])")
          echo "$TOKEN" | cut -d. -f2 | base64 -d 2>/dev/null | python3 -m json.tool
EOF
git add . && git commit -m "ci: oidc claims" && git push
```

В выводе найдите `sub` и `aud` — именно их ограничивают в политике доверия: `sub` до
`repo:org/app:ref:refs/heads/main`, `aud` до конкретного сервиса. Уберите `id-token: write` и повторите:
шаг упадёт, потому что переменные `ACTIONS_ID_TOKEN_REQUEST_*` не появятся.

### Шаг 5. Утечка в лог и лечение

```bash
cat > .github/workflows/leak.yml <<'EOF'
name: leak
on: [workflow_dispatch]
permissions:
  contents: read
jobs:
  bad:
    runs-on: ubuntu-latest
    steps:
      - run: |
          set -x
          echo "подключаюсь с $MY_SECRET"
        env:
          MY_SECRET: ${{ secrets.MY_SECRET }}
EOF
```

`set -x` печатает команду с подставленным значением. Лечение: `set +x` до работы с секретом, передача через
файл или `stdin` вместо аргумента, `echo "::add-mask::$VAL"` для динамических значений. Если секрет уже
утёк — порядок из §2: ротация, затем чистка логов и истории.

---
## 5. Частые ошибки новичков

1. **Секрет в `.env`, закоммиченном «для примера».** Это публикация; примеры — с плейсхолдерами.
2. **`--build-arg TOKEN`.** Значение остаётся в слое образа навсегда, `docker history` его покажет.
3. **`set -x` в шагах с секретами.** Трассировка печатает подставленные значения.
4. **Секрет в URL (`https://user:pass@host`).** Попадает в логи прокси, Nginx и историю shell.
5. **Секрет в `if:`.** Контекст `if` не видит секретов: проверка всегда ложна (см. 6.2).
6. **Один секрет на все среды.** Прод-токен доступен staging-джобам и PR-пайплайнам.
7. **`permissions: write-all`.** Компрометация workflow даёт доступ ко всему репозиторию.
8. **Широкий `sub` в OIDC-доверии.** `repo:org/app:*` доверяет любой ветке, включая форки.
9. **Маскировка вместо запрета.** `base64`/`jq`/`curl -v` обходят маску.

---

## 6. Сломай и почини

### Поломка 1: секрет в логе CI

```bash
cat > .github/workflows/leak2.yml <<'EOF'
name: leak2
on: [workflow_dispatch]
jobs:
  bad:
    runs-on: ubuntu-latest
    steps:
      - run: |
          set -x
          curl -sS -H "Authorization: Bearer $TOKEN" https://httpbin.org/bearer -o /dev/null
        env:
          TOKEN: ${{ secrets.MY_SECRET }}
```

В логе — `+ curl ... -H "Authorization: Bearer fake-...-123"`.

**Разбор.** `set -x` печатает команду после подстановки переменных, и маска может не узнать значение в
склеенном виде. Секрет уже в логе, доступном всем, у кого есть права на репозиторий.

**Лечение.** Немедленно ротация (старый секрет считаем скомпрометированным), затем удаление лога, затем
правка: `set +x` до работы с токеном, передача через файл, `::add-mask::`.

```bash
gh secret set MY_SECRET --body "fake-rotated-secret-789"
gh run delete <run-id> 2>/dev/null || echo "лог удаляется в UI"
```

### Поломка 2: OIDC-шаг падает с пустой переменной

```yaml
permissions:
  contents: read          # id-token: write забыли
jobs:
  claims:
    runs-on: ubuntu-latest
    steps:
      - run: echo "${ACTIONS_ID_TOKEN_REQUEST_URL:?нет URL}"
```

Джоб падает на пустой переменной, хотя «права вроде есть».

**Разбор.** Переменные `ACTIONS_ID_TOKEN_REQUEST_*` появляются только при `permissions: id-token: write`.
Без него шаг не получает ни URL, ни токен — и сообщение об ошибке говорит о переменной, а не о правах.

**Лечение.** Добавить `id-token: write` и ограничить доверие по `sub`:

```yaml
permissions:
  contents: read
  id-token: write
```

Проверка: claims содержат ожидаемый `sub` (`repo:org/app:ref:refs/heads/main`), а не `repo:org/app:*`.

---

## 7. Контрольные вопросы

<details><summary>1. Где нельзя хранить секреты?</summary>

В репозитории (`.env`, конфиги), в `Dockerfile` (`ARG`/`ENV`), в compose-файле и в логах: всё это попадает
в git или образ и остаётся навсегда.
</details>

<details><summary>2. Что даёт `environment:` для секретов?</summary>

Секреты среды выдаются только джобам с этой средой, плюс можно требовать approval. Прод-секрет перестаёт
быть доступен всем джобам репозитория.
</details>

<details><summary>3. Почему маскировка не гарантирует защиту?</summary>

Она ищет точное значение: `base64`, `curl -v`, `set -x` и разбиение строки дают форму, которую маска не
узнаёт.
</details>

<details><summary>4. Что такое OIDC и что он заменяет?</summary>

Обмен короткоживущего JWT от CI на временные credentials облака. Заменяет статические ключи: ничего не
хранится, токен живёт минуты и привязан к репозиторию.
</details>

<details><summary>5. Какие права нужны для OIDC?</summary>

`permissions: id-token: write`. Без него переменные `ACTIONS_ID_TOKEN_REQUEST_*` не появляются и шаг
падает.
</details>

<details><summary>6. Какие claims ограничивают в политике доверия?</summary>

`sub` (репозиторий, ветка, среда) и `aud` (сервис). Широкий `sub` вида `repo:org/app:*` доверяет любой
ветке.
</details>

<details><summary>7. Каков порядок действий при утечке?</summary>

Сначала ротация, затем удаление из логов и истории, затем разбор. Удаление без ротации бесполезно.
</details>

<details><summary>8. Почему `--build-arg` — плохой способ передать секрет?</summary>

Значение фиксируется в слое и видно в `docker history` любому, у кого есть образ. Секрет передают при
запуске.
</details>

<details><summary>9. Зачем урезать `permissions`?</summary>

`GITHUB_TOKEN` по умолчанию имеет лишние права; `contents: read` плюс точечные добавления ограничивают
ущерб при компрометации workflow.
</details>

<details><summary>10. Как передать пароль в CLI безопасно?</summary>

Через `stdin` (`--password-stdin`), файл с правами `600` или переменную окружения. Никогда аргументом: он
виден в `ps` и логах.
</details>

---
## 8. Критерий готовности

- [ ] Секреты только в CI-хранилище; в репозитории и образе их нет.
- [ ] Прогнал `gitleaks` по истории и понимаю, что он ищет.
- [ ] Показал разницу: `echo` маскируется, `base64` — нет.
- [ ] Урезал `permissions` до `contents: read` и добавил только нужное; проверил гейтом.
- [ ] Получил OIDC-токен, разобрал `sub`/`aud` и сформулировал узкую политику доверия.
- [ ] Секрет среды выдаётся только джобу с `environment:`.
- [ ] Провёл ротацию в правильном порядке: новый → проверка → отзыв старого.
- [ ] Убрал утечку через `set -x` и знаю порядок действий, если она уже случилась.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** модуль закрыт. Гейт — [checklist.md](checklist.md), артефакт — [project.md](project.md).
