# М3. Проект модуля: «командный» репозиторий

**Артефакт: репозиторий курса, доведённый до состояния, в котором в нём можно работать командой**

---

## Что это

Проект не про «написать код», а про процесс: чтобы `devops-journey` выглядел так, как выглядит рабочий
репозиторий в компании. Проверяется не «умею коммитить», а «умею не мешать коллегам и не терять работу».

Сдаётся в том же репозитории `devops-journey` (не отдельный), потому что цель — превратить его
в настоящий.

---

## Состав

| # | Что | Где |
|---|---|---|
| 1 | Осмысленная история (Conventional Commits) | весь репозиторий |
| 2 | Минимум 3 PR, влитых через squash | GitHub |
| 3 | Защищённый `main` | Settings → Branches |
| 4 | Шаблоны PR и issue | `.github/` |
| 5 | `CODEOWNERS` | `.github/CODEOWNERS` |
| 6 | `pre-commit` + gitleaks + хук на сообщение | `.pre-commit-config.yaml`, `.githooks/commit-msg` |
| 7 | `.gitattributes` (LF, бинарники) | корень |
| 8 | `docs/git-recovery.md` — 4 сценария | `docs/` |
| 9 | `Makefile` или `bootstrap.sh` — ставит хуки одной командой | корень |
| 10 | Демонстрация чистки секрета (на тренировочном репо) | `docs/git-recovery.md` |

---

## 1. История

Требования:

- сообщения по формату `type(scope): subject` (`feat|fix|docs|chore|refactor|test|ci`);
- нет коммитов «update», «fix», «wip» (или они переписаны через `rebase -i`);
- каждый коммит — логически законченное изменение;
- в `main` нет merge-мусора (squash при merge PR).

Проверка:

```bash
git log --oneline -30
git log --oneline main | grep -cE '^(wip|update|fix)$'   # должно быть 0
```

---

## 2. PR-цикл

Три PR, каждый — небольшая законченная вещь (например: шаблоны, `.gitattributes`, раздел в
`docs/`). Для каждого:

- заполненное описание (что/почему/как проверить);
- хотя бы один комментарий ревью и ответ автора;
- squash merge;
- удалённая ветка удалена.

Проверка:

```bash
git log --oneline --merges main        # при squash merge merge-коммитов не будет — это нормально
gh pr list --state merged --limit 5    # если установлен gh
```

---

## 3. Защита `main`

Скриншот `Settings → Branches` (или ruleset) с отмеченными пунктами:

- [ ] Require a pull request before merging (≥1 approval)
- [ ] Dismiss stale approvals
- [ ] Require conversation resolution
- [ ] Block force pushes
- [ ] Restrict deletions
- [ ] (если настроен CI) Require status checks

---

## 4. Хуки

`.pre-commit-config.yaml` (минимум):

```yaml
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
        args: ['--maxkb=500']
```

`.githooks/commit-msg` — проверка формата сообщения (из урока 3.7).

`bootstrap.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
python3 -m pip install --user pre-commit
pre-commit install
git config core.hooksPath .githooks
echo "хуки установлены: pre-commit + commit-msg"
```

**Требование:** новый человек после `git clone` + `./bootstrap.sh` получает все проверки.

---

## 5. `docs/git-recovery.md` — четыре сценария

Каждый: **ситуация → команды → что произошло → как не повторить**. С реальными выводами.

### Сценарий 1. «Удалил ветку, в ней была работа»

```markdown
git reflog | head -10
# находим hash коммита ветки
git branch rescue/lost <hash>
git log --oneline rescue/lost
```

Вывод: удаление ветки удаляет указатель, а не объекты. Пока reflog жив (90 дней) — восстановимо.

### Сценарий 2. «Сделал reset --hard не туда»

```markdown
git reflog
git reset --hard HEAD@{3}
```

Вывод: коммиты остались в reflog. Незакоммиченное — не восстановить (отметить это честно).

### Сценарий 3. «Испортил rebase»

```markdown
git reflog
git reset --hard <hash до rebase>
# или, если rebase не завершён:
git rebase --abort
```

Вывод: rebase создаёт новые коммиты; старые живы в reflog.

### Сценарий 4. «Закоммитил секрет»

```markdown
# 1) ротация секрета (главное!)
# 2) в тренировочном репо:
git filter-repo --path secrets.env --invert-paths
git grep 'fake_token' $(git rev-list --all) || echo "чисто"
# 3) force-push + уведомление команды
```

Вывод: порядок «ротация → доступ → проверка → история»; удаление из истории не отменяет утечку.

---

## 6. `CODEOWNERS`

`.github/CODEOWNERS`:

```
# владелец всего репозитория
*               @<ваш-логин>

# критичные пути — обязательный ревьюер
/.github/       @<ваш-логин>
/docs/          @<ваш-логин>
```

Смысл: изменения в опасных путях проходят через владельца. В одиночном репозитории это тренировка
механики, но в команде — обязательный инструмент.

---

## 7. `.gitattributes`

```
* text=auto
*.sh  text eol=lf
*.py  text eol=lf
*.md  text eol=lf
*.yml text eol=lf
*.png binary
*.jpg binary
```

Проверка:

```bash
git ls-files --eol | head
```

---

## Критерии приёмки

```bash
cd ~/devops-journey

# 1. хуки
pre-commit run --all-files
git config --get core.hooksPath

# 2. защита от секретов
printf 'AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n' > leak-test.txt
git add leak-test.txt
git commit -m "test: leak" || echo "ЗАБЛОКИРОВАНО — ок"
git reset --hard HEAD
rm -f leak-test.txt

# 3. история
git log --oneline -20
git log --oneline | grep -cE '^(wip|update|fix)$' || true

# 4. файлы
ls .github/ docs/
```

- [ ] `pre-commit run --all-files` проходит, `core.hooksPath` указывает на `.githooks`.
- [ ] Попытка закоммитить фейковый секрет блокируется.
- [ ] `main` защищён (скриншот), force-push запрещён.
- [ ] ≥ 3 PR влиты через squash, с описанием и комментариями ревью.
- [ ] `.github/` содержит шаблоны PR/issue и `CODEOWNERS`.
- [ ] `.gitattributes` есть, `git ls-files --eol` показывает LF.
- [ ] `docs/git-recovery.md` — 4 сценария с реальными выводами.
- [ ] `bootstrap.sh` ставит хуки с нуля (проверено на чистом клоне).
- [ ] В истории нет секретов: `gitleaks detect --source . --log-opts="--all"` — чисто.
- [ ] Коммиты оформлены по Conventional Commits.

---

## Как это звучит на собеседовании

Вопрос: «Как у вас был устроен процесс в Git?»

Плохо: «Коммитил в main, иногда делал ветки».

Хорошо: «Trunk-based: короткие ветки на 1–2 дня, PR с обязательным ревью, squash merge. `main`
защищён — force-push запрещён, нужны зелёные checks. Локально `pre-commit` с gitleaks и проверкой
формата сообщений, в CI — то же самое плюс линтеры. Секреты не попадают: сначала хук, потом CI,
плюс push protection на стороне GitHub. Один раз разбирал утечку: первым делом ротировали токен,
потом чистили историю через `filter-repo` и предупреждали команду о force-push».
