# 3.4. Отмена и спасение: reset, revert, restore, reflog

**4 часа · урок, который снимает страх перед Git**

---

## 1. Зачем это

Главный тормоз в работе с Git — страх: «если я что-то сделаю не так, потеряю работу». Из-за него люди
терпят неправильные коммиты, не откатывают плохие релизы и боятся трогать историю.

На самом деле Git почти ничего не теряет: объекты остаются, пока на них есть ссылка или запись
в reflog (90 дней). А «страшные» команды делают ровно то, что написано в таблице ниже.

После урока вы:

- знаете, чем `reset --soft`, `--mixed` и `--hard` отличаются **по зонам**;
- умеете откатить опубликованный коммит безопасно (`revert`);
- восстанавливаете удалённую ветку и «потерянный» коммит;
- понимаете, что можно откатить, а что — нет (незакоммиченное).

---

## 2. Теоретический базис

### Три указателя

```
рабочая копия  ←  индекс  ←  ветка (HEAD)
   (файлы)      (staging)      (история)
```

Любая «отмена» — это перенос одного или нескольких указателей. Важно понимать, каких именно.

### `reset`: три режима

`git reset <режим> <коммит>` — передвигает **ветку** на указанный коммит и (в зависимости от режима)
трогает индекс и рабочую копию.

| Режим | Ветка | Индекс | Рабочая копия |
|---|---|---|---|
| `--soft` | ← двигается | не трогается | не трогается |
| `--mixed` (по умолчанию) | ← двигается | сбрасывается на коммит | не трогается |
| `--hard` | ← двигается | сбрасывается | **перезаписывается** |

Практические сценарии:

- `reset --soft HEAD~1` — «убрать последний коммит, оставить изменения в индексе» (объединить коммиты);
- `reset HEAD~1` (mixed) — «убрать коммит и вывести изменения из индекса, но файлы оставить»;
- `reset --hard HEAD~1` — «выбросить коммит и все изменения» (опасно для незакоммиченного).

**Правило:** `reset` — только для **локальной** истории. Он переписывает ветку, и если она опубликована,
у коллег возникнет расхождение.

### `revert`: отмена без переписывания

`git revert <коммит>` создаёт **новый** коммит, который отменяет изменения указанного. История
сохраняется, hash'и не меняются — значит, это безопасно для опубликованных веток.

- `revert` merge-коммита требует `-m 1` (какой родитель считать «главным»).
- Конфликты возможны (как при merge) — решаются обычно.

Именно так откатывают плохой релиз в проде: `git revert <sha>` → push → CI деплоит.

### `restore`: работа с файлами

`git restore` (появился, чтобы разделить обязанности `checkout`):

| Команда | Что делает |
|---|---|
| `git restore file` | вернуть файл из индекса в рабочую копию (отменить правки) |
| `git restore --staged file` | убрать из индекса (оставить правки) |
| `git restore --source=HEAD~2 file` | вернуть версию из конкретного коммита |
| `git restore --staged --worktree file` | и из индекса, и файл |

`git checkout -- file` — старый способ, работает так же; `git switch`/`restore` — современные, понятнее.

### `reflog`: журнал всех перемещений

Каждое движение `HEAD` и веток пишется в `.git/logs/`:

```
a1b2c3d HEAD@{0}: commit: feat: add x
d4e5f6a HEAD@{1}: reset: moving to HEAD~1
7890abc HEAD@{2}: commit: feat: y
```

Сроки: по умолчанию `gc.reflogExpire` — 90 дней для достижимых, 30 дней для недостижимых записей.
Пока запись есть, коммит можно вернуть.

Типичные спасения:

```bash
git reflog                          # найти нужный hash
git reset --hard HEAD@{3}           # вернуть ветку
git branch rescue/lost <hash>       # создать ветку на «потерянном» коммите
```

### Что нельзя откатить

**Незакоммиченные изменения**, уничтоженные `reset --hard` или `checkout`/`restore` без сохранения, —
не восстанавливаются. Их не было ни в одном объекте Git.

