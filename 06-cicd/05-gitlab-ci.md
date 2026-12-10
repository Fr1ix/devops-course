# 6.5. GitLab CI

**9 часов · второй инструмент: после GitHub Actions он учится за неделю — если не искать сходства там, где их нет**

---

## 1. Зачем это

В российских компаниях self-hosted GitLab встречается чаще, чем GitHub: его ставят внутрь периметра, и
CI/CD живёт рядом с кодом. В вакансиях «GitLab CI» и «GitHub Actions» идут как равнозначные, а требование
«один CI/CD» на практике означает «уметь перенести пайплайн».

Перенос — и есть проверка понимания: в `.gitlab-ci.yml` нет `jobs:` и `runs-on`, зато есть `stages`,
`script`, `rules` и `tags`. Кто понял модель «граф стадий + джобы + артефакты», переносит пайплайн за вечер.

---

## 2. Теоретический базис

### Структура файла

`.gitlab-ci.yml` лежит в корне. Верхний уровень — `stages` (порядок) и **джобы прямо в корне**, без обёртки
`jobs:`. Ключи с точкой (`.test-base`) — шаблоны, а не джобы.

```yaml
stages: [lint, test, build]      # порядок; джобы внутри стадии идут параллельно
lint:
  stage: lint                    # к какой стадии относится
  script: [ruff check .]         # что выполнять
```

Джоб без `stage` попадает в `test`. Если стадии нет в `stages`, джоб молча не запустится.

### `rules` и `needs`

`rules` заменяет устаревшие `only/except`: список правил, первое совпавшее решает судьбу джоба.

```yaml
rules:
  - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'   # в MR
  - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'        # в main
```

`needs` превращает линейные стадии в граф: джоб стартует, как только готовы зависимости, не дожидаясь
стадии целиком. Ссылка на несуществующий джоб — ошибка конфига.

### `include` и `extends`

`include` подключает файлы (локальные, из другого проекта, шаблоны), `extends` наследует джоб по имени:
вместе это «библиотека пайплайнов» вместо копипасты.

### Artifacts, cache и отчёты

| | `artifacts` | `cache` |
|---|---|---|
| Смысл | результат: передать дальше, показать | ускорить: зависимости между запусками |
| Живёт | до `expire_in` | до очистки, ключ по `key:` |
| Где видно | страница джоба, MR | не видно, только скорость |

`artifacts:reports:junit` — особый случай: GitLab парсит XML и показывает тесты в MR, не нужно читать лог.

### Переменные: masked и protected

Переменные задаются в `Settings → CI/CD → Variables`: `masked` скрывает значение в логах, `protected`
отдаёт его только пайплайнам на защищённых ветках и тегах. Секрет деплоя обязан быть protected, иначе его
получит джоб из MR. Файл в репозитории всегда слабее настроек проекта.

### Runner и environments

Раннер регистрируется токеном проекта и получает `tags`; джоб выбирает его через `tags: [vm]`. Executor
`docker` запускает джоб в контейнере, `shell` — прямо на хосте (быстрее и опаснее). `environment: name:
staging` + `when: manual` даёт кнопку деплоя и историю выкатов в Deployments.

---
## 3. Команды и синтаксис

| Ключ/команда | Что делает | Когда использовать |
|---|---|---|
| `stages:` | порядок стадий | всегда, первым делом |
| `script:` | команды джоба | обязательный ключ джоба |
| `rules:if` | условие запуска | MR, main, теги, изменения |
| `needs:` | DAG-зависимость | ускорение, гейты |
| `include:local` | подключить файл | разбить пайплайн на части |
| `extends:` | наследование джоба | общие `image` и `before_script` |
| `artifacts:paths` | сохранить файлы | передача между джобами |
| `artifacts:reports:junit` | отчёт тестов | тесты в MR |
| `cache:key:files` | кэш по lock-файлу | зависимости |
| `variables:` | переменные джоба | параметры сборки |
| `tags: [vm]` | выбор раннера | self-hosted runner |
| `environment:` / `when: manual` | среда и кнопка | деплой staging/prod |
| `interruptible: true` | отменять устаревшие пайплайны | экономия и скорость |

