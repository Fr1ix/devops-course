# 6.3. GitHub Actions: продвинутое

**9 часов · урок, после которого пайплайн не копипастят, а собирают из переиспользуемых частей**

---

## 1. Зачем это

На пятом почти одинаковом workflow вы начнёте править `checkout` в шести файлах и забудете в одном. Дальше
классика: в одном репозитории тесты ставят `pytest`, в другом — `pytest-cov`, и «зелёный» означает разное.
Reusable workflows и composite actions дают одну версию правды, которую нельзя забыть обновить.

Второй слой — безопасность. `permissions` и OIDC отвечают на вопрос «как пайплайн получает доступ к
внешней системе, не храня долгоживущий ключ». На собеседовании это звучит так: «статических ключей в CI
не было, деплой шёл по OIDC-токену с коротким TTL».

---
## 2. Теоретический базис

### Reusable workflow

Файл с `on: workflow_call` вызывается строкой `uses: ./.github/workflows/ci.yml`. Вызывающий передаёт
`inputs` (`string`, `boolean`, `number`) и `secrets`; `secrets: inherit` отдаёт все секреты сразу — удобно
и опасно. Ограничения: `uses:` статичен (имя из матрицы не вычислить), вложенность до 4, секреты
объявляются в `on.workflow_call.secrets`.

### Composite action

Локальное действие `.github/actions/<name>/action.yml`: шаги, вызываемые как один
`uses: ./.github/actions/setup-app`. Отличия от reusable: переиспользует шаги, а не джобы; работает в
текущем джобе (свой `runs-on` задать нельзя) и требует `checkout` до вызова, иначе `./` не найдётся.

### Dynamic matrix

Джоб `plan` пишет JSON в `outputs`, следующий читает его через `fromJSON` — так собирают только изменённые
сервисы:

Матрица задаётся как `matrix: ${{ fromJSON(needs.plan.outputs.matrix) }}` (JSON вида
`{"service": ["api","web"]}`), плюс `max-parallel`, чтобы не положить registry. Пустой массив — законный
результат: «нечего собирать» лучше, чем собирать всё.

### OIDC вместо статических ключей

Раннер просит у GitHub **короткоживущий JWT** с утверждениями (`sub` — репозиторий и ветка, `aud` — адресат,
`ref`, `event_name`), а облако проверяет подпись и политику доверия: ничего не хранится, токен живёт минуты.
Нужно ровно одно: `permissions: id-token: write` и аккуратный `sub` в доверии — `repo:org/app:ref:refs/heads/main`,
а не `repo:org/app:*`, иначе доступ получит любая ветка.

### Concurrency, dispatch, permissions

`concurrency` — группа, где не может быть двух одновременных запусков (`cancel-in-progress` отменяет
предыдущий). `workflow_dispatch` с `inputs` — ручной запуск с параметрами. `permissions` — права
`GITHUB_TOKEN`, которых по умолчанию больше, чем нужно.

---
## 3. Команды и синтаксис

| Ключ | Что делает | Когда использовать |
|---|---|---|
| `on.workflow_call` | объявляет workflow переиспользуемым | общий CI для нескольких репозиториев |
| `jobs.<id>.uses` | вызывает reusable workflow | вместо копипасты джобов |
| `on.workflow_call.inputs` | типизированные входы | версия python, флаг деплоя |
| `secrets: inherit` | передать все секреты | только для доверенных workflow |
| `strategy.matrix: ${{ fromJSON(...) }}` | матрица из JSON | сборка только изменённых сервисов |
| `max-parallel` | предел одновременных джобов | не перегрузить раннер/registry |
| `concurrency` | группа и отмена | деплой не должен идти дважды |
| `workflow_dispatch.inputs` | параметры ручного запуска | выбор среды, тега |
| `permissions.id-token: write` | выдать OIDC-токен | доступ к облаку без ключей |
| `runs-on: [self-hosted, linux]` | выбор раннера по меткам | своя VM (урок 6.4) |

Reusable workflow и его вызов:

```yaml
# .github/workflows/reusable-ci.yml
on:
  workflow_call:                          # 1. делает workflow вызываемым
    inputs:
      python-version:
        type: string
        default: "3.12"                   # 2. значение по умолчанию
    secrets:
      REGISTRY_TOKEN:
        required: false                   # 3. секрет объявлен явно
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ inputs.python-version }}   # 4. вход подставляется
      - run: pytest -q tests/
```

```yaml
# .github/workflows/ci.yml
on: [push]
jobs:
  ci:
    uses: ./.github/workflows/reusable-ci.yml   # 5. путь от корня репозитория
    with:
      python-version: "3.11"                    # 6. переопределяем вход
    secrets: inherit                            # 7. передаём секреты (осторожно)
```

---

## 4. Лабораторная работа

Всё на VM, репозиторий `app-delivery` из 6.2. Джобы пока на облачных раннерах.

### Шаг 1. Вынести CI в reusable workflow

