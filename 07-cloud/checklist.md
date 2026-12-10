# Гейт М7 — чек-лист

Модуль закрыт, когда каждый пункт проверен командой. «Помню, что создавал» — не аргумент: облако не прощает забытых ресурсов, а счёт приходит независимо от того, что вы помните.

---

## 1. Уроки и конспекты

- [ ] Все 8 уроков пройдены, лабораторные сделаны.
- [ ] В `notes/07-cloud/` есть конспект по каждому уроку.
- [ ] Вопросы модуля — 32 из 40 минимум.
- [ ] Журнал ошибок: ≥ 6 записей, в каждой — «как не повторить».
- [ ] В конспектах есть таблица «Yandex Cloud ↔ AWS» из 7.1 и 7.4.

```bash
ls ~/devops-journey/notes/07-cloud | wc -l
grep -c "AWS" ~/devops-journey/notes/07-cloud/*.md
```

---

## 2. IAM и доступы

```bash
yc config list
yc iam service-account list
yc resource-manager folder list-access-bindings cloud-stand
yc iam key list --service-account-name <sa>
```

- [ ] Есть отдельные SA под деплой, Kubernetes и storage.
- [ ] Ни у одного SA нет ролей `editor`/`admin` на облако.
- [ ] Ключи не лежат в git: `git log -p | grep -c "private_key"` возвращает 0.
- [ ] Объясняю, зачем `iam.serviceAccounts.user` тому, кто привязывает SA.
- [ ] Умею показать, что SA не может больше, чем разрешено.

---

## 3. Сеть и CIDR

```bash
yc vpc network list
yc vpc subnet list
yc vpc security-group list
yc vpc security-group get <sg> --format yaml
```

- [ ] Сеть `/16`, подсети `/24`, диапазоны не пересекаются с офисом и VPN.
- [ ] Две подсети в разных зонах, объясняю зачем.
- [ ] В SG есть ровно нужные ingress; SSH не с `0.0.0.0/0`.
- [ ] Проверил egress: после удаления правила интернет пропадает (и вернул).
- [ ] Умею объяснить, почему SG на подсеть не защищает VM.
- [ ] NAT-шлюз и таблица маршрутов проверены: приватная VM выходит наружу.

---

## 4. VM, образы и cloud-init

```bash
yc compute instance list
yc compute instance get --name <vm> --format yaml | grep -A6 metadata
yc compute disk list
yc compute snapshot list
```

- [ ] VM создаётся одной командой с `--metadata-from-file` и `--ssh-key`.
- [ ] cloud-init отработал: `cloud-init status --long` → `done`, nginx на месте.
- [ ] Воспроизвёл «VM без настроек» и нашёл причину в логе.
- [ ] Снапшот снят после остановки сервиса, клон проверен.
- [ ] Отдельный диск пережил удаление VM — и я это показал.
- [ ] Объяснил, почему после `stop/start` меняется IP.

---

## 5. Managed Kubernetes

```bash
yc managed-kubernetes cluster list
yc managed-kubernetes node-group list
kubectl get nodes
kubectl get pods -A
```

- [ ] Кластер `RUNNING`, узлы `Ready`, kubeconfig получен через `--external` или `--internal`.
- [ ] SA кластера и узлов разные, роли проверены.
- [ ] hello-world задеплоен и доступен через сервис.
- [ ] Воспроизвёл `ImagePullBackOff` и `Forbidden`, объяснил разницу.
- [ ] Объяснил, из чего складывается счёт за кластер.
- [ ] Кластер удалён: `yc managed-kubernetes cluster list` пуст.

---

## 6. Managed PostgreSQL

```bash
yc managed-postgresql cluster list
yc managed-postgresql hosts list --cluster-name <pg>
yc managed-postgresql backup list --cluster-id <id>
```

- [ ] База в приватной подсети, публичного IP нет.
- [ ] SG пропускает 5432 только из подсети приложения.
- [ ] Подключение из подсети приложения с `sslmode=verify-full`.
- [ ] Снаружи — таймаут; я показал это.
- [ ] Есть отдельный пользователь с ограниченными правами.
- [ ] Объяснил, как проверяется восстановление из бэкапа.
- [ ] Кластер удалён, бэкапы не остались.

