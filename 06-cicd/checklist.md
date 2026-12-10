# Гейт М6 — чек-лист

Модуль закрыт, когда каждый пункт проверен **командой**, а не памятью: «помню, что умею» — не аргумент.

---

## 1. Уроки и вопросы

```bash
ls ~/devops-journey/notes/06-cicd/ | wc -l      # ожидаем 9 конспектов
cd ~/lab/app-delivery && git log --oneline -10
```

- [ ] Все 9 уроков пройдены, лабы сделаны.
- [ ] В `notes/06-cicd/` — 9 конспектов (по одному на урок).
- [ ] Ответил на 32 из 40 вопросов модуля без подсказок.
- [ ] По каждому уроку записал в журнал минимум одну свою ошибку.

---

## 2. Принципы

```bash
cat docs/pipeline.md
grep -n "stages\|needs\|jobs:" .github/workflows/*.yml | head -20
```

- [ ] Объясняю CI / delivery / deployment и показываю, где в моём пайплайне каждое.
- [ ] Схема лайна зафиксирована в `docs/pipeline.md` и совпадает с кодом.
- [ ] Тег образа — commit SHA, `latest` не используется для деплоя.
- [ ] `.last_good` и digest сохраняются и сверяются.

---

## 3. GitHub Actions: база

```bash
ls .github/workflows/
act -l 2>/dev/null || echo "act не установлен — проверяем в UI"
grep -n "on:\|permissions:\|runs-on:" .github/workflows/ci.yml
```

- [ ] `lint → test → build` с `needs`, гейт проверен (упавший тест блокирует `build`).
- [ ] Артефакт передаётся между двумя джобами через `upload-artifact`/`download-artifact`.
- [ ] Матрица запускает 2 комбинации, стоимость объяснена.
- [ ] Кэш включён, время до/после записано в `metrics.md`.
- [ ] Environment `production` требует подтверждения, секрет выдаётся только этому джобу.

---

## 4. Продвинутые приёмы

```bash
grep -n "workflow_call\|uses: ./\|fromJSON\|concurrency\|id-token" .github/workflows/*.yml
ls .github/actions/*/action.yml
```

- [ ] CI вынесен в reusable workflow, вызывается через `uses: ./`.
- [ ] Composite action используется минимум в двух местах.
- [ ] Dynamic matrix работает, пустой массив не ломает пайплайн.
- [ ] `concurrency` не отменяет прод-деплой (`cancel-in-progress` через `github.ref`).
- [ ] OIDC-токен получен, `sub` и `aud` разобраны.

---

## 5. Self-hosted runner

```bash
sudo systemctl status 'actions.runner.*' --no-pager | head -5
sudo systemctl is-enabled 'actions.runner.*'
gh api repos/:owner/:repo/actions/runners --jq '.runners[] | {name, status, labels: [.labels[].name]}'
```

- [ ] Раннер `Idle`, метки `self-hosted, linux, deploy`, служба `enabled`.
- [ ] Job с этими метками печатает `hostname` VM (проверено в логе).
- [ ] Раннер работает под отдельным пользователем, `sudo` ему недоступен.
- [ ] Показан persistent state: файл одного джоба виден следующему.
- [ ] Названы 5 рисков и способ изоляции для каждого.

---

## 6. GitLab CI

```bash
head -20 .gitlab-ci.yml
glab ci lint 2>/dev/null || echo "проверьте CI Lint в UI"
```

- [ ] Пайплайн `lint → test → build` работает на своём раннере с `tags: [vm]`.
- [ ] `rules` ограничивают деплой `main` и требуют `when: manual`.
- [ ] Отчёт JUnit виден в MR.
- [ ] `extends` + `include` убрали дублирование.
- [ ] `masked`/`protected` проверены: в feature-ветке секрета нет.

---

## 7. Сборка и кэш

```bash
grep -n "cache-from\|cache-to\|load:\|push:" .github/workflows/image.yml
time docker build -t "app:test" .        # сравнить с CI-цифрами
```

- [ ] Кэш слоёв работает: вторая сборка быстрее, `CACHED` в логе.
- [ ] `.dockerignore` есть, `COPY` зависимостей раньше `COPY` кода.
- [ ] Registry cache настроен (`type=registry`, `mode=max`).
- [ ] В `metrics.md` — цифры «до/после» по времени пайплайна.

