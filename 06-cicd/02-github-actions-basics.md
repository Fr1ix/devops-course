# 6.2. GitHub Actions: база

**9 часов · урок, после которого вы пишете рабочий workflow без подсказок и без копипасты из чужих репозиториев**

---

## 1. Зачем это

GitHub Actions уже есть в каждом репозитории на GitHub: ничего не надо ставить и оплачивать на учебных
объёмах. Поэтому он первый — за вечер вы получаете зелёный пайплайн, который реально запускает тесты на
каждый push. Плюс половина открытых репозиториев мира имеет `.github/workflows/*.yml`, и вы будете их
читать: «почему тут `needs`, откуда пустой секрет». После урока такой файл перестаёт быть магией.

---

## 2. Теоретический базис

### Анатомия workflow

`.github/workflows/ci.yml` — триггеры `on:`, граф `jobs:` (id, `runs-on`, `needs`, `steps` из `uses`/`run`).
Важен каталог, а не имя файла. Ключевое: **каждый job — новый чистый раннер**: файлы и пакеты между
джобами не переезжают, только через artifacts. Отсюда половина ошибок «собрал в build, а в deploy файла нет».

### Триггеры `on`

| Событие | Когда срабатывает | Зачем |
|---|---|---|
| `push` | коммит в указанные ветки | CI на `main` и feature-ветках |
| `pull_request` | открытие/обновление PR | проверка до мёржа |
| `workflow_dispatch` | кнопка Run workflow | ручной запуск, деплой по решению |
| `schedule` | cron | ночные сборки, скан |

`on: push` с фильтром `branches: [main]` — типичная причина «workflow не запускается»: вы пушите в
`feature/x`, а триггер ждёт только `main`.

### Джобы, `needs`, matrix

Без `needs` джобы идут **параллельно** — это ускорение, а не ошибка. `needs` строит граф: упавший `test`
не даёт запуститься `build` (статус `skipped`), и это и есть гейт. Matrix запускает job N раз по
комбинациям (`python: ["3.11","3.12"]` × `os`), стоимость умножается; `fail-fast: true` экономит минуты,
но скрывает, что сломалось только на одной версии.

### Cache vs artifacts

| | `actions/cache` | `actions/upload-artifact` |
|---|---|---|
| Смысл | ускорить: зависимости, слои | сохранить результат: отчёты, бинарники |
| Живёт | до истечения ключа | 90 дней по умолчанию |
| Кто читает | следующие запуски | джобы того же запуска и люди |

Кэш — оптимизация: он может не найтись, и пайплайн обязан работать без него. Артефакт — результат: если
его нет, дальше идти некуда.

### Secrets и environments

Секреты лежат в `Settings → Secrets and variables → Actions`, доступны как `${{ secrets.NAME }}` и
маскируются в логах — но не спасают от `| base64`. `environment:` добавляет правила (ревьюер, ожидание,
ограничение веток): джоб не начнётся без Approve — это continuous delivery из 6.1 в исполнении.

---
## 3. Команды и синтаксис

| Ключ | Что делает | Когда использовать |
|---|---|---|
| `on:` | триггеры | всегда; фильтры веток и путей |
| `jobs.<id>.runs-on` | раннер | `ubuntu-latest`, позже `[self-hosted, linux]` |
| `steps[].uses` | готовое действие `owner/repo@vN` | checkout, setup, cache, upload |
| `steps[].run` | shell-команда | сборка, тесты, свои скрипты |
| `steps[].with` | входные параметры действия | `python-version`, `path`, `key` |
| `needs:` | зависимость джобов | порядок стадий, гейты |
| `strategy.matrix` | матрица комбинаций | версии языка/ОС |
| `if:` | условие запуска | «только на main», «только при провале» |
| `timeout-minutes` | лимит времени | защита от зависших джобов |
| `permissions:` | права `GITHUB_TOKEN` | всегда урезать до нужного |

Рабочий workflow с пояснением строк:

```yaml
name: ci
on:                                 # 1. триггеры
  push:
    branches: [main]                # 2. только main — фильтр по ветке
  pull_request:                     # 3. и любой PR
permissions:
  contents: read                    # 4. минимум прав: только чтение кода
jobs:
  lint:                             # 5. id джоба
    runs-on: ubuntu-latest          # 6. чистый облачный раннер
    steps:
      - uses: actions/checkout@v4   # 7. код внутри раннера (без него файлов нет)
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"    # 8. версия python
      - run: pip install pytest
      - run: pytest -q tests/       # 9. гейт: код ≠ 0 → джоб красный
  build:
    needs: lint                     # 10. build не начнётся без lint
    runs-on: ubuntu-latest
    steps:
      - run: mkdir -p out && echo "${GITHUB_SHA::7}" > out/sha.txt
      - uses: actions/upload-artifact@v4
        with:
          name: sha-meta            # 11. имя артефакта
          path: out/sha.txt         # 12. файл должен существовать
```
---

