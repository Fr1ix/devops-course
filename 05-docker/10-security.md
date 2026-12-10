# 5.10. Безопасность образа и рантайма

**7 часов · минимум привилегий, минимум CVE, ноль секретов в слоях**

---

## 1. Зачем это

Образ, собранный «чтобы работало», несёт три подарка атакующему: процесс от root, полный набор capabilities и десятки CVE из базового слоя. Одной уязвимости в приложении достаточно, чтобы контейнер стал точкой входа.

Безопасность контейнера складывается из двух частей. **Образ**: меньше пакетов, свежие версии, non-root, никаких секретов в слоях. **Рантайм**: сброшенные capabilities, `no-new-privileges`, seccomp, read-only ФС, лимиты. Для джуна это норма: в вакансиях прямо пишут «сканирование образов, non-root, секреты не в образе».

На собеседовании спрашивают: «почему контейнер от root — плохо», «что делает `--cap-drop=ALL`», «как найти CVE в образе», «как передать секрет при сборке, чтобы он не остался в слое». В М6 это станет шагом пайплайна, в М11 — security gates и SBOM.

---

## 2. Теоретический базис

### Из чего складывается поверхность атаки

| Источник | Пример | Что делать |
|---|---|---|
| базовый образ | 200 пакетов в `ubuntu:24.04` | slim/alpine/distroless, фиксация digest |
| обвязка сборки | gcc, git, curl в финальном слое | multi-stage |
| секреты | токен в `ARG`, `.env` в `COPY . .` | BuildKit secrets, `.dockerignore` |
| процесс | root, все capabilities | `USER`, `--cap-drop`, `no-new-privileges` |

### Минимум привилегий

`USER` в Dockerfile — база. Дальше рантайм:

```bash
docker run --read-only --cap-drop=ALL --cap-add=NET_BIND_SERVICE \
  --security-opt no-new-privileges -u 10001:10001 -p 8080:8000 app:1
```

| Флаг | Что механически делает |
|---|---|
| `-u 10001:10001` | процесс не получает UID 0; права проверяются по числам |
| `--cap-drop=ALL` | обнуляет набор capabilities, с которым ядро разрешает привилегированные операции |
| `--cap-add=NET_BIND_SERVICE` | возвращает только право слушать порт < 1024 |
| `--security-opt no-new-privileges` | запрещает повышение прав через setuid-бинарники (`sudo`, `su`) |
| `--read-only` | корневая ФС монтируется ro; запись — только в tmpfs/volume |

Docker по умолчанию даёт около 14 capabilities — больше, чем нужно большинству приложений. `DAC_OVERRIDE` позволяет игнорировать права файлов, `NET_RAW` — сырые сокеты.

```bash
docker run --rm alpine grep Cap /proc/self/status
docker run --rm --cap-drop=ALL alpine grep Cap /proc/self/status
```

`CapEff` — эффективный набор в hex; после `--cap-drop=ALL` он нулевой.

### seccomp и почему он ломает «безобидное»

Профиль по умолчанию возвращает `EPERM` на опасные вызовы (`mount`, `ptrace`, `unshare`). Приложение, которому нужен `unshare`, получит `Operation not permitted`, хотя в VM работало. Лечение — точечный профиль, а не `seccomp=unconfined`: `unconfined` снимает защиту целиком и в проде недопустим.

### Секреты и слои

Всё, что попало в слой, остаётся в образе навсегда — даже если следующим `RUN` вы удалили файл.

```bash
docker history --no-trunc app:1 | grep -i -E "token|password"
docker run --rm app:1 env | grep -i pass
```

Правильные способы:

1. **Build-time секрет** — `RUN --mount=type=secret,id=npmrc`, файл живёт только на время шага.
2. **Runtime секрет** — файл тома или `/run/secrets`, секрет-менеджер (Vault, SOPS).
3. **Никогда** — `ARG TOKEN`, `ENV TOKEN`, `COPY .env` (всё это остаётся в истории и config).

`docker compose` умеет `secrets:` — файл монтируется в `/run/secrets/<name>`, а не в переменную, которую видно в `inspect`.

### Сканирование

| Инструмент | Что делает |
|---|---|
| `trivy image app:1` | CVE в пакетах ОС и зависимостях, JSON/SARIF вывод |
| `trivy fs .` | секреты и misconfig в файлах проекта |
| `docker scout cves app:1` | CVE с рекомендациями по базе |
| `trivy image --format cyclonedx` | SBOM для аудита и подписи |

В CI важен не отчёт, а **порог**: `--severity HIGH,CRITICAL --exit-code 1`. Иначе сканирование есть, а гейта нет. `--ignore-unfixed` — осознанное исключение, а не привычка.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker run -u 10001:10001 image` | процесс запускается без UID 0; файлы создаются от 10001 |
| `docker run --cap-drop=ALL --cap-add=NET_BIND_SERVICE image` | ядро выдаёт только право bind на порт < 1024 |
| `docker run --security-opt no-new-privileges image` | setuid-бинарники не могут повысить права |
| `docker run --security-opt seccomp=default.json image` | применяется явный фильтр syscall вместо встроенного |
| `docker history --no-trunc image \| grep -i token` | ищет секреты в слоях и командах сборки |
| `trivy image --severity HIGH,CRITICAL --exit-code 1 app:1` | сканирует и возвращает 1 при находках — гейт для CI |
| `docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy image app:1` | сканирование без установки Trivy на хост |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/security && cd ~/lab/security
```

