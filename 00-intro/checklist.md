# Гейт М0 — чек-лист

Сдаётся **по пунктам**. Если пункт не выполняется — модуль не закрыт, даже если «всё понятно».
Каждый пункт: как проверить → что делать, если нет.

---

## 1. VM загружается до логина

**Проверка:** запустить VM, дождаться `dev-01 login:`.

**Если нет:** [troubleshooting №1, №2](../00-intro/troubleshooting.md) (VT-x, ISO/диск).

---

## 2. Версия системы — 24.04

```bash
lsb_release -a      # Description: Ubuntu 24.04.x LTS
uname -r            # ядро 6.8+
hostnamectl         # имя dev-01, виртуализация: VirtualBox/kvm
```

---

## 3. Система обновлена, ошибок нет

```bash
sudo apt update && sudo apt full-upgrade -y
```

Ожидаемо: `0 upgraded, 0 newly installed` (или единичные обновления), без `Err:`/`E:`.

---

## 4. Базовые пакеты стоят

```bash
for p in curl wget vim htop tmux git tree jq unzip; do
  dpkg -s "$p" >/dev/null 2>&1 && echo "OK   $p" || echo "MISS $p"
done
```

Ожидаемо: девять строк `OK`. Если `MISS` — `sudo apt install -y <пакет>`.

---

## 5. SSH-сервер работает

```bash
systemctl status ssh --no-pager   # active (running)
ss -tlnp | grep :22               # LISTEN на 0.0.0.0:22
```

**Если нет:** `sudo apt install -y openssh-server && sudo systemctl enable --now ssh`.

---

## 6. Вход по ключу с хоста, без пароля

С хоста (PowerShell):

```powershell
ssh dev              # или: ssh -p 2222 user@127.0.0.1
```

Ожидаемо: пускает сразу, пароль не спрашивает.

**Если нет:** [troubleshooting №6, №7](../00-intro/troubleshooting.md) — ключ, права, пользователь.

---

## 7. Пароли и root по SSH отключены

С хоста:

```powershell
ssh -o PreferredAuthentications=password -p 2222 user@127.0.0.1
# ожидаемо: Permission denied (publickey)
```

В VM:

```bash
sudo sshd -t && echo "конфиг корректен"
sudo grep -E '^(PasswordAuthentication|PermitRootLogin)' /etc/ssh/sshd_config.d/*.conf
# ожидаемо: PasswordAuthentication no, PermitRootLogin no
```

**Внимание:** этот пункт делается только после того, как пункт 6 работает. Иначе потеряете доступ.

---

## 8. Порты пробрасываются

В VM:

```bash
sudo python3 -m http.server 80
```

С хоста:

```powershell
curl http://127.0.0.1:8080
# ожидаемо: HTML-листинг директории
```

Остановить сервер: `Ctrl+C`.

**Если нет:** [troubleshooting №10](../00-intro/troubleshooting.md) — занятый порт, сервис на localhost,
правило проброса.

---

## 9. Host-only сеть работает

В VM:

```bash
ip -4 addr show | grep 192.168.56    # адрес есть
```

С хоста:

```powershell
ping 192.168.56.10                   # подставьте адрес из VM
```

---

## 10. Снапшот создан и проверен откатом

1. `Machine → Snapshots` → есть `clean-install`.
2. Создать файл в VM, откатиться на `clean-install`, убедиться, что файл исчез.

**Если откат не проверяли — пункт не сдан.** Непроверенный снапшот — это не точка возврата.

---

## 11. Репозиторий курса опубликован

```bash
cd ~/devops-journey && git log --oneline | head -5 && git remote -v
```

Ожидаемо: ≥ 3 коммитов, `origin` указывает на GitHub, репозиторий открывается в браузере,
README виден, `.gitignore` содержит `id_ed25519`, `*.pem`, `.env`, `*terraform.tfstate*`.

---

## 12. Диагностический тест пройден и записан

```bash
cat ~/devops-journey/notes/00-intro/baseline.md
```

Ожидаемо: дата, результат `__ / 30`, три списка («не понимаю», «слышал», «умею»).

---

## 13. Журнал ошибок начат

```bash
ls ~/devops-journey/notes/journal/ | head
cat ~/devops-journey/notes/journal/$(ls ~/devops-journey/notes/journal/ | grep -v template | head -1)
```

Ожидаемо: минимум одна запись по шаблону «симптом → диагноз → лечение → вывод».

---

## 14. Трекер обновлён

- [ ] В [progress.html](../progress.html) блок 0 отмечен, гейт включён.
- [ ] JSON-бэкап сохранён в `docs/progress.json` и закоммичен.

---

## Итог

Все 14 пунктов — **гейт М0 сдан**. Отметьте в трекере и переходите к М1.

Если 1–2 пункта не закрываются больше двух дней — не сидите в них: откатитесь на `clean-install`,
пройдите 00.3 заново (это 40 минут) и сдайте. Упорство в тупике — не добродетель.

| Пункт | Статус | Дата |
|---|---|---|
| 1. VM грузится | ☐ | |
| 2. Ubuntu 24.04 | ☐ | |
| 3. Обновления | ☐ | |
| 4. Пакеты | ☐ | |
| 5. sshd работает | ☐ | |
| 6. Вход по ключу | ☐ | |
| 7. Пароли/root отключены | ☐ | |
| 8. Проброс портов | ☐ | |
| 9. Host-only | ☐ | |
| 10. Снапшот + откат | ☐ | |
| 11. Репозиторий | ☐ | |
| 12. Тест 30 вопросов | ☐ | |
| 13. Журнал ошибок | ☐ | |
| 14. Трекер | ☐ | |
