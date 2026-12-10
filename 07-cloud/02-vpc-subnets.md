# 7.2. VPC, подсети, CIDR и группы безопасности

**8 часов · сеть в облаке проектируют один раз, а чинят каждую неделю**

---

## 1. Зачем это

Сеть — единственный слой, который нельзя «пересоздать» без простоя: адреса уже в конфигах, DNS, белых списках баз и чужих системах. CIDR планируют заранее, а не «нарисуем /24, потом расширим».

И 80% обращений «сервис не работает» — это сеть: под не видит базу, VM не выходит в интернет, балансировщик отдаёт 503. Диагностика всегда одна: источник, назначение, порт, правила на обоих концах.

Третий навык — не запереть себя: после удаления правила 22 доступ теряется, и чинить его придётся через серийную консоль.

---

## 2. Теоретический базис

### Сеть и подсети

VPC — логическая сеть в каталоге, внутри неё живут подсети. Сеть не привязана к зоне, а **подсеть привязана**: один CIDR, одна зона. Для двух зон — две подсети.

Ресурсы в одной сети видят друг друга по внутренним IP без NAT. Ресурсы в разных сетях — нет, пока не настроен peering или они не соединены через публичные адреса. VPC — региональный ресурс: между регионами только интернет или VPN.

### CIDR-планирование

- RFC 1918: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`. В облаке берите `10.x`.
- В `/24` не 256 доступных адресов: часть служебная. Для приложений хватает.
- Не пересекайтесь с офисом, VPN и второй облачной сетью. Пересечение CIDR маршрутом не лечится.
- Две зоны — две подсети: `10.10.1.0/24` и `10.10.2.0/24`.

### Группы безопасности

**SG** — stateful-фильтр на сетевом интерфейсе: разрешённые правила, остальное запрещено. Ответ на разрешённое соединение проходит сам, обратное правило не нужно.

В Yandex Cloud SG вешается **на интерфейс VM или кластера**, а не на подсеть. Новая VM без SG останется открытой, сколько бы правил ни было «в подсети». В AWS SG тоже на интерфейсе, а на подсеть вешают NACL — аналога в YC нет.

По умолчанию входящий трафик запрещён, исходящий разрешён. Если вы удалили стандартное правило egress, `apt` и pull образов перестают работать — и это не «сломался интернет».

### NAT, публичные и приватные адреса

| Что | Как работает | Когда нужно |
|---|---|---|
| Публичный IP на VM | адрес на интерфейсе, виден из интернета | SSH, отладка, маленький стенд |
| Приватная подсеть | адресов из интернета нет | базы, поды, внутренние сервисы |
| NAT-шлюз | исходящий трафик через шлюз | обновления из приватной подсети |
| Статический IP | зарезервирован за вами | DNS, белый список у партнёра |

NAT-шлюз прикрепляется к подсети через таблицу маршрутов с маршрутом `0.0.0.0/0 → gateway`. Шлюз **платный по часам** даже без трафика. Без него приватная подсеть в интернет не выйдет: `apt update` висит, `ping` внутри сети идёт.

### DNS-зона

**Публичная зона** работает, только если у регистратора прописаны NS-серверы зоны: без делегирования мир её не видит. **Приватная** привязана к VPC и видна только внутри. Записи: `A`, `AAAA`, `CNAME`, `TXT`, `NS`. TTL задаёт, сколько живёт кэш: пока он не истёк, старый адрес продолжает отвечать.

---

## 3. Команды и синтаксис

| Команда / флаг | Что делает | Зачем |
|---|---|---|
| `yc vpc network create --name <n>` | создать VPC | базовая сеть каталога |
| `yc vpc subnet create --name <n> --network-name <net> --zone <z> --range <cidr>` | зональная подсеть | адреса для ресурсов |
| `yc vpc subnet list-used-addresses --name <s>` | занятые адреса | понять, что место кончается |
| `yc vpc security-group create --name <n> --network-name <net>` | создать SG | фильтр на интерфейсе |
| `yc vpc security-group update-rules <sg> --add-rule "direction=ingress,port=22,protocol=tcp,v4-cidrs=[<ip>/32]"` | добавить правило | доступ по SSH |
| `yc vpc address create --name <n> --external ipv4 --zone <z>` | зарезервировать IP | постоянный адрес для DNS |
| `yc vpc gateway create --name <n>` | создать NAT-шлюз | выход из приватной подсети |
| `yc vpc route-table create --name <n> --network-name <net> --route destination=0.0.0.0/0,gateway-id=<gw>` | таблица маршрутов | направить трафик в NAT |
| `yc vpc subnet update <s> --route-table-name <rt>` | привязать таблицу | включить NAT |
| `yc dns zone create --name <n> --zone <domain.>` | создать зону | имена для сервисов |
| `yc dns zone add-records --name <n> --record "app A 300 <ip>"` | добавить запись | имя → адрес |
| `dig +short app.example.com @<ns>` | проверить ответ | не гадать, а смотреть |

---

## 4. Лабораторная работа

> **Перед лабораторной.** NAT-шлюз и статический IP платные: шлюз тарифицируется по часам даже без трафика. Грант/free tier покроет часы лабы, но уборка обязательна. Если облака нет: опишите сеть в Terraform, прогоните `terraform validate` и `terraform plan` (план не создаёт ресурсы), шаги разберите по `yc vpc --help`.

### Шаг 1. Сеть и две подсети

```bash
yc vpc network create --name cloud-net
yc vpc subnet create --name app-a --network-name cloud-net \
  --zone ru-central1-a --range 10.10.1.0/24