### Шаг 1. Два образа: root и non-root

```bash
printf 'FROM python:3.12-slim\nCMD ["sleep","infinity"]\n' > Dockerfile.root
printf 'FROM python:3.12-slim\nUSER 10001\nCMD ["sleep","infinity"]\n' > Dockerfile.user
docker build -f Dockerfile.root -t app:root .
docker build -f Dockerfile.user -t app:user .
docker run -d --name rooted app:root && docker run -d --name unpriv app:user
docker exec rooted id; docker exec unpriv id
```

**Проверка:** `uid=0(root)` у первого, `uid=10001` у второго.

### Шаг 2. Capabilities

```bash
docker exec rooted grep Cap /proc/self/status
docker run --rm --cap-drop=ALL alpine grep Cap /proc/self/status
docker run --rm --cap-drop=ALL --cap-add=NET_BIND_SERVICE alpine grep Cap /proc/self/status
```

**Проверка:** `CapEff` у обычного контейнера непустой, после `--cap-drop=ALL` — нули, с добавкой — только `cap_net_bind_service` (0x400).

### Шаг 3. seccomp ломает `unshare`

```bash
docker run --rm alpine unshare -U true; echo "код: $?"
docker run --rm --security-opt seccomp=unconfined alpine unshare -U true; echo "код: $?"
```

**Проверка:** первая команда — `Operation not permitted` (профиль по умолчанию), вторая работает. Фильтр реально включён, и его отключение — осознанное решение.

### Шаг 4. Секрет в слое и BuildKit

```bash
printf 'FROM alpine\nARG TOKEN\nRUN echo "using $TOKEN" > /dev/null\nCMD ["sleep","infinity"]\n' > Dockerfile.secret
docker build --build-arg TOKEN=super-secret -f Dockerfile.secret -t app:leak .
docker history --no-trunc app:leak | grep -i "super-secret"
```

**Проверка:** секрет виден в истории — образ скомпрометирован навсегда, даже если слой потом «удалить».

```bash
printf 'FROM alpine\nRUN --mount=type=secret,id=token cat /run/secrets/token > /dev/null\nCMD ["sleep","infinity"]\n' > Dockerfile.ok
printf 'super-secret' > token.txt
DOCKER_BUILDKIT=1 docker build --secret id=token,src=token.txt -f Dockerfile.ok -t app:noleak .
docker history --no-trunc app:noleak | grep -i "super-secret"; echo "код: $?"
```

**Проверка:** `grep` ничего не находит — секрет был доступен только во время `RUN`.

### Шаг 5. Trivy: сравнить базы

```bash
for img in alpine:3.20 python:3.12 python:3.12-slim; do
  echo "== $img"
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
    aquasec/trivy:latest image --severity HIGH,CRITICAL --quiet "$img" | tail -8
done
```

**Проверка:** у `python:3.12` находок больше, чем у `-slim` и `alpine`; таблица «база — HIGH — CRITICAL» заполнена.

### Шаг 6. Уборка

```bash
docker rm -f rooted unpriv 2>/dev/null
docker rmi app:leak app:root app:user 2>/dev/null
```

Запишите в журнал: какие находки Trivy оказались ложными и что вы сделали с настоящими.

---

## 5. Частые ошибки новичков

1. **`USER` только в Dockerfile.** `docker run -u 0` перекрывает его молча; проверять надо запуск, а не файл.
2. **`--privileged` «чтобы заработало».** Даёт все capabilities и доступ к устройствам; почти всегда есть точечная замена.
3. **`--cap-drop=ALL` без анализа.** Приложение не стартует, и новичок возвращает полный набор вместо нужных трёх capabilities.
4. **`seccomp=unconfined` в проде.** Снимает фильтр целиком: `mount`, `ptrace` и прочее становятся доступны.
5. **Секрет в `ARG` или `ENV`.** Остаётся в `history` и `inspect` навсегда; ротация не поможет — образ уже разошёлся.
6. **`COPY .env`.** Файл попадает в слой, даже если приложение его не читает.
7. **Скан без порога.** Отчёт есть, пайплайн зелёный, CVE живут: нужен `--exit-code 1` и severity.
8. **Секреты в `docker inspect`.** `-e PASSWORD=...` виден в `inspect` и `/proc/<pid>/environ`; нужен файл или секрет-менеджер.

---

## 6. Сломай и почини

### Поломка 1: nginx не стартует после `--cap-drop=ALL`

```bash
docker run -d --name capbroken --cap-drop=ALL -p 8080:80 nginx:1.27-alpine
docker logs capbroken 2>&1 | tail -5
docker inspect -f '{{.State.ExitCode}}' capbroken
```

