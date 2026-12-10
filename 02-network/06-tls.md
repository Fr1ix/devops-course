# 2.6. TLS и сертификаты

**5 часов · урок про HTTPS, который «не работает» по пяти разным причинам**

---

## 1. Зачем это

HTTPS сейчас везде, и почти все проблемы с ним выглядят одинаково: «браузер пишет, что соединение
не защищено». Причин может быть пять: истёк срок, не тот домен, неполная цепочка, самоподписанный
сертификат, старый протокол. Каждая лечится по-своему.

Плюс это нужно дальше по курсу: в М7 вы будете привязывать сертификат к балансировщику, в М9 —
ставить `cert-manager` в Kubernetes, в М11 — делать mTLS и разбирать supply chain. На собеседовании
junior DevOps спрашивают: «как работает HTTPS?», «что в сертификате важно?», «почему нельзя просто
взять self-signed?».

---

## 2. Теоретический базис

### Симметричное и асимметричное шифрование вместе

- **Асимметричное** (RSA/ECDSA): медленное, но решает проблему обмена ключами.
- **Симметричное** (AES/ChaCha20): быстрое, им шифруют данные.

TLS использует оба: на handshake договариваются о сессионном ключе (асимметрикой/ECDHE), дальше данные
шифруются симметрично.

**Forward secrecy** (ECDHE): компрометация долгосрочного ключа сервера не позволяет расшифровать
прошлый трафик. Поэтому ECDHE обязателен.

### Handshake (упрощённо, TLS 1.3)

```
клиент → ClientHello (версии, шифры, SNI=домен, key share)
сервер → ServerHello (выбранный шифр, key share), Certificate, CertificateVerify, Finished
клиент → Finished
```

TLS 1.3 — 1 RTT (и 0-RTT при повторном соединении). TLS 1.2 — 2 RTT.

`SNI` (Server Name Indication) — домен в открытом виде в ClientHello. По нему сервер выбирает
сертификат. Без SNI (старые клиенты) сервер отдаёт сертификат по умолчанию.

### Что в сертификате

| Поле | Зачем |
|---|---|
| **Subject Alternative Name (SAN)** | домены, для которых сертификат валиден. **Проверяется SAN, а не CN** |
| CN | историческое поле; современные клиенты смотрят SAN |
| Issuer / Subject | кто выдал / кому |
| Validity (notBefore/notAfter) | срок действия |
| Public Key | публичный ключ |
| Key Usage / EKU | для чего годен (serverAuth, clientAuth) |
| Serial | номер, для отзыва |

**SAN — самое важное.** Сертификат на `example.com` не подойдёт для `www.example.com`, если
`www` не в SAN. Wildcard `*.example.com` покрывает **один** уровень (`api.example.com`), но не
`a.b.example.com`.

### Цепочка доверия

```
leaf (ваш сертификат) → intermediate CA → root CA (в trust store ОС/браузера)
```

Сервер должен отдавать **leaf + intermediate**. Root обычно не отдаётся (он есть у клиента).
«Incomplete chain» — одна из самых частых ошибок: `curl` с системным CA может работать, а браузер
или Java-клиент — нет.

### Виды сертификатов

