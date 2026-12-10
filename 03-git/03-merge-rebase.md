# 3.3. Слияние, конфликты и rebase

**5 часов · урок, который чаще всего спрашивают на собеседовании**

---

## 1. Зачем это

Три вопроса из любого интервью по Git:

1. «Чем merge отличается от rebase и когда что используешь?»
2. «Как разрешаешь конфликты?»
3. «Что нельзя делать с опубликованной веткой?»

Ответы на них — не мнемоника, а понимание: merge **сохраняет** историю, rebase **переписывает** её,
конфликт — это пересечение изменений одного и того же места в файле. Плюс есть практическая сторона:
неправильный rebase общей ветки ломает работу коллегам, а `--force` стирает чужие коммиты.

Этот урок — самый «взрослый» в модуле. После него вы сможете работать в команде, а не только
в одиночку.

---

## 2. Теоретический базис

### Три способа «влить ветку»

| Способ | Что делает | История |
|---|---|---|
| merge (fast-forward) | двигает указатель, если получатель не менялся | линейная, без merge-коммита |
| merge (`--no-ff`) | создаёт merge-коммит с двумя родителями | видны точки слияния фич |
| squash merge | складывает все коммиты ветки в один | очень компактно, но теряется внутренняя история |
| rebase | переносит коммиты поверх новой базы | линейная, но **новые** hash'и |

### Три стороны конфликта

`git merge` делает **three-way merge** по трём точкам:

- **base** — общий предок;
- **ours** — ваша ветка (куда вливаете);
- **theirs** — вливаемая ветка.

Конфликт возникает, когда обе стороны изменили одно и то же место (или одну строку) по-разному, и Git
не может выбрать автоматически.

Маркеры в файле:

```
<<<<<<< HEAD
наша версия
=======
их версия
>>>>>>> feature/login
```

### `--ours` и `--theirs`: ловушка

В **merge** `--ours` — ваша ветка, `--theirs` — вливаемая. Логично.

В **rebase** — **наоборот**: «ours» становится переносимая база (upstream), а «theirs» — ваш коммит,
который вы переносите. Если это забыть, легко «разрешить» конфликт в пользу чужого кода.

Практическое правило: во время rebase не пользуйтесь `--ours/--theirs` рефлекторно — смотрите, что
в файле.

### Rebase: что происходит на самом деле

Rebase берёт ваши коммиты (от `base` до `HEAD`), откладывает их, ставит ветку на новую базу и
**применяет их заново** — создавая **новые коммиты с новыми hash'ами**.

Следствия:

- история линейная и «чистая»;
- старые коммиты остаются в reflog, но ветка на них не указывает;
- **если ветка была опубликована**, у коллег остались старые коммиты → их `pull` даст расхождение,
  а ваш `push` потребует force. Отсюда правило: **не ребейзить общие ветки**.

### Interactive rebase

`git rebase -i HEAD~5` открывает редактор со списком коммитов:

| Команда | Что делает |
|---|---|
| `pick` | оставить как есть |
| `reword` | изменить сообщение |
| `edit` | остановиться, чтобы поправить коммит |
| `squash` | слить с предыдущим, объединив сообщения |
| `fixup` | слить с предыдущим, выбросив сообщение |
| `drop` | удалить коммит |

Плюс можно **переставлять** строки — порядок коммитов изменится.

### `--force-with-lease`

`git push --force` перезаписывает удалённую ветку **всегда**: если кто-то успел запушить, его коммиты
исчезнут.

`--force-with-lease` перезаписывает только если удалённая ветка всё ещё там, где вы её видели
(сравнивает с локальным `origin/<branch>`). Если коллега запушил — push откатится с предупреждением.

Это не «разрешение», а страховка. Правило: force только в свою ветку, только с lease, и только если
вы понимаете, что переписываете.

### `pull --rebase`

`git pull` = `fetch` + `merge`. `git pull --rebase` = `fetch` + `rebase` ваших локальных коммитов
поверх удалённых. Даёт линейную локальную историю без лишних merge-коммитов. Настраивается:

```bash
git config --global pull.rebase true
```

