# 6.8. Стратегии выката

**7 часов · урок, после которого обновление сервиса не роняет запросы пользователей**

---

## 1. Зачем это

Разница между «задеплоили» и «задеплоили без простоя» — секунды, в которые пользователи получают 502. Именно
их обсуждают на инцидентах.

Стратегия выката снижает риск: обновлять по одной реплике (rolling), переключать трафик между двумя
средами (blue-green) или отдавать новую версию части пользователей (canary). Всё это бесполезно без
**health checks**, которые говорят правду, и **graceful shutdown**.

---

## 2. Теоретический базис

### Rolling

Rolling обновляет экземпляры по одному: пока один перезапускается, остальные обслуживают трафик. Нужны
минимум две реплики, health check и прокси, умеющий выводить бэкенд из rotation. В Kubernetes это
`maxUnavailable`/`maxSurge` плюс readiness-пробы, на VM — две реплики за Nginx и ручной порядок обновления.

### Blue-green

Две среды: `blue` (текущая) и `green` (новая). Трафик целиком идёт в одну, после проверки переключается.

| Плюс | Минус |
|---|---|
| мгновенный откат | двойные ресурсы на время выката |
| smoke на green до переключения | общая БД: схема должна подходить обеим версиям |

Атомарность на VM — симлинк `current -> releases/<sha>` или перегенерация upstream с `nginx -t` перед `reload`.

### Canary

Canary отдаёт новой версии 1–10% трафика, смотрит на 5xx и задержки и либо расширяет долю, либо
откатывает. Решение принимается по цифрам, порог отказа задан заранее. В Nginx доля задаётся
`split_clients`, в Kubernetes — весом в Ingress. Делят по хэшу адреса или cookie, чтобы клиент не прыгал
между версиями.

### Health checks

- **liveness** — процесс жив, перезапускать не надо;
- **readiness** — готов принимать трафик (БД доступна, миграции применены).

`/health`, который всегда `200 ok`, — декорация. Readiness проверяет зависимости и отдаёт `503`, пока их
нет; именно поэтому прокси не отправляет трафик в неготовый экземпляр.

### Zero-downtime и graceful shutdown

Без корректного завершения zero-downtime невозможен: `docker stop` → SIGTERM → приложение мгновенно
умирает → текущие запросы обрываются → 502.

1. приложение ловит `SIGTERM` и перестаёт принимать новые соединения;
2. дорабатывает текущие (`server.shutdown()`, `--stop-timeout`);
3. прокси успевает убрать бэкенд из rotation (`max_fails`, `fail_timeout`);
4. `stop_grace_period` больше времени обработки самого долгого запроса.

### Feature flags

Флаг отделяет **деплой** от **релиза**: код в проде, фича выключена. Можно включать по расписанию и
выключать «kill switch» без отката. Цена — флаги надо убирать, иначе через год никто не знает, какие
комбинации живые.

---
## 3. Команды и синтаксис

| Команда/параметр | Что делает | Когда использовать |
|---|---|---|
| `docker stop -t 30 app` | SIGTERM и ожидание до 30 с | проверка graceful shutdown |
| `stop_grace_period` (compose) | сколько ждать до SIGKILL | сервис с долгими запросами |
| `healthcheck` в compose | проверка готовности контейнера | основа rolling |
| `upstream { server ... max_fails=2 fail_timeout=10s }` | выводит бэкенд из rotation | rolling на VM |
| `split_clients` | доля трафика по хэшу | canary |
| `nginx -t && systemctl reload nginx` | атомарное переключение | blue-green, canary |

Фрагмент compose с корректным завершением и проверкой:

```yaml
services:
  app:
    image: ghcr.io/org/app:${SHA}
    stop_grace_period: 35s          # 1. больше самого долгого запроса
    healthcheck:                    # 2. готовность, а не «процесс жив»
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8000/ready"]
      interval: 5s
      timeout: 3s
      retries: 3
      start_period: 10s             # 3. время на старт без провалов
```

Nginx: две реплики и canary по хэшу адреса:

```nginx
upstream app_pool {
    server 127.0.0.1:8081 max_fails=2 fail_timeout=10s;   # 4. blue
    server 127.0.0.1:8082 max_fails=2 fail_timeout=10s;   # 5. green
}
split_clients "${remote_addr}" $app_upstream {            # 6. стабильная доля
    10%     green;                                        # 7. 10% трафика на новую версию
    *       blue;
}
server {
    listen 8080;
    location / {
        proxy_pass http://$app_upstream;
        proxy_next_upstream error timeout http_502;       # 8. переключение при ошибке
    }
}
```

---

## 4. Лабораторная работа

На VM, Nginx из М2 установлен, `app` из 6.7 работает. Перед лабой — снапшот.

### Шаг 1. Две реплики и upstream