## 4. Лабораторная работа

Пишем и пушим с VM (Ubuntu Server 24.04); джобы идут на облачных раннерах GitHub. Перед лабой — снапшот
и репозиторий `app-delivery` из 6.1.

### Шаг 1. Первый workflow: lint и test

```bash
cd ~/lab/app-delivery && mkdir -p .github/workflows
cat > .github/workflows/ci.yml <<'EOF'
name: ci
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m py_compile app/main.py
  test:
    needs: lint
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install --user pytest && python -m pytest -q tests/
EOF
git add . && git commit -qm "ci: lint + test" && git push
```

Вкладка **Actions** должна показать запуск: `lint`, затем `test`. Пусто — workflow невалиден или лежит не
там (поломка 1).

### Шаг 2. Гейт: сломать тест

```bash
printf 'def test_break():\n    assert 0\n' > tests/test_break.py
git add -A && git commit -qm "test: on purpose" && git push
```

`lint` зелёный, `test` красный. Добавьте третий джоб с `needs: test` — он получит `skipped`: `needs` не
запускает дорогое, когда дешёвое упало. Почините: `git reset --hard HEAD~1 && git push --force-with-lease`.

### Шаг 3. Артефакт между джобами

```bash
cat > .github/workflows/artifact.yml <<'EOF'
name: artifact
on: [workflow_dispatch]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: mkdir -p out && echo "{\"sha\":\"${GITHUB_SHA::7}\"}" > out/meta.json
      - uses: actions/upload-artifact@v4
        with:
          name: image-meta
          path: out/meta.json
  report:
    needs: build
    runs-on: ubuntu-latest
    steps:
      - uses: actions/download-artifact@v4
        with:
          name: image-meta
      - run: cat image-meta/meta.json
EOF
git add . && git commit -qm "ci: artifact" && git push
```

Запустите вручную: в логе `report` файл уже есть. Диск между джобами не общий — файл переехал только
через артефакт.

### Шаг 4. Матрица и кэш

```bash
cat > .github/workflows/matrix.yml <<'EOF'
name: matrix
on: [workflow_dispatch]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python }}
          cache: pip
      - run: pip install pytest && python -V && pytest -q tests/
EOF
```

Два прогона: первый — cache miss, второй — `Cache restored`. Запишите оба времени в `metrics.md`: в 6.6
эти секунды станут «6 минут → 2 минуты». Добавьте вторую ОС — комбинаций станет вдвое больше.

### Шаг 5. Секрет и environment

В GitHub: `Settings → Environments → production` → Required reviewers: ваш логин; затем
`Settings → Secrets and variables → Actions → New secret` с именем `MY_SECRET`.

```bash
cat > .github/workflows/manual.yml <<'EOF'
name: manual
on: [workflow_dispatch]
permissions:
  contents: read
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: production
    steps:
      - run: |
          if [ -z "${MY_SECRET}" ]; then echo "секрет не задан"; exit 1; fi
          echo "секрет задан, длина ${#MY_SECRET}"
        env:
          MY_SECRET: ${{ secrets.MY_SECRET }}
EOF
```

Джоб ждёт подтверждения, в логе — длина, а не значение. Удалите секрет и проверьте обратный путь: джоб
падает с понятным сообщением, а не молча.

---
## 5. Частые ошибки новичков

1. **Workflow не в `.github/workflows/`.** Файл рядом с кодом — GitHub его не видит и молчит.
2. **`on: push` без `branches`.** В feature-ветке не запускается, потом «внезапно» срабатывает при мёрже.
3. **Расчёт на общий диск между джобами.** Собрали в `build`, в следующем джобе пусто: каждый джоб — новый
   раннер.
4. **`secrets` внутри `if:`.** Контекст `if` не видит секретов: условие всегда ложно. Проверять через
   `env` и bash.
5. **Секрет в `env` всего workflow.** Попадёт в каждый шаг, включая сторонние действия.
6. **Кэш вместо артефакта.** Кэш может испариться — деплой встанет. Результаты сборки — в artifact.
7. **`permissions` по умолчанию.** Токен получает лишние права; компромисс стоит дороже.
8. **Джоб без `timeout-minutes`.** Зависший тест съедает минуты и блокирует очередь.
9. **Логика в YAML вместо скрипта.** `run: |` на 40 строк не тестируется локально; выносите в `scripts/`.

---

## 6. Сломай и почини

### Поломка 1: workflow есть, но GitHub его не видит

```bash
mkdir -p workflows && cp .github/workflows/ci.yml workflows/ci.yml
git add workflows && git commit -qm "ci: wrong place" && git push
```

