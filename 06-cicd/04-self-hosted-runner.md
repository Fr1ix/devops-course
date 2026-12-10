# 6.4. Self-hosted runner на VM

**8 часов · урок, который делает деплой на вашу VM возможным — и показывает, чем это опасно**

---

## 1. Зачем это

Облачный раннер GitHub живёт в сети GitHub и до вашей VM за NAT не достанет: публичного адреса нет, а
открывать порт гипервизора наружу — плохая идея. Решение одно и оно же самое частое в компаниях:
**раннер работает на той машине, куда деплоим**. Он сам идёт наружу, забирает job и выполняет её локально.

Цена — доверие. Job выполняется от имени вашего пользователя, на вашем диске, с вашим Docker: любой, кто
может запустить workflow, может запустить **свой код** на вашей машине. Поэтому половина урока — риски и изоляция:
именно это спрашивают вопросом «а почему у вас self-hosted?».

---
## 2. Теоретический базис

### Как работает

`run.sh` держит long-poll (около 50 секунд) к `api.github.com`, забирает job с подходящими метками,
выполняет и отправляет лог. Нужен только **исходящий 443**; прокси задаётся через `HTTPS_PROXY`. «Раннер
offline» почти всегда означает сеть, остановленную службу или истёкшие учётные данные.

Метки — способ выбрать раннер: `self-hosted`, `linux`, `x64` добавляются сами, свои (`deploy`) задаются
при регистрации. `runs-on: [self-hosted, linux, deploy]` — логическое «И»: job уйдёт только туда, где есть
все три метки.

### Где что лежит

```
~/actions-runner/
├── config.sh, run.sh, svc.sh   ← управление
├── .runner                     ← имя и метки
├── .credentials                ← ключи раннера, chmod 600
├── _work/                      ← клоны репозитория (persistent!)
├── _diag/                      ← логи: Runner_*.log
└── bin/                        ← бинарь Runner.Listener
```

Служба ставится через `./svc.sh install <user>` и называется
`actions.runner.<owner>-<repo>.<name>.service`. Работает под указанным пользователем — это ключевое
решение по безопасности, а не деталь.

### Регистрация

Токен регистрации живёт час и выдаётся в `Settings → Actions → Runners → New self-hosted runner`. `config.sh`
пишет `.runner` и `.credentials`, после чего работает `run.sh`. Токен регистрации **не** равен PAT: он только на регистрацию.

### Риски

| Риск | Механика | Последствие |
|---|---|---|
| PR из форка | код из PR выполняется на раннере | чужой код на вашей машине |
| Секреты | доступны джобам вашего workflow | утечка в лог или артефакт |
| Persistent state | `_work/`, образы, `.env` остаются | секрет, попавший раз, живёт вечно |
| `docker` group | членство = права root | полный контроль над хостом |
| Домашний каталог | раннер видит `~/.ssh`, `~/.docker` | кража ключей |

Про форки важно понимать механику: GitHub **не передаёт секреты** в джобы из форка — это защита, а не баг.
Но при `pull_request_target` или деплойной метке код из PR всё равно окажется на машине: уже без секретов,
зато рядом с вашими файлами.

### Изоляция

1. Отдельный пользователь **без sudo**, служба от его имени. Никогда не root.
2. Отдельная VM или контейнер, если на машине есть что-то ценное.
3. Метки: деплой только `[self-hosted, linux, deploy]`, обычный CI — в облако.
4. `--ephemeral`: один джоб и выход, состояние не накапливается.
5. Не давать `docker.sock` без нужды: `docker run -v /:/host` никто не отменял.
6. Секреты — только в `secrets` GitHub, ничего на диске.

---
## 3. Команды и синтаксис

| Команда/параметр | Что делает | Когда использовать |
|---|---|---|
| `./config.sh --url <url> --token <t>` | регистрация раннера | один раз на машину |
| `--labels deploy,linux` | свои метки | выбор раннера в `runs-on` |
| `--name vm-runner` | имя в UI | несколько раннеров |
| `--unattended` | без интерактивных вопросов | скрипт/автоматизация |
| `--replace` | заменить раннер с тем же именем | переустановка |
| `--ephemeral` | один джоб и выход | изоляция и чистое состояние |
| `./svc.sh install <user>` | ставит systemd-службу | рабочий режим |
| `./svc.sh start/status/stop` | управление службой | диагностика |
| `journalctl -u actions.runner.*` | логи службы | «раннер offline» |
| `tail -f _diag/Runner_*.log` | лог самого раннера | сеть, регистрация, обновления |
| `./run.sh` | запуск вручную | отладка до установки службы |

Workflow, который гарантированно попадёт на вашу VM:

```yaml
name: where-am-i
on: [workflow_dispatch]
permissions:
  contents: read                  # 1. минимум прав даже на своём раннере
jobs:
  probe:
    runs-on: [self-hosted, linux, deploy]   # 2. все три метки обязательны
    timeout-minutes: 5                      # 3. чтобы зависший джоб не держал раннер
    steps:
      - run: hostname && uname -a && id    # 4. доказательство: это ваша VM
      - run: pwd && ls -la                 # 5. видно _work — persistent state
```

