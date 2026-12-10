# М6. Troubleshooting: 12 проблем CI/CD

Формат: **симптом → почему → что делать**. Все кейсы — из этого модуля, на VM и в GitHub/GitLab.

---

## 1. Workflow не запускается

**Симптом:** пуш прошёл, вкладка Actions пуста: ни запуска, ни ошибки. Или запуск есть, но не на той ветке.

**Почему:** файл лежит не в `.github/workflows/`; YAML невалиден; `on:` фильтрует другую ветку или путь;
workflow отключён в UI; для `push` в тег нужен отдельный триггер.

**Что делать:**

```bash
ls -la .github/workflows/
python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))" && echo "yaml ок"
git branch --show-current
grep -n -A4 "^on:" .github/workflows/ci.yml
```

Проверьте фильтры (`branches`, `paths`), включён ли workflow (`Actions → All workflows`), и не сработал ли
`[skip ci]` в сообщении коммита.

---

## 2. «Resource not accessible by integration»

**Симптом:** джоб падает при попытке создать комментарий в PR, обновить релиз, запушить образ.

**Почему:** у `GITHUB_TOKEN` не хватает прав. По умолчанию набор шире или уже нужного в зависимости от
настроек репозитория, а в новом репозитории часто `contents: read` и больше ничего.

**Что делать:**

```yaml
permissions:
  contents: read
  pull-requests: write     # комментарии в PR
  packages: write          # push в GHCR
```

Добавляйте по одному праву и проверяйте. Не ставьте `write-all` — это лечит симптом и создаёт проблему
безопасности. Для приватных registry и сторонних сервисов нужен не `GITHUB_TOKEN`, а свой секрет.

---

## 3. Раннер offline

**Симптом:** в `Settings → Actions → Runners` раннер серый, джобы висят в `Queued`.

**Почему:** служба остановлена; машина перезагрузилась без `enable`; нет исходящего доступа к
`api.github.com`; истекли/повреждены `.credentials`; раннер обновляется.

**Что делать:**

```bash
sudo systemctl status 'actions.runner.*' --no-pager
sudo systemctl is-enabled 'actions.runner.*'
journalctl -u 'actions.runner.*' -n 40 --no-pager
sudo tail -40 /home/runner/actions-runner/_diag/Runner_*.log
curl -sI https://api.github.com | head -1
```

`401` в логе — перерегистрируйте раннер новым токеном с `--replace`. Нет сети — смотрите прокси
(`HTTPS_PROXY`) и фаервол: нужен только исходящий 443.

---

## 4. Секрет пустой

**Симптом:** `echo "длина: ${#SECRET}"` печатает `0`, хотя секрет в настройках есть. В логе — пустая строка.

**Почему:** три классические причины: секрет использован в `if:`/`runs-on` (там он недоступен); имя
опечатано (`secrets.MySecret` вместо `secrets.MY_SECRET`); в джобе не указан `environment:`, к которому
привязан environment-секрет. Четвёртая — попытка подставить `${SECRET}` вместо `${{ secrets.SECRET }}` в
шаге без `env`.

**Что делать:**

```bash
gh secret list
gh variable list
```

```yaml
    steps:
      - run: test -n "${MY_SECRET}" && echo "есть" || { echo "пусто"; exit 1; }
        env:
          MY_SECRET: ${{ secrets.MY_SECRET }}
```

Правило: `${{ }}` — подстановка значения, `$VAR` — переменная окружения. Секрет попадает в окружение
только через `env:`.

---

## 5. `docker build` теряет кэш

**Симптом:** каждая сборка идёт столько же, сколько первая; `pip install` выполняется всегда.

**Почему:** `COPY . .` до установки зависимостей; нет `.dockerignore` (`.git`, `node_modules`, `__pycache__`
меняются каждый раз); кэш локальный и раннер чистый; `--no-cache`; кэш не выгружается в registry.

**Что делать:**

```bash
docker build --progress=plain -t app:test . 2>&1 | grep -E "CACHED|RUN pip"
docker buildx build --cache-from type=registry,ref=ghcr.io/org/app:buildcache --cache-to type=registry,ref=ghcr.io/org/app:buildcache,mode=max -t app:test .
```

Порядок в `Dockerfile`: сначала `COPY requirements.txt` + `RUN pip install`, только потом `COPY app/`.
`.dockerignore` обязателен.

---

## 6. CI-переменная видна в логе

**Симптом:** в логе джоба — значение токена, хотя GitHub маскирует секреты.

**Почему:** маска ищет точное значение: `base64`, `set -x`, `curl -v`, конкатенация и разбиение строки
обходят её. `--build-arg` оставляет значение в слое образа. Секрет в URL попадает в логи прокси.

**Что делать:**

1. Немедленно **ротировать** секрет — он уже скомпрометирован.
2. Удалить лог запуска.
3. Исправить: `set +x` до работы с секретом, передача через файл/`stdin`, `echo "::add-mask::$VAL"` для
   динамических значений.

```bash
gh secret set MY_SECRET --body "new-value"
gh run list --limit 5
```

---

## 7. «context deadline exceeded» на self-hosted

**Симптом:** джоб запускается на своей VM и падает через минуту с `context deadline exceeded` или
`Failed to acquire a token`.