Вкладка **Actions** пуста: ни запуска, ни ошибки.

**Разбор.** GitHub читает только `.github/workflows/*.{yml,yaml}` в корне. Файл в другом месте для него не
существует. Вторая причина того же симптома — невалидный YAML: такой workflow молча игнорируется.

**Лечение.**

```bash
rm -rf workflows
python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))" && echo "yaml ок"
git commit -qam "ci: fix path" && git push
```

Если YAML валиден и путь верный — сверьте триггер с веткой, куда пушите.

### Поломка 2: секрет «пустой»

```yaml
    steps:
      - if: ${{ secrets.MY_SECRET != '' }}   # так не работает
        run: echo "секрет есть"
```

Джоб зелёный, но шаг не выполняется (или выполняется всегда) — и в логе нет причины.

**Разбор.** `secrets` нельзя использовать в `if`, `env` уровня workflow и `runs-on`: контекст `if`
вычисляется до подстановки секретов, сравнение даёт пустую строку. Классическая ловушка на собеседовании.

**Лечение.** Секрет — в `env` шага, проверка — в bash:

```yaml
    steps:
      - run: |
          if [ -z "${MY_SECRET}" ]; then echo "секрет не задан"; exit 1; fi
          echo "ок"
        env:
          MY_SECRET: ${{ secrets.MY_SECRET }}
```

Проверьте оба пути: без секрета — внятная ошибка, с секретом — «ок».

---

## 7. Контрольные вопросы

<details><summary>1. Где должен лежать файл workflow?</summary>

В `.github/workflows/` в корне репозитория, `.yml` или `.yaml`. В другом месте GitHub файл не увидит и
ошибки не покажет.
</details>

<details><summary>2. Чем job отличается от step?</summary>

Job — единица планирования на отдельном чистом раннере. Step — шаг внутри джоба: выполняется
последовательно, файлы между шагами одного джоба сохраняются.
</details>

<details><summary>3. Что делает `needs`?</summary>

Строит граф: джоб стартует после успеха указанных, а при провале зависимости получает `skipped`. Без
`needs` джобы идут параллельно.
</details>

<details><summary>4. Как передать файл из одного джоба в другой?</summary>

Только через artifacts: `upload-artifact`, затем `download-artifact`. Общего диска нет — каждый джоб
выполняется на новом раннере.
</details>

<details><summary>5. Чем `actions/cache` отличается от `upload-artifact`?</summary>

Кэш ускоряет и не гарантирован: при промахе пайплайн обязан работать без него. Артефакт — результат
сборки или отчёт, который передаётся дальше и хранится 90 дней.
</details>

<details><summary>6. Что делает `strategy.matrix`?</summary>

Запускает джоб по комбинациям значений; стоимость умножается на их число. `fail-fast: false` не отменяет
остальные при падении одной.
</details>

<details><summary>7. Почему секрет нельзя использовать в `if:`?</summary>

Контекст `if` вычисляется до подстановки секретов, поэтому значение пустое. Секрет передают в `env`
шага, а проверку пишут на bash.
</details>

<details><summary>8. Что даёт `environment: production`?</summary>

Обязательного ревьюера, ожидание Approve и ограничение по веткам: без подтверждения джоб не начнётся.
Это ручной гейт continuous delivery.
</details>

<details><summary>9. Зачем урезать `permissions`?</summary>

`GITHUB_TOKEN` по умолчанию имеет лишние права. `contents: read` плюс точечное добавление ограничивают
ущерб при компрометации workflow или стороннего действия.
</details>

<details><summary>10. Почему пайплайн зелёный, а сборки нет?</summary>

Шаг не проверяет результат: `run: |` без `set -e` или артефакт из несуществующего пути. Проверяйте код
возврата и наличие файла.
</details>

---
## 8. Критерий готовности

- [ ] Объясняю анатомию workflow: `on`, `jobs`, `runs-on`, `steps`, `uses`/`run`.
- [ ] Собрал `lint → test` с `needs` и показал, что упавший `test` блокирует зависимые джобы.
- [ ] Передал файл между джобами через `upload-artifact`/`download-artifact`.
- [ ] Запустил матрицу и объяснил рост стоимости при добавлении ОС.
- [ ] Включил кэш и сравнил время прогонов до и после (цифры в `metrics.md`).
- [ ] Настроил environment с обязательным ревьюером и увидел ожидание Approve.
- [ ] Секрет доступен только в нужном шаге, проверка через `env` и bash.
- [ ] `permissions` урезаны до `contents: read` плюс необходимый минимум.
- [ ] Воспроизвёл «workflow не виден» и «секрет пустой», починил оба.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.3. GitHub Actions: продвинутое](03-github-actions-advanced.md).