---

## 7. Object Storage, Registry, Lockbox

```bash
yc storage bucket list
yc container registry list
yc container image list
yc lockbox secret list
```

- [ ] Бакет с уникальным именем, объект загружен через `--endpoint-url`.
- [ ] Версионирование включено, presigned URL работает и истекает.
- [ ] Правило жизненного цикла видно в конфигурации.
- [ ] Образ запушен в registry с тегом версии, не `latest`.
- [ ] Секрет создан, значение получено по ключу.
- [ ] Объяснил разницу ролей pusher и puller.
- [ ] Бакет, registry и секрет удалены; бакет — после очистки.

---

## 8. Балансировщик, домен и TLS

```bash
yc alb load-balancer list
yc alb backend-group get <bg> --format yaml
yc certificate-manager certificate list
yc dns zone list-records --name <zone>
```

- [ ] Приложение отвечает `200` на `/health` локально.
- [ ] Health check проходит, у балансировщика есть публичный IP.
- [ ] A-запись указывает на балансировщик, а не на VM.
- [ ] Сертификат в статусе `ISSUED`, HTTPS отдаёт `200`, редирект с 80 работает.
- [ ] `openssl s_client` показывает правильный домен и срок.
- [ ] Воспроизвёл `503` через health check и объяснил диагностику.
- [ ] Балансировщик, роутер, группы и сертификат удалены.

---

## 9. Стоимость и бюджет

```bash
yc billing account list
yc billing budget list
```

- [ ] Бюджет создан, уведомления включены на 50/80/100%.
- [ ] В `costs.md` есть смета на лабу и на месяц, итог меньше гранта.
- [ ] На ресурсах стоят метки `env`, `owner`, `module`.
- [ ] Объясняю каждую строку счёта и её источник.
- [ ] Знаю, что бюджет не останавливает ресурсы.

---

## 10. Уборка и «хвосты»

```bash
yc compute instance list; yc compute disk list; yc compute snapshot list
yc vpc address list; yc vpc gateway list; yc alb load-balancer list
yc managed-postgresql cluster list; yc managed-kubernetes cluster list
yc storage bucket list; yc container registry list
```

- [ ] Все списки пусты или каждая строка осознанно оставлена и записана.
- [ ] Удаление шло по зависимостям, без «повторяю команду, пока не получится».
- [ ] Проверил другие каталоги: ресурсы не уехали в соседний.
- [ ] Понимаю, почему счёт не падает сразу после удаления.

---

## 11. Артефакт `cloud-stand`

```bash
cd ~/cloud-stand
test -f README.md && grep -c 'mermaid' README.md
test -f costs.md && head -20 costs.md
git log --oneline -10
```

- [ ] `README` содержит схему Mermaid и порядок развёртывания по шагам.
- [ ] `costs.md` заполнен по шаблону из [project.md](project.md).
- [ ] Скрипт или набор команд поднимает стенд с нуля.
- [ ] Есть раздел «что сломалось и как чинил» с тремя реальными случаями.
- [ ] Репозиторий публичный, история осмысленная, секретов нет.
- [ ] Артефакт соответствует [project.md](project.md).

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и конспекты | ☐ | |
| 2. IAM и доступы | ☐ | |
| 3. Сеть и CIDR | ☐ | |
| 4. VM и cloud-init | ☐ | |
| 5. Managed Kubernetes | ☐ | |
| 6. Managed PostgreSQL | ☐ | |
| 7. Storage, Registry, Lockbox | ☐ | |
| 8. Балансировщик, DNS, TLS | ☐ | |
| 9. Стоимость и бюджет | ☐ | |
| 10. Уборка и хвосты | ☐ | |
| 11. Артефакт cloud-stand | ☐ | |

Все 11 — гейт М7 сдан. Отметить в трекере и переходить к М8 (Terraform/OpenTofu + Ansible), где этот же стенд описывается кодом.
