# М5. Troubleshooting: 12 проблем Docker

Формат: **симптом → почему → что делать**. Все команды — для Ubuntu Server 24.04 внутри VM.

---

## 1. Контейнер сразу завершился

**Симптом:** `docker run` печатает ID, но `docker ps` пуст, а `docker ps -a` показывает `Exited (0)` или `Exited (1)`.

**Почему:** приложение завершило работу (это норма для `echo`/`ls`), упало на старте (нет файла, переменной, порта) или `CMD` указывает на несуществующую команду.

**Что делать:**

```bash
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Command}}'
docker logs <name> 2>&1 | tail -30
docker inspect -f '{{.State.ExitCode}} {{.State.Error}}' <name>
docker run --rm -it --entrypoint sh <image>    # если shell есть
```

Код 127 — команда не найдена (опечатка в `CMD`), 126 — нет права на исполнение, 1 — ошибка приложения. Читайте логи, а не перезапускайте.

---

## 2. `port is already allocated`

**Симптом:** `Bind for 0.0.0.0:8080 failed: port is already allocated`.

**Почему:** порт хоста занят другим контейнером или процессом; Docker не умеет «делить» порт между контейнерами.

**Что делать:**

```bash
sudo ss -tulpn | grep :8080
docker ps --filter publish=8080
docker port <name>
```

Освободить порт (`docker stop` лишнего контейнера), публиковать на другой (`-p 8081:80`) или убрать публикацию вовсе, если сервис нужен только внутри сети. `--network host` — не решение, а тот же конфликт.

---

## 3. `no space left on device` на диске Docker

**Симптом:** `docker build` падает с `no space left on device`, `docker pull` — с той же ошибкой, хотя `df -h /` показывает место.

**Почему:** кончилось место в `/var/lib/docker` (образы, слои, логи, тома) или в inode. Часто виноваты логи контейнеров без ротации.

**Что делать:**

```bash
df -h /var/lib/docker; df -i /
docker system df -v | head -20
docker builder prune -f
docker image prune -a
sudo du -sh /var/lib/docker/* | sort -h | tail
```

Осторожно: `docker system prune -a --volumes` удалит и тома с данными. Логи лечатся настройкой `log-opts` (`max-size`, `max-file`) в `/etc/docker/daemon.json`.

---

## 4. `permission denied` на volume

**Симптом:** приложение пишет `Permission denied` при записи в смонтированный каталог, контейнер уходит в рестарт.

**Почему:** UID процесса в контейнере не совпадает с владельцем каталога. Bind mount наследует права хоста, новый именованный том — владельца из образа (или root, если пути нет).

**Что делать:**

```bash
docker inspect -f '{{json .Mounts}}' <name>
docker exec <name> id
ls -ln /path/on/host
sudo chown -R 10001:10001 /path/on/host      # под UID из контейнера
docker run --user "$(id -u):$(id -g)" ...
```

`chmod 777` не применять: он не решает причину и открывает данные всем. Для rootless — `podman unshare chown`.

---

## 5. `exec format error`

**Симптом:** `standard_init_linux.go: exec user process caused: exec format error`.

**Почему:** архитектура образа не совпадает с хостом (образ `arm64` на `amd64`), либо у файла нет shebang и он не бинарник, либо скрипт записан с CRLF.

**Что делать:**

```bash
docker image inspect <image> --format '{{.Architecture}}'
uname -m
file ./app
head -1 ./entrypoint.sh
```

Собрать под нужную платформу (`--platform linux/amd64`) или использовать multi-arch базу. CRLF лечится `sed -i 's/\r$//'` и настройкой `.gitattributes`.

---

## 6. `OOMKilled`, код 137

**Симптом:** контейнер завершается с кодом 137, в `docker inspect` — `OOMKilled: true`, в логах пусто.

**Почему:** превышен `--memory`; ядро убило процесс внутри cgroup. Либо кончилась память хоста, и OOM-killer выбрал ваш контейнер.

**Что делать:**

```bash
docker inspect -f '{{.State.OOMKilled}} {{.State.ExitCode}}' <name>
cat /sys/fs/cgroup/system.slice/docker-<id>.scope/memory.events
docker stats --no-stream
dmesg | tail -20
free -h
```

Поднять лимит до реального потребления, а не «на глаз»; для приложения с утечкой — исправлять утечку. `137` без `OOMKilled` — это `docker stop`, истёкший по таймауту.

---

## 7. `cannot connect to the Docker daemon`

**Симптом:** `Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?`