---

## 8. Скан, registry, подпись

```bash
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:latest image \
  --severity CRITICAL --exit-code 1 "app:$(git rev-parse --short HEAD)"; echo "код: $?"
docker buildx imagetools inspect "ghcr.io/$OWNER/app:$(git rev-parse --short HEAD)" | head
```

- [ ] Trivy стоит **до** push и валит джоб при `CRITICAL`.
- [ ] Проверены оба состояния: `exit-code: 1` (красный) и `0` (зелёный без гейта).
- [ ] Образ в GHCR с тегом по SHA, digest зафиксирован.
- [ ] Понимаю, что подписывается digest, и назову команды `cosign sign`/`verify`.

---

## 9. Деплой и откат

```bash
cat /opt/app/.last_good
docker ps --filter name=app --format '{{.Names}} {{.Status}} {{.Image}}'
curl -s http://127.0.0.1:8080/health; echo
./deploy/rollback.sh && curl -s http://127.0.0.1:8080/health; echo
```

- [ ] Деплой идёт с self-hosted раннера, SSH-ключ нигде не хранится.
- [ ] `deploy.sh` идемпотентен: два запуска с тем же SHA не ломают систему.
- [ ] `.last_good` пишется только после успешного smoke.
- [ ] Smoke проверяет код 200 и версию, работает с retry.
- [ ] Откат проверен вручную и автоматически (`if: failure()`).

---

## 10. Стратегии выката

```bash
sudo nginx -t && grep -n "upstream\|split_clients\|max_fails" /etc/nginx/conf.d/*.conf
docker inspect -f '{{.Config.StopSignal}} {{.HostConfig.StopTimeout}}' app
```

- [ ] Rolling на двух репликах прошёл без 502 (лог подсчёта кодов сохранён).
- [ ] Blue-green переключается и откатывается правкой upstream + `reload`.
- [ ] Canary настроен, доля проверена с разных адресов.
- [ ] Воспроизвёл 502 без graceful shutdown и убрал его.
- [ ] Feature flag включает/выключает фичу без нового SHA.

---

## 11. Секреты и права

```bash
gh secret list
gh api repos/:owner/:repo/actions/permissions/workflow --jq .default_workflow_permissions
grep -rn "permissions:" .github/workflows/ | head
docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:latest detect --source /repo --no-banner || true
```

- [ ] Секретов нет в репозитории, образах и логах (gitleaks по истории — чисто или разобрано).
- [ ] `permissions` урезаны в каждом workflow: `contents: read` + необходимое.
- [ ] OIDC: `id-token: write` только там, где нужно; политика доверия узкая.
- [ ] Ротация проведена в порядке «новый → проверка → отзыв старого».
- [ ] Знаю порядок действий при утечке: ротация → чистка → разбор.

---

## 12. Проект и журнал

```bash
cd ~/lab/app-delivery
ls docs/ deploy/ .github/workflows/ .gitlab-ci.yml
wc -l docs/pipeline.md docs/rollback.md docs/metrics.md
```

- [ ] `app-delivery` собран по [project.md](project.md): два пайплайна, скрипты, docs.
- [ ] `docs/rollback.md` — реальный откат с выводом команд.
- [ ] `docs/metrics.md` — время пайплайна до/после кэша и лид-тайм.
- [ ] Журнал ошибок: ≥ 6 записей за модуль, в каждой «как не повторить».

---

## Итог

| Пункт | Статус | Дата |
|---|---|---|
| 1. Уроки и вопросы | ☐ | |
| 2. Принципы | ☐ | |
| 3. GitHub Actions: база | ☐ | |
| 4. Продвинутые приёмы | ☐ | |
| 5. Self-hosted runner | ☐ | |
| 6. GitLab CI | ☐ | |
| 7. Сборка и кэш | ☐ | |
| 8. Скан, registry, подпись | ☐ | |
| 9. Деплой и откат | ☐ | |
| 10. Стратегии выката | ☐ | |
| 11. Секреты и права | ☐ | |
| 12. Проект и журнал | ☐ | |

Все 12 — гейт М6 сдан (Г2). Отметить в трекере и переходить к М7.