yc vpc subnet create --name app-b --network-name cloud-net \
  --zone ru-central1-b --range 10.10.2.0/24
yc vpc subnet list
```

**Проверка:** две подсети, разные зоны и диапазоны.

### Шаг 2. Группа безопасности

```bash
yc vpc security-group create --name web-sg --network-name cloud-net
yc vpc security-group update-rules web-sg --add-rule \
  "direction=ingress,port=22,protocol=tcp,v4-cidrs=[<ваш-ip>/32,10.10.0.0/16]"
yc vpc security-group update-rules web-sg --add-rule \
  "direction=ingress,port=80,protocol=tcp,v4-cidrs=[0.0.0.0/0]"
```

**Проверка:** два ingress-правила; SSH — с вашего адреса и из VPC, чтобы работал jump-хост.

### Шаг 3. NAT-шлюз и маршрут

```bash
yc vpc gateway create --name nat-gw
yc vpc route-table create --name nat-rt --network-name cloud-net \
  --route destination=0.0.0.0/0,gateway-id=<id-шлюза>
yc vpc subnet update app-b --route-table-name nat-rt
```

**Проверка:** `yc vpc route-table list` содержит маршрут по умолчанию.

### Шаг 4. Публичная и приватная VM

```bash
yc compute instance create --name web-vm --zone ru-central1-a \
  --network-interface subnet-name=app-a,nat-ip-version=ipv4,security-group-ids=<web-sg> \
  --create-boot-disk image-folder-id=standard-images,image-family=ubuntu-2404-lts,size=20 \
  --ssh-key ~/.ssh/id_ed25519.pub

yc compute instance create --name db-vm --zone ru-central1-b \
  --network-interface subnet-name=app-b,security-group-ids=<web-sg> \
  --create-boot-disk image-folder-id=standard-images,image-family=ubuntu-2404-lts,size=20 \
  --ssh-key ~/.ssh/id_ed25519.pub
```

**Проверка:** у `web-vm` есть публичный адрес, у `db-vm` — только внутренний (`yc compute instance get --name db-vm --format yaml`).

### Шаг 5. NAT работает, изоляция тоже

```bash
ssh -J ubuntu@<публичный-ip-web> ubuntu@10.10.2.x   # на db-vm
curl -s -o /dev/null -w "%{http_code}\n" https://example.com
ip route
```

**Проверка:** `200` от `curl`. Уберите таблицу маршрутов (`yc vpc subnet update app-b --route-table-name ""`) — `curl` перестанет отвечать, а `ping 10.10.1.x` продолжит. Верните.

### Шаг 6. DNS-зона и запись

```bash
yc dns zone create --name internal-zone --zone internal.example.
yc dns zone add-records --name internal-zone --record "db 300 A 10.10.2.10"
yc dns zone list-records --name internal-zone
```

**Проверка:** запись `db 300 A 10.10.2.10` в списке. Для публичного домена нужна ещё делегация NS у регистратора.

### Шаг 7. Уборка

```bash
yc compute instance delete --name web-vm
yc compute instance delete --name db-vm
yc vpc gateway delete --name nat-gw
yc vpc route-table delete --name nat-rt
yc vpc subnet delete --name app-a
yc vpc subnet delete --name app-b
yc vpc network delete --name cloud-net
```

**Проверка:** списки VM, шлюзов и сетей пусты.

---

## 5. Частые ошибки новичков

1. **SG на подсеть не защищает всё.** SG висит на интерфейсе: VM без группы останется открытой.
2. **Только ingress.** Убрали egress — `apt` и pull образов умирают; это не «сломался интернет».
3. **Пересечение CIDR с офисом или VPN.** Адреса неоднозначны, соединение не поднимается.
4. **Подсеть `/28` на всё.** 16 адресов минус служебные — не хватит даже на пару VM.
5. **NAT без таблицы маршрутов.** Шлюз платный, а трафик не идёт: нужен маршрут и привязка.
6. **Забытый статический IP.** Не привязан, но тарифицируется — непонятная строчка в счёте.
7. **Динамический IP вместо статического.** После остановки адрес меняется, DNS ломается.
8. **Публичная зона без делегирования.** Записи есть, `dig` снаружи пуст.
9. **Долгий TTL на переезде.** Запись изменена, кэш держит старый адрес часы.
10. **SSH с `0.0.0.0/0`.** Открытый 22-й находят сканеры за минуты.

---

## 6. Сломай и почини

### Поломка 1: «пропал интернет», а SSH работает

```bash
yc vpc subnet update app-b --route-table-name ""
```

**Симптом:** SSH на публичную VM работает, `ping 10.10.1.5` идёт, а с приватной `curl https://example.com` висит до таймаута, `apt update` не двигается.