Поэтому привычка: перед рискованной операцией — `git status` (нет ли важного), `git stash` (если
сомневаетесь), `git diff > /tmp/patch` (если совсем важно).

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `git reset --soft HEAD~1` | убрать коммит, оставить в индексе |
| `git reset HEAD~1` | убрать коммит и из индекса (файлы целы) |
| `git reset --hard HEAD~1` | убрать коммит и изменения (осторожно!) |
| `git reset --hard origin/main` | привести ветку к удалённой |
| `git revert <sha>` | новый коммит-отмена |
| `git revert -m 1 <merge-sha>` | отмена merge |
| `git revert --no-commit <sha>` | подготовить отмену без коммита |
| `git restore <file>` | отменить правки файла |
| `git restore --staged <file>` | убрать из индекса |
| `git restore --source=<sha> -- <path>` | взять версию из коммита |
| `git commit --amend` | переписать последний коммит |
| `git reflog` / `git reflog show <branch>` | журнал |
| `git branch <name> <sha>` | ветка на коммит |
| `git fsck --lost-found` | найти «висячие» объекты (редко) |
| `git stash` / `stash pop` | отложить/вернуть (подробно — 3.5) |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/git-undo && cd ~/lab/git-undo
git init -b main
printf 'v1\n' > f.txt && git add f.txt && git commit -m "feat: v1"
printf 'v2\n' > f.txt && git commit -am "feat: v2"
printf 'v3\n' > f.txt && git commit -am "feat: v3"
git log --oneline
```

### Шаг 1. Три режима `reset` — по очереди и с проверкой

**`--soft`:**

```bash
git reset --soft HEAD~1
git status -sb          # v3 в индексе (staged)
git log --oneline -2    # коммита v3 нет
cat f.txt               # v3 на месте
git commit -m "feat: v3 (restored)"   # вернули
```

**`--mixed`:**

```bash
git reset HEAD~1
git status -sb          # v3 в рабочей копии, не в индексе
git log --oneline -2
cat f.txt               # v3 на месте
git add f.txt && git commit -m "feat: v3 (again)"
```

**`--hard`:**

```bash
git reset --hard HEAD~1
git log --oneline -2
cat f.txt               # v2 — изменения v3 уничтожены
```

Вернуть v3 из reflog:

```bash
git reflog | head -5
git reset --hard HEAD@{1}
cat f.txt               # снова v3
```

**Вывод:** `--hard` уничтожил изменения в рабочей копии, но коммит остался в reflog — и вернулся.

### Шаг 2. `revert` опубликованного коммита

```bash
git revert HEAD --no-edit
git log --oneline -3
cat f.txt               # вернулся v2
```

Обратите внимание: история **выросла** (появился новый коммит), старые hash'и не изменились. Это
безопасно пушить.

Отмена отмены:

```bash
git revert HEAD --no-edit
cat f.txt               # снова v3
```

### Шаг 3. `restore` для файлов

```bash
printf 'broken\n' > f.txt
git status -sb          # modified
git restore f.txt       # отменили правку
cat f.txt               # v3

# убрать из индекса, оставив правки
printf 'staged-change\n' > f.txt
git add f.txt
git status -sb          # staged
git restore --staged f.txt
git status -sb          # не staged, правки на месте
git restore f.txt       # вернуть

# взять версию из конкретного коммита
git restore --source=HEAD~2 -- f.txt
cat f.txt
git restore f.txt       # вернуть актуальную
```

### Шаг 4. Спасти удалённую ветку

```bash
git switch -c feature/lost
printf 'important\n' > lost.txt && git add lost.txt && git commit -m "feat: important work"
git switch main
git branch -D feature/lost
git branch                # ветки нет
git log --oneline --all   # коммита не видно в ветках