| Вид | Кто выдаёт | Браузер доверяет |
|---|---|---|
| Self-signed | вы сами | нет (предупреждение) |
| Локальный CA (`mkcert`) | вы, но CA установлен в trust store | да, на этой машине |
| DV (Let's Encrypt) | CA, проверка домена | да |
| OV/EV | CA, проверка организации | да (EV-индикация ушла из браузеров) |
| Wildcard / multi-SAN | CA, много имён | да |

### Let's Encrypt и ACME

Бесплатные сертификаты на 90 дней, продление автоматическое. Проверка владения доменом:

- **HTTP-01** — CA стучится на `http://домен/.well-known/acme-challenge/...` (нужен публичный 80);
- **DNS-01** — TXT-запись `_acme-challenge` (работает для wildcard и для сервисов без публичного 80);
- **TLS-ALPN-01** — через TLS на 443.

Почему в нашей VM Let's Encrypt не сработает: нужен публичный домен, смотрящий на публичный IP.
Локально используем `mkcert` (свой CA) — и это правильно: механизм тот же, доверие разное.

### mTLS

Обычный TLS: клиент проверяет сервер. mTLS: сервер тоже требует сертификат клиента. Применяется
в service mesh (Istio/Linkerd), zero trust, API между сервисами. В K8s — SVID/SPIFFE (обзорно).

### Частые ошибки браузера и что они значат

| Ошибка | Причина |
|---|---|
| `NET::ERR_CERT_DATE_INVALID` | истёк или «из будущего» |
| `ERR_CERT_COMMON_NAME_INVALID` | домен не в SAN |
| `ERR_CERT_AUTHORITY_INVALID` | подписан неизвестным CA (self-signed) |
| `ERR_CERT_REVOKED` | отозван |
| `ERR_SSL_PROTOCOL_ERROR` | не TLS на порту / несовместимые версии |
| «Неполная цепочка» (Java/Android) | сервер не отдал intermediate |

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `openssl s_client -connect host:443 -servername host` | показать handshake и цепочку |
| `openssl s_client -connect host:443 -servername host -showcerts` | + все сертификаты в PEM |
| `openssl s_client ... \| openssl x509 -noout -text` | разобрать лист |
| `openssl x509 -in cert.pem -noout -dates -subject -issuer` | срок и кто выдал |
| `openssl x509 -in cert.pem -noout -ext subjectAltName` | список SAN |
| `openssl verify -CAfile ca.pem cert.pem` | проверить подпись цепочкой |
| `openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 30 -subj "/CN=test"` | самоподписанный |
| `mkcert -install` | установить локальный CA в trust store |
| `mkcert mysite.test "*.mysite.test"` | выпустить сертификат |
| `curl -vI https://host` | проверить TLS и код |
| `curl --cacert ca.pem https://host` | проверить с конкретным CA |
| `curl -k https://host` | **игнорировать** проверку (только для тестов) |
| `echo \| openssl s_client -connect host:443 2>/dev/null \| grep 'Protocol\|Cipher'` | версия и шифр |

Установка: `sudo apt install -y openssl mkcert` (mkcert есть в Ubuntu 24.04; если нет — из релизов).

---

## 4. Лабораторная работа

### Шаг 1. Посмотреть handshake на реальном сайте

```bash
openssl s_client -connect example.com:443 -servername example.com < /dev/null 2>/dev/null | head -25
```

Найдите: `Protocol: TLSv1.3`, `Cipher`, строку `Verify return code: 0 (ok)`, и блок `Certificate chain`
(сколько сертификатов отдал сервер).

Разбор листа:

```bash
openssl s_client -connect example.com:443 -servername example.com < /dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates -ext subjectAltName
```

### Шаг 2. Свой локальный CA и сертификат

```bash
mkcert -install                       # установит CA в системный trust store
mkdir -p ~/lab/tls && cd ~/lab/tls
mkcert -key-file mysite.key -cert-file mysite.crt mysite.test "*.mysite.test"
ls -l
openssl x509 -in mysite.crt -noout -subject -issuer -ext subjectAltName
openssl x509 -in mysite.crt -noout -dates
```

**Проверьте глазами:** в SAN есть `DNS:mysite.test` и `DNS:*.mysite.test`, а issuer — ваш локальный CA.

### Шаг 3. Самоподписанный «вручную» и в чём разница

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 30 \
  -keyout self.key -out self.crt -subj "/CN=selfsigned.test" 2>/dev/null

openssl x509 -in self.crt -noout -ext subjectAltName   # SAN отсутствует!
```

Это важное открытие: у сертификата, созданного «по старинке» через `-subj`, **нет SAN**. Современные
клиенты такой сертификат не примут, даже если CN совпадает.

Сравните:

```bash
openssl verify self.crt        # ошибка: self-signed certificate
openssl verify mysite.crt      # ok (CA установлен через mkcert -install)
```

### Шаг 4. Поднять HTTPS и проверить разными способами

Нужен веб-сервер. Проще всего — `openssl s_server`:

```bash
cd ~/lab/tls
# терминал 1: HTTPS-сервер на 9443
openssl s_server -accept 9443 -cert mysite.crt -key mysite.key -www &

# терминал 2
curl -s -o /dev/null -w "%{http_code}\n" --resolve mysite.test:9443:127.0.0.1 https://mysite.test:9443/
curl -s -o /dev/null -w "%{http_code}\n" -k https://127.0.0.1:9443/      # без проверки — работает
curl -s -o /dev/null https://127.0.0.1:9443/ || echo "ошибка проверки (ожидаемо)"
```

Разберите второй и третий вариант: почему `-k` работает, а без него — ошибка (сертификат выдан
на `mysite.test`, а подключились к `127.0.0.1`; плюс проверка имени).

Остановите сервер: `kill %1` (или `pkill -f s_server`).

### Шаг 5. Увидеть неполную цепочку

```bash
openssl s_client -connect example.com:443 -servername example.com -showcerts < /dev/null 2>/dev/null \
  | grep -E '^ *[0-9]+ s:|i:'
```

Сервер отдаёт leaf и intermediate. Если бы отдал только leaf, получилось бы:

```bash
openssl s_client -connect host:443 < /dev/null 2>/dev/null | grep 'Verify return code'
# Verify return code: 21 (unable to verify the first certificate)
```

Это самая частая проблема у клиентов, которым нужен intermediate (Java, Android, некоторые SDK).
`curl` с системным CA может при этом работать — потому что цепочка добирается из trust store.

### Шаг 6. Проверить срок и продление

```bash
openssl x509 -in mysite.crt -noout -enddate
openssl s_client -connect example.com:443 -servername example.com < /dev/null 2>/dev/null \
  | openssl x509 -noout -enddate
```

Посчитайте, сколько дней осталось. В проде на это должен быть **алерт**, а не «вспомнили».
В М12 сделаем алерт на 21 день до истечения — это один из обязательных SRE-алертов.

### Шаг 7. Собрать шпаргалку ошибок

В `notes/02-network/05-tls.md` — таблица «ошибка → причина → как починить» по 6 ошибкам из раздела 2
(истёк, не тот домен, неизвестный CA, неполная цепочка, отозван, протокол). Это будет нужно в 2.7,
когда Nginx начнёт отдавать ошибки TLS.

---

## 5. Частые ошибки новичков

1. **`curl -k` в продакшене.** Отключает проверку сертификата — вы не узнаете, что сертификат истёк
   или подменён. Только для локальных тестов.
2. **Сертификат без SAN.** CN уже не проверяется современными клиентами. Всегда SAN.
3. **Wildcard «на два уровня».** `*.example.com` не покрывает `a.b.example.com`.
4. **Не отдавать intermediate.** Работает у `curl`, ломается у Java/Android/старых клиентов.
5. **Забыть `-servername` при проверке.** Без SNI сервер отдаст другой сертификат — и вы будете
   отлаживать не то.
6. **Самоподписанный сертификат «для прода».** Клиенты не доверяют; исключение — внутренние сети,
   где CA распространён централизованно.
7. **Продление вручную.** Сертификаты живут 90 дней (LE) и сокращаются дальше; автопродление
   обязательно, плюс алерт.
8. **Широкие права на приватный ключ.** Ключ — `600` и владелец-сервис; иначе его прочитает кто угодно.
9. **Проверять только браузером.** Браузер прощает то, что не прощает SDK: цепочку, TLS 1.0 и т.п.
10. **Путать «шифрование» и «доверие».** Self-signed тоже шифрует трафик; проблема в аутентификации
    сервера.

---

## 6. Сломай и почини

### Поломка 1: сертификат без SAN

1. Используйте `self.crt` из шага 3 (без SAN) для `s_server`.
2. Подключитесь с `--resolve` и проверкой:

```bash
openssl s_server -accept 9444 -cert self.crt -key self.key -www &
curl --resolve selfsigned.test:9444:127.0.0.1 https://selfsigned.test:9444/ ; echo "exit=$?"
```

Ожидаемо: ошибка проверки — «self-signed certificate» или «no alternative certificate subject name».

3. «Лечение» в реальности: перевыпустить с SAN (`openssl req -addext "subjectAltName=DNS:..."` или
   `mkcert`), а не отключать проверку.

### Поломка 2: истечение срока (симуляция)

Настоящий сертификат «из прошлого» можно сделать так:

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 1 \
  -keyout short.key -out short.crt \
  -subj "/CN=short.test" -addext "subjectAltName=DNS:short.test"
```

Через сутки он станет невалидным. Проверьте даты:

```bash
openssl x509 -in short.crt -noout -dates
```

**Вывод:** срок — самая частая причина «внезапно отвалилось»; единственное лечение — автоматизация
продления и алерт за 21/7 дней.

---

## 7. Контрольные вопросы

<details><summary>1. Как работает HTTPS в двух словах?</summary>

Handshake: клиент и сервер договариваются о ключе (ECDHE), сервер предъявляет сертификат, клиент
проверяет его цепочкой до доверенного CA и имя в SAN. Дальше данные шифруются симметрично.
</details>

<details><summary>2. Что проверяет клиент в сертификате?</summary>

Подпись цепочкой до доверенного CA, срок действия, соответствие имени (SAN), иногда отзыв и назначение
(EKU).
</details>

<details><summary>3. Почему SAN важнее CN?</summary>

Современные клиенты (браузеры, curl, Java) игнорируют CN и проверяют только SAN. Сертификат с CN без
SAN считается невалидным.
</details>

<details><summary>4. Что такое цепочка доверия и почему «неполная цепочка» ломает?</summary>

Leaf → intermediate → root. Сервер должен отдать leaf+intermediate; root есть у клиента. Если
intermediate не отдан, клиент не может построить цепочку (Java/Android падают, curl может «добрать»
из хранилища).
</details>

<details><summary>5. Почему Let's Encrypt не выпустит сертификат на localhost?</summary>

ACME требует доказать контроль над доменом: HTTP-01 (публичный 80), DNS-01 (TXT) или TLS-ALPN.
Для `localhost`/приватного IP это невозможно. Локально — `mkcert`.
</details>

<details><summary>6. Чем HTTP-01 отличается от DNS-01?</summary>

HTTP-01 — CA запрашивает файл на порту 80 вашего домена; DNS-01 — TXT-запись `_acme-challenge`.
DNS-01 работает для wildcard и там, где нет публичного 80.
</details>

<details><summary>7. Что такое mTLS и где применяется?</summary>

Взаимная аутентификация: клиент тоже предъявляет сертификат. Применяется в service mesh, zero trust,
межсервисных API.
</details>

<details><summary>8. Почему `curl -k` опасен?</summary>

Отключает проверку сертификата: принимает self-signed, просроченные и подменённые. В проде это
маскирует MITM и истечение срока.
</details>

<details><summary>9. Что такое SNI и зачем `-servername` при проверке?</summary>

Домен в ClientHello, по которому сервер выбирает сертификат (виртуальные хосты на одном IP).
Без `-servername` `openssl s_client` может получить сертификат по умолчанию и вы будете отлаживать
не тот сайт.
</details>

<details><summary>10. Почему сертификаты «внезапно» отваливаются и как это предотвратить?</summary>

Истекает срок (90 дней у LE, сокращается дальше). Предотвращение: автопродление (certbot/cert-manager)
+ алерт за 21/7 дней + тест продления.
</details>

<details><summary>11. Шифрует ли трафик self-signed сертификат?</summary>

Да, шифрование работает. Проблема не в шифровании, а в аутентификации: клиент не может убедиться,
что сервер — тот, за кого себя выдаёт.
</details>

<details><summary>12. Где хранить приватный ключ?</summary>

На сервере с правами `600` и владельцем-сервисом; в K8s — Secret (лучше — внешний менеджер секретов),
не в Git. В контейнер монтировать read-only.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю handshake TLS 1.3 и роль ECDHE (forward secrecy).
- [ ] Читаю сертификат: SAN, срок, issuer, цепочка (`openssl x509`/`s_client`).
- [ ] Выпустил локальный сертификат через `mkcert` и проверил, что он валиден (`openssl verify`).
- [ ] Показал, что сертификат без SAN не принимается современным клиентом.
- [ ] Объясняю, почему `-k` только для тестов и что именно он отключает.
- [ ] Понимаю, где нужен DNS-01 и почему для wildcard — только он.
- [ ] Собрал шпаргалку ошибок TLS в `notes/02-network/05-tls.md`.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [2.7. Nginx как reverse proxy](07-nginx.md) — самый практичный урок модуля.
