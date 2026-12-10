# М3. Troubleshooting: 12 проблем Git, которые встретятся в лабах

Формат: **симптом → почему → что делать**. Сначала пробуйте сами.

---

## 1. `fatal: not a git repository (or any of the parent directories)`

**Симптом:** любая команда Git падает.

**Почему:** вы не в репозитории (или внутри `.git` его нет выше по дереву).

**Что делать:**

```bash
pwd
ls -a | head
git rev-parse --show-toplevel    # где корень репозитория
```

Если репозитория нет — `git init -b main` в нужном каталоге. Если вы «в репозитории», но Git не видит —
проверьте, не внутри ли `.git` (например, после `cd .git/objects`).

---

## 2. `! [rejected] main -> main (non-fast-forward)` / `failed to push some refs`

**Симптом:** push отклонён.

**Почему:** на удалённой ветке есть коммиты, которых нет у вас (кто-то пушил раньше).

**Что делать:**

```bash
git fetch
git status -sb                 # ahead/behind
git log --oneline HEAD..origin/main   # что пришло
git pull --rebase              # или git pull (merge)
git push
```

`--force` тут — **неправильно**: он сотрёт чужие коммиты. Force уместен только в своей ветке и только
через `--force-with-lease`.

---

## 3. `Everything up-to-date`, но изменений на GitHub нет

**Симптом:** push «прошёл», а коммита нет.

**Почему:** несколько вариантов:

1. вы закоммитили не в ту ветку (или вообще не закоммитили — `git status` покажет);
2. вы в **detached HEAD** и коммит не принадлежит ветке;
3. push ушёл в другую ветку/remote.

**Что делать:**

```bash
git status -sb
git log --oneline -3
git branch -vv
git remote -v
git rev-parse --abbrev-ref HEAD
```

Если detached: `git switch -c fix/from-detached` (коммит сохранится) или перенести cherry-pick.

---

## 4. `Permission denied (publickey)` при push в GitHub

**Симптом:** `ssh -T git@github.com` тоже отказывает.

**Почему:** нет ключа в SSH-агенте, ключ не добавлен на GitHub, или используется не тот ключ.

**Что делать:**

```bash
ssh -T git@github.com            # что ответит?
ssh -vT git@github.com 2>&1 | grep -E 'Offering|identity file|Authenticated'
ls -l ~/.ssh
ssh-add -l                        # что в агенте
```

Проверьте `~/.ssh/config`:

```
Host github.com
    HostName github.com
    User git
    IdentityFile ~/.ssh/id_ed25519_github
```

Ключ на GitHub: `Settings → SSH and GPG keys`. Проверка соответствия: отпечаток вашего ключа
(`ssh-keygen -lf ~/.ssh/id_ed25519_github.pub`) должен совпадать с добавленным.

---

## 5. `remote: Support for password authentication was removed`

**Симптом:** push по HTTPS просит пароль и отказывает.

**Почему:** GitHub (и GitLab) не принимают пароль от аккаунта. Нужен **personal access token** (PAT)
или SSH.

**Что делать:**

- **SSH (рекомендуется):** `git remote set-url origin git@github.com:<login>/<repo>.git`.
- **HTTPS + PAT:** создать token (scope `repo`) и использовать его как пароль; лучше через credential
  helper, чтобы не вводить каждый раз:

```bash
git config --global credential.helper store    # хранит в открытом виде — только на своей машине
# безопаснее: gh auth login или ssh
```

---

## 6. `fatal: refusing to merge unrelated histories`

**Симптом:** `git pull` отказывает после создания локального репозитория с нуля.

**Почему:** у локального и удалённого репозитория нет общего предка (вы делали `git init` и коммиты,
а на GitHub — свой README).

**Что делать (осознанно):**

```bash
git pull --allow-unrelated-histories origin main
# разрешить конфликты, если есть
git push -u origin main
```

**Альтернатива (чище):** клонировать удалённый репозиторий и перенести свои файлы в него.

