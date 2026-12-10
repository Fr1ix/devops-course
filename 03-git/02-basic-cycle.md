# 3.2. Базовый цикл и ветки

**4 часа · ежедневный рабочий цикл, который должен стать автоматизмом**

---

## 1. Зачем это

80% времени в Git — это один и тот же цикл: что-то поменял → посмотрел `status`/`diff` → добавил →
закоммитил → отправил → получил чужое. Если этот цикл доведён до автоматизма, вы не теряете работу,
не коммитите мусор и не ломаете коллегам ветку.

Остальные 20% (конфликты, rebase, отмена) разбираются в следующих уроках. Но они бессмысленны без
аккуратной базы: 90% «страшных» ситуаций возникают из-за небрежного `add .` и коммитов «как получилось».

---

## 2. Теоретический базис

### Состояния файлов

| Состояние | Что значит | Как попасть |
|---|---|---|
| untracked | Git не знает о файле | создали новый |
| modified | известен, изменён | отредактировали |
| staged | подготовлен к коммиту | `git add` |
| committed | в истории | `git commit` |
| ignored | исключён | `.gitignore` |

`git status` показывает все пять (кроме ignored, если не `--ignored`).

### `.gitignore`

Файл со списком шаблонов, которые Git не отслеживает. Важно:

- игнорирование работает только для **неотслеживаемых** файлов: если файл уже в индексе, `.gitignore`
  его не уберёт (нужен `git rm --cached`);
- шаблоны: `*.log`, `build/`, `!important.log` (исключение), `**/tmp`;
- глобальный игнор: `~/.config/git/ignore`.

### Ветки

Ветка — указатель на коммит (3.1). Работа в ветке:

```bash
git switch -c feature/login     # создать и переключиться
# ... коммиты ...
git switch main
git merge feature/login         # влить в main
```

### Fast-forward и merge-коммит

Если `main` не двигался с момента создания ветки, merge просто **передвинет** указатель — это
fast-forward (история линейна, merge-коммита нет).

Если `main` ушёл вперёд — Git создаст **merge-коммит** с двумя родителями (или сделает rebase,
3.3).

`git merge --no-ff` принудительно создаёт merge-коммит даже при возможности fast-forward — так видно
«эта была фича». Многие команды включают это по умолчанию.

### Удалённый репозиторий

- `origin` — имя удалённого репозитория (обычно GitHub/GitLab).
- `fetch` — забрать объекты и обновить `origin/*`, **не меняя** ваши ветки.
- `pull` = `fetch` + `merge` (или `fetch` + `rebase`, если настроено).
- `push` — отправить свои коммиты.
- **tracking branch**: локальная ветка, связанная с `origin/<branch>` (`git push -u` запоминает связь).

`git branch -vv` показывает, кто впереди/позади.

### Типичный цикл

```bash
git switch main
git pull --ff-only                # обновить main
git switch -c feature/x
# правки
git status
git diff
git add -p                        # по кускам, осознанно
git commit -m "feat: ..."
git push -u origin feature/x      # первый раз
# PR → ревью → merge
git switch main && git pull
git branch -d feature/x
```

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `git status -sb` | короткий статус с веткой и upstream |
| `git diff` / `git diff --staged` | рабочая копия / индекс |
| `git add <file>` / `git add -p` | добавить файл / по кускам |
| `git commit -m "..."` | коммит |
| `git commit --amend` | переписать последний (до push) |
| `git log --oneline --graph --decorate -10` | история |
| `git show <ref> --stat` | что в коммите |
| `git switch <b>` / `-c` | переключение/создание |
| `git branch -vv` / `-d` / `-D` | список/удалить/удалить силой |
| `git merge <b>` / `--no-ff` / `--abort` | слияние |
| `git fetch --prune` | забрать и убрать исчезнувшие ветки |
| `git pull --ff-only` | обновить, только если fast-forward |
| `git push -u origin <b>` | отправить и связать |
| `git push --force-with-lease` | перезаписать удалённую ветку безопасно (3.3) |
| `git restore <file>` | откатить файл из индекса |
| `git restore --staged <file>` | убрать из индекса |

---

## 4. Лабораторная работа

Снапшот не нужен — всё в `~/lab`.

### Шаг 1. Цикл с нуля

