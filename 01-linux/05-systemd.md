# 1.5. Пакеты, systemd и журналы

**8 часов · самый «собеседовательный» урок модуля**

---

## 1. Зачем это

На собеседовании junior DevOps почти гарантированно спрашивают: «сервис не запускается после
перезагрузки — почему?», «чем `start` отличается от `enable`?», «где смотреть логи сервиса?»,
«почему `systemctl restart` не подхватил конфиг?». Это не теория ради теории: на работе вы будете
делать это каждый день.

Плюс systemd — это не только «запуск сервисов». Это ещё:

- **логи** (`journalctl`), которые заменяют «а где у него лог-файл?»;
- **таймеры**, которые на современных серверах вытеснили `cron`;
- **cgroups**, из которых выросли лимиты в Docker и Kubernetes (`requests/limits` — это те же
  контрольные группы).

---

## 2. Теоретический базис

### От SysV к systemd

Раньше сервисами управляли shell-скрипты в `/etc/init.d/`, а порядок запуска задавался номерами.
Хрупко, медленно, без зависимостей. Сейчас `systemd` — это PID 1, который:

- запускает юниты **параллельно**, соблюдая зависимости (`After=`, `Requires=`);
- следит за процессом и умеет его перезапускать (`Restart=`);
- собирает stdout/stderr в журнал (`journald`);
- запускает задачи по расписанию (`.timer`), слушает сокеты (`.socket`), управляет монтированием (`.mount`);
- ограничивает ресурсы через cgroups (`MemoryMax=`, `CPUQuota=`).

### Типы юнитов

| Расширение | Что это |
|---|---|
| `.service` | служба (демон или одноразовая задача) |
| `.timer` | таймер (замена cron) |
| `.socket` | активация по сокету (сервис стартует при первом подключении) |
| `.mount`, `.automount` | точки монтирования |
| `.target` | группа юнитов, «уровень загрузки» (аналог runlevel) |
| `.path` | запуск при изменении файла |

### Где лежат юниты

| Каталог | Кто пишет | Приоритет |
|---|---|---|
| `/lib/systemd/system/` | пакеты (apt) | базовый |
| `/etc/systemd/system/` | **администратор** | выше, перекрывает пакетный |
| `/etc/systemd/system/<unit>.d/*.conf` | drop-in дополнения | выше основного файла |
| `~/.config/systemd/user/` | пользовательские (`systemctl --user`) | для user-сессий |

Правило: **свои юниты — только в `/etc/systemd/system`**, пакетные файлы в `/lib` не редактируем
(их перезапишет обновление). Чтобы изменить чужой юнит — `systemctl edit <unit>` (создаст drop-in).

### Анатомия unit-файла

```ini
[Unit]
Description=My monitoring agent
Documentation=man:monitor(8) https://example.com/docs
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=monitor
Group=monitor
WorkingDirectory=/opt/monitor
Environment=INTERVAL=5
EnvironmentFile=-/etc/monitor/env
ExecStart=/opt/monitor/monitor.sh
ExecReload=/bin/kill -HUP $MAINPID
Restart=on-failure
RestartSec=5
LimitNOFILE=65536
UMask=0027

[Install]
WantedBy=multi-user.target
```

| Директива | Зачем |
|---|---|
| `After=` / `Requires=` | порядок и зависимости (сеть должна быть готова) |
| `Type=simple` | основной процесс не форкается (обычный случай) |
| `Type=oneshot` | одноразовая задача (скрипт, который завершается) — с `RemainAfterExit=yes` |
| `Type=notify` | процесс сообщит о готовности (`sd_notify`) |
| `User=` | запуск не от root — **обязательная гигиена** |
| `ExecStart=` | **полный путь**, аргументы отдельно, без `shell` |
| `Restart=on-failure` | рестарт при ненулевом коде/сигнале |
| `RestartSec=` | пауза перед рестартом |
| `LimitNOFILE=` | лимит файловых дескрипторов (тут, а не в `limits.conf`) |
| `WantedBy=multi-user.target` | включать при обычной загрузке |

### `start`, `enable`, `daemon-reload`, `mask`

Это четыре разных действия, и их постоянно путают:

| Команда | Что делает |
|---|---|
| `systemctl start x` | запустить **сейчас** (в текущей загрузке) |
| `systemctl enable x` | включить **автозапуск при загрузке** (симлинки в `/etc/systemd/system/*.wants/`) |
| `systemctl enable --now x` | и то, и другое |
| `systemctl daemon-reload` | перечитать **файлы юнитов** с диска (после правки `.service`) |
| `systemctl mask x` | запретить запуск вообще (симлинк на `/dev/null`) |
| `systemctl disable x` | убрать автозапуск |

