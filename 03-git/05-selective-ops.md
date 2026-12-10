# 3.5. Cherry-pick, stash, bisect и теги

**3 часа · инструменты, которые спасают в конкретных ситуациях**

---

## 1. Зачем это

Это не «каждый день», но когда нужно — без них никак:

- **hotfix в прод** уже готов в ветке, а релизная ветка другая → `cherry-pick`;
- надо **срочно переключиться**, а правки не готовы → `stash`;
- «вчера работало, сегодня нет», 200 коммитов → `bisect` находит виновника за ~8 проверок;
- нужно пометить релиз → **теги** и `semver`.

На собеседовании это любят спрашивать в форме «как перенести один коммит в другую ветку?»,
«как найти коммит, который сломал сборку?», «чем annotated tag отличается от lightweight?».

---

## 2. Теоретический базис

### `cherry-pick`

Применяет изменения **одного коммита** на текущую ветку как новый коммит (новый hash). Полезно, когда
нужен не весь merge, а конкретная правка: хотфикс, конфиг, миграция.

- Конфликты возможны — разрешаются как при merge.
- `-x` добавляет в сообщение строку `(cherry picked from commit <sha>)` — трассируемость. Хорошая
  практика для аудита.
- Cherry-pick **дублирует** изменение: если потом влить исходную ветку, возможен конфликт «уже есть».

### `stash`

Откладывает незакоммиченные изменения в стек и возвращает рабочую копию к `HEAD`.

| Команда | Что делает |
|---|---|
| `git stash push -m "msg"` | отложить (tracked-файлы) |
| `git stash push -u` | + untracked файлы (**часто нужно!**) |
| `git stash push -p` | по кускам |
| `git stash list` | список |
| `git stash show -p stash@{0}` | что внутри |
| `git stash pop` | применить и удалить из стека |
| `git stash apply` | применить, оставив в стеке |
| `git stash drop stash@{0}` | удалить запись |
| `git stash branch <name>` | применить в новую ветку |

Важно: без `-u` новые (untracked) файлы останутся в рабочей копии — иногда это сюрприз.

### `bisect`

Двоичный поиск «плохого» коммита. Вы говорите, какой коммит был хорошим (`good`) и какой плохой
(`bad`), Git переключает на середину, вы проверяете и повторяете. Для 1000 коммитов — ~10 проверок
(log₂).

Автоматизация: `git bisect run ./test.sh` — скрипт возвращает 0 (good) или non-zero (bad), Git делает
всё сам.

### Теги

| | lightweight | annotated |
|---|---|---|
| Что это | просто ссылка на коммит | объект с сообщением, автором, датой |
| Создание | `git tag v1.0.0` | `git tag -a v1.0.0 -m "release 1.0.0"` |
| Для чего | временные метки | релизы (рекомендуется) |

`git push origin <tag>` или `git push --tags` (все). Теги **не** пушатся по умолчанию вместе с ветками.

### `worktree` (обзорно)

`git worktree add ../hotfix main` — второй рабочий каталог с другой веткой, без клонирования. Удобно,
когда нужно срочно поправить `main`, не трогая текущую работу.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `git cherry-pick <sha>` | применить коммит на текущую ветку |
| `git cherry-pick -x <sha>` | + пометка источника |
| `git cherry-pick --abort/--continue` | отменить/продолжить |
| `git stash push -u -m "wip"` | отложить с untracked |
| `git stash list` / `show -p` / `drop` | работа со стеком |
| `git stash pop` / `apply` | применить |
| `git stash branch fix/wip` | применить в новую ветку |
| `git bisect start` / `good` / `bad` / `reset` | двоичный поиск |
| `git bisect run <cmd>` | автоматический поиск |
| `git tag -a v1.2.0 -m "..."` | annotated-тег |
| `git push origin v1.2.0` / `--tags` | отправить тег |
| `git describe --tags` | описание от ближайшего тега |
| `git worktree add <path> <branch>` | второй рабочий каталог |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/git-select && cd ~/lab/git-select
git init -b main
printf 'app v1\n' > app.txt && git add app.txt && git commit -m "feat: app v1"
printf 'config\n' > config.txt && git add config.txt && git commit -m "chore: config"
```

### Шаг 1. Cherry-pick хотфикса

```bash
git switch -c release/1.0
printf 'bug fixed\n' >> app.txt && git commit -am "fix: critical bug"
HOTFIX=$(git rev-parse --short HEAD)

