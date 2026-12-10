# М3. Вопросы модуля — 40 вопросов с ответами

**Как проверять:** ответить вслух, потом открыть спойлер. Меньше 32 из 40 — модуль не закрыт.

---

## Модель и цикл (3.1–3.2)

1. Какие четыре типа объектов хранит Git?
2. Почему в blob нет имени файла?
3. Что такое ветка с точки зрения файлов `.git`?
4. Что такое HEAD и что бывает в detached HEAD?
5. Чем `git diff` отличается от `git diff --staged`?
6. Может ли файл быть одновременно в индексе и изменённым дальше?
7. Почему `.gitignore` не убирает уже отслеживаемый файл?
8. Что такое fast-forward merge и зачем `--no-ff`?
9. Чем `fetch` отличается от `pull`?
10. Зачем `git add -p`?

## Merge, rebase, конфликты (3.3)

11. Чем merge отличается от rebase?
12. Почему после rebase меняются hash'и?
13. Когда rebase безопасен, а когда нет?
14. Что означают `--ours` и `--theirs` в merge и в rebase?
15. Как правильно разрешать конфликт?
16. Чем `squash` отличается от `fixup`?
17. Что делает `--force-with-lease` и от чего защищает?
18. Как отменить начатый rebase и как — завершённый неудачный?

## Отмена (3.4)

19. Чем отличаются `reset --soft`, `--mixed` и `--hard`?
20. Когда `reset`, а когда `revert`?
21. Что создаёт `git revert <sha>`?
22. Чем `restore` отличается от `reset`?
23. Что такое reflog и сколько он живёт?
24. Как восстановить удалённую ветку?
25. Можно ли восстановить незакоммиченные изменения после `reset --hard`?

## Избирательные операции (3.5)

26. Что делает `cherry-pick` и чем отличается от merge?
27. Зачем `-x` в cherry-pick?
28. Чем `stash push` отличается от `stash push -u`?
29. Чем `pop` отличается от `apply`?
30. Как работает `bisect` и что должен возвращать тест?
31. Чем annotated-тег отличается от lightweight?
32. Почему теги не пушатся обычным `git push`?

## Процесс и безопасность (3.6–3.7)

33. Чем trunk-based отличается от GitFlow?
34. Что должно быть в описании PR?
35. Какие правила защиты `main` обязательны?
36. Чем squash merge отличается от rebase merge?
37. Что делать в первую очередь при утечке секрета?
38. Почему удаление файла из последнего коммита не решает проблему с секретом?
39. Почему нельзя полагаться только на локальные хуки?

## История (3.8)

40. Чем `A..B` отличается от `A...B` и что делает `git log -S`?

---

## Ответы

<details><summary>1. Четыре типа объектов</summary>

blob (содержимое файла), tree (каталог), commit (снимок + метаданные + родители), annotated tag (метка).
</details>

<details><summary>2. Имя файла</summary>

Имя хранится в tree; blob адресуется только содержимым. Отсюда дедупликация и «не отслеживаются
переименования» как отдельные объекты.
</details>

<details><summary>3. Ветка</summary>

Файл в `.git/refs/heads/<name>` с hash'ом коммита. Указатель, а не копия файлов.
</details>

<details><summary>4. HEAD и detached</summary>

HEAD — указатель на текущую ветку (файл `.git/HEAD`). В detached HEAD он указывает на коммит напрямую;
коммиты там не принадлежат ветке.
</details>

<details><summary>5. diff</summary>

`git diff` — рабочая копия против индекса; `--staged` — индекс против последнего коммита.
</details>

<details><summary>6. Файл в индексе и изменён дальше</summary>

Да. `add` зафиксировал версию в индексе; дальнейшие правки на диске не влияют на коммит, пока не
сделаете `add` снова.
</details>

<details><summary>7. .gitignore и отслеживаемый файл</summary>

Git уже отслеживает файл; игнор применяется только к неотслеживаемым. Нужен `git rm --cached`.
</details>

<details><summary>8. fast-forward и --no-ff</summary>

Fast-forward — просто передвигает указатель (линейная история). `--no-ff` всегда создаёт merge-коммит,
чтобы в истории было видно фичу.
</details>

<details><summary>9. fetch и pull</summary>

`fetch` забирает объекты и обновляет `origin/*`, не трогая локальные ветки. `pull` = fetch + merge/rebase.
</details>

<details><summary>10. add -p</summary>

Добавить изменения по кускам, чтобы один файл дал несколько логических коммитов. Улучшает историю
и ревью.
</details>

<details><summary>11. merge и rebase</summary>

Merge сохраняет историю и создаёт merge-коммит (или ff). Rebase переносит коммиты на новую базу,
создавая новые hash'и: линейно, но история переписана.
</details>

<details><summary>12. Почему меняются hash'и</summary>

Коммит адресуется содержимым, включая родителя. Новый родитель → новый hash.
</details>

<details><summary>13. Когда rebase безопасен</summary>

Для своих, ещё не опубликованных (или никем не используемых) веток. Никогда — для общих (`main`).
</details>