```bash
cd ~/lab/app-delivery; SHA=$(cat /opt/app/.last_good)
docker run -d --name app-b1 -p 127.0.0.1:8081:8000 -e APP_VERSION="b1-$SHA" "app:$SHA"
docker run -d --name app-b2 -p 127.0.0.1:8082:8000 -e APP_VERSION="b2-$SHA" "app:$SHA"
sudo tee /etc/nginx/conf.d/rollout.conf >/dev/null <<'EOF'
upstream app_pool {
    server 127.0.0.1:8081 max_fails=2 fail_timeout=10s;
    server 127.0.0.1:8082 max_fails=2 fail_timeout=10s;
}
server {
    listen 8080;
    location / { proxy_pass http://app_pool; proxy_next_upstream error timeout http_502; }
}
EOF
sudo nginx -t && sudo systemctl reload nginx
for i in $(seq 1 4); do curl -s http://127.0.0.1:8080/health; echo; done
```

Ответы чередуются между `b1` и `b2` — есть что обновлять по одной реплике.

### Шаг 2. Rolling без ошибок

```bash
for port in 8081 8082; do
  name="app-b$([ "$port" = 8081 ] && echo 1 || echo 2)"
  docker rm -f "$name" >/dev/null
  docker run -d --name "$name" -p "127.0.0.1:$port:8000" -e APP_VERSION="new-$SHA" "app:$SHA"
  until curl -fsS "http://127.0.0.1:$port/health" >/dev/null; do sleep 0.5; done
  echo "$name обновлён"
done
```

Параллельно считайте коды ответов (в другом терминале):

```bash
( for i in $(seq 1 200); do curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/health; done \
  | sort | uniq -c )
```

Ожидаемо только `200`. Появились `502` — Nginx отправил запрос в убитую реплику: смотрите
`max_fails`/`fail_timeout` и порядок «сначала готовность, потом гасим старую».

### Шаг 3. Blue-green

```bash
sudo tee /etc/nginx/conf.d/rollout.conf >/dev/null <<'EOF'
upstream blue  { server 127.0.0.1:8081; }
upstream green { server 127.0.0.1:8082; }
map $arg_canary $target { default blue; "1" green; }
server {
    listen 8080;
    location / { proxy_pass http://$target; add_header X-Backend $target always; }
}
EOF
sudo nginx -t && sudo systemctl reload nginx
curl -s -D- -o /dev/null http://127.0.0.1:8080/health | grep -i x-backend
curl -s -D- -o /dev/null "http://127.0.0.1:8080/health?canary=1" | grep -i x-backend
```

Переключение среды — правка `map` на `green` и `reload`; откат — обратная правка, секунды.

### Шаг 4. Canary на 10%

```bash
sudo tee /etc/nginx/conf.d/rollout.conf >/dev/null <<'EOF'
upstream blue  { server 127.0.0.1:8081; }
upstream green { server 127.0.0.1:8082; }
split_clients "${remote_addr}" $target { 10% green; * blue; }
server {
    listen 8080;
    location / { proxy_pass http://$target; add_header X-Backend $target always; }
}
EOF
sudo nginx -t && sudo systemctl reload nginx
for i in $(seq 1 10); do curl -s -D- -o /dev/null http://127.0.0.1:8080/health | grep -i x-backend; done | sort | uniq -c
```

С одного адреса видна **одна** версия — это правильно: доля стабильна для клиента. Проверять надо с разных
адресов.

### Шаг 5. Graceful shutdown: 502 и его исчезновение

```bash
docker stop -t 1 app-b1
( for i in $(seq 1 50); do curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/health; done | sort | uniq -c )
docker run -d --name app-b1 -p 127.0.0.1:8081:8000 --stop-timeout 30 -e APP_VERSION="$SHA" "app:$SHA"
docker stop -t 30 app-b1 &
( for i in $(seq 1 50); do curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/health; done | sort | uniq -c )
wait
```

Первый прогон даёт `502`, второй — только `200`: приложение доработало запросы, Nginx успел переключиться.

### Шаг 6. Feature flag вместо деплоя

```bash
docker rm -f app-b2 >/dev/null
docker run -d --name app-b2 -p 127.0.0.1:8082:8000 -e FEATURE_NEW_UI=off -e APP_VERSION="$SHA" "app:$SHA"
curl -s "http://127.0.0.1:8080/health?canary=1"; echo
docker rm -f app-b2 >/dev/null
docker run -d --name app-b2 -p 127.0.0.1:8082:8000 -e FEATURE_NEW_UI=on -e APP_VERSION="$SHA" "app:$SHA"
curl -s "http://127.0.0.1:8080/health?canary=1"; echo
```

Фича включается переменной, без пересборки и нового SHA. Откат фичи — тоже переменная, секунды.

---
## 5. Частые ошибки новичков

1. **Rolling с одной репликой.** Пока единственный экземпляр перезапускается, сервис недоступен — это не
   rolling, а простой.
2. **`/health`, который всегда 200.** Не проверяет зависимости, поэтому трафик идёт в неготовое приложение.
3. **Нет graceful shutdown.** `docker stop` обрывает соединения — 502 при любом выкате.
4. **`stop_grace_period` меньше времени запроса.** SIGKILL приходит раньше, чем приложение доработало.
5. **Blue-green с общей БД и несовместимой схемой.** Откат «на секунду» ломается о миграцию.
6. **Canary по случайному числу на каждый запрос.** Один пользователь прыгает между версиями, метрики
   врут.