Рабочий пайплайн с пояснениями:

```yaml
stages: [lint, test, build]          # 1. порядок стадий
default:
  image: python:3.12-slim            # 2. образ для всех джобов
  interruptible: true                # 3. новый push отменяет старый пайплайн

lint:
  stage: lint                        # 4. стадия из списка выше
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'   # 5. в MR
    - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'        # 6. и в main
  script:
    - pip install ruff && ruff check .   # 7. код ≠ 0 → джоб красный

test:
  stage: test
  needs: [lint]                      # 8. не ждём всю стадию lint
  script: [pip install -r requirements-dev.txt, pytest -q --junitxml=report.xml]
  artifacts:
    when: always                     # 9. отчёт нужен даже при падении
    reports:
      junit: report.xml              # 10. тесты появятся в MR

build:
  stage: build
  needs: [test]
  script:
    - docker build -t "$CI_REGISTRY_IMAGE:$CI_COMMIT_SHORT_SHA" .   # 11. тег по SHA
```

---

## 4. Лабораторная работа

На VM (Ubuntu Server 24.04). Проект — на gitlab.com, раннер — на вашей VM: облачный тоже не достучится до
неё, приём тот же, что в 6.4. Перед лабой — снапшот.

### Шаг 1. Раннер на VM

```bash
curl -fsSL "https://packages.gitlab.com/install/repositories/runner/gitlab-runner/script.deb.sh" | sudo bash
sudo apt-get install -y gitlab-runner
sudo gitlab-runner register \
  --url https://gitlab.com --token "$RUNNER_TOKEN" \
  --executor docker --docker-image docker:27-cli \
  --docker-volumes /var/run/docker.sock:/var/run/docker.sock \
  --tag-list vm,deploy --description vm-runner
sudo gitlab-runner list && sudo gitlab-runner verify
```

`RUNNER_TOKEN` — из `Settings → CI/CD → Runners → New project runner` (теги `vm,deploy`). В UI раннер должен
стать зелёным.

### Шаг 2. Первый пайплайн

```bash
cd ~/lab/app-delivery
cat > .gitlab-ci.yml <<'EOF'
stages: [lint, test, build]
default:
  image: python:3.12-slim
  interruptible: true
  tags: [vm]

lint:
  stage: lint
  script: [pip install ruff, ruff check .]

test:
  stage: test
  needs: [lint]
  script: [pip install -r requirements-dev.txt, pytest -q]

build:
  stage: build
  needs: [test]
  script:
    - docker build -t "app:$CI_COMMIT_SHORT_SHA" .
    - docker images | grep app:
EOF
git add .gitlab-ci.yml && git commit -m "ci: gitlab base" && git push
```

`Build → Pipelines`: три стадии, `build` стартует сразу после `test`.

### Шаг 3. `rules` и ручной деплой

```bash
cat >> .gitlab-ci.yml <<'EOF'

deploy-staging:
  stage: build
  needs: [build]
  rules:
    - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'
      when: manual
  environment:
    name: staging
  script:
    - echo "деплой $CI_COMMIT_SHORT_SHA в staging"
EOF
git add . && git commit -m "ci: env staging" && git push
```

Три сценария: feature-ветка — джобы нет, MR — нет, `main` — есть, но ждёт кнопки.

### Шаг 4. Artifacts, JUnit и кэш

```bash
cat >> .gitlab-ci.yml <<'EOF'

test:
  artifacts:
    when: always
    expire_in: 1 week
    paths: [report.xml]
    reports:
      junit: report.xml
  cache:
    key:
      files: [requirements-dev.txt]
    paths: [.cache/pip]
  variables:
    PIP_CACHE_DIR: "$CI_PROJECT_DIR/.cache/pip"
EOF
```

