# 7.7. Балансировщик, домен и TLS

**7 часов · одна точка входа, один сертификат, ноль «сайт не открывается»**

---

## 1. Зачем это

Пока приложение доступно по IP, у вас нет ни домена, ни HTTPS, ни возможности пережить падение VM. Балансировщик приложений (ALB) решает три задачи сразу: принимает трафик на один адрес, распределяет его по нескольким бэкендам и терминирует TLS. Дальше приложение можно пересоздавать, не меняя DNS.

TLS в облаке почти всегда живёт на балансировщике, а не на VM: сертификат продлевает managed-сервис, ключ не лежит на сервере, внутри сети трафик идёт по HTTP. Самая частая причина «сертификат не выпускается» — DNS: пока домен не делегирован и нет валидационной записи, сертификат остаётся в `VALIDATING`.

---

## 2. Теоретический базис

### L4 и L7

| | Network Load Balancer (L4) | Application Load Balancer (L7) |
|---|---|---|
| Что видит | IP и порт | HTTP: хост, путь, заголовки |
| Что умеет | распределять TCP/UDP | маршрутизация, TLS, редиректы |
| Когда | базы, не-HTTP протоколы | веб-приложения и API |

### Проверки здоровья

Health check — HTTP-запрос к бэкенду, например `GET /health` каждые 2 секунды. Не ответил `2xx` — цель `UNHEALTHY`, трафик на неё не идёт; нездоровы все — клиент получает `503`. Поэтому `/health` отвечает `200` быстро и без тяжёлых зависимостей: проверка «есть ли база» выкинет все бэкенды, когда база моргнёт.

### TLS и Certificate Manager

Сертификат выпускает Certificate Manager: Let's Encrypt с DNS-валидацией и автопродлением. Порядок: создать сертификат → получить CNAME `_acme-challenge.<домен>` → добавить его в делегированную зону → дождаться `ISSUED` → привязать к обработчику 443. Пока домен не делегирован, валидация не пройдёт: Let's Encrypt проверяет запись через публичный DNS.

### DNS

A-запись указывает на публичный IP балансировщика, а не на IP VM: иначе при пересоздании машины сайт отваливается. TTL задаёт время кэширования, и на время переезда его снижают заранее.

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc alb load-balancer create <n> --network-name <net> --location subnet-name=<s>,zone=<z>` | создать ALB в подсетях | точка входа |
| `yc alb load-balancer add-listener <n> --listener-name <l> --http-router-id <r> --external-ipv4-endpoint port=80` | обработчик 80 | приём HTTP |
| `yc alb target-group create <n> --location ...` | целевая группа | список бэкендов |
| `yc alb backend-group create <n>` | группа бэкендов | health check и порт |
| `yc alb backend-group add-http-backend --backend-group-name <bg> --name <b> --port 80 --target-group-id <tg> --http-healthcheck port=80,path=/health,interval=2s,timeout=1s` | добавить бэкенд | проверка здоровья |
| `yc alb http-router create <n>` | HTTP-роутер | маршрутизация по домену |
| `yc alb virtual-host create <n> --http-router-name <r>` | виртуальный хост | домен |
| `yc alb load-balancer list` | балансировщики и IP | найти адрес для DNS |
| `yc certificate-manager certificate request --name <n> --domains <d> --challenge-type dns` | выпустить сертификат | HTTPS |
| `yc certificate-manager certificate get --name <n>` | статус и валидация | не гадать, почему не выпускается |
| `yc dns zone create --name <n> --zone <domain.>` | зона | управление DNS |
| `yc dns zone add-records --name <n> --record "app 300 A <ip>"` | A-запись | домен → балансировщик |
| `curl -I https://<домен>` | проверить HTTPS | конечная проверка |

---

## 4. Лабораторная работа

> **Перед лабораторной.** Платные: балансировщик (по часам), сертификат (бесплатный, домен — нет), VM. Домен нужен настоящий: на `example.com` сертификат не выпустят. Нет облака или домена — опишите ALB, DNS и сертификат в Terraform, прогоните `terraform plan` и разберите шаги по документации. Грант/free tier покрывает часы, не сутки; уборка обязательна.

### Шаг 1. Приложение с health check

На `web-vm`:

```bash
sudo tee /etc/nginx/sites-available/app > /dev/null <<'EOF'
server {
    listen 80;
    location / { return 200 "hello from alb\n"; }
    location /health { access_log off; return 200 "ok\n"; }
}
EOF
sudo ln -sf /etc/nginx/sites-available/app /etc/nginx/sites-enabled/app
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
curl -s localhost/health
```

**Проверка:** `ok` локально. Если тут нет — балансировщик не поможет.

### Шаг 2. Группа безопасности

```bash
yc vpc security-group update-rules web-sg --add-rule \
  "direction=ingress,port=80,protocol=tcp,v4-cidrs=[10.10.0.0/16]"
```