git switch main
git cherry-pick -x "$HOTFIX"
git log --oneline -3
git show HEAD --stat
```

Проверьте: в сообщении появилась строка `(cherry picked from commit ...)`, а `app.txt` содержит фикс.

Теперь посмотрите на «дубль»: если влить `release/1.0` в `main`, Git может сообщить конфликт или
применить пустой коммит — потому что изменение уже есть.

```bash
git merge release/1.0
# возможно: "Already up to date" или конфликт — зависит от изменений
git log --oneline --graph -6
```

### Шаг 2. Stash: срочно переключиться

```bash
printf 'uncommitted work\n' >> app.txt
printf 'new file\n' > untracked.txt
git status -sb

git stash push -m "wip: app change"      # без -u
git status -sb                            # untracked.txt остался!
git stash list

git stash pop
git status -sb

git stash push -u -m "wip: everything"   # с untracked
git status -sb                            # чисто
git stash list
git stash show -p stash@{0}
git stash pop
```

Проверьте оба случая и запомните разницу.

### Шаг 3. Stash в новую ветку

```bash
printf 'experiment\n' >> app.txt
git stash push -m "experiment"
git stash branch feature/from-stash stash@{0}
git log --oneline -3
git status -sb
```

**Зачем:** если правки относятся к другой ветке, чем текущая, — сразу в новую.

### Шаг 4. Bisect: найти сломанный коммит

```bash
cd ~/lab && rm -rf bisect-demo && mkdir bisect-demo && cd bisect-demo
git init -b main
cat > check.sh <<'EOF'
#!/usr/bin/env bash
# "тест": падает, если в app.txt есть слово BROKEN
grep -q 'BROKEN' app.txt && exit 1 || exit 0
EOF
chmod +x check.sh

for i in $(seq 1 20); do
  echo "line $i" >> app.txt
  git add app.txt check.sh
  git commit -m "step $i" > /dev/null
done
```

Теперь «ломаем» коммит в середине:

```bash
git switch -c broken-branch HEAD~10
sed -i '12a BROKEN' app.txt
git commit -am "step 11: introduce bug"
git switch main
git cherry-pick broken-branch
```

Запускаем bisect:

```bash
git bisect start
git bisect bad HEAD
git bisect good HEAD~10        # там точно хорошо (примерно)
git bisect run ./check.sh
```

Git сам пройдёт ~4 шага и покажет коммит-виновник. Затем:

```bash
git bisect reset
git log --oneline -1 <найденный hash>
```

**Обратите внимание:** `git bisect run` требует, чтобы тест был надёжным и быстрым. Именно так ищут
регрессии в больших репозиториях.

### Шаг 5. Теги

```bash
cd ~/lab/git-select
git tag v1.0.0                      # lightweight
git tag -a v1.1.0 -m "release 1.1.0"  # annotated
git tag -l
git show v1.1.0 --stat
git describe --tags