Типичная последовательность после правки юнита:

```bash
sudo systemctl daemon-reload     # обязательно: иначе systemd работает со старым файлом
sudo systemctl restart myapp
sudo systemctl status myapp
```

`restart` нужен, потому что уже запущенный процесс не узнает о новой конфигурации. Если приложение
умеет перечитывать конфиг — `reload` (это `SIGHUP`, соединения не рвутся).

### journald

Логи юнитов идут в `journald` — бинарный журнал, а не текстовый файл. Читать — `journalctl`:

| Команда | Что покажет |
|---|---|
| `journalctl -u myapp` | логи конкретного юнита |
| `journalctl -u myapp -f` | в реальном времени |
| `journalctl -u myapp --since "10 min ago"` | за период |
| `journalctl -u myapp -n 50 --no-pager` | последние 50 строк без пейджера |
| `journalctl -p err -b` | ошибки с текущей загрузки |
| `journalctl --disk-usage` | сколько занимает |
| `journalctl --vacuum-size=200M` | обрезать журнал до 200 МБ |

Две вещи, которые надо знать:

1. По умолчанию журнал **не сохраняется между загрузками** (хранится в `/run/log/journal`). Чтобы
   сохранялся — `sudo mkdir -p /var/log/journal && sudo systemctl restart systemd-journald`.
   Это почти всегда нужно на сервере: «после ребута логи пропали» — плохо для инцидента.
2. Текстовые логи в `/var/log/` всё ещё есть — их пишет `rsyslog`/приложения. `journald` и `/var/log`
   живут параллельно.

### Таймеры вместо cron

| | `cron` | `systemd timer` |
|---|---|---|
| Синтаксис | `* * * * *` (легко ошибиться) | `OnCalendar=` (читаемо) |
| Логи | надо настраивать | автоматически в journal |
| Зависимости | нет | `After=`, `Requires=` |
| Защита от наложения | нет (два запуска параллельно) | есть (один инстанс) |
| Пропущенный запуск (сервер спал) | теряется | `Persistent=true` — догонит |

```ini
# /etc/systemd/system/backup.timer
[Unit]
Description=Daily backup

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=10m

[Install]
WantedBy=timers.target
```

```ini
# /etc/systemd/system/backup.service
[Unit]
Description=Backup job

[Service]
Type=oneshot
ExecStart=/opt/backup/backup.sh
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now backup.timer
systemctl list-timers --all
sudo systemctl start backup.service     # проверить руками
```

`RandomizedDelaySec` — важная деталь: если у вас 100 серверов с `OnCalendar=daily`, они все стартуют
в 00:00 и положат общий ресурс. Разброс решает проблему.

### Пакеты

`apt` — front-end над `dpkg`. `apt update` обновляет **список** пакетов из репозиториев (не ставит!),
`apt upgrade` — ставит обновления, `apt install` — пакет + зависимости, `apt remove` — удаляет пакет,
`apt purge` — пакет + конфиги.

Полезное: `dpkg -L <пакет>` (файлы пакета — см. 1.1), `dpkg -S <файл>` (какому пакету принадлежит файл),
`apt-cache policy <пакет>` (какая версия и откуда), `apt-mark hold <пакет>` (зафиксировать версию).

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `systemctl status x --no-pager` | состояние + последние строки лога |
| `systemctl start/stop/restart/reload x` | управление |
| `systemctl enable/disable/--now x` | автозапуск |
| `systemctl is-active x` / `is-enabled x` | машинные проверки (для скриптов) |
| `systemctl mask/unmask x` | запретить/разрешить запуск |
| `systemctl daemon-reload` | перечитать юниты |
| `systemctl list-units --failed` | что упало |
| `systemctl list-timers --all` | таймеры и когда следующий запуск |
| `systemd-analyze blame` | кто тормозит загрузку |
| `systemd-analyze verify /etc/systemd/system/x.service` | **проверить юнит до запуска** |
| `systemctl cat x` | показать итоговый конфиг (с drop-in) |
| `systemctl edit x` | создать drop-in override |
| `journalctl -u x -f / --since / -p err / --vacuum-size` | логи |
| `apt update / upgrade / install / remove / purge` | пакеты |
| `dpkg -l \| grep <name>` | установлен ли пакет |
| `apt-mark hold/unhold x` | зафиксировать версию |
| `logrotate -d /etc/logrotate.d/<file>` | **отладка** правил ротации (dry-run) |