Второе объявление `test` не переопределяет, а **дополняет** джоб — GitLab сливает определения. В MR
появится вкладка с тестами, `report.xml` можно скачать, кэш обновится при изменении lock-файла.

### Шаг 5. `extends` и `include`

```bash
mkdir -p .gitlab/ci
cat > .gitlab/ci/base.yml <<'EOF'
.base-test:
  image: python:3.12-slim
  before_script:
    - pip install -r requirements-dev.txt
  tags: [vm]
EOF
sed -i '1i include:\n  - local: .gitlab/ci/base.yml\n' .gitlab-ci.yml
sed -i 's/^test:$/test:\n  extends: .base-test/' .gitlab-ci.yml
git add . && git commit -m "ci: extends + include" && git push
```

Общие `image`, `before_script`, `tags` теперь в одном файле: второй проект-потребитель подключает его и
получает ту же базу.

### Шаг 6. Masked и protected

В `Settings → CI/CD → Variables` создайте `DEPLOY_TARGET` (masked) и `DEPLOY_TOKEN` (masked + protected),
затем:

```bash
cat >> .gitlab-ci.yml <<'EOF'

show-vars:
  stage: test
  script:
    - echo "target=${DEPLOY_TARGET:-нет}"
    - test -n "${DEPLOY_TOKEN:-}" && echo "токен есть" || echo "токен не выдан"
EOF
git add . && git commit -m "ci: vars" && git push
```

В `main` — «токен есть», в feature-ветке — «не выдан»: `protected` не даёт секрет коду из MR.

---
## 5. Частые ошибки новичков

1. **Джоб без объявленной стадии.** Стадии нет в `stages` — джоб молча не запускается, пайплайн зелёный.
2. **`only/except` в новом проекте.** Устаревший синтаксис конфликтует с `rules`; используйте `rules`.
3. **Джоб объявлен дважды.** Второе объявление не переопределяет, а сливается: неожиданные `script`.
4. **`rules` без `when: manual`.** Деплой в прод запускается сам при каждом мёрже в `main`.
5. **Секрет без `protected`.** Доступен пайплайну из MR, то есть чужому коду.
6. **`artifacts` вместо `cache`.** Артефакты не предназначены для зависимостей: они грузятся и хранятся.
7. **`needs` на джоб из будущей стадии.** Пайплайн невалиден; `needs` должен ссылаться на существующий джоб.
8. **`script` без `set -e`.** Многострочный `script: |` продолжается после ошибки: `- set -e` в начале.
9. **Кэш без `key:files`.** После обновления зависимостей кэш «залипает» и тесты падают непонятно.
10. **Раннер с тегом, которого нет в джобе.** `tags: [vm]` при зарегистрированном `deploy` — job вечно
    в `pending`.

---

## 6. Сломай и почини

### Поломка 1: джоб не появляется в пайплайне

```bash
python3 - <<'EOF'
import pathlib
p = pathlib.Path(".gitlab-ci.yml")
t = p.read_text().replace("$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH", '$CI_COMMIT_BRANCH == "release/*"')
p.write_text(t)
EOF
git commit -qam "ci: break rules" && git push
```

Пайплайн в `main` зелёный, джоба деплоя отсутствует, ошибки нет.

**Разбор.** Правило `if` по `release/*` не совпало — джоб исключён. Это не сбой: `rules` без совпавшего
правила означает «джобы нет». Вторая причина того же симптома — опечатка в `stage`, которой нет в `stages`.

**Лечение.**

```bash
git revert --no-edit HEAD && git push
grep -n "stages" .gitlab-ci.yml
grep -n -A3 "deploy-staging:" .gitlab-ci.yml
```

Перед запуском проверяйте конфиг в `Build → Pipelines → CI Lint`: он ловит ошибки без пуша.

### Поломка 2: protected-переменная пустая