```bash
cd ~/lab/app-delivery
cat > .github/workflows/reusable-ci.yml <<'EOF'
name: reusable-ci
on:
  workflow_call:                     # делает файл вызываемым
    inputs:
      python-version:
        type: string
        default: "3.12"
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ inputs.python-version }}
      - run: pip install --user pytest && python -m pytest -q tests/
EOF
cat > .github/workflows/ci.yml <<'EOF'
name: ci
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
jobs:
  ci:
    uses: ./.github/workflows/reusable-ci.yml
    with:
      python-version: "3.12"
EOF
git add . && git commit -qm "ci: reusable workflow" && git push
```

В UI джоб называется ci / test.

### Шаг 2. Composite action для окружения

```bash
mkdir -p .github/actions/setup-app
cat > .github/actions/setup-app/action.yml <<'EOF'
name: setup-app
description: python + зависимости с кэшем
inputs:
  python-version:
    default: "3.12"
runs:
  using: composite
  steps:
    - uses: actions/setup-python@v5
      with:
        python-version: ${{ inputs.python-version }}
        cache: pip
    - run: pip install -r requirements-dev.txt
      shell: bash
EOF
cat > .github/workflows/quick.yml <<'EOF'
name: quick
on: [workflow_dispatch]
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4        # без checkout локальный action не найдётся
      - uses: ./.github/actions/setup-app
      - run: pytest -q tests/
EOF
git add . && git commit -qm "ci: composite action" && git push
```

Четыре строки подготовки свернулись в одну и обновляются в одном месте.

### Шаг 3. Dynamic matrix

```bash
cat > .github/workflows/changed.yml <<'EOF'
name: changed
on: [workflow_dispatch]
jobs:
  plan:
    runs-on: ubuntu-latest
    outputs:
      matrix: ${{ steps.set.outputs.matrix }}
    steps:
      - id: set
        run: echo 'matrix={"service":["api","web"]}' >> "$GITHUB_OUTPUT"
  build:
    needs: plan
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      max-parallel: 2
      matrix: ${{ fromJSON(needs.plan.outputs.matrix) }}
    steps:
      - run: echo "собираю ${{ matrix.service }}"
EOF
```

Запустите: два джоба `build`, не больше двух одновременно. Замените JSON на `{"service":[]}` — `build`
не запустится, и это правильное поведение.

### Шаг 4. Concurrency и ручной запуск

```bash
cat > .github/workflows/deploy.yml <<'EOF'
name: deploy
on:
  workflow_dispatch:
    inputs:
      environment:
        type: choice
        options: [staging, production]
        default: staging
concurrency:
  group: deploy-${{ inputs.environment }}                    # одна группа на среду
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}  # на main не отменяем
permissions:
  contents: read
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: ${{ inputs.environment }}                   # approval для production
    steps:
      - run: echo "деплой в ${{ inputs.environment }}"
EOF
```

Запустите два раза подряд в `production`: второй встанет в очередь, а не пойдёт параллельно.

### Шаг 5. OIDC-токен: посмотреть, что внутри

```bash
cat > .github/workflows/oidc.yml <<'EOF'
name: oidc
on: [workflow_dispatch]
permissions:
  id-token: write        # без этого токена не будет
  contents: read
jobs:
  claims:
    runs-on: ubuntu-latest
    steps:
      - run: |
          TOKEN=$(curl -sS -H "Authorization: bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
            "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=github" \
            | python3 -c "import sys,json;print(json.load(sys.stdin)['value'])")
          echo "$TOKEN" | cut -d. -f2 | base64 -d 2>/dev/null | python3 -m json.tool
EOF
git add . && git commit -qm "ci: concurrency + oidc" && git push
```

В выводе — `sub`, `aud`, `ref`, `event_name`: то, что облако сверяет в политике доверия. Без
`id-token: write` шаг упадёт: переменных `ACTIONS_ID_TOKEN_REQUEST_*` не будет.

---
## 5. Частые ошибки новичков

1. **Вызов reusable без `on: workflow_call`.** GitHub отвечает «workflow not found»: одного `uses` мало,
   вызываемый файл обязан объявить `workflow_call`.
2. **Динамический `uses:`.** `uses: ./.github/workflows/${{ matrix.svc }}.yml` не работает: путь статичен.
3. **`secrets: inherit` во все вызовы.** Любой вызванный workflow получает всё, включая секреты деплоя.
4. **Composite action без `checkout`.** `uses: ./.github/actions/x` падает, если код не выгружен.
5. **`concurrency` без `cancel-in-progress`.** Запуски копятся в очереди, деплой ждёт вчерашний прогон.
6. **`cancel-in-progress: true` на `main`.** Отменяет собственный прод-деплой при следующем мёрже.
7. **`id-token: write` без ограничения `sub`.** Облако доверяет любой ветке, включая PR из форка.
8. **`permissions: write-all`.** Токен может пушить и в код, и в packages — компромисс дороже.
9. **Пустая матрица считается сбоем.** `{"service":[]}` — это ноль джобов; `if` «на всякий случай»
   скроет реальную проблему.