# пуш тегов (в реальном репозитории с remote)
# git push origin v1.1.0
# git push --tags
```

Сравните `git show v1.0.0` (просто коммит) и `git show v1.1.0` (объект тега с сообщением и датой).

### Шаг 6. Worktree (по желанию)

```bash
cd ~/lab/git-select
git worktree add ../git-select-hotfix main
ls ../git-select-hotfix
git worktree list
git worktree remove ../git-select-hotfix
```

---

## 5. Частые ошибки новичков

1. **Cherry-pick одного и того же коммита дважды.** Дубли или конфликты. Проверяйте `git log --grep`
   или `-x`-пометку.
2. **Cherry-pick вместо merge «на всякий случай».** Ломает связь истории; для переноса всей ветки —
   merge/rebase.
3. **`stash` без `-u`.** Untracked остаются и потом «внезапно» попадают в коммит.
4. **`stash pop` в грязной рабочей копии.** Конфликт; лучше `apply`, разобраться, потом `drop`.
5. **`stash drop` «на всякий случай».** Восстановить сложно (объекты недостижимы, только `fsck`).
6. **Bisect без `run`.** 1000 коммитов руками — неделя. Пишите тест и автоматизируйте.
7. **Bisect с «плавающим» тестом.** Если тест нестабилен, поиск найдёт не тот коммит.
8. **Забыть `git bisect reset`.** Останетесь в detached HEAD и удивитесь.
9. **Тег без пуша.** `git push` не отправляет теги; нужен `--tags` или явно.
10. **Lightweight-тег для релиза.** Нет автора/даты/сообщения; для релизов — annotated.

---

## 6. Сломай и почини

### Поломка 1: cherry-pick дважды

```bash
cd ~/lab/git-select
git switch main
git cherry-pick -x v1.1.0 2>/dev/null || true
git cherry-pick -x v1.1.0 2>/dev/null || true
git log --oneline -4
```

**Разбор:** второй раз изменение уже есть — Git либо скажет «empty», либо создаст конфликт.
Лечение: `git cherry-pick --abort` (или `git reset --hard`), затем по одному разу.

**Вывод:** cherry-pick — «копирование изменения», а не «перемещение». Дубли отслеживайте через `-x`.

### Поломка 2: stash pop с конфликтом

```bash
printf 'base\n' > conflict.txt && git add conflict.txt && git commit -m "chore: conflict base"
printf 'stashed\n' > conflict.txt
git stash push -m "change conflict.txt"
printf 'working\n' > conflict.txt
git stash pop
git status -sb
cat conflict.txt
```

**Разбор:** правки пересеклись. Лечение: разрешить маркеры, `git add`, `git stash drop` (если применили)
или `git checkout --theirs` по ситуации.

**Вывод:** `pop` = `apply` + `drop`; если боитесь потерять — делайте `apply`, потом `drop` осознанно.

---

## 7. Контрольные вопросы

<details><summary>1. Что делает `cherry-pick` и чем отличается от merge?</summary>

Применяет изменения одного коммита на текущую ветку (новый hash). Merge вливает целую ветку
с сохранением связи истории; cherry-pick — «копия изменения».
</details>

<details><summary>2. Зачем `-x` в cherry-pick?</summary>

Добавляет в сообщение `(cherry picked from commit <sha>)` — трассируемость: видно, откуда пришло
изменение. Помогает при аудите и при поиске дублей.
</details>

<details><summary>3. Чем `stash push` отличается от `stash push -u`?</summary>

Без `-u` откладываются только отслеживаемые файлы; untracked остаются в рабочей копии. С `-u` —
и новые файлы.
</details>

<details><summary>4. Чем `pop` отличается от `apply`?</summary>

`pop` применяет и удаляет из стека; `apply` применяет, оставляя запись. Если сомневаетесь — `apply`.
</details>

<details><summary>5. Как работает `bisect` и сколько шагов нужно?</summary>

Двоичный поиск между good и bad: каждый шаг делит диапазон пополам. Для N коммитов ~log₂N проверок
(1000 → ~10). С `bisect run` — автоматически.
</details>

<details><summary>6. Что должен возвращать тест для `bisect run`?</summary>

0 — «хорошо», non-zero — «плохо» (кроме кода 125 — «пропустить»). Тест должен быть стабильным и быстрым.
</details>

<details><summary>7. Чем annotated-тег отличается от lightweight?</summary>

Annotated — отдельный объект: автор, дата, сообщение, можно подписать. Lightweight — просто ссылка
на коммит. Для релизов — annotated.
</details>

<details><summary>8. Как отправить теги на удалённый репозиторий?</summary>

`git push origin <tag>` или `git push --tags`. Обычный `git push` теги не отправляет.
</details>

<details><summary>9. Что такое `git worktree` и зачем он?</summary>

Дополнительный рабочий каталог, привязанный к другой ветке того же репозитория. Удобно для срочного
хотфикса без переключения и без второго клона.
</details>

<details><summary>10. Почему cherry-pick дублирует изменение и чем это опасно?</summary>

Применяет то же изменение как новый коммит; при последующем merge/rebase возможны конфликты «уже есть».
Отслеживайте через `-x` и не дублируйте.
</details>

<details><summary>11. Как найти коммит, который сломал сборку, если тестов нет?</summary>

Сначала минимальный воспроизводящий скрипт (даже grep/curl), затем `bisect run`. Без теста — ручной
bisect, но всё равно логарифмически быстро.
</details>

<details><summary>12. Как «пометить» релиз и что ещё нужно, кроме тега?</summary>

Annotated-тег с semver (`v1.2.0`) + push тега + (в идеале) changelog и CI-пайплайн, который собирает
артефакт по тегу. Тег — не «деплой», а метка.
</details>

---

## 8. Критерий готовности

- [ ] Перенёс хотфикс через `cherry-pick -x` и увидел пометку в сообщении.
- [ ] Показал `stash` с `-u` и без, объяснил разницу.
- [ ] Применил stash в новую ветку (`stash branch`).
- [ ] Нашёл «сломанный» коммит через `bisect run` за 1–2 минуты.
- [ ] Поставил lightweight и annotated теги, показал разницу в `git show`.
- [ ] Объясняю, почему теги не пушатся сами.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [3.6. PR, ревью, trunk-based](06-pr-review.md).