```bash
mkdir -p ~/lab/git-cycle && cd ~/lab/git-cycle
git init -b main
git config --global user.name "Ваше Имя"
git config --global user.email "you@example.com"

printf 'node_modules/\n*.log\n.env\n' > .gitignore
printf '# git-cycle\n' > README.md

git status -sb
git add README.md .gitignore
git commit -m "chore: initial commit with gitignore"

echo "app" > app.py
echo "debug" > debug.log        # должен игнорироваться
git status -sb                   # debug.log не виден — .gitignore работает
git add app.py
git commit -m "feat: add app.py"
git log --oneline --graph
```

Проверка «уже отслеживаемый не игнорируется»:

```bash
git add -f debug.log
git commit -m "chore: add debug.log (нарочно)"
echo "more" >> debug.log
git status -sb                   # теперь modified, .gitignore не спасает
git rm --cached debug.log         # убрать из индекса (файл на диске остаётся)
git commit -m "chore: stop tracking debug.log"
```

### Шаг 2. Ветка и fast-forward

```bash
git switch -c feature/hello
echo "print('hello')" >> app.py
git commit -am "feat: print hello"

git switch main
git log --oneline --graph --all
git merge feature/hello            # fast-forward
git log --oneline --graph --all    # линейно, без merge-коммита
```

Теперь то же, но с `--no-ff`:

```bash
git switch -c feature/bye
echo "print('bye')" >> app.py
git commit -am "feat: print bye"
git switch main
git merge --no-ff feature/bye -m "merge: feature/bye"
git log --oneline --graph --all
```

Сравните граф: появился merge-коммит с двумя родителями.

### Шаг 3. `add -p`: коммит по кускам

```bash
printf 'a=1\nb=2\nc=3\n' > config.py
git add config.py && git commit -m "feat: add config"

printf 'a=10\nb=2\nc=30\n' > config.py
git diff                       # два изменения в одном файле

git add -p config.py           # разбить на куски
# ответы: y (первый хунк), n (второй)
git diff --staged              # только a=10
git commit -m "tune: increase a"

git add -p config.py
git commit -m "tune: increase c"
git log --oneline -3
```

**Навык:** два логических изменения — два коммита, хотя файл один. Это то, что делает историю читаемой.

### Шаг 4. Удалённый репозиторий: полный цикл с «коллегой»

Создайте на GitHub пустой репозиторий `git-cycle` и:

```bash
git remote add origin git@github.com:<login>/git-cycle.git
git push -u origin main

# «коллега» клонирует во второй каталог
cd ~/lab && git clone git@github.com:<login>/git-cycle.git colleague
cd colleague && git config user.name "Colleague" && git config user.email "c@example.com"
echo "colleague change" >> README.md
git commit -am "docs: colleague note"
git push
```

Теперь в исходном репозитории:

```bash
cd ~/lab/git-cycle
git fetch --prune
git status -sb                 # ahead 0, behind 1
git pull --ff-only
git log --oneline -3
```

### Шаг 5. Расхождение истории (без паники)

```bash
# в исходном
echo "local change" >> README.md
git commit -am "docs: local note"

# в colleague
cd ~/lab/colleague && git pull --ff-only
echo "another colleague change" >> README.md
git commit -am "docs: colleague note 2" && git push

# в исходном
cd ~/lab/git-cycle
git pull --ff-only      # отказ: diverged
git pull                # создаст merge-коммит
git log --oneline --graph
```

`git pull` без стратегии по умолчанию сделает merge. Позже (3.3) разберём `pull --rebase` и когда
что уместно.

### Шаг 6. Удаление ветки

```bash
git branch -d feature/hello       # сольётся — удалится
git branch -d feature/bye         # не влита — отказ
git branch -D feature/bye         # силой (осторожно)
git branch -vv
```

---

## 5. Частые ошибки новичков

1. **`git add .` без `git status`.** Утаскивает `debug.log`, `.env`, `venv`. Привычка: сначала `status`.
2. **Коммит «как получилось».** Сообщение «fix» через месяц бесполезно.
3. **Работа прямо в `main`.** Потом больно: PR, ревью, откат.
4. **`git pull` без понимания, что он делает.** Может создать merge-коммит там, где вы ждали линейность.
   В командах часто настраивают `pull.ff = only`.
5. **`git push --force` в общую ветку.** Стирает чужие коммиты. Только `--force-with-lease`, и только
   в свою ветку (3.3).
6. **Думать, что `.gitignore` уберёт уже отслеживаемый файл.** Нужен `git rm --cached`.
7. **Коммитить сгенерированное** (`dist/`, `node_modules`, артефакты сборки).
8. **Не настроить `user.name`/`user.email`.** Коммиты «от неизвестного», CI/подписи ломаются.
9. **Удалять ветку без `-d` (проверки влита).** `-D` — для осознанных случаев.
10. **Игнорировать `status -sb` перед push.** Отправите не то, что думали.