Но: если вы ребейзите ветку, которую уже пушили, — см. правило выше.

---

## 3. Команды и синтаксис

| Команда | Что делает |
|---|---|
| `git merge <branch>` | слить |
| `git merge --no-ff <branch>` | с merge-коммитом всегда |
| `git merge --squash <branch>` | один коммит (без merge-коммита) |
| `git merge --abort` | отменить слияние |
| `git mergetool` | открыть инструмент разрешения |
| `git checkout --ours <file>` / `--theirs` | взять сторону (осторожно в rebase!) |
| `git add <file>` | отметить конфликт разрешённым |
| `git rebase <base>` | перенести коммиты на `base` |
| `git rebase -i HEAD~N` | интерактивно |
| `git rebase --continue` / `--skip` / `--abort` | продолжить/пропустить/отменить |
| `git rebase --onto <new> <old> <branch>` | перенести диапазон (редко, но полезно) |
| `git push --force-with-lease` | безопасный force |
| `git log --oneline --graph` | проверить результат |
| `git reflog` | спастись после неудачного rebase |

---

## 4. Лабораторная работа

Создайте отдельный репозиторий, чтобы не портить `devops-journey`:

```bash
mkdir -p ~/lab/git-merge && cd ~/lab/git-merge
git init -b main
printf 'line1\nline2\nline3\n' > app.txt
git add app.txt && git commit -m "feat: initial app.txt"
```

### Шаг 1. Конфликт руками

```bash
git switch -c feature/a
printf 'line1\nline2-branch\nline3\n' > app.txt
git commit -am "feat: change line2 in branch"

git switch main
printf 'line1\nline2-main\nline3\n' > app.txt
git commit -am "feat: change line2 in main"

git merge feature/a
git status                 # both modified: app.txt
cat app.txt                # маркеры
```

Разрешите вручную: оставьте одну строку (например, `line2-merged`) и удалите маркеры.

```bash
printf 'line1\nline2-merged\nline3\n' > app.txt
git add app.txt
git commit -m "merge: resolve conflict in line2"
git log --oneline --graph
```

**Упражнение:** повторите с `git checkout --ours app.txt` / `--theirs` и сравните, что получится.
(В merge: `ours` — main, `theirs` — ветка.)

### Шаг 2. Rebase без конфликта

```bash
cd ~/lab/git-merge
git switch -c feature/b
printf 'line4\n' >> app.txt
git commit -am "feat: add line4"
git switch main
printf 'line5\n' >> app.txt
git commit -am "feat: add line5"

git switch feature/b
git rebase main
git log --oneline --graph --all
```

Обратите внимание: hash коммита `feature/b` **изменился** (это новый коммит). История линейная.

### Шаг 3. Rebase с конфликтом и инверсией сторон

```bash
git switch main
git switch -c feature/c
printf 'line1\nline2-c\nline3\n' > app.txt
git commit -am "feat: line2-c"

git switch main
printf 'line1\nline2-main2\nline3\n' > app.txt
git commit -am "feat: line2-main2"

git switch feature/c
git rebase main
git status                       # конфликт
cat app.txt                      # маркеры: <<<<<<< HEAD (main!) и >>>>>>> ваш коммит
```

**Важно:** во время rebase `HEAD` — это **база** (main), а не ваша ветка. Теперь:

```bash
printf 'line1\nline2-final\nline3\n' > app.txt
git add app.txt
git rebase --continue
git log --oneline --graph
```

Проверьте, что получилось ровно то, что вы хотели — не «наугад».

### Шаг 4. Interactive rebase: причесать историю

```bash
git switch -c feature/messy
for i in 1 2 3 4; do echo "step$i" >> messy.txt; git add messy.txt; git commit -m "wip $i"; done
git log --oneline -5

git rebase -i HEAD~4
```

В редакторе замените:

```
pick <hash1> wip 1
squash <hash2> wip 2
squash <hash3> wip 3
squash <hash4> wip 4
```

Сохраните, затем отредактируйте итоговое сообщение: `feat: add messy steps`.

```bash
git log --oneline -3
```

Теперь `reword`:

```bash
git rebase -i HEAD~1
# заменить pick на reword, поправить сообщение
git log -1 --pretty=%s
```

