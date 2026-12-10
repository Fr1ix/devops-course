# 6.7. Деплой и откат

**9 часов · урок, после которого «деплой прошёл» значит «приложение отвечает», а откат — одна команда**

---

## 1. Зачем это

Самый дорогой навык в CI/CD — не сборка, а **безопасный выкат**. Потому что именно здесь ошибка видна
пользователям: контейнер поднялся и упал, порт не тот, миграция не применилась, а «зелёный» джоб уже
отчитался об успехе.

Правильная схема состоит из трёх частей: идемпотентный деплой (повторный запуск ничего не ломает),
smoke-тест (проверяет реальный HTTP, а не код выхода `docker run`) и откат одной командой (потому что в
3 часа ночи никто не будет вспоминать, какой SHA был предыдущим). Без третьей части первые две — театр.

---

## 2. Теоретический базис

### Два способа доставить на VM

| Способ | Как работает | Когда применим |
|---|---|---|
| SSH из облачного CI | раннер подключается по ключу к VM | у VM есть публичный адрес |
| Self-hosted runner | джоб выполняется на самой VM | VM за NAT (наш случай) |

Второй способ собран в 6.4 и снимает вопрос «где хранить ключ»: деплой идёт локально. SSH-вариант
остаётся для облака (М7).

### Идемпотентный деплой

`deploy.sh` должен выполняться повторно и на любой версии: `./deploy.sh <sha>` — развернуть, повторный
вызов с тем же SHA — no-op. Внутри: остановить старый контейнер, поднять новый с тегом `sha`, дождаться
готовности, записать `sha` в `/opt/app/.last_good`. Последний пункт — **после** успешного smoke, иначе
откатываться будет некуда.

### Версии на диске и откат

```
/opt/app/
├── releases/<sha>/      ← версия: compose-файл, .env
├── current -> releases/<sha>   ← активная версия
└── .last_good           ← SHA, который точно работал
```

Откат — `deploy.sh` с предыдущим SHA, то есть **тот же** скрипт. Поэтому образы нельзя тегировать `latest`:
откат обязан ссылаться на существующий неизменяемый артефакт.

### Smoke-тест

`docker run -d` возвращает 0, когда контейнер **создан**, а не когда приложение отвечает. Обязательные
элементы smoke: **retry** (стартует не мгновенно), **код ответа** (200, а не 502) и **содержимое**
(версия совпадает). Без проверки версии можно «успешно» ничего не задеплоить.

### Миграции: expand/contract (обзор)

Код откатывается легко, схема БД — нет. Правило: миграция не должна ломать предыдущую версию.

1. **Expand** — добавить колонку/таблицу, ничего не удаляя: старый код работает.
2. **Migrate** — новый код пишет в старое и новое, данные переносятся.
3. **Contract** — удалить ненужное отдельным релизом, когда старый код выведен.

Обратный порядок («сначала удалили, потом задеплоили») делает откат невозможным — классический инцидент
в три ночи.

---
## 3. Команды и синтаксис

| Команда/параметр | Что делает | Когда использовать |
|---|---|---|
| `docker compose up -d --wait` | поднять и дождаться healthy | деплой вместо голого `docker run` |
| `docker compose down --remove-orphans` | убрать старый стек | перед выкатом новой версии |
| `curl -fsS -w '%{http_code}'` | запрос с кодом ответа | smoke-тест |
| `ln -sfn <dir> current` | атомарная смена версии | releases + симлинк |
| `set -euo pipefail` | падать на первой ошибке | любой скрипт деплоя |
| `flock -n` | не запускать два деплоя одновременно | защита от гонки |
| `if: failure()` | джоб при провале предыдущего | автооткат |
| `environment: production` | среда и approval | ручной гейт на прод |
| `ssh -o BatchMode=yes` | подключение без интерактива | деплой по SSH (в облаке) |

Workflow деплоя с автооткатом:

```yaml
on:
  push:
    branches: [main]
jobs:
  deploy:
    needs: image                        # 1. образ уже собран и просканирован
    runs-on: [self-hosted, linux, deploy]
    environment: production             # 2. approval перед выкатом
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy/smoke.sh "http://127.0.0.1:8080" "$GITHUB_SHA"   # 3. проверить текущее
      - run: ./deploy/deploy.sh "$GITHUB_SHA"                          # 4. выкатить
      - run: ./deploy/smoke.sh "http://127.0.0.1:8080" "$GITHUB_SHA"   # 5. проверить новое
  rollback:
    needs: deploy                       # 6. запускается только при провале
    if: failure()
    runs-on: [self-hosted, linux, deploy]
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy/rollback.sh       # 7. вернуть .last_good и проверить smoke
```

---

## 4. Лабораторная работа

На VM, раннер из 6.4 работает, приложение собрано. Перед лабой — снапшот.

### Шаг 1. Каталоги, deploy.sh и smoke.sh

```bash
sudo mkdir -p /opt/app/{releases,logs} && sudo chown -R "$USER":"$USER" /opt/app
mkdir -p ~/lab/app-delivery/deploy && cd ~/lab/app-delivery

cat > deploy/deploy.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
SHA="${1:?usage: deploy.sh <sha>}"
APP=/opt/app; RELEASE="$APP/releases/$SHA"; IMAGE="ghcr.io/$OWNER/app:$SHA"

exec 9>"$APP/deploy.lock"                 # два деплоя одновременно не пойдут
flock -n 9 || { echo "деплой уже идёт"; exit 1; }
docker pull "$IMAGE" >/dev/null
mkdir -p "$RELEASE"
docker rm -f app >/dev/null 2>&1 || true
docker run -d --name app --restart unless-stopped \
  -p 127.0.0.1:8080:8000 -e APP_VERSION="$SHA" "$IMAGE"

./deploy/smoke.sh "http://127.0.0.1:8080" "$SHA" || { echo "smoke провален"; exit 1; }
echo "$SHA" > "$APP/.last_good"           # успех фиксируем ПОСЛЕ проверки
ln -sfn "$RELEASE" "$APP/current"
echo "задеплоено $SHA"
EOF

cat > deploy/smoke.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
URL="${1:?usage: smoke.sh <url> <sha>}"; WANT="${2:?}"
for i in $(seq 1 20); do
  body=$(curl -fsS "$URL/health" 2>/dev/null || true)
  printf '%s' "$body" | grep -q "\"version\":\"$WANT\"" && exit 0
  sleep 2
done
echo "smoke failed: ожидали $WANT"; exit 1
EOF

cat > deploy/rollback.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
PREV=$(cat /opt/app/.last_good_before 2>/dev/null || true)
[ -n "$PREV" ] || { echo "нет предыдущей версии"; exit 1; }
exec ./deploy/deploy.sh "$PREV"
EOF
chmod +x deploy/*.sh && echo "скрипты готовы"
```

### Шаг 2. Первый деплой вручную

```bash
SHA=$(git rev-parse --short HEAD)
cp /opt/app/.last_good /opt/app/.last_good_before 2>/dev/null || true
./deploy/deploy.sh "$SHA"
curl -s http://127.0.0.1:8080/health; echo
cat /opt/app/.last_good
```

Проверьте: `docker ps` показывает контейнер `app`, `/health` отдаёт вашу версию, `.last_good` содержит SHA.

### Шаг 3. Деплой из пайплайна

```bash
cat > .github/workflows/deploy.yml <<'EOF'
name: deploy
on:
  push:
    branches: [main]
permissions:
  contents: read
  packages: read
jobs:
  deploy:
    runs-on: [self-hosted, linux, deploy]
    environment: production
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy/deploy.sh "$GITHUB_SHA"
      - run: curl -fsS http://127.0.0.1:8080/health
EOF
git add . && git commit -m "ci: deploy" && git push
```

