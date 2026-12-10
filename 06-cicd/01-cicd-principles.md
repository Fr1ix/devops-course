# 6.1. Принципы CI/CD

**6 часов · урок, после которого «пайплайн» перестаёт быть словом из вакансии и становится схемой на доске**

---

## 1. Зачем это

Пока вы собираете образ руками, вы единственный, кто знает, как это делается. Как только сборку выполняет
пайплайн, знание переезжает из головы в репозиторий: его можно прочитать, отревьюить, откатить и передать
коллеге.

На собеседовании junior-инженера спрашивают «Чем CI отличается от CD?» и «Что такое build once, deploy
many?» — это проверка понимания процесса, а не знания инструмента. Плюс пайплайн на 40 минут, падающий
на флейки, стоит команде человеко-часы в день, поэтому в модуле есть метрики времени.

---

## 2. Теоретический базис

### CI, CD (delivery) и CD (deployment)

| Термин | Что означает | Где заканчивается автоматика |
|---|---|---|
| **CI** | каждый коммит собирается и проверяется | на зелёных тестах и артефакте |
| **CD (delivery)** | артефакт готов к выкату, выкат — решение человека | на кнопке или approval |
| **CD (deployment)** | каждый зелёный коммит сам уезжает в прод | автоматика полная |

Delivery — готовность выкатить в любой момент, deployment — выкат без человека. Практика: **строят
delivery, а deployment включают позже и постепенно**.

### Pipeline as code

Пайплайн — файл в репозитории, а не настройки в UI: он версионируется, ревьюится как код, воспроизводится
на форке и не теряется с аккаунтом человека. Обратная сторона — у конфига права на прод, поэтому нужны
защита веток и урезанные `permissions`.
### Стадии: конвейер, а не список

```text
lint → test → build → scan → push → deploy → smoke → (rollback)
```

| Стадия | Что проверяет | Почему стоит здесь |
|---|---|---|
| `lint` | стиль, синтаксис, секреты | самое дешёвое — падать первым |
| `test` | поведение | тестам образ не нужен |
| `build` | что код собирается | единственное место создания артефакта |
| `scan` | CVE в образе | раньше сканировать нечего |
| `push` | доставка в registry | плохой образ не должен попасть в реестр |
| `deploy` | выкат | только после успешного push |
| `smoke` | приложение живое | проверяет HTTP, а не код 0 |
| `rollback` | возврат версии | срабатывает при провале smoke |

Принципы: **дешёвое раньше дорогого** и **необратимое последним**. Стадия, которая не может провалиться, —
декорация.

### Build once, deploy many

**Один артефакт** продвигается по средам, а не пересобирается для каждой: пересборка даёт другой digest
даже при том же коде, и «в тесте работало» перестаёт что-либо значить.

Механика: собрали → протестировали digest → просканировали его же → запушили → staging → **тот же digest**
в прод. Отсюда тег по commit SHA вместо `latest`: `pull latest` привезёт чужую сборку, откат невозможен.

### DORA-метрики (обзорно)

| Метрика | Что измеряет | Где видно у вас |
|---|---|---|
| Lead time for changes | коммит → прод | push → зелёный smoke |
| Deployment frequency | как часто выкатываете | деплои в неделю |
| Change failure rate | доля выкатов с проблемой | упавшие smoke / все деплои |
| MTTR | время восстановления | алерт → зелёный smoke |

Смысл — уменьшать батч изменений, а не гнать скорость.

---

## 3. Команды и синтаксис

| Команда/параметр | Что делает | Когда использовать |
|---|---|---|
| `set -euo pipefail` | падать на ошибке, пустой переменной, упавшем звене пайпа | в любом скрипте CI |
| `git rev-parse --short HEAD` | короткий SHA коммита | тег образа, имя артефакта |
| `docker build -t repo/app:$SHA .` | сборка с тегом по коммиту | всегда вместо `latest` |
| `docker inspect -f '{{.Id}}'` | идентификатор образа | убедиться, что образ тот самый |
| `SECONDS` | встроенный таймер bash | замер стадий |
| `exit 1` | провалить шаг | единственный способ сделать гейт настоящим |

Тот же конвейер в виде YAML — пока читаем как схему, в 6.2 он станет рабочим файлом:

```yaml
name: ci
on: [push]                          # 1. триггер: каждый коммит
jobs:                               # 2. граф джобов, не список
  lint:
    runs-on: ubuntu-latest          # 3. где выполняется job
    steps:
      - uses: actions/checkout@v4   # 4. получить код в раннер
      - run: ruff check .           # 5. гейт: код ≠ 0 валит всю job
  test:
    needs: lint                     # 6. порядок стадий = зависимости
    runs-on: ubuntu-latest
    steps:
      - run: pytest -q              # 7. провал теста останавливает конвейер
```

---

## 4. Лабораторная работа

Всё на VM (Ubuntu Server 24.04) из М0–М5, Docker уже стоит. Перед лабой — снапшот.