---

## 4. Лабораторная работа

Снапшот `before-1.5`.

### Шаг 1. Свой сервис: скрипт + юнит

```bash
sudo mkdir -p /opt/monitor
sudo tee /opt/monitor/monitor.sh > /dev/null <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
INTERVAL="${INTERVAL:-5}"
echo "monitor started pid=$$ interval=${INTERVAL}"
while true; do
  echo "$(date -Is) load=$(cut -d' ' -f1-3 /proc/loadavg) mem_free=$(free -m | awk '/Mem:/{print $4}')MB"
  sleep "$INTERVAL"
done
EOF
sudo chmod +x /opt/monitor/monitor.sh

sudo useradd --system --no-create-home --shell /usr/sbin/nologin monitor || true
sudo mkdir -p /etc/monitor
echo "INTERVAL=3" | sudo tee /etc/monitor/env
```

Юнит:

```bash
sudo tee /etc/systemd/system/monitor.service > /dev/null <<'EOF'
[Unit]
Description=Simple load monitor
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=monitor
Group=monitor
WorkingDirectory=/opt/monitor
EnvironmentFile=-/etc/monitor/env
ExecStart=/opt/monitor/monitor.sh
Restart=on-failure
RestartSec=5
LimitNOFILE=65536
UMask=0027

[Install]
WantedBy=multi-user.target
EOF

sudo systemd-analyze verify /etc/systemd/system/monitor.service   # проверка ДО запуска
sudo systemctl daemon-reload
sudo systemctl enable --now monitor
systemctl status monitor --no-pager
journalctl -u monitor -n 10 --no-pager
```

### Шаг 2. `start` против `enable` — на живом примере

```bash
sudo systemctl disable monitor     # автозапуск выключен, процесс идёт
sudo reboot
# после загрузки:
systemctl is-active monitor        # inactive
```

Включите обратно (`enable`) и перезагрузитесь — сервис поднимется сам.

**Проверка на понимание:** `disable` не останавливает работающий сервис; `stop` не отключает автозапуск.

### Шаг 3. Автоперезапуск

```bash
PID=$(systemctl show -p MainPID --value monitor); echo "PID=$PID"
sudo kill -9 "$PID"
sleep 7
systemctl status monitor --no-pager | head -8     # active (running), новый PID
journalctl -u monitor -n 5 --no-pager
```

Вы увидите в журнале запись про `SIGKILL`/`failed` и автоматический рестарт — ровно то, что делает
система, когда процесс упал. В Docker это делает restart policy, в Kubernetes — kubelet.

### Шаг 4. Drop-in вместо правки основного файла

```bash
sudo systemctl edit monitor
```

В открывшемся файле:

```ini
[Service]
Environment=INTERVAL=10
```

Сохранить, затем:

```bash
sudo systemctl daemon-reload
sudo systemctl restart monitor
systemctl cat monitor | tail -12        # видно основной + override
journalctl -u monitor -n 3 --no-pager   # interval=10
```

**Почему drop-in:** правка `/etc/systemd/system/monitor.service` затрудняет будущие изменения
(и конфликтует с пакетными файлами). Drop-in — «наш слой поверх».

### Шаг 5. Таймер

```bash
sudo tee /opt/monitor/report.sh > /dev/null <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
echo "$(date -Is) report: uptime=$(uptime -p), disk=$(df -h / | awk 'NR==2{print $5}')"
EOF
sudo chmod +x /opt/monitor/report.sh

sudo tee /etc/systemd/system/monitor-report.service > /dev/null <<'EOF'
[Unit]
Description=Monitor report (oneshot)

[Service]
Type=oneshot
User=monitor
ExecStart=/opt/monitor/report.sh
EOF

sudo tee /etc/systemd/system/monitor-report.timer > /dev/null <<'EOF'
[Unit]
Description=Run monitor report every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
Persistent=true

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now monitor-report.timer
systemctl list-timers monitor-report.timer
sudo systemctl start monitor-report.service
journalctl -u monitor-report -n 5 --no-pager
```

### Шаг 6. Журнал: сделать постоянным

```bash
journalctl --disk-usage
sudo mkdir -p /var/log/journal
sudo systemctl restart systemd-journald
journalctl --disk-usage
# ограничить размер, чтобы не съел диск
sudo sed -i 's/^#\?SystemMaxUse=.*/SystemMaxUse=200M/' /etc/systemd/journald.conf
sudo systemctl restart systemd-journald

journalctl -b -1 -n 5 --no-pager      # логи предыдущей загрузки
```