### Шаг 5. Отмена посреди rebase

```bash
git switch main && git switch -c feature/d
printf 'x\n' > d.txt && git add d.txt && git commit -m "feat: d"
git switch main && printf 'y\n' > e.txt && git add e.txt && git commit -m "feat: e"
git switch feature/d
git rebase main       # конфликт (разные файлы — конфликта не будет; создайте конфликт в одном файле, если нужно)
git rebase --abort    # вернуться в исходное состояние
git log --oneline --graph
```

`--abort` — ключевая команда: любой rebase/merge можно отменить, пока вы не завершили его.

### Шаг 6. `--force-with-lease` и «коллега»

Нужен удалённый репозиторий (можно тот же `git-cycle` из 3.2 или новый).

```bash
# в git-merge добавьте remote (если есть GitHub-репозиторий)
git remote add origin git@github.com:<login>/git-merge.git
git push -u origin main
git switch -c feature/shared && git push -u origin feature/shared
```

«Коллега» клонирует и пушит в эту же ветку:

```bash
cd ~/lab && git clone git@github.com:<login>/git-merge.git colleague2
cd colleague2 && git switch feature/shared
echo "colleague" >> shared.txt && git add shared.txt && git commit -m "feat: colleague" && git push
```

Теперь вы у себя ребейзите и пробуете force:

```bash
cd ~/lab/git-merge
git switch feature/shared
echo "mine" >> shared.txt && git add shared.txt && git commit -m "feat: mine"
git rebase main
git push --force-with-lease        # ОТКАЗ: удалённая ветка ушла вперёд
git fetch
git push --force-with-lease        # после fetch: перезапишет (согласуйте с коллегой!)
```

**Вывод:** lease защищает от «незаметного» стирания чужой работы. `--force` стёр бы молча.

---

## 5. Частые ошибки новичков

1. **Rebase опубликованной ветки.** Коллеги получают расхождение истории; их pull создаёт дубли.
   Правило: rebase — только для своих, ещё не опубликованных веток.
2. **`git push --force` вместо `--force-with-lease`.** Стирает чужие коммиты без предупреждения.
3. **`--ours/--theirs` в rebase «по привычке».** Стороны инвертированы — можно взять чужой код.
4. **Разрешать конфликт не читая.** Маркеры удалены, «зелено», но логика сломана. После разрешения —
   прогнать тесты/проверить руками.
5. **Squash чужих коммитов.** Переписывает историю, которую вы не должны менять.
6. **`rebase --abort` забыт.** Застряли в состоянии rebase и не понимаете, почему `git status` странный.
7. **Мержить не в ту ветку.** `git merge feature` находясь в `feature` — «слияние с самим собой».
8. **Забыть `git add` перед `--continue`.** «No changes — did you forget to git add?».
9. **Force-push без уведомления команды.** Даже в свою ветку — коллеги могут работать с ней.
10. **Не смотреть `git log --graph` после rebase.** Легко не заметить, что потерялся коммит (он в reflog).

---

## 6. Сломай и почини

### Поломка 1: rebase общей ветки (и спасение)

1. Сделайте ветку, запушьте, попросите «коллегу» склонировать.
2. У себя: `git rebase -i` (измените историю) и `git push --force-with-lease`.
3. «Коллега» делает `git pull` — получает расхождение.

**Разбор:** у коллеги локальные старые коммиты, у вас — новые с другими hash. Git не знает, что они
«те же самые».

**Спасение у коллеги:**

```bash
git fetch
git reset --hard origin/feature/shared   # принять вашу версию (свои правки — в stash/ветку!)
# или сохранить свои: git switch -c my-work && git reset --hard origin/...
```

**Спасение у вас** (если переписали не то):

```bash
git reflog                     # найти hash до rebase
git reset --hard HEAD@{5}      # вернуть ветку
```

**Вывод:** rebase общей ветки — социальная операция, а не техническая. Либо не делать, либо
предупреждать.

### Поломка 2: «конфликт разрешён, но всё сломалось»

