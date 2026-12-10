# 3.7. Хуки, pre-commit и секреты в истории

**3 часа · урок про то, что стоит дороже всего: утёкший ключ**

---

## 1. Зачем это

Один закоммиченный приватный ключ или токен от облака — это не «мелкая опечатка». Это:

- счёт за криптомайнинг (реальные истории: десятки тысяч долларов за ночь);
- доступ к чужим данным;
- обязательная ротация всех связанных секретов;
- чистка истории, force-push и уведомление команды.

При этом защита стоит 15 минут настройки: локальный хук + серверная проверка + гигиена.

После урока вы умеете: не пустить секрет в коммит, поймать его в истории, правильно отреагировать
на утечку и настроить проверки в `pre-commit`.

---

## 2. Теоретический базис

### Клиентские хуки

Скрипты в `.git/hooks/` (по умолчанию `.sample`), выполняются локально:

| Хук | Когда | Типичное использование |
|---|---|---|
| `pre-commit` | до создания коммита | gitleaks, линтеры, проверка файлов |
| `commit-msg` | после ввода сообщения | проверка Conventional Commits |
| `pre-push` | перед отправкой | тесты, линтеры, запрет пуша в `main` |
| `post-checkout` | после переключения | установка зависимостей (редко) |

**Проблема:** `.git/hooks/` не версионируется, а хук можно обойти `--no-verify`. Значит, локальные
хуки — удобство, а не защита.

### Фреймворк `pre-commit`

Решает проблему «у всех разные хуки в `.git/hooks`»: конфиг в репозитории, установка одной командой.

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.21.2
    hooks: [{ id: gitleaks }]
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-added-large-files
```

```bash
pre-commit install              # поставить в .git/hooks
pre-commit run --all-files      # прогнать по всему репозиторию
pre-commit autoupdate           # обновить версии hooks
```

### Серверные хуки и CI

`pre-receive`/`update` на стороне Git-сервера — то, что нельзя обойти. Плюс:

- **CI-проверка** (тот же gitleaks в пайплайне) — обязательный статус в PR;
- **push protection** у GitHub/GitLab — блокирует пуш с похожим на секрет содержимым;
- **secret scanning** — постоянный мониторинг репозитория.

Только комбинация «локально + сервер» даёт реальную защиту: локальный хук ловит до коммита, сервер — если
хук обошли.

### Что считается секретом

| Секрет | Почему опасен |
|---|---|
| приватные SSH-ключи (`id_*`) | доступ к серверам |
| токены (GitHub, GitLab, cloud) | доступ к репозиториям/инфраструктуре |
| пароли в `.env`, `docker-compose.yml`, `values.yaml` | доступ к БД/сервисам |
| `kubeconfig` | полный доступ к кластеру |
| `terraform.tfstate` | содержит все ресурсы и часто секреты |
| сертификаты с приватным ключом | MITM/доступ |
| AWS-ключи (`AKIA...`) | деньги |

**Base64 — не шифрование.** «Закодировал пароль» = оставил его в открытом виде.

### Что делать при утечке (порядок важен!)

1. **Ротировать секрет.** Считать скомпрометированным. Сменить пароль, отозвать токен, перевыпустить
   ключ. Это **первое** действие.
2. **Убрать доступ**, который секрет давал: удалить ключ из `authorized_keys`, отозвать токен, снять
   права.
3. **Проверить использование**: логи, биллинг, неожиданные ресурсы.
4. **Только потом** чистить историю (`git filter-repo`/BFG) и делать force-push.
5. Уведомить команду (и, если нужно, службу безопасности).
6. Добавить проверку, чтобы не повторилось (pre-commit + CI + push protection).

Почему такой порядок: удаление файла из истории **не отменяет** утечку. Репозиторий уже могли
склонировать, форкнуть, а в кэше GitHub объект живёт ещё долго.

### `filter-repo` (или BFG)

```bash
pip install git-filter-repo
git filter-repo --path secrets.env --invert-paths      # удалить файл из всей истории
git filter-repo --replace-text <(echo 'OLD_SECRET==>***REMOVED***')
```

После этого **все hash'и меняются**: всем коллегам нужно переклонировать, force-push обязателен.
Поэтому чистка — крайняя мера, а ротация — обязательная.

### `.gitattributes`

Полезно для кросс-платформенных команд (вы работаете с Windows-хостом!):

```
* text=auto
*.sh text eol=lf
*.bat text eol=crlf
*.png binary
```

Без этого скрипты, созданные в Windows, приезжают с CRLF и падают с `/bin/bash^M` (см. troubleshooting М1).

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `pre-commit install` | установить хуки |
| `pre-commit run --all-files` | прогнать по всему репо |
| `pre-commit run --files a b` | по файлам |
| `git commit --no-verify` | **обойти** хуки (для экстренных случаев, не для привычки) |
| `gitleaks detect --source . --log-opts="--all"` | сканировать всю историю |
| `gitleaks protect --staged` | проверить только staged |
| `trufflehog git file://.` | альтернативный сканер |
| `git log -p --all -- .env` | когда и что менялось в файле |
| `git log --all --full-history -- '*secret*'` | найти упоминания |
| `git filter-repo --path <p> --invert-paths` | вырезать путь из истории |
| `git filter-repo --replace-text <file>` | заменить строки во всей истории |
| `git reflog expire --expire=now --all && git gc --prune=now` | очистить следы (после filter-repo) |
| `git config core.hooksPath .githooks` | использовать версионируемые хуки |
| `git commit -S` | подписать коммит (GPG/SSH) |