Создайте `DEPLOY_TOKEN` с флагом `protected`, запушьте `feature/x` и запустите джоб, печатающий
`${DEPLOY_TOKEN:-пусто}`. В `main` — «есть», в `feature/x` — «пусто», без единой ошибки.

**Разбор.** `protected`-переменные выдаются только пайплайнам на защищённых ветках и тегах. `feature/x`
не защищена, переменной нет. Это механизм, а не баг: код из MR не должен видеть секрет.

**Лечение.** Не снимать `protected`, а деплоить из защищённой ветки (`Settings → Repository → Protected
branches → main`). Проверьте: в `main` переменная есть, в feature-ветке нет, деплой идёт только из `main`.

---
## 7. Контрольные вопросы

<details><summary>1. Чем структура `.gitlab-ci.yml` отличается от GitHub Actions?</summary>

Джобы лежат прямо в корне файла, без `jobs:`, а порядок задаётся `stages`. Остальное похоже: джоб, скрипт,
артефакты, граф зависимостей.
</details>

<details><summary>2. Что будет с джобом, чья стадия не объявлена?</summary>

Он не запустится, и ошибки не будет: пайплайн просто не содержит джоба. Классическая причина «всё зелёное,
а деплоя нет».
</details>

<details><summary>3. Чем `rules` отличается от `only/except`?</summary>

`rules` — список правил с условиями и действиями, проверяется до первого совпадения. `only/except` устарел
и плохо сочетается с `rules`.
</details>

<details><summary>4. Что делает `needs`?</summary>

Строит DAG: джоб стартует после своих зависимостей, не дожидаясь стадии целиком. Ссылка на несуществующий
джоб — ошибка конфига.
</details>

<details><summary>5. Чем `artifacts` отличаются от `cache`?</summary>

Артефакты — результат: передаются дальше, скачиваются из UI, живут до `expire_in`. Кэш — ускорение между
запусками, его не видно и он не гарантирован.
</details>

<details><summary>6. Зачем `artifacts:reports:junit`?</summary>

GitLab парсит XML и показывает тесты в MR: какие упали и сколько всего. Иначе детали видно только в логе.
</details>

<details><summary>7. Как `extends` сливает значения?</summary>

Глубоко: хеши сливаются, массивы заменяются. Поэтому `image` и `before_script` держат в шаблоне, а `script`
переопределяют в джобе.
</details>

<details><summary>8. Чем `masked` отличается от `protected`?</summary>

`masked` скрывает значение в логах, `protected` выдаёт переменную только пайплайнам на защищённых ветках
и тегах — чтобы код из MR не получил секрет.
</details>

<details><summary>9. Как выбрать self-hosted раннер для джоба?</summary>

Метками: раннер регистрируется с `--tag-list vm,deploy`, джоб указывает `tags: [vm]`. При несовпадении
джоб вечно в `pending`.
</details>

<details><summary>10. Что даёт `environment` с `when: manual`?</summary>

Кнопку ручного деплоя и запись выката в Deployments: видно, какая версия куда ушла. Без `manual` деплой
пойдёт автоматически.
</details>

---
## 8. Критерий готовности

- [ ] Объясняю соответствие понятий GitHub Actions и GitLab CI (`job`↔`job`, `runs-on`↔`tags`, `needs`↔`needs`).
- [ ] GitLab Runner зарегистрирован на VM с тегами и виден зелёным в UI.
- [ ] Пайплайн `lint → test → build` работает на своём раннере.
- [ ] `rules` ограничивают деплой `main` и требуют `when: manual`.
- [ ] Отчёт JUnit виден в MR, артефакты скачиваются, кэш работает.
- [ ] `extends` + `include` убрали дублирование `image` и `before_script`.
- [ ] `masked` и `protected` проверены: в feature-ветке секрета нет.
- [ ] Воспроизвёл «джоб не появляется» и «protected пустая», починил оба.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.6. Сборка, скан, push](06-build-scan-push.md).