**Симптом:** контейнер сразу завершается, в логах — `chown("/var/cache/nginx/...") failed (1: Operation not permitted)`.

**Разбор:** nginx от root занимает порт 80, делает `chown` кэша и переходит на `nginx`-пользователя. Все три операции требуют `CHOWN`, `SETUID`, `NET_BIND_SERVICE`, а вы их отняли.

**Лечение:** вернуть ровно нужные:

```bash
docker run -d --name capok --cap-drop=ALL --cap-add=CHOWN --cap-add=SETUID \
  --cap-add=SETGID --cap-add=NET_BIND_SERVICE -p 8080:80 nginx:1.27-alpine
```

Либо взять non-root образ и слушать 8080 без привилегий. Проверка: `docker ps` — `Up`, `curl 127.0.0.1:8080` — `200`.

### Поломка 2: секрет остался в образе

```bash
printf 'FROM alpine\nARG DB_PASS\nENV DB_PASS=$DB_PASS\nCMD ["sleep","infinity"]\n' > Dockerfile.leak2
docker build --build-arg DB_PASS=hunter2 -f Dockerfile.leak2 -t app:leak2 .
docker history --no-trunc app:leak2 | grep hunter2
docker run --rm app:leak2 env | grep DB_PASS
```

**Симптом:** пароль виден и в истории сборки, и в окружении контейнера.

**Разбор:** `ARG` попадает в `history`, `ENV` — в config, и оба остаются в образе. Удалить их следующим слоем нельзя.

**Лечение:** пересобрать без секрета, значение передавать файлом (`/run/secrets`) или из секрет-менеджера. Старый образ отозвать, пароль перевыпустить — он скомпрометирован.

**Проверка:** `docker history --no-trunc` не содержит строки с паролем, `docker inspect` — без `DB_PASS`.

---

## 7. Контрольные вопросы

<details><summary>1. Почему запуск от root в контейнере опасен?</summary>

Уязвимость в приложении даёт root внутри контейнера, а оттуда — монтирования, capabilities и возможный выход на хост.
</details>

<details><summary>2. Что делает `--cap-drop=ALL`?</summary>

Обнуляет набор capabilities. Ядро перестаёт разрешать привилегированные операции: `chown`, `setuid`, bind на порт < 1024, создание сетевых интерфейсов.
</details>

<details><summary>3. Зачем `--cap-add`, если можно не сбрасывать?</summary>

Принцип минимальных привилегий: сбрасываем всё и возвращаем только необходимое — список прав становится явным.
</details>

<details><summary>4. Что делает `no-new-privileges`?</summary>

Запрещает повышение прав через setuid/setgid-бинарники: `sudo` и `su` внутри контейнера перестают работать, даже если файл с suid.
</details>

<details><summary>5. Зачем seccomp и что он блокирует?</summary>

Фильтр системных вызовов. Профиль Docker по умолчанию блокирует `mount`, `ptrace`, `unshare` и ещё десятки вызовов, возвращая `EPERM`.
</details>

<details><summary>6. Почему секрет в `ARG` нельзя «убрать»?</summary>

`ARG` попадает в `history`, `ENV` — в config. Слои неизменяемы, поэтому секрет остаётся в образе навсегда; нужна пересборка и ротация.
</details>

<details><summary>7. Как передать секрет при сборке правильно?</summary>

BuildKit secret: `RUN --mount=type=secret,id=token` и `--secret id=token,src=file`. Файл доступен только на время шага и не попадает в слой.
</details>

<details><summary>8. Чем `trivy image` отличается от `docker scout`?</summary>

Оба ищут CVE. Trivy — open-source, умеет SBOM и много форматов; Docker Scout встроен в экосистему Docker и даёт рекомендации по базе.
</details>

<details><summary>9. Почему сканирование без порога бесполезно?</summary>

Отчёт не блокирует пайплайн, и CVE живут в проде. Нужен `--severity HIGH,CRITICAL --exit-code 1` или явное решение об исключении.
</details>

<details><summary>10. Что даёт `--read-only`?</summary>

Корневая ФС только для чтения: нельзя подменить бинарники или дописать файл. Запись — только в tmpfs и тома.
</details>

---

## 8. Критерий готовности

- [ ] Показал разницу `uid=0` и `uid=10001` на живых контейнерах.
- [ ] Показал `CapEff` до и после `--cap-drop=ALL`.
- [ ] Воспроизвёл отказ nginx при сбросе capabilities и починил точечным `--cap-add`.
- [ ] Показал, что seccomp по умолчанию блокирует `unshare`.
- [ ] Нашёл «утёкший» секрет через `docker history` и пересобрал с BuildKit secret.
- [ ] Прогнал Trivy по трём базам и сравнил HIGH/CRITICAL.
- [ ] Запустил приложение с `--read-only` и tmpfs.
- [ ] Сформулировал чек-лист безопасности для своего образа из 5.3.

**Дальше:** [Проект модуля: `docker-lab`](project.md).
