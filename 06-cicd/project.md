# М6. Проект модуля: `app-delivery`

**Артефакт: один репозиторий, два пайплайна, доставка на VM с откатом одной командой**

---

## Что это

Проект проверяет не «умею писать YAML», а «умею отвечать за доставку»: чтобы по коммиту в `main` образ
собирался, сканировался, уезжал в registry и появлялся на сервере, а при провале возвращался предыдущий —
без ручных команд в 3 ночи.

Сдаётся в репозитории `app-delivery` (тот же, что в 6.1–6.9). Пайплайны GitHub Actions и GitLab CI делают
**одно и то же**, разными инструментами: это и есть доказательство, что вы поняли модель, а не выучили
синтаксис.

---

## Состав

| # | Что | Где |
|---|---|---|
| 1 | Приложение и тесты | `app/`, `tests/` |
| 2 | Multi-stage non-root образ | `Dockerfile` (из М5) |
| 3 | CI: lint → test → build → scan → push | `.github/workflows/ci.yml` |
| 4 | Деплой: deploy → smoke → rollback | `.github/workflows/deploy.yml` |
| 5 | То же на GitLab CI | `.gitlab-ci.yml` |
| 6 | Скрипты доставки | `deploy/deploy.sh`, `smoke.sh`, `rollback.sh` |
| 7 | Схема, откат, метрики | `docs/pipeline.md`, `rollback.md`, `metrics.md` |
| 8 | Self-hosted runner на VM | `Settings → Actions → Runners`, `vm-runner` |
| 9 | Скриншот зелёного пайплайна | `docs/screenshots/` |
| 10 | Журнал ошибок | `docs/journal.md` |

---

## 1. Пайплайн: обязательная цепочка

```text
lint → test → build → scan → push → deploy → smoke → rollback (при провале)
```

Требования по стадиям:

- **lint**: линтер падает с кодом ≠ 0; без `|| true`.
- **test**: тесты в CI, отчёт (JUnit или артефакт) сохраняется.
- **build**: тег `ghcr.io/<owner>/app:<short-sha>`, `latest` не используется для деплоя.
- **scan**: Trivy **до** push, `exit-code: 1`, `severity: CRITICAL`, `ignore-unfixed: true`.
- **push**: только после успешного скана, права `packages: write`.
- **deploy**: `self-hosted` раннер на VM, деплой в `/opt/app`, approval для `production`.
- **smoke**: HTTP-проверка `/health` с retry и сверкой версии.
- **rollback**: `if: failure()`, возвращает `.last_good` и снова проверяет smoke.

Обязательное условие: **провал любой стадии останавливает следующие**. Проверяется намеренной поломкой.

---

## 2. Вариант A: GitHub Actions

`.github/workflows/ci.yml`:

```yaml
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
      - run: pip install ruff && ruff check .
  test:
    needs: lint
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -r requirements-dev.txt
      - run: pytest -q --junitxml=report.xml
      - uses: actions/upload-artifact@v4
        with:
          name: test-report
          path: report.xml
```

`.github/workflows/deploy.yml`:

```yaml
name: deploy
on:
  push:
    branches: [main]
permissions:
  contents: read
  packages: read
jobs:
  deploy:
    needs: []                 # в реальном проекте: needs: image
    runs-on: [self-hosted, linux, deploy]
    environment: production
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy/deploy.sh "$GITHUB_SHA"
      - run: ./deploy/smoke.sh "http://127.0.0.1:8080" "$GITHUB_SHA"
  rollback:
    needs: deploy
    if: failure()
    runs-on: [self-hosted, linux, deploy]
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy/rollback.sh
      - run: ./deploy/smoke.sh "http://127.0.0.1:8080" "$(cat /opt/app/.last_good)"
```

Сборка образа со сканом — из 6.6 (`build-push-action@v6` + `trivy-action@0.24.0`, `load: true` до пуша).

---

## 3. Вариант B: GitLab CI

`.gitlab-ci.yml` — те же стадии и те же гейты:

```yaml
stages: [lint, test, build, deploy]

default:
  image: python:3.12-slim
  interruptible: true
  tags: [vm]

lint:
  stage: lint
  script: [pip install ruff, ruff check .]

test:
  stage: test
  script: [pip install -r requirements-dev.txt, pytest -q --junitxml=report.xml]
  artifacts:
    when: always
    reports:
      junit: report.xml

build:
  stage: build
  script:
    - docker build -t "app:$CI_COMMIT_SHORT_SHA" .
    - docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:latest image \
        --severity CRITICAL --exit-code 1 --ignore-unfixed "app:$CI_COMMIT_SHORT_SHA"
    - docker push "app:$CI_COMMIT_SHORT_SHA"

deploy:
  stage: deploy
  needs: [build]
  rules:
    - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'
      when: manual
  environment:
    name: production
  script:
    - ./deploy/deploy.sh "$CI_COMMIT_SHORT_SHA"
    - ./deploy/smoke.sh "http://127.0.0.1:8080" "$CI_COMMIT_SHORT_SHA"
  after_script:
    - ./deploy/rollback.sh || true     # после провала
```

Требование: перенос синтаксиса не должен менять **поведение**. Пайплайн на GitLab проходит те же проверки,
что и на GitHub, и так же откатывается.

---

## 4. Self-hosted runner на VM

- раннер `vm-runner`, метки `self-hosted, linux, deploy`;
- служба `actions.runner.*` в состоянии `enabled`, работает под пользователем `runner`, не root;
- деплой выполняется **на VM**, поэтому SSH-ключ нигде не хранится;
- в GitLab — раннер с `tags: [vm]`, executor `docker`, socket смонтирован осознанно (см. 6.4).