### Шаг 1. Приложение, тест, Dockerfile

```bash
mkdir -p ~/lab/app-delivery/{app,tests} && cd ~/lab/app-delivery
git init -q 2>/dev/null || true

cat > app/main.py <<'EOF'
import http.server, json, os
V = os.environ.get("APP_VERSION", "dev")
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = json.dumps({"status": "ok", "version": V}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
http.server.HTTPServer(("0.0.0.0", 8000), H).serve_forever()
EOF

printf 'def test_placeholder():\n    assert True\n' > tests/test_main.py

cat > Dockerfile <<'EOF'
FROM python:3.12-slim
WORKDIR /app
COPY app/ ./app/
RUN useradd -r -u 10001 appuser
USER appuser
CMD ["python", "-m", "app.main"]
EOF
```

### Шаг 2. Локальный пайплайн со стадиями

```bash
cat > ci.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
t0=$(date +%s)
log "lint";  command -v docker >/dev/null || { log "нет docker"; exit 1; }
log "test";  python3 -m pytest -q tests/ 2>/dev/null || log "pytest нет, заглушка"
log "build"; SHA=$(git rev-parse --short HEAD 2>/dev/null || echo nogit001)
             docker build -q -t "app:$SHA" . >/dev/null
log "образ app:$SHA готов за $(( $(date +%s) - t0 ))s"
echo "$SHA" > .last_sha
EOF
chmod +x ci.sh
git add -A && git commit -qm "feat: app skeleton"
./ci.sh && docker images | grep 'app:'
```

### Шаг 3. Сделать стадию гейтом

```bash
printf 'def test_broken():\n    assert 1 == 2\n' > tests/test_broken.py
./ci.sh; echo "код выхода: $?"
```

Ожидаемо: код ≠ 0 и строка про образ **не появляется**. Если появилась — гейт фиктивный. Уберите файл:
`rm tests/test_broken.py`.

### Шаг 4. Build once: один образ, три среды

```bash
SHA=$(cat .last_sha); docker inspect -f '{{.Id}}' "app:$SHA"
docker build -q -t "app:$SHA" . >/dev/null
docker inspect -f '{{.Id}}' "app:$SHA"                    # тот же Id — артефакт идентичен

docker rm -f app-dev app-stage app-prod 2>/dev/null || true
docker run -d --name app-dev   -e APP_VERSION=dev-$SHA   -p 127.0.0.1:8081:8000 "app:$SHA"
docker run -d --name app-stage -e APP_VERSION=stage-$SHA -p 127.0.0.1:8082:8000 "app:$SHA"
docker run -d --name app-prod  -e APP_VERSION=prod-$SHA  -p 127.0.0.1:8083:8000 "app:$SHA"
sleep 2; for p in 8081 8082 8083; do curl -s "http://127.0.0.1:$p/health"; echo; done
```

Три ответа содержат **один и тот же SHA** и разные имена сред — это и есть build once deploy many.

### Шаг 5. Идемпотентность и метрики

```bash
./ci.sh && ./ci.sh
docker images --format '{{.Repository}}:{{.Tag}}' | grep '^app:' | sort | uniq -c
/usr/bin/time -f 'длительность: %es' ./ci.sh 2>&1 | tail -1 | tee metrics.log
```

Второй запуск не падает и не создаёт второй тег. Запишите в `metrics.md` длительность: в 6.6 вы сравните
«до/после» — это и есть доказательство, что кэш работает.

---

## 5. Частые ошибки новичков

1. **Пайплайн без настоящих гейтов.** `echo "test ok"` вместо тестов: зелено всегда, включая прод.
2. **`latest` вместо SHA.** Прокатили и не знаете, что в проде; откатиться некуда — указатель перезаписан.
3. **Пересборка образа под каждую среду.** «Для прода соберём заново» = два разных артефакта.
4. **Секреты в `Dockerfile`/`ARG`.** `ARG TOKEN` виден в `docker history`; секрет — только в окружение.
5. **Порядок стадий «как удобно».** Пуш до тестов: в registry лежит заведомо плохой образ.
6. **`set -e` без `pipefail`.** `pytest | tee log` зелёный, потому что `tee` вернул 0.
7. **«Деплой прошёл» вместо «сервис работает».** Код 0 у `docker run -d` значит «контейнер создан».
8. **Пайплайн только в UI.** Джоб из веб-интерфейса не ревьюится и умирает вместе с аккаунтом.

---

## 6. Сломай и почини

### Поломка 1: зелёный пайплайн, который ничего не проверяет

```bash
printf '#!/usr/bin/env bash\npytest -q tests/\necho "tests passed"\ndocker build -q -t app:latest . >/dev/null && echo built\n' > bad-ci.sh
chmod +x bad-ci.sh
printf 'def test_x():\n    assert 1 == 2\n' > tests/test_x.py
./bad-ci.sh; echo "код: $?"
```