7. **Canary без метрик.** «Выглядит нормально» — не критерий; нужен порог ошибок и задержки.
8. **`reload` без `nginx -t`.** Синтаксическая ошибка — и переключение не произошло, а вы уверены, что да.
9. **Переключение без прогрева.** Новая версия получает весь трафик на холодном кэше и падает по таймауту.
10. **Флаги, которые не убирают.** Через год никто не знает, какие комбинации живые.

---

## 6. Сломай и почини

### Поломка 1: выкат даёт 502

```bash
docker rm -f app-b2 >/dev/null
( for i in $(seq 1 100); do curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/health; done \
  | sort | uniq -c ) &
docker rm -f -t 1 app-b1 >/dev/null
wait
```

Ожидаемо: часть ответов `502`, хотя «деплой прошёл».

**Разбор.** Осталась одна реплика, её убили без graceful shutdown — Nginx отправил запросы в закрытые
соединения. Вторая причина — `max_fails`/`fail_timeout`: бэкенд не исключается мгновенно.

**Лечение.** Две реплики минимум, graceful shutdown, `--stop-timeout` и порядок: поднять новую, дождаться
`/ready`, погасить старую.

```bash
docker run -d --name app-b1 -p 127.0.0.1:8081:8000 --stop-timeout 30 "app:$SHA"
until curl -fsS http://127.0.0.1:8081/ready; do sleep 0.5; done
```

### Поломка 2: canary не даёт эффекта

```bash
for i in $(seq 1 10); do curl -s -D- -o /dev/null http://127.0.0.1:8080/health | grep -i x-backend; done
```

Все ответы — `blue`, хотя в `split_clients` стоит `10%`.

**Разбор.** `split_clients` хэширует `$remote_addr`: с одного IP доля либо 0%, либо 100%. Это не баг, а
правильное поведение — ошибка в том, что долю проверяют с одного адреса.

**Лечение.** Проверять с разных адресов (или временно делить по cookie), а вывод делать по метрикам 5xx и
latency за период, а не по десяти запросам.

---
## 7. Контрольные вопросы

<details><summary>1. Чем rolling отличается от blue-green?</summary>

Rolling обновляет экземпляры по одному в одной среде. Blue-green держит две среды и переключает трафик
целиком: мгновенный откат, но двойные ресурсы.
</details>

<details><summary>2. Минимальное условие для rolling?</summary>

Две реплики минимум, health check и прокси, умеющий выводить бэкенд из rotation. С одной репликой это
простой, а не rolling.
</details>

<details><summary>3. Чем liveness отличается от readiness?</summary>

Liveness — «процесс жив», readiness — «готов принимать трафик»: проверяет зависимости и отвечает 503, пока
их нет.
</details>

<details><summary>4. Почему без graceful shutdown нет zero-downtime?</summary>

`docker stop` посылает SIGTERM и затем SIGKILL. Без обработчика текущие запросы обрываются, и клиент
получает 502 при любой стратегии.
</details>

<details><summary>5. Что задаёт `stop_grace_period`?</summary>

Время между SIGTERM и SIGKILL. Оно должно быть больше самого долгого запроса, иначе приложение не успеет
доработать.
</details>

<details><summary>6. Как сделать canary стабильным для клиента?</summary>

Делить по хэшу адреса или cookie, а не случайно на каждый запрос: иначе пользователь прыгает между
версиями, а метрики искажаются.
</details>

<details><summary>7. По каким метрикам останавливают canary?</summary>

Доля 5xx, задержка p95/p99 и бизнес-метрики против базовой линии. Порог задаётся заранее, иначе решение
«на глаз».
</details>

<details><summary>8. Зачем feature flags, если есть стратегии выката?</summary>

Флаг отделяет деплой от релиза: код в проде, фича выключена. Включить и отключить можно без отката
и пересборки.
</details>

<details><summary>9. Почему blue-green требует совместимой схемы БД?</summary>

Обе среды работают с одной базой: если схема несовместима со старой версией, откат переключением даст
ошибки. Нужны expand/contract из 6.7.
</details>

<details><summary>10. Что будет при `reload` Nginx с ошибкой в конфиге?</summary>

Nginx не применит конфиг и продолжит работать со старым, вернув ошибку. Поэтому `nginx -t` перед `reload`
обязателен.
</details>

---
## 8. Критерий готовности

- [ ] Объясняю rolling, blue-green и canary и когда какую стратегию выбирать.
- [ ] Rolling на двух репликах прошёл без единого 502.
- [ ] Blue-green переключается правкой upstream и `nginx -t && reload`, откат — обратной правкой.
- [ ] Canary настроен через `split_clients`, доля проверена с разных адресов.
- [ ] Воспроизвёл 502 при `docker stop` без graceful shutdown и убрал его.
- [ ] `stop_grace_period`/`--stop-timeout` больше времени обработки запроса.
- [ ] `/ready` проверяет зависимости и отдаёт 503, пока их нет.
- [ ] Feature flag включает и выключает фичу без пересборки образа.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.9. Секреты и OIDC](09-secrets-oidc.md).