Проверка:

```bash
sudo systemctl is-active 'actions.runner.*'
gh api repos/:owner/:repo/actions/runners --jq '.runners[] | {name, status}'
```

---

## 5. Скрипты доставки

### `deploy/deploy.sh`

- `set -euo pipefail`, `flock` от параллельных деплоев;
- принимает SHA аргументом, повторный запуск — no-op;
- обновляет `/opt/app/releases/<sha>` и симлинк `current`;
- `.last_good` пишет **только после** успешного smoke;
- secrets не содержит: читает окружение.

### `deploy/smoke.sh`

- retry до 20 раз с паузой 2 с;
- проверяет код 200 **и** версию (`APP_VERSION` равна ожидаемой);
- код 1 при провале, понятное сообщение.

### `deploy/rollback.sh`

- читает `/opt/app/.last_good_before` (или предыдущий из `.last_good`);
- вызывает `deploy.sh` с предыдущим SHA;
- после отката повторяет smoke.

---

## 6. Метрики времени

`docs/metrics.md` — таблица с реальными цифрами, а не «стало быстрее»:

| Метрика | До кэша | После кэша | Как измерено |
|---|---|---|---|
| `lint` | ? | ? | время шага в логе CI |
| `test` | ? | ? | время шага |
| `build` (первая сборка) | ? | ? | `docker buildx build`, холодный кэш |
| `build` (повторная) | ? | ? | `CACHED` в логе |
| Пайплайн целиком | ? | ? | от push до зелёного |
| Lead time (push → prod) | ? | ? | время до зелёного smoke |
| Деплой + smoke | ? | ? | время джоба `deploy` |

Требование: цифры получены **из своих запусков**, с датой измерения. Цель модуля — уменьшить длительность
пайплайна минимум вдвое за счёт кэша и параллелизма.

---

## 7. Документация

- `docs/pipeline.md` — схема стадий, гейты, где что запускается (таблица, как в 6.1).
- `docs/rollback.md` — реальный сценарий: что сломали, что видели, какой командой откатили, вывод `curl`
  до и после.
- `docs/metrics.md` — таблица из §6.
- `docs/journal.md` — ≥ 6 записей «симптом → причина → лечение → как не повторить».
- `README.md` — как запустить локально, как деплоить, где смотреть логи.

---

## 8. Критерии приёмки

```bash
cd ~/lab/app-delivery

# 1. структура
ls Dockerfile .github/workflows/ci.yml .github/workflows/deploy.yml .gitlab-ci.yml deploy/ docs/

# 2. тег по SHA, не latest
grep -n "github.sha\|CI_COMMIT_SHORT_SHA" .github/workflows/*.yml .gitlab-ci.yml
grep -rn "latest" .github/workflows/ deploy/ | grep -v "self-hosted" || echo "latest не используется"

# 3. гейты не фиктивные
grep -n "exit-code" .github/workflows/*.yml
grep -n "needs:\|if: failure()" .github/workflows/deploy.yml

# 4. секреты и права
gh secret list
grep -rn "permissions:" .github/workflows/
docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:latest detect --source /repo --no-banner || true

# 5. скрипты
bash -n deploy/deploy.sh deploy/smoke.sh deploy/rollback.sh && echo "синтаксис ок"
shellcheck deploy/*.sh 2>/dev/null || echo "shellcheck не установлен"

# 6. состояние VM
cat /opt/app/.last_good
curl -s http://127.0.0.1:8080/health; echo
```

- [ ] Оба пайплайна (GitHub и GitLab) выполняют одинаковую цепочку и оба зелёные.
- [ ] Образ тегируется по SHA, `latest` для деплоя не используется.
- [ ] Trivy блокирует push при `CRITICAL`, проверено на старом образе.
- [ ] Деплой идёт на VM с self-hosted раннера, без SSH-ключей.
- [ ] Smoke проверяет версию, а не только код 200.
- [ ] Откат одной командой проверен; после отката `/health` отдаёт предыдущую версию.
- [ ] `docs/metrics.md` содержит цифры до/после кэша.
- [ ] `docs/rollback.md` — реальный разбор, а не шаблон.
- [ ] `permissions` урезаны, секретов в репозитории нет.
- [ ] Скриншот зелёного пайплайна и запись в журнале ошибок ≥ 6.

---

## Как это звучит на собеседовании

Вопрос: «Расскажите про ваш пайплайн».

Плохо: «Ну, GitHub Actions, там тесты запускаются, потом деплой».

Хорошо: «Один репозиторий, два пайплайна — GitHub Actions и GitLab CI, одинаковое поведение. Цепочка
lint → test → build → scan → push → deploy → smoke. Образ тегируется по SHA, `latest` не использую: деплой
идёт по неизменяемому артефакту, digest пишется в лог. Trivy стоит до push с `exit-code: 1`, поэтому
забракованный образ в registry не попадает. Деплой на VM — self-hosted раннер, потому что машина за NAT;
секретов на диске нет, OIDC-токен для облака. Деплой идемпотентный, `.last_good` пишется после smoke,
откат — одна команда, при провале smoke срабатывает джоб `rollback`. Из метрик: пайплайн был 6 минут,
стал 2 после registry cache и параллельных джобов; lead time — около 10 минут. Отдельно разбирал случай,
когда после `docker stop` без graceful shutdown выкат давал 502 — починил обработчиком SIGTERM и
`stop_timeout`».

Это ответ на уровне «берут на CI/CD инженера».