**Почему:** раннер не может достучаться до API GitHub в нужный срок: медленный прокси, блокировка исходящих,
неверное время на VM (TLS-проверка), перегрузка машины (нет CPU/памяти для `Runner.Listener`).

**Что делать:**

```bash
timedatectl status                    # часы и синхронизация
curl -sS -o /dev/null -w '%{time_total}s\n' https://api.github.com
free -h; uptime; nproc
journalctl -u 'actions.runner.*' -n 50 --no-pager
sudo tail -50 /home/runner/actions-runner/_diag/Runner_*.log
```

Проверьте `HTTPS_PROXY`, `no_proxy`, время (NTP), и не запущен ли на той же VM ещё один тяжёлый процесс.

---

## 8. `exit code 1` без логов

**Симптом:** джоб красный, в логе — только `Process completed with exit code 1`.

**Почему:** команда упала до вывода (`command not found`, нет прав, пустая переменная под `set -u`); вывод
съеден (`>/dev/null 2>&1`); несколько команд в одной строке и упала не первая; в `run: |` нет `set -e`, и
ошибка произошла в последней команде.

**Что делать:**

```yaml
      - run: |
          set -euo pipefail
          set -x
          ./scripts/build.sh
```

Локально повторите ту же команду в том же окружении (тот же образ, те же переменные). В GitLab смотрите
полный лог джоба (`Build → Jobs → job → Complete raw`): интерфейс иногда обрезает вывод.

---

## 9. Артефакт не находится между джобами

**Симптом:** в `build` файл создан, в `deploy` — `No such file or directory`.

**Почему:** каждый джоб выполняется на новом раннере, диск не общий. Артефакт не выгружен, выгружен из
несуществующего пути, лежит под другим именем или джоб не имеет `needs`.

**Что делать:**

```yaml
  build:
    steps:
      - run: mkdir -p out && cp dist/app.tar.gz out/ && ls -la out/
      - uses: actions/upload-artifact@v4
        with:
          name: app-dist
          path: out/app.tar.gz
  deploy:
    needs: build
    steps:
      - uses: actions/download-artifact@v4
        with:
          name: app-dist
          path: out
      - run: ls -la out/
```

Проверяйте `ls` до выгрузки и имя артефакта: при несовпадении `download-artifact` создаст пустой каталог
или упадёт.

---

## 10. `EACCES` на `docker.sock`

**Симптом:** в джобе `permission denied while trying to connect to the Docker daemon socket at
unix:///var/run/docker.sock`.

**Почему:** пользователь раннера не в группе `docker`; в GitLab docker-executor не смонтирован socket;
SELinux/AppArmor; rootless Docker и переменная `DOCKER_HOST` не задана.

**Что делать:**

```bash
sudo usermod -aG docker runner
sudo -u runner -H bash -c 'docker ps'          # проверка без перелогина сессии
ls -l /var/run/docker.sock
```

Для GitLab Runner: `--docker-volumes /var/run/docker.sock:/var/run/docker.sock`. Помните: доступ к
`docker.sock` = root на хосте. Если это неприемлемо — используйте rootless (М5) или Kaniko/buildx с
отдельным контекстом.

---

## 11. PR из форка без секретов

**Симптом:** пайплайн в PR из форка красный: тесты проходят, деплой/публикация падают на пустом токене.

**Почему:** GitHub **не передаёт секреты** в джобы, запущенные из форка, — это защита от выполнения чужого
кода с вашими ключами. `GITHUB_TOKEN` при этом доступен только на чтение.

**Что делать:** разделить пайплайны.

```yaml
on:
  pull_request:            # только проверки, без секретов
  push:
    branches: [main]       # деплой и публикация — здесь
```

Не используйте `pull_request_target` с checkout кода из PR: это ровно тот сценарий, где чужой код получает
ваши секреты. Для деплоя из PR — только через отдельный workflow с approval.

---

## 12. Flaky-тест в матрице

**Симптом:** в матрице 4 прогона, один красный, при перезапуске зелёный; на другой версии Python — стабильно
красный.

**Почему:** тест зависит от времени, порядка, сети или общего состояния (`tmp`-файлы, порт, БД); гонка в
тестах; разное поведение версий; `fail-fast: false` показывает все комбинации, и одна падает.

**Что делать:**

```bash
pytest -q --maxfail=1 -p no:randomly                  # исключить зависимость от порядка
pytest -q tests/test_flaky.py --count=20 2>/dev/null || for i in $(seq 1 20); do pytest -q tests/test_flaky.py; done
```

Признаки и лечение: `tmp_path` вместо фиксированных путей, свободный порт вместо `8080`, `freezegun` вместо
`datetime.now()`, мок сети, изоляция БД. Если тест нестабилен принципиально — помечайте `xfail` с задачей,
а не перезапускайте пайплайн: перезапуск скрывает дефект.

---

## Если ничего не помогло

1. Сузьте проблему: `set -x`, `docker logs`, `journalctl -u`, полный raw-лог джоба.
2. Воспроизведите локально в том же образе и с теми же переменными.
3. Запишите кейс в журнал: симптом, что проверяли, что помогло — это и есть материал для собеседования.