**Зачем:** без persistent-журнала после перезагрузки вы не узнаете, почему упал сервис ночью.

### Шаг 7. `logrotate` для своего лога

```bash
sudo tee /etc/logrotate.d/monitor-report > /dev/null <<'EOF'
/var/log/monitor-report.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
    create 0640 monitor monitor
}
EOF

sudo logrotate -d /etc/logrotate.d/monitor-report   # dry-run: видно, что сделает
sudo logrotate -f /etc/logrotate.d/monitor-report   # принудительно
ls -l /var/log/monitor-report.log*
```

`-d` — это `--debug`: показывает решение, ничего не делая. Всегда проверяйте правила так, а не «в бою».

### Шаг 8. `mask`

```bash
sudo systemctl stop monitor
sudo systemctl mask monitor
sudo systemctl start monitor        # Failed: unit is masked
sudo systemctl unmask monitor
sudo systemctl enable --now monitor
```

`mask` нужен, когда сервис не должен запускаться вообще (конфликт портов, «мы это выключили навсегда»),
и `disable` тут недостаточно: `disable` убирает автозапуск, но `start` всё равно сработает.

---

## 5. Частые ошибки новичков

1. **Забыли `daemon-reload`.** Правка юнита без `daemon-reload` — systemd работает со старой версией,
   и вы «чините» то, чего уже нет.
2. **`systemctl start` вместо `enable`.** Сервис работает, а после перезагрузки — нет. Классика первого
   деплоя.
3. **Править `/lib/systemd/system/…`.** Обновление пакета перезапишет файл. Только `/etc` и drop-in.
4. **Относительный путь в `ExecStart`.** Нужен абсолютный; `ExecStart=./app` не сработает.
5. **Сервис от root «чтобы работало».** `User=` + права на файлы — правильное решение; root
   маскирует ошибки конфигурации.
6. **`Restart=always` на одноразовом скрипте.** Скрипт завершается с кодом 0 → systemd запускает снова →
   бесконечный цикл → `start-limit-hit`. Для таких задач `Type=oneshot` и `Restart=no`.
7. **`Type=forking` без `PIDFile`.** systemd теряет процесс, считает сервис упавшим.
8. **Логи «не видны».** Приложение пишет в свой файл, а не в stdout — `journalctl` пуст.
   Либо смотреть файл, либо переделать на stdout (в контейнерах это обязательно).
9. **Не настроен persistent journal.** Ночной инцидент — и логов нет.
10. **`limit` в `limits.conf`.** Для systemd-сервисов не работает: `LimitNOFILE` в юните.

---

## 6. Сломай и почини

### Поломка 1: юнит с ошибкой

```bash
sudo tee /etc/systemd/system/broken.service > /dev/null <<'EOF'
[Unit]
Description=Broken service

[Service]
ExecStart=/opt/monitor/nonexistent.sh
User=monitor
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl start broken
systemctl status broken --no-pager
journalctl -u broken -n 10 --no-pager
```

Ожидаемо: `status=failed`, код `203/EXEC` («cannot execute»), в журнале — путь и причина.

**Разбор алгоритма (он же ответ на собеседовании):**
`systemctl status` → код и первая ошибка → `journalctl -u` → проверить путь, права, `User=`, `ExecStart` →
иногда `systemd-analyze verify`.

**Лечение:** исправить путь, `daemon-reload`, `restart`. Сбойный юнит удалить:
`sudo rm /etc/systemd/system/broken.service && sudo systemctl daemon-reload`.

### Поломка 2: «флаппинг» сервиса

```bash
sudo tee /etc/systemd/system/flappy.service > /dev/null <<'EOF'
[Unit]
Description=Flapping service

[Service]
ExecStart=/bin/true
Restart=always
RestartSec=1
StartLimitIntervalSec=10
StartLimitBurst=3
EOF

sudo systemctl daemon-reload
sudo systemctl start flappy
sleep 5
systemctl status flappy --no-pager | head -8
```

Ожидаемо: `start-limit-hit`, сервис в `failed`. Это защита systemd от бесконечного цикла: 3 рестарта
за 10 секунд — стоп.

**Разбор:** именно так выглядит «приложение падает при старте и перезапускается по кругу» в проде.
Чинить нужно приложение/конфиг, а не увеличивать лимиты. В Kubernetes аналог — `CrashLoopBackOff`.

**Уборка:** `sudo rm /etc/systemd/system/flappy.service && sudo systemctl daemon-reload`.

---

## 7. Контрольные вопросы