---

## 7. `error: Your local changes to the following files would be overwritten by merge/checkout`

**Симптом:** не даёт переключиться/слить, потому что есть незакоммиченные правки.

**Почему:** Git не хочет молча потерять ваши изменения.

**Что делать:**

```bash
git status -sb
git stash push -u -m "before pull"
git pull
git stash pop
# или закоммитить, если правки готовы
git commit -am "wip: ..."
```

Не используйте `git checkout -f` / `reset --hard` не прочитав, что потеряете.

---

## 8. `fatal: You have not concluded your merge (MERGE_HEAD exists)`

**Симптом:** любая команда ругается на незавершённый merge.

**Почему:** начатый merge/конфликт не завершён.

**Что делать:**

```bash
git status                 # какие файлы в конфликте
# завершить: разрешить → git add → git commit
# или отменить:
git merge --abort
```

Аналогично для rebase: `git rebase --continue` / `--abort`.

---

## 9. После rebase/checkout «пропали» коммиты (detached HEAD)

**Симптом:** коммитили, а в ветке ничего нет; `git status` пишет `HEAD detached at ...`.

**Почему:** коммит создан в detached HEAD и не принадлежит ветке.

**Что делать:**

```bash
git reflog | head -10
git branch rescue/detached <hash>
git switch rescue/detached
# или перенести в текущую ветку:
git cherry-pick <hash>
```

---

## 10. `warning: LF will be replaced by CRLF` / скрипты падают с `^M`

**Симптом:** предупреждения при коммите; на сервере файл с `/bin/bash^M`.

**Почему:** разные окончания строк (Windows CRLF vs Linux LF), нет `.gitattributes`.

**Что делать:**

```bash
cat > .gitattributes <<'EOF'
* text=auto
*.sh text eol=lf
*.py text eol=lf
EOF
git add --renormalize .
git commit -m "chore: normalize line endings"

# и в рабочей копии:
sed -i 's/\r$//' script.sh     # или dos2unix
```

---

## 11. `fatal: Unable to create '.git/index.lock': File exists`

**Симптом:** Git отказывается работать, предлагает удалить lock.

**Почему:** предыдущий процесс Git упал/был убит, или параллельно запущен другой Git в этом же
репозитории.

**Что делать:**

```bash
ps aux | grep -i git          # нет ли живого процесса?
ls -l .git/index.lock
rm .git/index.lock            # если процессов нет
git status
```

Не удаляйте lock, пока работает другой git-процесс (например, IDE делает commit) — получите битый
индекс.

---

## 12. `remote: error: GH001: Large files detected` / push отклонён из-за размера

**Симптом:** push падает на файле > 100 МБ (GitHub).

**Почему:** крупный файл попал в историю (дамп БД, архив, `venv`).

**Что делать:**

1. Понять, что это: `git log --all --stat | grep -B2 -A2 'big file'` или `git rev-list --objects --all | git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' | sort -k3 -n | tail`.
2. Убрать из истории:

```bash
python3 -m pip install --user git-filter-repo
git filter-repo --path path/to/big.iso --invert-paths
# или все файлы > 10 МБ:
git filter-repo --strip-blobs-bigger-than 10M
```

3. Добавить в `.gitignore`, force-push, предупредить команду.
4. Для больших артефактов — Git LFS или объектное хранилище (не Git).

---

## Если ничего не помогло

1. `git status` + `git log --oneline --graph --all` — почти всегда объясняют ситуацию.
2. `git reflog` — если что-то «пропало».
3. Снапшот/клон репозитория перед экспериментами: `cp -r repo repo.bak` — 5 секунд, спасает вечер.
4. Запишите кейс в журнал: симптом, что проверяли, команда-лечение.

Напоминание из 3.4: Git почти ничего не теряет, пока живы объекты и reflog. Единственная реальная
потеря — незакоммиченные изменения, уничтоженные `--hard`/`checkout -f`.