**Проверка:** health check идёт с адресов балансировщика в вашей сети, поэтому 80 открыт для подсетей VPC, а не только для вашего IP.

### Шаг 3. Целевая группа и группа бэкендов

```bash
yc alb target-group create app-tg --location subnet-name=app-a,zone=ru-central1-a \
  --target subnet-id=<id-app-a>,ip-address=<внутренний-ip-web-vm>
yc alb backend-group create app-bg
yc alb backend-group add-http-backend --backend-group-name app-bg --name web \
  --port 80 --target-group-id <id-app-tg> \
  --http-healthcheck port=80,path=/health,healthy-threshold=2,unhealthy-threshold=3,timeout=1s,interval=2s
```

**Проверка:** `yc alb backend-group get app-bg` показывает бэкенд и health check.

### Шаг 4. Балансировщик и обработчик

```bash
yc alb load-balancer create app-lb --network-name cloud-net \
  --location subnet-name=app-a,zone=ru-central1-a \
  --location subnet-name=app-b,zone=ru-central1-b
yc alb http-router create app-router
yc alb virtual-host create app-host --http-router-name app-router
yc alb virtual-host append-http-route app-host --http-router-name app-router \
  --route-name main --path-prefix / --backend-group-name app-bg
yc alb load-balancer add-listener app-lb --listener-name http \
  --http-router-id <id-app-router> --external-ipv4-endpoint port=80
```

**Проверка:** у балансировщика есть публичный IP; `curl -H 'Host: app.example.com' http://<ip>/health` отдаёт `ok`.

### Шаг 5. DNS-запись на балансировщик

```bash
yc dns zone create --name app-zone --zone example.com.
yc dns zone add-records --name app-zone --record "app 300 A <ip-балансировщика>"
yc dns zone list-records --name app-zone
```

**Проверка:** запись на IP балансировщика (не VM). У регистратора NS-серверы зоны делегированы; `dig +short app.example.com` отвечает этим IP.

### Шаг 6. Сертификат

```bash
yc certificate-manager certificate request --name app-cert \
  --domains app.example.com --challenge-type dns
yc certificate-manager certificate get --name app-cert
```

**Проверка:** в выводе есть статус и валидационная запись `_acme-challenge`. Добавьте её в зону:

```bash
yc dns zone add-records --name app-zone \
  --record "_acme-challenge.app 300 CNAME <значение-из-вывода>."
```

Повторяйте `certificate get`, пока статус не станет `ISSUED`.

### Шаг 7. HTTPS и редирект

В консоли: у балансировщика добавьте обработчик 443 с сертификатом `app-cert` и тот же HTTP-роутер; в роутере добавьте маршрут-редирект с 80 на 443.

```bash
curl -I http://app.example.com
curl -I https://app.example.com
openssl s_client -connect app.example.com:443 -servername app.example.com </dev/null | openssl x509 -noout -dates -subject
```

**Проверка:** `301` с HTTP на HTTPS, `200` по HTTPS, сертификат на нужный домен и не просрочен.

### Шаг 8. Уборка

Удаляйте в обратном порядке: балансировщик, роутер, группа бэкендов, целевая группа, сертификат.

```bash
yc alb load-balancer delete --name app-lb
yc alb http-router delete --name app-router
yc alb backend-group delete --name app-bg
yc alb target-group delete --name app-tg
yc certificate-manager certificate delete --name app-cert
```

**Проверка:** `yc alb load-balancer list` пуст, балансировщик не тарифицируется.

---

## 5. Частые ошибки новичков

1. **Health check на `/` с редиректом.** Бэкенд отдаёт `301`, проверка ждёт `200` — все цели нездоровы.
2. **A-запись на IP VM.** При пересоздании VM сайт отваливается; запись должна указывать на балансировщик.
3. **Домен не делегирован.** Сертификат висит в `VALIDATING`, сколько ни ждать.
4. **Забыли валидационную CNAME.** То же самое: Let's Encrypt не видит подтверждения.
5. **SG не пускает health check.** Балансировщик не может достучаться до VM: `503` при живом приложении.
6. **TLS терминируется на балансировщике, а приложение редиректит на HTTP.** Бесконечный редирект; приложение должно уважать `X-Forwarded-Proto`.
7. **Один обработчик без сертификата на 443.** Клиент получает ошибку TLS.
8. **Балансировщик в одной подсети.** Потеря зоны — потеря сервиса; нужны две-три локации.
9. **Порт бэкенда не совпадает.** Health check на 80, приложение на 8080 — все цели `UNHEALTHY`.
10. **TTL 3600 на время переезда.** Старый IP живёт в кэшах час; TTL снижают заранее.

---

## 6. Сломай и почини

### Поломка 1: балансировщик отдаёт 503