<details><summary>1. Чем `systemctl start` отличается от `systemctl enable`?</summary>

`start` запускает сейчас, в текущей загрузке. `enable` включает автозапуск при загрузке (создаёт
симлинки в `*.wants`). `disable` не останавливает работающий сервис, `stop` не убирает автозапуск.
</details>

<details><summary>2. Зачем `daemon-reload` и когда он нужен?</summary>

Перечитывает файлы юнитов с диска. Нужен после любой правки `.service`/`.timer`. Без него systemd
использует старую версию конфига, и изменения «не применяются».
</details>

<details><summary>3. Где писать свой unit-файл и почему не в `/lib`?</summary>

`/etc/systemd/system/` — каталог администратора, он приоритетнее. `/lib/systemd/system/` принадлежит
пакетам: обновление пакета перезапишет ваши правки.
</details>

<details><summary>4. Сервис не поднялся после `reboot`. Что проверять?</summary>

1) `systemctl is-enabled` — включён ли автозапуск; 2) `systemctl status` и `journalctl -u` — почему упал;
3) `After=network-online.target` — не стартовал ли раньше сети; 4) права и `User=`.
</details>

<details><summary>5. Как найти, почему сервис падает, за 4 команды?</summary>

`systemctl status <unit>` → код выхода и первая ошибка; `journalctl -u <unit> -n 50`;
`systemd-analyze verify <unit>`; проверить путь/права/`ExecStart`/`User`.
</details>

<details><summary>6. Что означает `203/EXEC`?</summary>

systemd не смог запустить `ExecStart`: файла нет, нет прав на исполнение, битый интерпретатор
(например, `#!/usr/bin/env bash` при отсутствии bash) или неверный путь.
</details>

<details><summary>7. Чем `Type=simple` отличается от `Type=oneshot`?</summary>

`simple` — основной процесс работает постоянно (демон). `oneshot` — процесс завершается, и это успех;
применяется для скриптов и задач по таймеру. Для `oneshot` `Restart=always` бессмысленен.
</details>

<details><summary>8. Почему `restart` может быть хуже `reload`?</summary>

`restart` убивает процесс и поднимает новый: рвутся соединения, теряются сессии, возможен простой.
`reload` (SIGHUP) заставляет перечитать конфиг, не прерывая обслуживание, — если приложение это умеет.
</details>

<details><summary>9. Где логи сервиса и почему их иногда «нет»?</summary>

В journald: `journalctl -u <unit>`. Если приложение пишет в свой файл, а не в stdout — в journald пусто.
По умолчанию journald не хранится между загрузками; нужно `mkdir /var/log/journal` + рестарт.
</details>

<details><summary>10. Зачем `logrotate` и что делает `logrotate -d`?</summary>

Ротация логов: архивирование, сжатие, удаление старых, чтобы диск не заполнился. `-d` (debug) —
dry-run: показывает, что сделает, ничего не меняя. Проверять правила нужно так, а не на живом сервере.
</details>

<details><summary>11. Что делает `systemctl mask` и чем отличается от `disable`?</summary>

`mask` запрещает запуск вообще: симлинк на `/dev/null`, `start` не сработает. `disable` только убирает
автозапуск — вручную запустить можно.
</details>

<details><summary>12. Почему таймер лучше cron в современной системе?</summary>

Логи в journald, зависимости (`After=`), защита от наложения, `Persistent=true` для пропущенных
запусков, `RandomizedDelaySec` против «все серверы в 00:00», читаемый `OnCalendar`.
</details>

---

## 8. Критерий готовности

- [ ] Написал рабочий `.service` с `User=`, `EnvironmentFile`, `Restart=on-failure`, `LimitNOFILE`.
- [ ] Проверил `systemd-analyze verify` до запуска и объясняю, зачем.
- [ ] Продемонстрировал разницу `start`/`enable` на перезагрузке.
- [ ] Убил процесс `kill -9` и увидел автоперезапуск в журнале.
- [ ] Сделал drop-in через `systemctl edit` и вижу его в `systemctl cat`.
- [ ] Настроил таймер, проверил `list-timers` и ручной запуск сервиса.
- [ ] Включил persistent journal и ограничил его размер.
- [ ] Сделал правило `logrotate` и проверил через `logrotate -d`.
- [ ] Обе поломки (203/EXEC и start-limit-hit) воспроизвёл и объяснил.
- [ ] Знаю, где искать причину падения сервиса, без гугления.

**Дальше:** [1.6. Диски, inodes, монтирование, LVM](06-storage.md).