---

## 4. Лабораторная работа

На VM (Ubuntu Server 24.04), Docker из М5 уже есть. Перед лабой — **снапшот**: ставим службу, которая
переживёт перезагрузку.

### Шаг 1. Отдельный пользователь

```bash
sudo useradd -m -s /bin/bash runner
sudo usermod -aG docker runner          # осознанно: docker group ≈ root
sudo -u runner -H bash -c 'id && sudo -n true 2>&1 | head -1'   # sudo должен быть запрещён
```

Если `sudo` для `runner` работает — изоляция фиктивная, исправьте до продолжения.

### Шаг 2. Скачать и распаковать раннер

```bash
sudo -u runner -H bash <<'EOF'
cd ~
RUNNER_VERSION=2.321.0    # актуальную версию смотрите на странице релизов actions/runner
curl -fsSL -o runner.tar.gz \
  "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz"
mkdir -p ~/actions-runner && tar xzf runner.tar.gz -C ~/actions-runner
cd ~/actions-runner && ./bin/installdependencies.sh
EOF
```

### Шаг 3. Регистрация

Токен берётся в `Settings → Actions → Runners → New self-hosted runner` (живёт час). Через `gh`:

```bash
TOKEN=$(gh api -X POST "repos/$OWNER/$REPO/actions/runners/registration-token" --jq .token)
sudo -u runner -H bash -c "cd ~/actions-runner && ./config.sh \
  --url https://github.com/$OWNER/$REPO --token $TOKEN \
  --name vm-runner --labels self-hosted,linux,deploy --unattended --replace"
sudo ls -la /home/runner/actions-runner/.runner /home/runner/actions-runner/.credentials
```

Ожидаемо: `Runner successfully added`, а в `.runner` — имя и метки (токена там нет).

### Шаг 4. Служба

```bash
sudo -u runner -H bash -c 'cd ~/actions-runner && ./svc.sh install runner && ./svc.sh start'
sudo systemctl status 'actions.runner.*' --no-pager | head -5
journalctl -u 'actions.runner.*' -n 20 --no-pager
```

В статусе — `active (running)`, в UI (`Settings → Actions → Runners`) раннер становится `Idle` с метками
`self-hosted, linux, deploy`.

### Шаг 5. Job на своей VM

```bash
cd ~/lab/app-delivery
cat > .github/workflows/probe.yml <<'EOF'
name: probe
on: [workflow_dispatch]
permissions:
  contents: read
jobs:
  probe:
    runs-on: [self-hosted, linux, deploy]
    timeout-minutes: 5
    steps:
      - run: hostname && uname -a && id && pwd
EOF
git add . && git commit -qm "ci: probe" && git push
```

В логе — `hostname` вашей VM, `ubuntu` в `uname -a`, `uid=...(runner)`, путь внутри `_work`. Облако до VM
«достало» — только наоборот, VM пришла в облако.

### Шаг 6. Увидеть persistent state

```bash
cat > .github/workflows/state.yml <<'EOF'
name: state
on: [workflow_dispatch]
jobs:
  write:
    runs-on: [self-hosted, linux, deploy]
    steps:
      - run: date >> /home/runner/actions-runner/leak.txt
  read:
    needs: write
    runs-on: [self-hosted, linux, deploy]
    steps:
      - run: cat /home/runner/actions-runner/leak.txt && echo "файл пережил джоб"
EOF
```

Файл вне `_work` виден следующему джобу и любому следующему запуску. Так на self-hosted раннерах годами
живут чужие `.env` и ключи — поэтому `--ephemeral` не роскошь.

---
## 5. Частые ошибки новичков

1. **Раннер под root.** Любой джоб получает root на VM: одна ошибка в чужом action — и машина чужая.
2. **Self-hosted в публичном репозитории.** Любой PR выполняет код на вашей машине; GitHub предупреждает
   не зря.
3. **Секреты, положенные руками на диск.** `~/actions-runner/.env`, `~/.aws/credentials` остаются навсегда
   и доступны всем джобам.
4. **`docker` group без осознания.** Членство в группе `docker` — это root на хосте.
5. **`runs-on: self-hosted` без меток.** Job уйдёт на любой self-hosted раннер, включая чужой в организации.
6. **Один раннер на все джобы.** Параллельные джобы встают в очередь, и CI «внезапно медленный».
7. **`_work` как место для данных.** Раннер сам чистит рабочие копии: артефакты — в artifacts, данные —
   в volume.
8. **Забыть `--replace` при переустановке.** В UI остаются два «мёртвых» раннера.
9. **Не обновлять раннер.** Старые версии перестают работать после обновлений GitHub.
10. **Открывать порты «чтобы раннер работал».** Ему нужен только исходящий 443.

---
## 6. Сломай и почини

### Поломка 1: раннер Offline

**Воспроизведение.**