1. Создайте конфликт в файле с логикой (например, `config.py` с `port = 8080` / `port = 9090`).
2. Разрешите «наугад», оставив обе строки.
3. Запустите проверку, которая ждёт одно значение (например, `grep -c '^port' config.py`).

**Лечение:** отменить и разрешить осознанно:

```bash
git merge --abort        # или git rebase --abort
# повторить, читая обе версии
```

**Вывод:** «зелёный» merge — не гарантия корректности. После разрешения конфликта всегда проверяйте
смысл, а не только отсутствие маркеров.

---

## 7. Контрольные вопросы

<details><summary>1. Чем merge отличается от rebase?</summary>

Merge сохраняет историю и создаёт merge-коммит (или fast-forward). Rebase переносит коммиты на новую
базу, создавая **новые** коммиты: история линейная, но hash'и меняются.
</details>

<details><summary>2. Когда rebase безопасен?</summary>

Когда ветка ваша и ещё не опубликована (или опубликована, но с ней никто не работает). Никогда —
для общих веток вроде `main`.
</details>

<details><summary>3. Почему после rebase меняются hash'и?</summary>

Коммит адресуется содержимым, включая родителя. Новая база → новый родитель → новый hash.
</details>

<details><summary>4. Что означают `--ours` и `--theirs` в merge и в rebase?</summary>

В merge: ours — ваша ветка, theirs — вливаемая. В rebase: ours — база (upstream), theirs — ваш
переносимый коммит. Стороны инвертированы.
</details>

<details><summary>5. Как разрешить конфликт правильно?</summary>

Прочитать обе версии (и base при желании), понять намерение обеих сторон, собрать итог, удалить
маркеры, `git add`, завершить (`commit`/`--continue`), **проверить поведение** (тесты/ручной запуск).
</details>

<details><summary>6. Чем `squash` отличается от `fixup` в интерактивном rebase?</summary>

`squash` объединяет коммиты и даёт отредактировать итоговое сообщение; `fixup` объединяет и выбрасывает
сообщение присоединяемого коммита.
</details>

<details><summary>7. Зачем `--force-with-lease`?</summary>

Перезаписывает удалённую ветку только если она не изменилась с вашего последнего fetch. Защищает от
стирания чужих коммитов, в отличие от `--force`.
</details>

<details><summary>8. Как отменить начатый rebase?</summary>

`git rebase --abort` — вернёт состояние до начала. Пока rebase не завершён, это всегда доступно.
</details>

<details><summary>9. Как отменить завершённый неудачный rebase?</summary>

`git reflog` → найти hash до rebase → `git reset --hard <hash>`. Объекты живы ~90 дней.
</details>

<details><summary>10. Что делает `git pull --rebase` и когда это хорошо?</summary>

Fetch + rebase локальных коммитов поверх удалённых: линейная история без merge-коммитов «pull #123».
Хорошо для своих локальных веток, плохо — если ветка общая и вы её уже пушили.
</details>

<details><summary>11. Почему squash merge популярен в PR?</summary>

В `main` попадает один коммит на фичу: история читаемая, откат простой, внутренние «wip» не мешают.
Минус — теряется детальная история разработки (но она остаётся в PR).
</details>

<details><summary>12. Что делать, если конфликт в бинарном файле?</summary>

Автоматического слияния нет: выбрать одну сторону (`--ours/--theirs`) или пересобрать файл. Для
конфигов/локалей лучше избегать бинарных конфликтов, разделяя файлы.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю merge vs rebase и называю, когда что применять.
- [ ] Разрешил конфликт вручную и через `--ours/--theirs`, показал разницу.
- [ ] Сделал rebase без конфликта и с конфликтом, объяснил инверсию сторон.
- [ ] Причесал историю через `rebase -i` (squash + reword).
- [ ] Отменил rebase через `--abort`, а «завершённый неудачный» — через reflog.
- [ ] Показал `--force-with-lease` и объяснил, от чего он защищает.
- [ ] Понимаю, почему rebase общей ветки — социальная проблема.
- [ ] Обе поломки разобраны, записи в журнале есть.

**Дальше:** [3.4. Отмена и спасение: reset, revert, restore, reflog](04-undo.md).