**Почему:** демон не запущен, вы не в группе `docker`, либо `DOCKER_HOST` указывает не туда (например, на rootless-сокет).

**Что делать:**

```bash
systemctl status docker --no-pager
sudo systemctl start docker
groups | tr ' ' '\n' | grep docker
sudo usermod -aG docker "$USER" && newgrp docker
echo "$DOCKER_HOST"; docker context ls
```

После `usermod` нужен `newgrp` или перелогин: старая сессия группу не видит.

---

## 8. DNS внутри контейнера не работает

**Симптом:** `curl: (6) Could not resolve host`, приложение пишет `Name or service not known`, хотя `ping` по IP проходит.

**Почему:** контейнеры в разных сетях, используется default bridge (там нет DNS по именам), либо сломан `/etc/resolv.conf` хоста, либо запрос уходит в недоступный DNS.

**Что делать:**

```bash
docker exec <name> cat /etc/resolv.conf
docker exec <name> getent hosts <service>
docker network inspect <net> -f '{{range .Containers}}{{.Name}} {{end}}'
docker exec <name> nslookup example.com   # если есть
```

Свести сервисы в одну пользовательскую сеть, обращаться по имени сервиса, а не по IP. В default bridge имя не заработает — пересоздайте контейнер в своей сети.

---

## 9. `healthcheck` показывает `unhealthy`

**Симптом:** `docker ps` показывает `(unhealthy)`, хотя приложение отвечает; зависимый сервис не стартует из-за `condition: service_healthy`.

**Почему:** команда проверки отсутствует в образе (`curl` в distroless/slim), проверяет не тот порт, слишком короткий `start-period`, или приложение действительно не готово.

**Что делать:**

```bash
docker inspect -f '{{json .State.Health}}' <name>
docker exec <name> sh -c 'command -v curl wget'
docker inspect -f '{{json .Config.Healthcheck}}' <name>
```

Писать проверку на том, что есть (например, `python -c "import urllib.request..."`, `pg_isready`, `redis-cli ping`), увеличить `start-period`/`retries`, проверять `127.0.0.1`, а не `localhost`, если приложение слушает только IPv4.

---

## 10. Кэш сборки не обновляется

**Симптом:** изменили файл, а шаг помечен `CACHED`, в образе старые данные.

**Почему:** файл не попал в контекст (исключён `.dockerignore`), сборка идёт из другого каталога, или изменился не тот слой, который вы ждёте.

**Что делать:**

```bash
docker build --progress=plain . 2>&1 | grep -E "CACHED|transferring context"
docker build --no-cache -t app:test .
docker history app:1 | head
cat .dockerignore
```

`--no-cache` — диагностика, а не лечение: он прячет причину. Проверьте путь контекста и порядок `COPY`.

---

## 11. `COPY failed: no source files were specified`

**Симптом:** сборка падает на `COPY app.py .` или `COPY . .` с этой ошибкой.

**Почему:** файла нет в контексте (не тот каталог сборки, исключён `.dockerignore`), опечатка в имени, или `COPY --from=build` ссылается на путь, которого в том этапе нет.

**Что делать:**

```bash
ls -la
docker build -t app:dbg --progress=plain . 2>&1 | head -20
docker build -t stage --target build .
docker run --rm stage ls -la /src
```

Проверьте, что контекст — каталог с файлом, а `.dockerignore` не исключает его. Для `--from` убедитесь, что файл создан именно в этом этапе и путь абсолютный внутри образа.

---

## 12. Rootless-контейнер не открывает порт 80

**Симптом:** `podman run -p 80:80 nginx` — `rootlessport cannot expose privileged port` или `permission denied`; при этом `-p 8080:80` работает.

**Почему:** порт меньше 1024 требует `CAP_NET_BIND_SERVICE`, которой у непривилегированного процесса нет. Это ограничение ядра, а не Podman.

**Что делать:**

```bash
podman run -d -p 8080:80 nginx:1.27-alpine        # правильный вариант
sudo sysctl net.ipv4.ip_unprivileged_port_start=80   # системное послабление
sysctl net.ipv4.ip_unprivileged_port_start
```

Второй вариант разрешает всем непривилегированным процессам слушать порт 80 — возвращайте значение 1024 после лабы. В проде перед контейнером ставят nginx или балансировщик на привилегированном порту.

---

## Если ничего не помогло

1. `docker events` в одном терминале, воспроизведение — в другом: видно `die`, `oom`, `health_status`.
2. Минимальный воспроизводящий пример: один `docker run` без compose и лишних флагов.
3. Записать в журнал: симптом, три проверенные гипотезы, что помогло.