---

## 4. Лабораторная работа

### Шаг 1. `pre-commit` в репозитории курса

```bash
cd ~/devops-journey
python3 -m pip install --user pre-commit

cat > .pre-commit-config.yaml <<'EOF'
repos:
  - repo: https://github.com/gitleaks/gitleaks
    rev: v8.21.2
    hooks:
      - id: gitleaks
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.6.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-added-large-files
        args: ['--maxkb=500']
EOF

pre-commit install
pre-commit run --all-files
```

Если что-то поправилось автоматически — закоммитьте:

```bash
git add -A && git commit -m "chore: add pre-commit config and apply fixes"
```

### Шаг 2. Проверить, что секрет блокируется

```bash
printf 'AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE\nAWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n' > .env.example
git add .env.example
git commit -m "test: try to commit fake secret"
```

Ожидаемо: **коммит заблокирован**, gitleaks показал файл и правило.

**Важно:** это фейковые ключи (публичные примеры AWS), специально для тренировки. Настоящие —
никогда.

Убедитесь, что обход возможен (чтобы понять, почему нужен CI):

```bash
git commit --no-verify -m "test: bypass hooks"   # пройдёт!
git log --oneline -1
git reset --hard HEAD~1                            # убрать
```

### Шаг 3. Хук на сообщение коммита

```bash
mkdir -p .githooks
cat > .githooks/commit-msg <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
msg_file="$1"
first_line=$(head -1 "$msg_file")
if ! printf '%s' "$first_line" | grep -qE '^(feat|fix|docs|chore|refactor|test|ci)(\(.+\))?: .+'; then
  echo "ОШИБКА: сообщение должно быть в формате type(scope): subject"
  echo "Пример: feat(api): add rate limit"
  exit 1
fi
EOF
chmod +x .githooks/commit-msg
git config core.hooksPath .githooks

echo "test" > t.txt && git add t.txt
git commit -m "bad message"        # должно упасть
git commit -m "chore: add test file"   # должно пройти
git reset --hard HEAD~1
```

`core.hooksPath` — способ версионировать хуки вместе с репозиторием (их получат все после клона,
если выполнят `git config core.hooksPath .githooks`; можно добавить в Makefile/bootstrap-скрипт).

### Шаг 4. Утечка в отдельном репозитории и её ликвидация

Делаем в тренировочном репо, чтобы не портить основной.

```bash
cd ~/lab && rm -rf leak-demo && mkdir leak-demo && cd leak-demo
git init -b main
printf 'app\n' > app.txt && git add app.txt && git commit -m "feat: app"

# "случайно" коммитим секрет (фейковый)
printf 'TOKEN=fake_token_1234567890abcdef\n' > secrets.env
git add secrets.env && git commit -m "chore: config"
printf 'more\n' >> app.txt && git commit -am "feat: more"

git log --oneline --all
git log --all -- secrets.env
```

Теперь «лечение» в правильном порядке:

1. **Ротация** (в реальности: отозвать токен).
2. Удаление из истории:

```bash
python3 -m pip install --user git-filter-repo
git filter-repo --path secrets.env --invert-paths --force

git log --oneline --all
git log --all -- secrets.env        # пусто — файла в истории нет
ls                                  # файла в рабочей копии тоже нет
```

3. Проверка, что в объектах не осталось:

```bash
git grep 'fake_token_1234567890abcdef' $(git rev-list --all) || echo "не найдено"
```

