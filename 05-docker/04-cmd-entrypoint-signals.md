# 5.4. CMD, ENTRYPOINT, PID 1 и сигналы

**5 часов · почему `docker stop` ждёт 10 секунд и откуда берётся код 137**

---

## 1. Зачем это

Любой деплой — это остановка старого контейнера. Если приложение не получило SIGTERM, оно не успевает закрыть соединения, дописать данные и ответить «я выключаюсь», и через 10 секунд Docker убивает его SIGKILL. Для пользователя это выглядит как оборванные запросы и потерянные задачи, для вас — как `Exited (137)` в `docker ps -a`.

Причина почти всегда одна из двух: `CMD` записан в shell-форме, и сигнал получает `/bin/sh`, а не приложение; или приложение не умеет обрабатывать SIGTERM. Оба случая лечатся в Dockerfile и коде, а не «перезапуском пода». В Kubernetes это станет `terminationGracePeriodSeconds`, и там ошибка стоит дороже: под убивают на каждом релизе.

На собеседовании спрашивают: «чем CMD отличается от ENTRYPOINT», «что такое PID 1 в контейнере», «почему нужен `--init`», «что означает 137 и 143». Ниже — ответы с воспроизведением.

---

## 2. Теоретический базис

### CMD и ENTRYPOINT

| | `ENTRYPOINT` | `CMD` |
|---|---|---|
| роль | исполняемый файл (что запускаем) | аргументы по умолчанию (с какими аргументами) |
| перекрытие | `docker run --entrypoint ...` | `docker run image <args>` |
| если нет | берётся `CMD` целиком | нет аргументов |
| в образе | один, последний побеждает | один, последний побеждает |

Вместе они склеиваются: `ENTRYPOINT ["python", "app.py"]` + `CMD ["--port", "8000"]` дают команду `python app.py --port 8000`, а `docker run image --port 9000` заменяет только аргументы.

### Shell-форма и exec-форма

```dockerfile
CMD python app.py             # shell: /bin/sh -c "python app.py"
CMD ["python", "app.py"]      # exec: python запускается напрямую
```

В shell-форме PID 1 — `/bin/sh`: `bash`/`dash` создают дочерний процесс и **не** пересылают ему SIGTERM. Приложение сигнал не получает, не завершается, и через таймаут его убивают.

Правило: `CMD` и `ENTRYPOINT` — всегда exec-форма. Если нужна подстановка переменных, пишите `ENTRYPOINT ["/bin/sh", "-c", "exec python app.py"]` — `exec` важен.

### PID 1 и его особенности

Внутри PID-namespace первый процесс получает PID 1, и ядро относится к нему иначе:

1. **Сигналы без обработчика игнорируются.** Приложение без handler на SIGTERM просто не заметит сигнал — обычный процесс от него умирает.
2. **PID 1 собирает зомби.** Завершившиеся дети висят в таблице, пока родитель не вызовет `wait()`; приложение этого обычно не делает.

Поэтому в контейнерах появляется маленький init: `tini` (в Docker — `--init`, бинарник `docker-init`). Он становится PID 1, пересылает сигналы и собирает зомби.

### Как работает `docker stop`

`docker stop` шлёт SIGTERM процессу PID 1, ждёт `stop-timeout` (10 с) и при неудаче посылает SIGKILL — отсюда 137. `docker kill` отправляет SIGKILL сразу, если не указан `-s`; `--stop-signal` и `--stop-timeout` меняют это поведение.

### Коды выхода

| Код | Значение |
|---|---|
| 0 | успешное завершение |
| 1 | общая ошибка приложения |
| 2 | ошибка аргументов/конфигурации |
| 126 | команда найдена, но не исполняема |
| 137 | 128 + 9: SIGKILL (OOM или истёк `stop-timeout`) |
| 143 | 128 + 15: SIGTERM, обработчика нет или он завершил процесс |

137 и 143 — не «коды ошибок приложения», а способ, которым его убили. Разбираться нужно в причине: `OOMKilled`, таймаут остановки, `docker kill`.

### Graceful shutdown в приложении

Порядок правильный: поймать SIGTERM, перестать принимать новое, дождаться текущих запросов, закрыть соединения, выйти с кодом 0. Код обработчика — в лабораторной, шаг 1. Таймаут остановки должен быть больше худшего времени запроса, иначе вы всё равно получите 137.

---

## 3. Команды и синтаксис

| Команда / флаг | Что механически происходит |
|---|---|
| `docker run --init image` | добавляет `docker-init` (tini) как PID 1: пересылка сигналов и сбор зомби |
| `docker run --stop-signal=SIGQUIT image` | задаёт сигнал, который пошлёт `docker stop` вместо SIGTERM |
| `docker run --stop-timeout=30 image` | ждёт 30 с между SIGTERM и SIGKILL |
| `docker inspect -f '{{.State.ExitCode}}' name` | код выхода после остановки |
| `docker inspect -f '{{.State.OOMKilled}}' name` | отличить OOM от таймаута остановки |
| `docker exec name ps -o pid,ppid,stat,cmd` | видно, кто PID 1 и есть ли `<defunct>` |
| `time docker stop name` | измеряет, сколько реально длилась остановка |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/signals && cd ~/lab/signals
```

### Шаг 1. Приложение с обработчиком сигналов

```bash
cat > app.py <<'EOF'
import signal, sys, time
from http.server import HTTPServer, SimpleHTTPRequestHandler