---
## 6. Сломай и почини

### Поломка 1: «workflow not found» при вызове reusable

```bash
cp .github/workflows/reusable-ci.yml .github/workflows/lib-ci.yml
sed -i 's|uses: ./.github/workflows/reusable-ci.yml|uses: ./.github/workflows/lib-ci.yml|' .github/workflows/ci.yml
git add . && git commit -qm "ci: break reusable" && git push
```

Запуск падает мгновенно: workflow по указанному пути не найден.

**Разбор.** У `lib-ci.yml` нет `on: workflow_call` — он всё ещё триггерится по `push`. Вызывать можно
только workflow, объявивший `workflow_call`; вторая причина того же сообщения — путь `uses` не от корня.

**Лечение.**

```bash
git revert --no-edit HEAD && git push
head -5 .github/workflows/reusable-ci.yml      # on: workflow_call
grep -n "uses:" .github/workflows/ci.yml       # путь от корня
```

### Поломка 2: деплой отменился сам собой

Поставьте в `deploy.yml` `cancel-in-progress: true`, запустите деплой, а через минуту сделайте мёрж в
`main`, который тоже его триггерит.

**Разбор.** «Новый запуск убивает предыдущий» на `main` убивает уже начавшийся выкат — получается
полузадеплоенная версия. Отменять надо устаревшие ветки, а прод ставить в очередь.

**Лечение.**

```yaml
concurrency:
  group: deploy-${{ inputs.environment }}
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}
```

Проверьте: два запуска на `main` идут последовательно, на feature-ветке второй отменяет первый.

---
## 7. Контрольные вопросы

<details><summary>1. Зачем нужен `workflow_call`?</summary>

Он превращает файл в переиспользуемый workflow, вызываемый через `jobs.<id>.uses`: один источник правды
вместо копипасты по репозиториям.
</details>

<details><summary>2. Чем reusable workflow отличается от composite action?</summary>

Reusable переиспользует целые джобы и задаёт свой `runs-on`; composite — набор шагов внутри текущего
джоба. Для «поставить окружение» достаточно composite.
</details>

<details><summary>3. Можно ли вычислить имя reusable workflow из матрицы?</summary>

Нет, `uses:` должен быть статической строкой. Динамику делают через `if` на несколько шагов или через
джоб-генератор матрицы.
</details>

<details><summary>4. Как передать секреты в reusable workflow?</summary>

Объявить в `on.workflow_call.secrets` и передать вызывающему либо `secrets: inherit`. Второе удобно и
опасно: вызванный workflow получает всё сразу.
</details>

<details><summary>5. Как сделать матрицу по изменённым сервисам?</summary>

Джоб `plan` пишет JSON в `outputs`, следующий читает `fromJSON(needs.plan.outputs.matrix)`. Пустой массив
означает «собирать нечего».
</details>

<details><summary>6. Что такое OIDC и почему это лучше статического ключа?</summary>

Раннер получает короткоживущий JWT с утверждениями о репозитории, ветке и событии, а облако проверяет
подпись и политику доверия. Ключ не хранится, токен живёт минуты.
</details>

<details><summary>7. Какие права нужны для OIDC?</summary>

`permissions: id-token: write` плюс минимум на чтение кода. Без `id-token` переменные
`ACTIONS_ID_TOKEN_REQUEST_*` не появятся и шаг упадёт.
</details>

<details><summary>8. Что делает `concurrency` и где ловушка?</summary>

В одной группе одновременно идёт только один запуск, остальные ждут или отменяются (`cancel-in-progress`).
Ловушка — отмена прод-деплоя на `main`.
</details>

<details><summary>9. Зачем `workflow_dispatch.inputs`?</summary>

Ручной запуск с параметрами: среда, тег, версия. Типы `choice`, `boolean`, `string` валидируются до
запуска, а не внутри скрипта.
</details>

<details><summary>10. Как ограничить доверие облака по OIDC?</summary>

Сузить `sub` до конкретной ветки (`repo:org/app:ref:refs/heads/main`) и `aud` до нужного сервиса:
`repo:org/app:*` доверяет любой ветке, включая PR.
</details>

---
## 8. Критерий готовности

- [ ] Вынес CI в workflow с `on: workflow_call` и вызвал его из вызывающего файла.
- [ ] Объясняю разницу reusable workflow и composite action и когда что брать.
- [ ] Сделал composite action и использую его в двух местах.
- [ ] Собрал dynamic matrix через `fromJSON` и проверил пустой массив.
- [ ] Настроил `concurrency` так, что прод не отменяется, а feature-ветка отменяется.
- [ ] Запустил `workflow_dispatch` с `inputs` и увидел валидацию выбора среды.
- [ ] Получил OIDC-токен, разобрал claims (`sub`, `aud`) и проверил отказ без `id-token: write`.
- [ ] `permissions` урезаны в каждом workflow, лишних прав нет.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.4. Self-hosted runner на VM](04-self-hosted-runner.md).
