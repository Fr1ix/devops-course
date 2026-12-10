# Гейт М1 — чек-лист

Модуль закрыт, если все пункты выполнены **и проверены командой**. «Понятно» не считается.

Формат: пункт → как проверить → что делать, если нет.

---

## 1. Уроки пройдены

- [ ] Все 10 уроков прочитаны, лабы выполнены.
- [ ] В `notes/01-linux/` есть конспект по каждому уроку (3–5 строк своими словами).
- [ ] Вопросы по каждому уроку — 80%+ (сначала отвечаете, потом открываете спойлер).

**Если нет:** не идите дальше с «прочитал». Один непонятный урок тянет за собой три следующих.

---

## 2. Файловая система и ссылки

```bash
ls -l / | head -20
ln ~/f1 ~/f2 && stat -c '%i %h %n' ~/f1 ~/f2
ln -s ~/f1 ~/f3 && ls -l ~/f3
```

- [ ] Объясняю, что такое UUID-независимые `/bin -> usr/bin`.
- [ ] Показываю одинаковый inode у жёстких ссылок и разный — у симлинка.
- [ ] Знаю, где искать конфиги/логи/бинарники пакета (`dpkg -L`).

---

## 3. Права и пользователи

```bash
sudo -u nobody ls /opt/app 2>&1 | head -2
stat -c '%A %n' /opt/app /opt/app/conf/app.yml
sudo visudo -c
```

- [ ] Каталог приложения `drwxr-x---`, конфиг `-rw-r-----`.
- [ ] `nobody` получает `Permission denied`, член группы `deploy` — читает.
- [ ] Sticky bit проверен на `/srv/shared` (чужой файл не удаляется).
- [ ] `sudo`-правило на одну команду работает, полный `sudo` — нет.
- [ ] Знаю, как спасти систему при сломанном sudoers.

---

## 4. Процессы и сигналы

```bash
ps -eo pid,ppid,stat,cmd | awk '$3 ~ /Z/' | head
systemd-analyze verify /etc/systemd/system/monitor.service
```

- [ ] Могу воспроизвести зомби и «пожать» его.
- [ ] Объясняю, почему `kill -9` не сработает на процессе в `D`.
- [ ] Знаю, что `137 = 128 + 9` и откуда это берётся.
- [ ] Лимит `nofile` поднимается в юните, а не в `limits.conf`.

---

## 5. Обработка текста

```bash
awk '{print $1}' ~/lab/logs/access.log | sort | uniq -c | sort -rn | head -3
jq -r '.orders[] | .status' ~/lab/orders.json | sort | uniq -c
```

- [ ] Топ-10 по логу — без подсказок.
- [ ] Доля 5xx и средний размер ответа через `awk`.
- [ ] `uniq` всегда после `sort` — и я объясняю, почему.
- [ ] Разница `>`/`>>` и порядок `2>&1` — объясняю на пальцах.

---

## 6. systemd

```bash
systemctl is-enabled monitor
systemctl show monitor -p LimitNOFILE -p MainPID
journalctl -u monitor -n 5 --no-pager
systemctl list-timers monitor-report.timer
```

- [ ] Свой сервис работает, `enable` включён.
- [ ] После `kill -9` сервис поднялся сам (видно в журнале).
- [ ] Drop-in через `systemctl edit` применён и виден в `systemctl cat`.
- [ ] Таймер настроен и выполнялся.
- [ ] Журнал persistent (`/var/log/journal` существует), размер ограничен.
- [ ] `logrotate` для своего лога проверен через `logrotate -d`.

---

## 7. Хранилище и LVM

```bash
findmnt /mnt/data
df -h / /mnt/data
df -i /mnt/data
swapon --show
```

- [ ] Второй диск добавлен, корень расширен через LVM без перезагрузки.
- [ ] `/mnt/data` монтируется после reboot (запись в `fstab` с `nofail`).
- [ ] Воспроизведён «`df` полный, `du` пустой» и найден виновник через `lsof +L1`.
- [ ] Знаю, чем `df -h` отличается от `df -i`.
- [ ] Система восстановлена после битого `fstab` (emergency mode).