```bash
# на VM: health check начинает отвечать 404
sudo sed -i 's|location /health { access_log off; return 200 "ok\\n"; }|location /health { return 404; }|' /etc/nginx/sites-available/app
sudo nginx -t && sudo systemctl reload nginx
yc alb load-balancer target-states app-lb
```

**Симптом:** `curl http://app.example.com/health` → `503`, приложение локально живо.

**Разбор:** health check ждёт `200`, получает `404`; все цели `UNHEALTHY`. Либо не тот путь, либо SG, либо порт.

**Лечение:** вернуть `200` на `/health` и дождаться, пока цели станут `HEALTHY`.

```bash
sudo sed -i 's|location /health { return 404; }|location /health { access_log off; return 200 "ok\\n"; }|' /etc/nginx/sites-available/app
sudo nginx -t && sudo systemctl reload nginx
```

**Вывод:** `503` от ALB — это всегда «нет здоровых целей». Смотрите `target-states`, а не логи приложения.

### Поломка 2: сертификат не выпускается

**Симптом:** `certificate get` часами показывает `VALIDATING`.

**Разбор:** либо домен не делегирован на NS зоны, либо нет `_acme-challenge` CNAME, либо он указывает не туда, либо зона не та, где вы добавили запись.

**Лечение:** сверить делегирование и запись.

```bash
dig +short NS example.com
dig +short _acme-challenge.app.example.com CNAME
yc certificate-manager certificate get --name app-cert --format yaml | grep -A10 challenges
```

**Вывод:** сертификат — это DNS-задача. Пока `dig` снаружи не показывает запись, `ISSUED` не появится.

---

## 7. Контрольные вопросы

<details><summary>1. Чем L7-балансировщик отличается от L4?</summary>

L7 видит HTTP и умеет маршрутизировать по домену и пути, терминировать TLS и редиректить. L4 работает с IP и портом.
</details>

<details><summary>2. Зачем нужен HTTP-роутер?</summary>

Он связывает домен и путь с группой бэкендов: по какому хосту и какому URL куда идти.
</details>

<details><summary>3. Что проверяет health check?</summary>

Отвечает ли бэкенд ожидаемым кодом по заданному пути и порту. Нездоровые цели исключаются из балансировки.
</details>

<details><summary>4. Почему A-запись указывает на балансировщик, а не на VM?</summary>

Балансировщик — постоянная точка входа; VM можно пересоздать, DNS при этом не меняется.
</details>

<details><summary>5. Где живёт TLS-сертификат?</summary>

На балансировщике. Внутри сети трафик идёт по HTTP, ключ на VM не хранится.
</details>

<details><summary>6. Почему сертификат в статусе `VALIDATING`?</summary>

Не пройдена DNS-валидация: домен не делегирован, нет CNAME `_acme-challenge` или он добавлен в чужую зону.
</details>

<details><summary>7. Откуда берётся 503 на балансировщике?</summary>

Нет здоровых целей: health check не проходит, порт не тот, SG блокирует или приложение не отвечает.
</details>

<details><summary>8. Зачем две-три локации у балансировщика?</summary>

Чтобы потеря зоны не роняла сервис: узлы балансировщика живут в разных зонах.
</details>

<details><summary>9. Что такое `X-Forwarded-Proto`?</summary>

Заголовок, которым прокси сообщает приложению исходную схему. Без него приложение может редиректить на HTTP и зациклиться.
</details>

<details><summary>10. Почему TTL снижают заранее?</summary>

Кэши держат старый адрес до истечения TTL. Снизив его заранее, вы сокращаете окно, когда часть клиентов идёт не туда.
</details>

---

## 8. Критерий готовности

- [ ] Приложение отвечает `200` на `/health` локально по IP.
- [ ] SG пропускает health check из подсетей VPC.
- [ ] Создал целевую группу и группу бэкендов с HTTP-проверкой.
- [ ] Создал балансировщик в двух зонах и обработчик 80.
- [ ] Направил A-запись на IP балансировщика, проверил `dig`.
- [ ] Довёл сертификат до `ISSUED` через CNAME.
- [ ] Включил HTTPS и редирект 80→443, проверил `curl -I` и `openssl`.
- [ ] Воспроизвёл `503` и объяснил диагностику.
- [ ] Снёс балансировщик, роутер, группы и сертификат.

### Погасить ресурсы

Платные: балансировщик, публичный IP, VM. Удаляйте: обработчики → балансировщик → роутер → группа бэкендов → целевая группа. Сертификат бесплатный, но удалите и его. Проверка: `yc alb load-balancer list` пуст, `yc certificate-manager certificate list` без `app-cert`. DNS-зону удалите, если она публичная: она тарифицируется.

**Дальше:** [7.8. Стоимость, бюджет и уборка](08-cost-budget.md).