Джоб ждёт Approve и выполняет деплой **на вашей VM** (self-hosted раннер), затем проверяет `/health`.

### Шаг 4. Откат: сломать и вернуть

```bash
sed -i 's/"status": "ok"/"status": "broken"/' app/main.py
git commit -qam "feat: break health" && git push
```

Деплой упадёт на smoke. Убедитесь, что `.last_good` не изменился, и верните версию:

```bash
curl -s http://127.0.0.1:8080/health; echo
cat /opt/app/.last_good
./deploy/rollback.sh
curl -s http://127.0.0.1:8080/health; echo
git revert --no-edit HEAD && git push
```

Откат — та же команда деплоя с предыдущим SHA. Никакой магии: `.last_good_before` и проверенный smoke.

### Шаг 5. Автооткат в пайплайне

```bash
cat >> .github/workflows/deploy.yml <<'EOF'
  rollback:
    needs: deploy
    if: failure()
    runs-on: [self-hosted, linux, deploy]
    steps:
      - uses: actions/checkout@v4
      - run: ./deploy/rollback.sh
      - run: curl -fsS http://127.0.0.1:8080/health
EOF
git add . && git commit -m "ci: auto rollback" && git push
```

Запушьте сломанную версию снова: `deploy` краснеет, `rollback` возвращает предыдущую и проверяет smoke.
Миграции (expand/contract) разбираются в §2 и в вопросах: главное — не удалять колонку в том же релизе,
иначе откат кода станет невозможен.

---
## 5. Частые ошибки новичков

1. **Считать `docker run -d` успешным деплоем.** Код 0 значит «контейнер создан», приложение может падать.
2. **Писать `.last_good` до smoke.** Откат будет возвращать ту же сломанную версию.
3. **Smoke без retry.** Приложение стартует 3–5 секунд, первый `curl` всегда падает.
4. **Smoke без проверки версии.** Деплой «успешен», хотя контейнер не обновился.
5. **Откат через пересборку.** Пересборка даёт другой артефакт; откат — только существующий SHA.
6. **Миграция, ломающая старый код.** Удаление колонки в релизе делает откат невозможным.
7. **Два деплоя одновременно.** Без `flock` два пайплайна поднимают контейнеры вперемешку.
8. **Деплой без `--restart`.** После перезагрузки VM приложение не поднимется само.
9. **Секреты в `deploy.sh`.** Скрипт лежит в репозитории: пароли БД — в environments/secrets.
10. **Проверять `/` вместо `/health`.** Главная может отдавать 200 из кэша, пока БД недоступна.

---

## 6. Сломай и почини

### Поломка 1: деплой зелёный, приложение лежит

```bash
sed -i 's|127.0.0.1:8080:8000|127.0.0.1:8080:9999|' deploy/deploy.sh
./deploy/deploy.sh "$(git rev-parse --short HEAD)"; echo "код деплоя: $?"
curl -s -o /dev/null -w 'http: %{http_code}\n' http://127.0.0.1:8080/health
```

Деплой завершился с кодом 0 (`smoke` не сработал из-за подменённого порта), `/health` не отвечает.

**Разбор.** `docker run -d` создал контейнер, но приложение слушает 8000, а проброшен 9999. Скрипт верит в
успех, пока не спросили HTTP. Классика «деплой прошёл, а сайт лежит».

**Лечение.**

```bash
sed -i 's|8080:9999|8080:8000|' deploy/deploy.sh
./deploy/deploy.sh "$(git rev-parse --short HEAD)"   # smoke ловит проблему
docker ps --filter name=app --format '{{.Status}}'
docker logs app --tail 20
```

### Поломка 2: откат возвращает сломанную версию