**Разбор.** Без `set -e` скрипт продолжается после неудачи, код возврата берётся от последней команды,
а «успех» печатается безусловно — в CI это зелёный job на сломанном коде.

**Лечение.** `set -euo pipefail` первой строкой: любая ошибка прерывает скрипт. Повторите
`./bad-ci.sh; echo $?` — код ≠ 0, до сборки дело не дошло. Затем `rm tests/test_x.py`.

### Поломка 2: откат, которого нет

```bash
docker build -q -t app:latest . >/dev/null && docker rm -f app-prod 2>/dev/null || true
docker run -d --name app-prod -p 127.0.0.1:8083:8000 -e APP_VERSION=v1 app:latest
sed -i 's/hello/hello v2/' app/main.py                  # «новая версия»
docker build -q -t app:latest . >/dev/null
docker rm -f app-prod && docker run -d --name app-prod -p 127.0.0.1:8083:8000 app:latest
```

**Разбор.** «Откатить к v1» нечем: тега нет, digest не сохранён, указатель `latest` перезаписан — ровно
это и происходит в реальном проекте на `latest`.

**Лечение.** Тег по SHA, и список тегов становится списком версий для отката:

```bash
git add -A && git commit -qm "feat: v2"
SHA=$(git rev-parse --short HEAD) && docker build -q -t "app:$SHA" . >/dev/null
docker image ls --format '{{.Repository}}:{{.Tag}}' | grep '^app:' | sort
```

Откат — `docker run app:<предыдущий SHA>`, без сборки.

---

## 7. Контрольные вопросы

<details><summary>1. Чем CI отличается от continuous delivery?</summary>

CI — сборка и проверка каждого коммита. Delivery — состояние, когда прошедший проверки артефакт готов
к выкату, но выкат подтверждает человек; CI — часть delivery.
</details>

<details><summary>2. Чем delivery отличается от continuous deployment?</summary>

Delivery заканчивается готовностью и подтверждением, deployment идёт дальше: каждый зелёный коммит сам
уезжает в прод. Для этого нужны быстрый откат, мониторинг и флаги.
</details>

<details><summary>3. Что означает pipeline as code?</summary>

Пайплайн описан файлом в репозитории: изменения версионируются и ревьюятся, конфиг воспроизводим и не
теряется с настройками UI. Обратная сторона — у него права на прод, отсюда урезанные `permissions`.
</details>

<details><summary>4. Почему `latest` — плохой тег для деплоя?</summary>

Это перезаписываемый указатель, а не версия: непонятно, что запущено, и некуда откатиться. `pull latest`
может привезти другую сборку, чем та, что прошла тесты.
</details>

<details><summary>5. В чём смысл build once, deploy many?</summary>

Один артефакт продвигается по средам: в проде те же байты, что прошли тесты и скан, а предыдущие остаются
для отката. Пересборка создаёт новый digest и обнуляет доверие к проверкам.
</details>

<details><summary>6. Почему `lint` раньше `test`, а `scan` после `build`?</summary>

Дешёвое падение первым: линтер — секунды, тесты — минуты. CVE ищется только в готовом образе, поэтому
`scan` стоит после сборки; необратимые шаги — последними.
</details>

<details><summary>7. Что такое идемпотентность пайплайна?</summary>

Повторный запуск на том же коммите даёт тот же результат без дублей: те же теги, один контейнер.
Проверка — прогнать пайплайн дважды и сравнить `docker ps` и список тегов.
</details>

<details><summary>8. Назовите четыре DORA-метрики.</summary>

Lead time for changes, deployment frequency, change failure rate, MTTR. Их смысл — уменьшать размер батча
изменений, а не гнать скорость в ущерб качеству.
</details>

<details><summary>9. Почему `set -e` без `pipefail` опасен в пайплайне?</summary>

Код конвейера берётся от последней команды: `pytest | tee log` вернёт 0, даже если тесты упали.
`-o pipefail` заставляет вернуть код первой упавшей команды.
</details>

<details><summary>10. «Деплой прошёл, а сервис не работает» — почему?</summary>

Код 0 у `docker run -d` значит «контейнер создан», а не «приложение отвечает»: оно может падать на
старте, слушать другой порт, не иметь доступа к БД. Деплой обязан кончаться smoke-тестом.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю разницу CI / delivery / deployment с примером из своего пайплайна.
- [ ] Нарисовал схему стадий и обосновал их порядок.
- [ ] Собрал приложение один раз и запустил три «среды» из одного образа.
- [ ] Тег образа — commit SHA; `latest` для деплоя не использую.
- [ ] Проверил идемпотентность: два запуска подряд без дублей и падений.
- [ ] Провал теста останавливает пайплайн до сборки (показал кодом `$?`).
- [ ] Воспроизвёл «откатиться некуда» на `latest` и починил тегом по SHA.
- [ ] Записал в `metrics.md` длительность пайплайна и самый медленный шаг.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.
**Дальше:** [6.2. GitHub Actions: база](02-github-actions-basics.md).