git reflog | head -5      # hash коммита виден
git branch rescue/lost <hash из reflog>
git log --oneline rescue/lost
```

### Шаг 5. Спасти коммит после `reset --hard`

```bash
git switch main
printf 'work\n' > work.txt && git add work.txt && git commit -m "feat: work"
HASH=$(git rev-parse --short HEAD)
git reset --hard HEAD~1
git log --oneline -2       # коммита нет
git branch rescue/work "$HASH"
git log --oneline rescue/work
```

### Шаг 6. `amend`: исправить последний коммит

```bash
git switch main
printf 'a\n' > a.txt && git add a.txt && git commit -m "feat: a"
printf 'b\n' > b.txt && git add b.txt     # забыли добавить в коммит
git commit --amend --no-edit               # теперь b.txt в том же коммите
git show --stat HEAD
```

Затем поправьте сообщение:

```bash
git commit --amend -m "feat: add a and b"
git log -1 --pretty=%s
```

**Важно:** amend создаёт новый коммит. Если старый уже был запушен — понадобится `--force-with-lease`.

---

## 5. Частые ошибки новичков

1. **`reset --hard` на опубликованной ветке.** Переписывает историю; коллеги получат расхождение.
   Для опубликованного — `revert`.
2. **`reset --hard` без `git status`.** Уничтожает незакоммиченное, и восстановить нельзя.
3. **Путать `restore` и `reset`.** `restore` — про файлы, `reset` — про ветку/индекс.
4. **`git restore` без `--staged` для снятия из индекса.** Файл вернётся к версии из индекса,
   правки потеряются.
5. **Думать, что reflog бесконечен.** 90/30 дней, потом `gc` чистит.
6. **`revert` merge-коммита без `-m`.** Git не знает, какую сторону отменять.
7. **`checkout -- .` «на всякий случай».** Стирает все правки разом.
8. **Делать `amend` после push.** Нужен force; если ветка общая — не делать.
9. **Восстанавливать «наугад» через `git fsck`.** Сначала reflog — он проще и точнее.
10. **Не записывать hash перед рискованным экспериментом.** `git rev-parse HEAD` в блокнот — 2 секунды,
    спасает вечер.

---

## 6. Сломай и почини

### Поломка 1: «удалил несохранённое»

```bash
printf 'very important\n' > f.txt      # не закоммичено
git reset --hard HEAD                   # ОЙ
cat f.txt                               # v3 — правки исчезли
```

**Разбор:** незакоммиченные изменения не были объектом Git, восстанавливать нечего. Это единственная
категория «настоящих» потерь.

**Профилактика:** перед `reset --hard`/`checkout .`:

```bash
git status
git stash push -m "before risky"        # если жалко
git diff > /tmp/wip.patch                # или сохранить патч
```

### Поломка 2: «удалил ветку с работой»

```bash
git branch -D feature/lost   # без проверки влитости
```

**Спасение:**

```bash
git reflog                      # hash коммита ветки
git branch feature/lost <hash>
```

Если reflog уже почищен (редкость), остаётся `git fsck --lost-found` — но это уже криминалистика.

**Вывод:** удаление ветки — это удаление указателя, а не объектов. Пока объекты живы — всё
восстановимо.

---

## 7. Контрольные вопросы

<details><summary>1. Чем `reset --soft`, `--mixed` и `--hard` отличаются?</summary>

`soft` двигает ветку, оставляя индекс и файлы. `mixed` двигает ветку и сбрасывает индекс, файлы целы.
`hard` двигает ветку и перезаписывает файлы (уничтожает правки).
</details>

<details><summary>2. Когда `reset`, а когда `revert`?</summary>

`reset` — для локальной истории (переписывает). `revert` — для опубликованной (создаёт коммит-отмену,
история сохраняется).
</details>

<details><summary>3. Что делает `git revert <sha>`?</summary>

Создаёт новый коммит, который отменяет изменения указанного. Старые hash'и не меняются.
</details>

<details><summary>4. Чем `restore` отличается от `reset`?</summary>

`restore` работает с файлами (рабочая копия/индекс), `reset` — с веткой и индексом. `restore` не
двигает историю.
</details>

<details><summary>5. Что такое reflog и сколько он живёт?</summary>

Журнал перемещений HEAD/веток. По умолчанию 90 дней (достижимые) и 30 (недостижимые), потом `gc`.
Пока запись есть — коммит можно вернуть.
</details>

<details><summary>6. Как восстановить удалённую ветку?</summary>

Найти hash в `git reflog` → `git branch <name> <hash>`.
</details>

<details><summary>7. Можно ли восстановить незакоммиченные изменения после `reset --hard`?</summary>

Нет. Их не было в объектах Git. Поэтому перед рискованными операциями — `stash` или `diff` в файл.
</details>

<details><summary>8. Почему `revert` merge-коммита требует `-m`?</summary>

У merge два родителя; Git должен знать, какую сторону считать «основной» для отмены.
</details>

<details><summary>9. Что делает `commit --amend` и чем опасен после push?</summary>

Переписывает последний коммит (новый hash). После push нужен force-push, а в общей ветке это
недопустимо.
</details>

<details><summary>10. Как «привести ветку к состоянию удалённой»?</summary>

`git fetch` + `git reset --hard origin/<branch>`. Осторожно: локальные коммиты/правки будут потеряны.
</details>

<details><summary>11. Что делать, если случайно сделали `reset --hard HEAD~3` и это заметили?</summary>

`git reflog`, найти запись «reset: moving to HEAD~3» и взять hash **до** неё: `git reset --hard <hash>`.
</details>

<details><summary>12. Как безопасно «попробовать» рискованную операцию?</summary>

Создать временную ветку (`git switch -c tmp/try`) или снапшот рабочего каталога, выполнить, посмотреть
`git log --graph`, при необходимости вернуться. Плюс `git rev-parse HEAD` на память.
</details>

---

## 8. Критерий готовности

- [ ] Показал три режима `reset` и разницу по зонам.
- [ ] Восстановил коммит после `reset --hard` через reflog.
- [ ] Откатил опубликованный коммит через `revert` (и «отменил отмену»).
- [ ] Использовал `restore`, `restore --staged`, `restore --source`.
- [ ] Восстановил удалённую ветку через reflog.
- [ ] Сделал `amend` с добавлением забытого файла и сменой сообщения.
- [ ] Объясняю, что нельзя восстановить и как страховаться.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [3.5. Cherry-pick, stash, bisect, теги](05-selective-ops.md).