**Вывод:** `filter-repo` переписал все коммиты (hash'и изменились). Если бы это был общий репозиторий,
понадобился бы force-push и переклон всем.

### Шаг 5. `.gitattributes` для CRLF

```bash
cd ~/devops-journey
cat > .gitattributes <<'EOF'
* text=auto
*.sh text eol=lf
*.py text eol=lf
*.md text eol=lf
*.png binary
*.jpg binary
EOF
git add .gitattributes && git commit -m "chore: normalize line endings"
git ls-files --eol | head
```

`git ls-files --eol` показывает, какие файлы в индексе с LF/CRLF — полезная проверка.

### Шаг 6. Проверка «а что если секрет в конфиге приложения»

```bash
cd ~/devops-journey
grep -rInE '(password|secret|token|api_key)\s*[:=]' --include='*.yaml' --include='*.yml' --include='*.json' . | grep -v node_modules | head
```

Это ручной «бедный» сканер. В М11 добавим Trivy/gitleaks в пайплайн — то же самое, но автоматически
и на каждый PR.

---

## 5. Частые ошибки новичков

1. **Полагаться только на локальные хуки.** `--no-verify` обходит их; нужна серверная проверка/CI.
2. **Сначала удалять из истории, потом ротировать.** Порядок обратный: сначала ротация.
3. **Считать `git rm` достаточным.** Файл остаётся в истории; нужен `filter-repo`.
4. **Force-push после чистки без предупреждения.** У коллег разъедется история.
5. **«Забыть» про форки и кэш.** Объект может жить в форках/кэше GitHub; поэтому ротация обязательна.
6. **Хранить секреты в `.env`, который не в `.gitignore`.** Классика.
7. **Секреты в логах CI.** `echo $TOKEN` в пайплайне — утечка в лог.
8. **Base64/«обфускация» вместо секрет-менеджера.** Это не защита.
9. **Коммит `terraform.tfstate`.** Внутри — все ресурсы и часто пароли.
10. **Игнорировать CRLF.** Скрипты с Windows-хоста падают на сервере; `.gitattributes` решает.

---

## 6. Сломай и почини

### Поломка 1: секрет всё-таки в истории

1. Создайте коммит с фейковым «секретом» в отдельном репо (как в шаге 4).
2. Прогоните `gitleaks detect --source . --log-opts="--all"`.
3. Убедитесь, что сканер находит его в истории, хотя файла уже нет (`git rm`).
4. Удалите через `filter-repo`, проверьте снова — чисто.

**Разбор:** «удалить файл» ≠ «удалить из истории». Сканеры смотрят историю, потому что злоумышленник
тоже посмотрит.

### Поломка 2: «хук мешает работать»

1. Попробуйте закоммитить файл с trailing whitespace — хук исправит/заблокирует.
2. Обойдите `--no-verify`, запушьте.
3. В CI (М6) та же проверка упадёт — PR не пройдёт.

**Вывод:** локальный хук — удобство, CI — контроль. Один без другого не работает.

---

## 7. Контрольные вопросы

<details><summary>1. Чем клиентские хуки отличаются от серверных?</summary>

Клиентские (`.git/hooks`) выполняются локально и обходятся `--no-verify`. Серверные (`pre-receive`)
и CI-проверки обойти нельзя — они обязательны.
</details>

<details><summary>2. Зачем `pre-commit` фреймворк, если есть `.git/hooks`?</summary>

Конфиг версионируется, единые версии хуков у всей команды, установка одной командой, много готовых
проверок.
</details>

<details><summary>3. Почему нельзя полагаться только на локальный хук?</summary>

Его можно обойти (`--no-verify`), а также он не установлен у нового участника. Нужна серверная/CI
проверка.
</details>

<details><summary>4. Что делать в первую очередь при утечке секрета?</summary>

Ротировать/отозвать секрет. Потом убрать доступ, проверить использование, затем чистить историю
и уведомлять.
</details>

<details><summary>5. Почему удаление файла из последнего коммита не решает проблему?</summary>

Он остаётся в предыдущих коммитах и в кэше/форках. Нужна чистка истории (`filter-repo`) **и** ротация.
</details>

<details><summary>6. Что меняется после `git filter-repo`?</summary>

Все hash'и коммитов. Всем участникам нужно переклонировать; нужен force-push; старые копии всё ещё
содержат секрет.
</details>

<details><summary>7. Что такое push protection?</summary>

Серверная блокировка push с содержимым, похожим на секрет (GitHub/GitLab). Работает даже если
локальный хук обойдён.
</details>

<details><summary>8. Какие файлы нельзя коммитить?</summary>

Приватные ключи, `.env` с реальными значениями, `kubeconfig`, `terraform.tfstate`, токены, дампы БД,
сертификаты с ключами.
</details>

<details><summary>9. Зачем `.gitattributes` с `eol=lf`?</summary>

Чтобы скрипты не приезжали с CRLF из Windows и не падали с `/bin/bash^M`. Плюс единые окончания строк
в команде.
</details>

<details><summary>10. Как проверить весь репозиторий на секреты?</summary>

`gitleaks detect --source . --log-opts="--all"` (вся история) или `pre-commit run --all-files`;
дополнительно `trufflehog git file://.`.
</details>

<details><summary>11. Зачем подписывать коммиты (`-S`)?</summary>

Подтверждение авторства: сервер/CI может требовать подписанные коммиты. В open source и regulated
средах — норма.
</details>

<details><summary>12. Что делать, если секрет попал в CI-лог?</summary>

Считать скомпрометированным, ротировать; маскировать переменные (`masked`), не печатать секреты,
ограничить доступ к логам и ретенцию.
</details>

---

## 8. Критерий готовности

- [ ] `pre-commit` установлен, конфиг в репозитории, `run --all-files` проходит.
- [ ] Попытка закоммитить фейковый секрет **блокируется** gitleaks.
- [ ] Показал, что `--no-verify` обходит хук, и объяснил, почему нужен CI.
- [ ] Хук на сообщение коммита работает (`core.hooksPath`).
- [ ] В тренировочном репо: секрет в истории → найден gitleaks → удалён `filter-repo` → не находится.
- [ ] Знаю правильный порядок реакции на утечку (ротация → доступ → проверка → история).
- [ ] `.gitattributes` настроен, `git ls-files --eol` проверен.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [3.8. История как инструмент: log, blame, bisect](08-history-tools.md).