```bash
sudo -u runner -H bash -c 'cd ~/actions-runner && ./svc.sh stop'
sudo systemctl status 'actions.runner.*' --no-pager | head -5
```

В UI раннер через минуту становится `Offline`, джобы висят в `Queued`.

**Разбор.** Служба остановлена — соединение разорвано. Другие причины: нет исходящего доступа,
повреждены `.credentials`, машина перезагрузилась без `enable`.

**Лечение.**

```bash
sudo systemctl start 'actions.runner.*'
sudo systemctl is-enabled 'actions.runner.*'          # должно быть enabled
journalctl -u 'actions.runner.*' -n 30 --no-pager     # что говорит служба
sudo tail -30 /home/runner/actions-runner/_diag/Runner_*.log
```

Если в логе `401` — перерегистрируйте раннер новым токеном (`--replace`).

### Поломка 2: job вечно в Queued

**Воспроизведение.** Поставьте в workflow `runs-on: [self-hosted, linux, windows]` — метки, которой нет.

```bash
sed -i 's/runs-on: \[self-hosted, linux, deploy\]/runs-on: [self-hosted, linux, windows]/' \
  .github/workflows/probe.yml
git commit -qam "ci: wrong label" && git push
```

Job остаётся в `Queued` навсегда и ничего не пишет в лог.

**Разбор.** GitHub ищет раннер со **всеми** указанными метками; комбинация невыполнима, поэтому
job не начнётся никогда.

**Лечение.** Сверить метки в UI (`Settings → Actions → Runners`) с `runs-on` и повторить:

```bash
git revert --no-edit HEAD && git push
sudo cat /home/runner/actions-runner/.runner | grep -i label
```

---

## 7. Контрольные вопросы

<details><summary>1. Почему облачный раннер не может задеплоить на вашу VM?</summary>

VM за NAT гипервизора и не имеет публичного адреса, а входящие наружу не открывают. Раннер на самой VM
решает задачу: он сам инициирует исходящее соединение.
</details>

<details><summary>2. Какие сетевые требования у раннера?</summary>

Только исходящий HTTPS на 443 к `api.github.com`; входящие порты не нужны. При необходимости задаётся
`HTTPS_PROXY`.
</details>

<details><summary>3. Где лежат состояние и логи раннера?</summary>

`_work/` — рабочие копии, `_diag/` — логи `Runner_*.log`, `.runner` и `.credentials` — регистрация и
ключи, `bin/` — бинарь.
</details>

<details><summary>4. Чем опасен PR из форка?</summary>

Код из PR выполняется на вашей машине. Секреты GitHub в такой джоб не попадут, но ваши файлы, ключи и
Docker доступны — поэтому нужна изоляция.
</details>

<details><summary>5. Что такое persistent state и чем он плох?</summary>

Всё, что осталось на диске между джобами: файлы вне `_work`, образы, кэши. Секрет, попавший однажды,
доступен всем следующим джобам, а сборки перестают быть воспроизводимыми.
</details>

<details><summary>6. Почему `docker` group равна root?</summary>

Член группы запускает контейнеры с монтированием `/` и `--privileged`, то есть читает и меняет любые файлы
хоста. Это не «почти root», а root.
</details>

<details><summary>7. Зачем `--ephemeral`?</summary>

Раннер обслуживает один джоб и завершается: состояние не накапливается, следующий джоб получает чистую
машину. Обычно комбинируется с пересозданием VM или контейнера.
</details>

<details><summary>8. Как выбрать нужный раннер среди нескольких?</summary>

Метками: `runs-on` требует все перечисленные. Деплойные метки не должны совпадать с метками обычного CI.
</details>

<details><summary>9. Как поставить раннер службой?</summary>

`./config.sh` для регистрации, затем `./svc.sh install <user>` и `./svc.sh start`. Юнит
`actions.runner.<owner>-<repo>.<name>.service` должен быть `enabled`, иначе после перезагрузки — offline.
</details>

<details><summary>10. Что делать, если job висит в Queued?</summary>

Сверить `runs-on` с метками: GitHub требует все метки одновременно. Проверить, что раннер `Idle`, а не
`Offline`, и что self-hosted раннеры разрешены в репозитории.
</details>

---
## 8. Критерий готовности

- [ ] Объясняю, почему деплой на VM возможен только через раннер на самой VM.
- [ ] Раннер работает под отдельным пользователем, не root; `sudo` для него недоступен.
- [ ] Раннер зарегистрирован с метками `self-hosted, linux, deploy`.
- [ ] Раннер установлен как служба, `enabled`, переживает перезагрузку.
- [ ] Job с `runs-on: [self-hosted, linux, deploy]` показывает `hostname` моей VM.
- [ ] Показал файл, переживший джоб (persistent state).
- [ ] Воспроизвёл `Offline` (остановка службы) и `Queued` (неверные метки), починил оба.
- [ ] Назвал 5 рисков раннера и способ изоляции для каждого.
- [ ] Обе поломки разобраны, записи в журнале ошибок есть.

**Дальше:** [6.5. GitLab CI](05-gitlab-ci.md).
