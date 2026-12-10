# Гейт М5 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой. «Помню, что умею» — не аргумент: Docker прощает ошибки в конспекте и не прощает в командах.

---

## 1. Уроки и конспекты

- [ ] Все 10 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/05-docker/` есть конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум.
- [ ] Журнал ошибок: ≥ 6 записей, в каждой — «как не повторить».

---

## 2. Установка и база

```bash
docker version --format '{{.Server.Version}}'
docker info --format '{{.CgroupVersion}} {{.Driver}}'
docker compose version
stat -fc %T /sys/fs/cgroup
```

- [ ] Docker из официального репозитория, версия 27+.
- [ ] `CgroupVersion` = 2, драйвер `overlay2`.
- [ ] `docker compose` (v2) работает без `sudo`.
- [ ] Объясняю, почему `snap`/`docker.io` из apt не подходят.

---

## 3. Образ и слои

```bash
cd ~/lab/layers
docker image ls app:good --format '{{.Size}}'
docker history app:good | head -8
docker image inspect app:good --format '{{len .RootFS.Layers}}'
```

- [ ] Финальный образ < 150 МБ, размер записан в таблицу.
- [ ] Показываю на `docker history`, какой слой от какой инструкции.
- [ ] Воспроизвёл «кэш не обновился» и починил порядком инструкций.
- [ ] Проверил `.dockerignore`: контекст уменьшился.

---

## 4. Dockerfile

```bash
docker inspect --format '{{.Config.User}} {{json .Config.Healthcheck}}' app:slim
docker run --rm app:slim id
docker exec slimcheck sh -c 'command -v apt curl; echo "rc=$?"'
```

- [ ] Multi-stage: в финальном образе нет компилятора и pip-кэша.
- [ ] `USER` = 10001, `id` внутри подтверждает.
- [ ] `HEALTHCHECK` есть в config и даёт `healthy`.
- [ ] Объяснил каждую инструкцию своего Dockerfile вслух.

---

## 5. Сигналы и остановка

```bash
docker run -d --name sigtest -p 8080:8000 app:sig
time docker stop sigtest
docker inspect -f '{{.State.ExitCode}}' sigtest
docker logs sigtest | tail -2
```

- [ ] Остановка занимает меньше секунды, код 0, в логах — сообщение обработчика.
- [ ] Воспроизвёл shell-форму `CMD`: 10 секунд и код 137.
- [ ] Показал зомби без `--init` и их отсутствие с `--init`.
- [ ] Объяснил разницу 137 и 143.

---

## 6. Данные и права

```bash
docker volume ls
docker volume inspect pgdata --format '{{.Mountpoint}}'
docker run --rm -v pgdata:/data:ro alpine ls /data | head -3
ls -ln ~/lab/volumes/data
```

- [ ] Данные PostgreSQL переживают `docker rm` и `up -d` заново.
- [ ] Нашёл `Mountpoint` и объяснил, где физически лежат файлы.
- [ ] Воспроизвёл `permission denied` и починил через `chown`/`--user`.
- [ ] Сделал бэкап тома и восстановил его в другой том.

---

## 7. Сети

```bash
docker network ls
docker network inspect appnet --format '{{range .Containers}}{{.Name}} {{end}}'
docker exec client getent hosts redis
sudo iptables -t nat -L DOCKER -n | grep 8080
```

- [ ] Контейнеры в одной сети резолвят имена, в разных — нет.
- [ ] Опубликованный порт виден в `iptables` как DNAT.
- [ ] Сравнил `bridge`, `host`, `none` на живых контейнерах.
- [ ] Воспроизвёл `address already in use` и объяснил причину.

---

## 8. Compose-стек

```bash
cd ~/docker-lab
docker compose config >/dev/null && echo "конфиг ок"
docker compose up -d --wait; echo "код: $?"
docker compose ps --format 'table {{.Name}}\t{{.Status}}'
docker compose exec app getent hosts postgres
```

- [ ] `up -d --wait` возвращает 0, все сервисы `healthy`.
- [ ] `depends_on` использует `condition: service_healthy`.
- [ ] Данные БД переживают `down` + `up`.
- [ ] Профиль `debug` поднимается только с `--profile`.
- [ ] Переменные не пустые: проверено `docker compose config`.

---

## 9. Registry и GHCR

```bash
docker image inspect --format '{{index .RepoDigests 0}}' ghcr.io/<owner>/docker-lab:sha-<sha>
curl -s localhost:5000/v2/_catalog
docker manifest inspect ghcr.io/<owner>/docker-lab:sha-<sha> | head -5
```

- [ ] Образ запушен в GHCR с тегом по commit SHA.
- [ ] Digest зафиксирован в README и в логе CI.
- [ ] Локальный registry принимает пуш (или разобран кейс с HTTP).
- [ ] Объяснил, почему `latest` не используется в деплое.

---

## 10. Безопасность

```bash
trivy image --severity HIGH,CRITICAL --exit-code 1 docker-lab:local; echo "код: $?"
docker run --rm --cap-drop=ALL --cap-add=NET_BIND_SERVICE docker-lab:local id
docker history --no-trunc docker-lab:local | grep -iE "token|password" ; echo "код: $?"
```

- [ ] Trivy не находит CRITICAL; по HIGH есть запись в журнале.
- [ ] Приложение работает с `--cap-drop=ALL` и минимальным набором `--cap-add`.
- [ ] Секретов в `history` и `inspect` нет (grep возвращает 1).
- [ ] Запуск с `--read-only` и tmpfs проверен.

---

## 11. Rootless и Podman

```bash
grep "$USER" /etc/subuid
podman run --rm alpine id
podman unshare cat /proc/self/uid_map
podman run -d -p 8080:80 nginx:1.27-alpine && curl -s -o /dev/null -w "%{http_code}\n" 127.0.0.1:8080
```

- [ ] Показал `uid=0` внутри при UID 100000 снаружи.
- [ ] Объяснил, почему файл на хосте принадлежит 100000.
- [ ] Порт 8080 работает, 80 — нет (и знаю два обхода).
- [ ] Сформулировал три ограничения rootless.

---

## 12. Проект и README

```bash
cd ~/docker-lab
test -f README.md && grep -c "почему контейнер" README.md
docker compose down
git log --oneline -5
```

- [ ] `README` содержит архитектуру, команды запуска и три разбора «почему контейнер упал».
- [ ] Скриншот/лог зелёного CI с шагом Trivy и пушем.
- [ ] Репозиторий публичный, история осмысленная.
- [ ] Артефакт соответствует [project.md](project.md).

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. Установка и база | ☐ | |
| 3. Образ и слои | ☐ | |
| 4. Dockerfile | ☐ | |
| 5. Сигналы и остановка | ☐ | |
| 6. Данные и права | ☐ | |
| 7. Сети | ☐ | |
| 8. Compose-стек | ☐ | |
| 9. Registry и GHCR | ☐ | |
| 10. Безопасность | ☐ | |
| 11. Rootless и Podman | ☐ | |
| 12. Проект и README | ☐ | |

Все 12 — гейт М5 сдан. Отметить в трекере и переходить к М6 (CI/CD), где этот образ станет артефактом пайплайна.