class H(SimpleHTTPRequestHandler):
    def do_GET(self):
        time.sleep(2)
        self.send_response(200); self.send_header("Content-Length", "3")
        self.end_headers(); self.wfile.write(b"ok\n")
    def log_message(self, *a): pass

server = HTTPServer(("0.0.0.0", 8000), H)

def shutdown(signum, frame):
    print(f"сигнал {signum}: закрываюсь аккуратно", flush=True)
    server.shutdown()
    sys.exit(0)

signal.signal(signal.SIGTERM, shutdown)
print("готов, жду запросы", flush=True)
server.serve_forever()
EOF
printf 'FROM python:3.12-slim\nWORKDIR /app\nCOPY app.py .\nCMD ["python","app.py"]\n' > Dockerfile
docker build -t app:sig .
```

**Проверка:** образ собрался, `CMD` в exec-форме.

### Шаг 2. Остановка «как надо»

```bash
docker run -d --name sig -p 8080:8000 app:sig
sleep 1 && time docker stop sig
docker logs sig | tail -3
docker inspect -f '{{.State.ExitCode}}' sig
```

**Проверка:** остановка занимает меньше секунды, в логах `сигнал 15: закрываюсь аккуратно`, код `0`.

### Шаг 3. Shell-форма ломает всё

```bash
printf 'FROM python:3.12-slim\nWORKDIR /app\nCOPY app.py .\nCMD python app.py\n' > Dockerfile.shell
docker build -f Dockerfile.shell -t app:shell .
docker run -d --name sigshell -p 8081:8000 app:shell
sleep 1
docker top sigshell | tail -2
docker exec sigshell cat /proc/1/comm
time docker stop sigshell
docker inspect -f '{{.State.ExitCode}}' sigshell
docker logs sigshell | tail -3
```

**Проверка:** `/proc/1/comm` — `sh`, остановка ~10 секунд, код `137`, в логах **нет** строки про сигнал.

### Шаг 4. Починить shell-форму

```bash
printf 'FROM python:3.12-slim\nWORKDIR /app\nCOPY app.py .\nCMD ["sh","-c","exec python app.py"]\n' > Dockerfile.exec
docker build -f Dockerfile.exec -t app:exec .
docker run -d --name sigexec -p 8082:8000 app:exec
sleep 1 && time docker stop sigexec
docker inspect -f '{{.State.ExitCode}}' sigexec
```

**Проверка:** `exec` подменяет `sh` на `python`, PID 1 — python, остановка быстрая, код 0.

### Шаг 5. Зомби и `--init`

```bash
printf 'FROM alpine:3.20\nCMD ["sh","-c","while true; do sleep 30; done"]\n' > Dockerfile.zombie
docker build -f Dockerfile.zombie -t zombie:app .
docker run -d --name noinit zombie:app
docker exec noinit sh -c 'sleep 1 & sleep 1 & sleep 1; ps -o pid,ppid,stat,cmd' | head
```

**Проверка:** в выводе есть строки со `stat Z` и `<defunct>` — дети не собраны, PID 1 их не ждёт.

```bash
docker rm -f noinit && docker run -d --init --name withinit zombie:app
docker exec withinit sh -c 'sleep 1 & sleep 1 & sleep 1; ps -o pid,ppid,stat,cmd' | head
```

**Проверка:** зомби нет, PID 1 — `docker-init`.

### Шаг 6. Уборка

```bash
docker rm -f sig sigshell sigexec withinit
```

---

## 5. Частые ошибки новичков

1. **`CMD python app.py` вместо exec-формы.** PID 1 — оболочка, SIGTERM до приложения не доходит, каждый `docker stop` — 10 секунд и 137.
2. **`CMD` и `ENTRYPOINT` одновременно «на всякий случай».** Аргументы склеиваются неожиданно; перекрыть `ENTRYPOINT` из `docker run` нельзя без `--entrypoint`.
3. **Нет обработчика SIGTERM.** Приложение умирает от сигнала сразу, обрывая запросы: код 143, в логах ни слова о завершении.
4. **`--stop-timeout` меньше времени запроса.** Docker убивает приложение посреди работы.
5. **`docker kill` вместо `docker stop`.** SIGKILL не даёт шанса закрыться; `kill` — только когда нужно «прямо сейчас».
6. **Ожидание, что 137 — код приложения.** Это SIGKILL: смотреть `OOMKilled` и таймаут остановки.
7. **`exec` забыт в `sh -c`.** `CMD ["sh","-c","python app.py"]` — снова оболочка вместо приложения.
8. **Логи в буфер.** Без `flush=True`/`PYTHONUNBUFFERED=1` последние строки при SIGTERM теряются, и кажется, что обработчик не сработал.
9. **Остановка без ожидания.** `docker restart` в скрипте деплоя без проверки `State.ExitCode` прячет медленное завершение.

---

## 6. Сломай и почини

### Поломка 1: контейнер не реагирует на `docker stop`

```bash
docker run -d --name hang python:3.12-slim sleep 3600
time docker stop hang
docker inspect -f '{{.State.ExitCode}}' hang
```

**Симптом:** остановка ровно 10 секунд, код `137`.

**Разбор:** `sleep` не устанавливает обработчик SIGTERM, а PID 1 без обработчика игнорирует сигнал по правилам ядра. Docker ждёт таймаут и убивает.

**Лечение:** обработчик в приложении; для чужих бинарников — обёртка с `exec` и `trap`, `--init` или `--stop-signal=SIGINT`.

### Поломка 2: зомби копятся, контейнер «тормозит»

```bash
docker run -d --name z1 alpine:3.20 sh -c 'while true; do sleep 5 & sleep 5 & wait; done'
sleep 12
docker exec z1 ps -o pid,ppid,stat,cmd | grep -c Z
docker rm -f z1
docker run -d --init --name z2 alpine:3.20 sh -c 'while true; do sleep 5 & sleep 5 & wait; done'
sleep 12
docker exec z2 ps -o pid,ppid,stat,cmd | grep -c Z
```

**Симптом:** без `--init` число процессов со статусом `Z` растёт, `pids.max` может упереться в лимит.

**Разбор:** PID 1 обязан собирать потомков через `wait()`. `sh` в busybox это делает не всегда, а приложение — почти никогда.

**Лечение:** `--init` (tini) или `docker-init` в образе; в Kubernetes — `shareProcessNamespace`/`tini` в образе. Проверка: `docker exec <name> ps -o stat | grep -c Z` возвращает 0.

---

## 7. Контрольные вопросы

<details><summary>1. Чем `CMD` отличается от `ENTRYPOINT`?</summary>

`ENTRYPOINT` — исполняемый файл, `CMD` — аргументы по умолчанию. `docker run image args` заменяет `CMD`, а `ENTRYPOINT` перекрывается только флагом `--entrypoint`.
</details>

<details><summary>2. Почему shell-форма `CMD` ломает остановку?</summary>

PID 1 становится оболочкой. `bash`/`dash` не пересылают SIGTERM дочернему процессу, приложение его не получает и живёт до SIGKILL через 10 секунд.
</details>

<details><summary>3. Что особенного у PID 1 в контейнере?</summary>

Сигналы без установленного обработчика игнорируются, и он обязан собирать зомби через `wait()`. Обычный процесс от SIGTERM умирает, PID 1 — нет.
</details>

<details><summary>4. Зачем `--init`?</summary>

Добавляет tini как PID 1: пересылает сигналы дочернему процессу и собирает завершившихся детей. Нужен приложениям-супервизорам, которые сами не делают `wait()`.
</details>

<details><summary>5. Как работает `docker stop` по шагам?</summary>

SIGTERM процессу PID 1, ожидание `stop-timeout` (10 с), затем SIGKILL. Код 137 означает, что сработал третий шаг.
</details>

<details><summary>6. Чем 137 отличается от 143?</summary>

137 = 128 + 9 (SIGKILL, OOM или таймаут остановки). 143 = 128 + 15 (SIGTERM, обычно без обработчика). Причина ищется по `OOMKilled` и `StopTimeout`.
</details>

<details><summary>7. Почему `docker kill` — не замена `docker stop`?</summary>

`kill` сразу посылает SIGKILL, без шанса закрыть соединения и дописать данные. `stop` даёт время на корректное завершение.
</details>

<details><summary>8. Как сделать graceful shutdown в приложении?</summary>

Поймать SIGTERM/SIGINT, перестать принимать новые запросы, дождаться текущих, закрыть ресурсы, выйти с кодом 0. Таймаут остановки — больше худшего запроса.
</details>

<details><summary>9. Что покажет `docker inspect -f '{{.State.ExitCode}}'` после успешной остановки?</summary>

0, если обработчик завершил процесс сам. 143 — если приложение умерло от SIGTERM без обработчика. 137 — если его добили.
</details>

<details><summary>10. Зачем `exec` в `sh -c`?</summary>

`exec` заменяет оболочку приложением: PID 1 становится приложением, сигналы доходят, зомби не копятся.
</details>

---

## 8. Критерий готовности

- [ ] Объяснил разницу `CMD` и `ENTRYPOINT` и показал перекрытие обоих.
- [ ] Воспроизвёл остановку за 10 секунд с кодом 137 на shell-форме.
- [ ] Починил её exec-формой и обработчиком SIGTERM: остановка быстрая, код 0.
- [ ] Показал в `docker exec ps`, кто PID 1 и есть ли `<defunct>`.
- [ ] Продемонстрировал работу `--init` на процессах-детях.
- [ ] Объяснил разницу 137 и 143 и нашёл причину через `inspect`.
- [ ] Измерил время остановки через `time docker stop`.
- [ ] Настроил `--stop-timeout` и `--stop-signal` и увидел их в config.
- [ ] Записал разбор в журнал ошибок.

**Дальше:** [5.5. Данные: volumes и bind mounts](05-volumes.md).