**Разбор:** у подсети больше нет маршрута по умолчанию — пакеты не знают, куда идти.

**Лечение:** вернуть таблицу маршрутов.

```bash
yc vpc subnet update app-b --route-table-name nat-rt
```

Если не помогло — смотрите egress в SG.

**Вывод:** «нет интернета» при рабочем SSH — это маршрут, NAT или egress, а не DNS.

### Поломка 2: сами закрыли себе SSH

```bash
yc vpc security-group update-rules web-sg --remove-rule \
  "direction=ingress,port=22,protocol=tcp,v4-cidrs=[<ваш-ip>/32]"
ssh ubuntu@<публичный-ip>
```

**Симптом:** `ssh: connect to host ... port 22: Connection timed out`.

**Разбор:** timeout, а не `Connection refused`, значит пакеты отбрасываются молча: порт слушается, но SG не пропускает.

**Лечение:** вернуть правило из консоли или через серийную консоль.

```bash
yc compute instance add-metadata --name web-vm --metadata serial-port-enable=1
yc compute instance connect-to-serial-port --name web-vm
```

**Вывод:** перед правкой SG сохраняйте правила (`yc vpc security-group get web-sg --format yaml > sg-backup.yaml`), а на VM держите серийную консоль.

---

## 7. Контрольные вопросы

<details><summary>1. Чем VPC отличается от подсети?</summary>

VPC — сеть в каталоге, подсеть — её зональный сегмент с CIDR; в одной сети подсетей много.
</details>

<details><summary>2. Почему подсеть привязана к зоне?</summary>

Это зональный ресурс в Yandex Cloud и AWS; отказоустойчивость даёт пара подсетей в разных зонах.
</details>

<details><summary>3. Что значит stateful у security group?</summary>

Ответ разрешённого соединения проходит сам; исходящие всё равно требуют правила egress.
</details>

<details><summary>4. Почему SG на подсеть не защищает?</summary>

SG на интерфейсе: VM без группы открыта, даже если «в подсети правила есть».
</details>

<details><summary>5. Зачем NAT, если есть публичный IP?</summary>

Публичный IP открывает ресурс из интернета; NAT даёт исходящий доступ подсети, не открывая её.
</details>

<details><summary>6. Сколько стоит NAT-шлюз?</summary>

По часам плюс трафик; поэтому шлюз гасят сразу после лабы.
</details>

<details><summary>7. Чем статический IP отличается от динамического?</summary>

Статический зарезервирован и тарифицируется; динамический меняется при остановке VM.
</details>

<details><summary>8. Почему публичная DNS-зона не отвечает?</summary>

Нет делегирования NS у регистратора: записи в зоне есть, но мир их не видит.
</details>

<details><summary>9. Что будет при пересечении CIDR двух сетей?</summary>

Маршрутизация невозможна: адреса неоднозначны, лечится только перепланированием.
</details>

<details><summary>10. Как понять, что кончились адреса?</summary>

`list-used-addresses` показывает занятые, а создание интерфейса падает с ошибкой.
</details>

---

## 8. Критерий готовности

- [ ] Спроектировал `/16` и две подсети `/24` в разных зонах, объяснил выбор.
- [ ] Создал сеть, подсети и SG с двумя ingress; SSH не с `0.0.0.0/0`.
- [ ] Поднял NAT-шлюз, таблицу маршрутов и привязал к приватной подсети.
- [ ] Поднял две VM и вошёл на приватную через `ssh -J`.
- [ ] Показал выход через NAT и его отсутствие без маршрута.
- [ ] Создал DNS-зону и запись, проверил `list-records` и `dig`.
- [ ] Воспроизвёл потерю SSH и объяснил разницу timeout/refused.
- [ ] Снёс VM, шлюз, маршруты, подсети и сеть, проверил списки.

### Погасить ресурсы

Платные: NAT-шлюз, публичный IP, VM. Порядок: VM → статические адреса → шлюз → таблица маршрутов → подсети → сеть. Проверка: `yc vpc gateway list`, `yc vpc address list`, `yc compute instance list` пусты. Если оставили стенд, запишите дату и сумму в README и вернитесь к уборке в 7.8.

**Дальше:** [7.3. VM, образы и cloud-init](03-vm-cloudinit.md).