---

## 6. Сломай и почини

### Поломка 1: `push rejected (non-fast-forward)`

```bash
cd ~/lab/colleague && git pull --ff-only
echo "remote only" >> README.md && git commit -am "docs: remote only" && git push

cd ~/lab/git-cycle   # локально есть свои коммиты
echo "local only" >> README.md && git commit -am "docs: local only"
git push             # rejected
```

**Разбор:** удалённая ветка ушла вперёд, локальная — тоже. Push не перезаписывает чужие коммиты.

**Лечение (два варианта):**

```bash
# merge
git pull
git log --oneline --graph
git push

# или rebase (линейно)
git pull --rebase
git log --oneline --graph
git push
```

**Вывод:** «rejected» — это защита, а не поломка. И `--force` тут — неправильное решение.

### Поломка 2: закоммитили в `main` вместо ветки

```bash
git switch main
echo "oops" > oops.txt && git add oops.txt && git commit -m "feat: oops"
```

**Лечение:** перенести коммит на ветку и убрать из `main`:

```bash
git switch -c feature/oops       # ветка с этим коммитом
git switch main
git reset --hard origin/main      # main как на удалённом (осторожно: это стирает локальные правки!)
git log --oneline -2
git switch feature/oops           # коммит живёт в ветке
```

Альтернатива без `reset`: `git revert HEAD` (если уже запушено) — урок 3.4.

---

## 7. Контрольные вопросы

<details><summary>1. Чем `modified` отличается от `staged`?</summary>

`modified` — файл изменён в рабочей копии, но не в индексе. `staged` — изменения подготовлены
(`git add`) и войдут в следующий коммит.
</details>

<details><summary>2. Почему `.gitignore` не работает для уже отслеживаемого файла?</summary>

Git отслеживает файл, который был добавлен. Игнорирование применяется только к неотслеживаемым.
Нужен `git rm --cached <file>`.
</details>

<details><summary>3. Что такое fast-forward merge?</summary>

Ветка-получатель не двигалась, поэтому merge просто передвигает указатель на коммит ветки —
без merge-коммита, история линейна.
</details>

<details><summary>4. Зачем `--no-ff`?</summary>

Принудительно создаёт merge-коммит, чтобы в истории было видно, что изменения пришли фичей (веткой),
а не отдельными коммитами.
</details>

<details><summary>5. Чем `fetch` отличается от `pull`?</summary>

`fetch` забирает объекты и обновляет `origin/*`, не меняя локальные ветки. `pull` = `fetch` +
`merge`/`rebase` (уже меняет вашу ветку).
</details>

<details><summary>6. Что делает `git push -u`?</summary>

Отправляет и связывает локальную ветку с `origin/<branch>` (upstream), чтобы дальше хватало `git push`.
</details>

<details><summary>7. Что такое tracking branch?</summary>

Локальная ветка, связанная с удалённой. Видно в `git branch -vv` (ahead/behind).
</details>

<details><summary>8. Зачем `git add -p`?</summary>

Добавить изменения по кускам, чтобы один файл дал несколько логических коммитов. Делает историю
читаемой и упрощает ревью.
</details>

<details><summary>9. Что означает `push rejected (non-fast-forward)`?</summary>

Удалённая ветка содержит коммиты, которых нет локально. Нужно сначала `pull` (merge или rebase),
потом push.
</details>

<details><summary>10. Как понять, что локальная ветка отстала?</summary>

`git status -sb` (behind), `git branch -vv`, `git log --oneline HEAD..origin/main`.
</details>

---

## 8. Критерий готовности

- [ ] Ежедневный цикл доведён до автоматизма: status → diff → add -p → commit → push.
- [ ] `.gitignore` настроен, проверил, что уже отслеживаемый файл требует `git rm --cached`.
- [ ] Сделал ветку, fast-forward merge и `--no-ff`, показал разницу в графе.
- [ ] Разбил одно изменение файла на два коммита через `add -p`.
- [ ] Провёл полный цикл с «коллегой»: clone, commit, push, pull.
- [ ] Воспроизвёл `push rejected` и починил двумя способами (merge и rebase).
- [ ] Перенёс ошибочный коммит из `main` в ветку.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [3.3. Слияние, конфликты и rebase](03-merge-rebase.md).