---

## 8. Загрузка, память, cgroups

```bash
journalctl -b -p err --no-pager | head
sysctl vm.swappiness
free -h
cat /sys/fs/cgroup/system.slice/monitor.service/memory.max
```

- [ ] Разбираю `systemd-analyze blame`, `critical-chain`.
- [ ] Параметр `sysctl` переживает перезагрузку.
- [ ] OOM воспроизведён в cgroup, `137` и запись в `dmesg` найдены.
- [ ] Объясняю `available` vs `free` и почему кэш — не утечка.
- [ ] Понимаю связь `MemoryMax` и `limits.memory` в K8s.

---

## 9. Сеть и firewall

```bash
ip route get 8.8.8.8
ss -tulpn | head
resolvectl query example.com
sudo nft list ruleset | head
sudo ufw status verbose
```

- [ ] Объясняю маршрут пакета и роль шлюза.
- [ ] Различаю `LISTEN`/`ESTAB`/`TIME-WAIT`/`CLOSE-WAIT`.
- [ ] Сломал DNS и починил: «по IP работает, по имени нет».
- [ ] Применил `nftables` с `policy drop` + `ct state` и снял правила.
- [ ] Включил `ufw` без потери SSH, логи смотрел.

---

## 10. Диагностика

- [ ] Метод USE: называю utilization/saturation/errors для 4 ресурсов.
- [ ] «60 секунд»: знаю 10 команд и что смотреть в каждой.
- [ ] Три нагрузки (CPU/I-O/память) определил **вслепую** по метрикам.
- [ ] Заполнен отчёт `notes/01-linux/incident-diagnostics.md`.
- [ ] Снята базовая линия (uptime, nproc, vmstat, free).

---

## 11. Ubuntu-специфика

```bash
ls /etc/netplan/
sudo netplan generate && echo "yaml ok"
sudo ufw status numbered | head
tldr tar | head -5
```

- [ ] Статический IP на host-only через `netplan`, доступ по нему.
- [ ] `netplan try` использовал хотя бы раз.
- [ ] DNS меняется через `netplan`/`resolvectl`, а не правкой `resolv.conf`.
- [ ] `tldr` установлен и используется.
- [ ] `vim`: замена во всём файле, `:w !sudo tee %`.

---

## 12. Проект модуля

```bash
cd ~/devops-journey/projects/linux-baseline
ls -la
bash -n setup.sh && bash -n backup.sh && echo "syntax ok"
```

- [ ] `setup.sh` отрабатывает на чистой VM (откат на `clean-install`) без ручных шагов.
- [ ] Повторный запуск не падает и не дублирует правила/ключи.
- [ ] `backup.sh`: `flock`, `trap`, проверка `tar -tzf`, ротация, коды возврата.
- [ ] Restore проверен, `diff -r` чистый.
- [ ] `incidents/` — три разбора с реальными выводами.
- [ ] `README.md` описывает запуск, проверку и ограничения.
- [ ] Всё закоммичено и запушено.

---

## 13. Журнал ошибок

- [ ] В `notes/journal/` ≥ 8 записей за модуль.
- [ ] В каждой есть «как не повторить» (это главное).

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. ФС и ссылки | ☐ | |
| 3. Права и sudo | ☐ | |
| 4. Процессы и сигналы | ☐ | |
| 5. Обработка текста | ☐ | |
| 6. systemd | ☐ | |
| 7. Хранилище и LVM | ☐ | |
| 8. Память и cgroups | ☐ | |
| 9. Сеть и firewall | ☐ | |
| 10. Диагностика | ☐ | |
| 11. Ubuntu-специфика | ☐ | |
| 12. Проект `linux-baseline` | ☐ | |
| 13. Журнал ошибок | ☐ | |

Все 13 — гейт М1 сдан. Отметить в трекере и переходить к М2.