<details><summary>14. ours/theirs</summary>

В merge: ours — ваша ветка, theirs — вливаемая. В rebase: ours — база (upstream), theirs — ваш
переносимый коммит.
</details>

<details><summary>15. Разрешение конфликта</summary>

Прочитать обе версии, понять намерения, собрать итог, удалить маркеры, `git add`, завершить, **проверить
поведение**.
</details>

<details><summary>16. squash и fixup</summary>

`squash` объединяет и даёт отредактировать сообщение; `fixup` объединяет, выбрасывая сообщение
присоединяемого коммита.
</details>

<details><summary>17. force-with-lease</summary>

Перезаписывает удалённую ветку только если она не менялась с вашего последнего fetch. Защищает от
стирания чужих коммитов.
</details>

<details><summary>18. Отмена rebase</summary>

Начатый — `git rebase --abort`. Завершённый неудачный — `git reflog` и `git reset --hard <hash до rebase>`.
</details>

<details><summary>19. Режимы reset</summary>

`soft` — двигает ветку, индекс и файлы целы. `mixed` — двигает ветку, сбрасывает индекс. `hard` —
двигает ветку и перезаписывает файлы.
</details>

<details><summary>20. reset или revert</summary>

`reset` для локальной истории (переписывает). `revert` для опубликованной (создаёт коммит-отмену).
</details>

<details><summary>21. revert</summary>

Новый коммит, отменяющий изменения указанного. Hash'и не меняются.
</details>

<details><summary>22. restore и reset</summary>

`restore` работает с файлами (рабочая копия/индекс), не двигает историю. `reset` двигает ветку.
</details>

<details><summary>23. reflog</summary>

Журнал перемещений HEAD/веток. 90 дней (достижимые), 30 (недостижимые), затем gc.
</details>

<details><summary>24. Восстановление ветки</summary>

`git reflog` → найти hash → `git branch <name> <hash>`.
</details>

<details><summary>25. Незакоммиченное</summary>

Нет. Его не было в объектах Git. Профилактика: `stash` или `diff` в файл перед рискованными операциями.
</details>

<details><summary>26. cherry-pick и merge</summary>

Cherry-pick применяет изменения одного коммита (новый hash). Merge вливает ветку с сохранением связи.
</details>

<details><summary>27. -x</summary>

Добавляет `(cherry picked from commit <sha>)` — трассируемость origin.
</details>

<details><summary>28. stash -u</summary>

Без `-u` откладываются только tracked-файлы; untracked остаются в рабочей копии. С `-u` — и они.
</details>

<details><summary>29. pop и apply</summary>

`pop` применяет и удаляет из стека; `apply` применяет, оставляя запись.
</details>

<details><summary>30. bisect</summary>

Двоичный поиск между good и bad: ~log₂N проверок. Тест возвращает 0 (good), non-zero (bad), 125 (skip).
</details>

<details><summary>31. Теги</summary>

Annotated — объект с сообщением/автором/датой (для релизов). Lightweight — просто ссылка.
</details>

<details><summary>32. Теги и push</summary>

`git push` отправляет ветки; теги — `git push origin <tag>` или `--tags`.
</details>

<details><summary>33. trunk-based и GitFlow</summary>

Trunk-based: короткие ветки, частый merge, feature flags. GitFlow: долгоживущие develop/release/hotfix,
редкие релизы.
</details>

<details><summary>34. Описание PR</summary>

Что, **почему**, как проверить, риски/откат, ссылка на задачу.
</details>

<details><summary>35. Защита main</summary>

PR + approvals, зелёные checks, запрет force-push, resolution комментариев, linear history, CODEOWNERS.
</details>

<details><summary>36. squash и rebase merge</summary>

Squash — один коммит на PR. Rebase merge — коммиты по одному без merge-коммита. Оба дают линейность.
</details>

<details><summary>37. Утечка: первое действие</summary>

Ротировать/отозвать секрет. Затем убрать доступ, проверить использование, потом чистить историю.
</details>

<details><summary>38. Почему удаление не решает</summary>

Секрет остаётся в предыдущих коммитах, форках и кэше хостинга. Поэтому ротация обязательна, чистка —
дополнение.
</details>

<details><summary>39. Локальные хуки</summary>

Их обходит `--no-verify`, и они не установлены у новых участников. Нужны серверные проверки/CI.
</details>

<details><summary>40. `..`, `...`, `-S`</summary>

`A..B` — коммиты в B, которых нет в A. `A...B` — diff от общего предка (PR). `-S` — коммиты, где
изменилось число вхождений строки (pickaxe).
</details>

---

## Ориентир

| Балл | Что делать |
|---|---|
| 0–20 | перечитать 3.3–3.7, повторить лабы по конфликтам и отмене |
| 21–31 | закрыть пробелы, пересдать через 2–3 дня |
| 32–36 | норма для перехода к М4 |
| 37–40 | отлично; можно параллельно начинать М5 |

Правило: ответ = механизм + пример из лабы. «Rebase переписывает историю» без примера — половина ответа.