```bash
python3 - <<'EOF'
import pathlib
p = pathlib.Path("deploy/deploy.sh")
t = p.read_text()
t = t.replace('echo "$SHA" > "$APP/.last_good"  ', 'echo "$SHA" > "$APP/.last_good"  ')
# переносим запись .last_good ДО smoke
t = t.replace('''./deploy/smoke.sh "http://127.0.0.1:8080" "$SHA" || { echo "smoke провален"; exit 1; }
echo "$SHA" > "$APP/.last_good"''','''echo "$SHA" > "$APP/.last_good"
./deploy/smoke.sh "http://127.0.0.1:8080" "$SHA" || true''')
p.write_text(t)
EOF
sh -n deploy/deploy.sh && echo "синтаксис ок"
./deploy/deploy.sh "$(git rev-parse --short HEAD)"
./deploy/rollback.sh; curl -s http://127.0.0.1:8080/health; echo
```

`.last_good` записался до проверки, поэтому откат вернул ту же версию.

**Разбор.** Нарушен порядок: «сначала отметили успех, потом проверили». Теперь любая ошибка в smoke не
влияет на `.last_good`, и откат бессмысленен.

**Лечение.** Вернуть проверку и перенести запись после неё:

```bash
git checkout deploy/deploy.sh
grep -n "last_good\|smoke" deploy/deploy.sh    # smoke раньше записи
./deploy/deploy.sh "$(git rev-parse --short HEAD)"
```

---
## 7. Контрольные вопросы

<details><summary>1. Почему деплой по SSH не подходит в нашей лабе?</summary>

VM за NAT и без публичного адреса: облачный раннер до неё не достучится. Деплой выполняет self-hosted
раннер на самой VM.
</details>

<details><summary>2. Что значит идемпотентный деплой?</summary>

Повторный запуск с тем же SHA даёт то же состояние: один контейнер, тот же `.last_good`, без дублей.
</details>

<details><summary>3. Зачем `.last_good` и когда его писать?</summary>

Это SHA последней проверенной версии — источник для отката. Писать только после успешного smoke.
</details>

<details><summary>4. Что обязательно в smoke-тесте?</summary>

Retry, код ответа 200 и совпадение версии. Без retry первый запрос падает, без версии деплой может ничего
не изменить.
</details>

<details><summary>5. Почему откат — это тот же `deploy.sh`?</summary>

Деплой идемпотентен и принимает версию параметром, поэтому откат — вызов с предыдущим SHA; `rollback.sh`
только читает это значение.
</details>

<details><summary>6. Что такое expand/contract?</summary>

Добавить новое → научить код писать в оба места → удалить старое отдельным релизом. Обе версии приложения
работают на одной схеме, откат кода безопасен.
</details>

<details><summary>7. Почему нельзя удалять колонку в том же релизе?</summary>

Предыдущая версия к ней обращается: после удаления откат даст ошибки, а без отката схемы можно потерять
данные.
</details>

<details><summary>8. Как защититься от двух одновременных деплоев?</summary>

`flock` на файле блокировки в скрипте плюс `concurrency` в CI.
</details>

<details><summary>9. Зачем `environment: production`?</summary>

Обязательный ревьюер и история выкатов: прод не обновляется по мёржу без подтверждения.
</details>

<details><summary>10. Деплой прошёл, но видна старая версия. Что проверить?</summary>

Smoke с проверкой версии, тег образа в `docker ps`, `.last_good`, старый контейнер и кэш Nginx.
</details>

---
## 8. Критерий готовности

- [ ] Деплой выполняет self-hosted раннер на VM, SSH-ключ нигде не хранится.
- [ ] `deploy.sh` идемпотентен: два запуска подряд с тем же SHA не ломают систему.
- [ ] `.last_good` пишется только после успешного smoke.
- [ ] Smoke-тест проверяет код 200 и версию, работает с retry.
- [ ] Откат проверен вручную и в пайплайне (`if: failure()`).
- [ ] После отката `/health` отдаёт предыдущую версию — я это видел.
- [ ] Понимаю expand/contract и могу объяснить, почему откат кода безопасен.
- [ ] Два деплоя одновременно заблокированы `flock`.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.8. Стратегии выката](08-strategies.md).
