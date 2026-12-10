# 11.2. Сканирование, SBOM и подпись образов

**7 часов · гейт в пайплайне, инвентарь внутри образа и доказательство, что образ собрали вы**

---

## 1. Зачем это

Сканирование без порога — отчёт, который никто не читает: пайплайн зелёный, `CRITICAL` в проде, на вопрос «почему пропустили» отвечать нечем. Гейт отличается от сканера одной строкой `--exit-code 1`, а дальше начинается дисциплина: что делать с находкой без исправления и кто это решает.

Второй слой — знать, что внутри. `python:3.12-slim` содержит сотни пакетов, и `docker history` о них молчит. SBOM отвечает «из чего собран артефакт» без запуска контейнера, подпись — «кто его собрал и не подменили ли по дороге».

---

## 2. Теоретический базис

### Инструменты и их категории

Сканер не находит уязвимости — он сопоставляет пакеты с базой CVE, поэтому важны версия пакета, наличие **fixed version** и контекст. `False positive` — не «сканер врёт», а «уязвимый код недостижим», и это надо доказать.

| Инструмент | Что проверяет |
|---|---|
| `trivy image` / `fs` / `config` | пакеты образа / файлы проекта и секреты / IaC и Dockerfile |
| `grype` | CVE по образу или по SBOM — альтернатива Trivy |
| `gitleaks` / `trufflehog` | секреты в дереве и истории; trufflehog проверяет, живой ли ключ |
| `dependabot` / `renovate` | обновления зависимостей через PR |
| `semgrep` / `codeql` | SAST: инъекции, небезопасные API |

Для джуна достаточно Trivy + gitleaks + Dependabot, остальное — обзор. Категории разные (SCA, secret scanning, SAST, container scanning) и друг друга не заменяют.

### SBOM

SBOM — список компонентов артефакта с версиями; форматы **CycloneDX** (безопасность, есть в Trivy и syft) и **SPDX** (лицензии). Нужен, чтобы ответить «что было в образе три месяца назад», сканировать **без** образа (`grype sbom:./sbom.json`) и стать условием политики. Скан он не заменяет: состав описан, а уязвимости появляются позже, когда обновилась база.

### Подпись и supply chain

`docker tag` — указатель, digest — содержимое. Подпись ставится на **digest**: тег можно перевесить, digest нельзя. У cosign два режима: **пара ключей** (`generate-key-pair`, приватный в секрете CI, публичный в кластере) и **keyless** — короткоживущий сертификат от Fulcio по OIDC CI, подпись в журнале Rekor. Keyless не хранит ключ, но проверять надо identity (`--certificate-identity`), иначе пройдёт подпись любого пользователя Fulcio.

**SLSA** — уровни зрелости сборки: 1 — автоматизация и provenance, 2 — изолированный сервис с подписанным provenance, 3 — невозможность подменить вход. Provenance — метаданные «кто, из какого коммита, каким билдером»; подпись без него защищает от подмены, но не от сборки из чужого коммита.

### Гейт: что именно валить

`CRITICAL` с исправлением — валить пайплайн и обновлять базу; без исправления — решение владельца с записью в `.trivyignore.yaml`; секрет в истории — валить всегда; неподписанный образ — валить деплой, а не сборку. `.trivyignore.yaml` лучше плоского: `id`, `statement` и `expired_at` делают исключение проверяемым и самоистекающим.

---

## 3. Команды и синтаксис

| Команда / директива | Что делает |
|---|---|
| `trivy image --severity HIGH,CRITICAL --exit-code 1 app:1` | сканирует и возвращает 1 при находках — гейт |
| `trivy image --format json -o report.json app:1` | отчёт для архива и разбора |
| `trivy image --format cyclonedx -o sbom.json app:1` | SBOM прямо из образа |
| `trivy fs --scanners secret,misconfig .` | секреты и misconfig в проекте |
| `trivy config ./k8s` | манифесты и Dockerfile |
| `trivy image --ignorefile .trivyignore.yaml app:1` | исключения с обоснованием и сроком |
| `syft app:1 -o cyclonedx-json > sbom.json` | SBOM через syft |
| `grype sbom:sbom.json --fail-on high` | скан по SBOM без образа |
| `gitleaks detect --source . --log-opts=--all` | секреты по всей истории, не только в HEAD |
| `gitleaks protect --staged` | проверка перед коммитом |
| `trufflehog git file://. --only-verified` | только «живые» секреты |
| `cosign generate-key-pair` | пара ключей: `cosign.pub` в кластер, `cosign.key` в секрет CI |
| `cosign sign --key cosign.key app@sha256:...` | подпись по digest, не по тегу |
| `cosign verify --key cosign.pub app@sha256:...` | проверка подписи по digest |
| `cosign verify --certificate-identity-regexp ... --certificate-oidc-issuer ...` | keyless: кто именно подписал |

---

## 4. Лабораторная работа

```bash
mkdir -p ~/lab/m11/02-scan && cd ~/lab/m11/02-scan
```

### Шаг 1. Образ с проблемами и гейт

```bash
printf 'FROM python:3.8-slim\nRUN pip install --no-cache-dir "flask==1.0"\nCMD ["sleep","infinity"]\n' > Dockerfile
docker build -t app:vuln .

TRIVY="docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.55"
$TRIVY image --severity HIGH,CRITICAL --quiet app:vuln | head -20
$TRIVY image --severity CRITICAL --exit-code 1 app:vuln; echo "код: $?"
$TRIVY image --severity CRITICAL --ignore-unfixed --exit-code 1 app:vuln; echo "код: $?"
$TRIVY config . --severity HIGH; echo "код: $?"
```

**Проверка:** отчёт показывает пакеты ОС и `flask` с зависимостями; первый код — `1`, второй — `0`, если все `CRITICAL` без исправления. `trivy config` отдельно ругается на Dockerfile: root, отсутствие `USER`.

### Шаг 2. Секреты: дерево и история

```bash
git init -q . && printf '.env\n' > .gitignore
echo "AWS_SECRET_ACCESS_KEY=fakeAKIAIOSFODNN7EXAMPLE" > .env && git add -f .env && git commit -qm leak
rm .env && git commit -qam "remove env"

gitleaks detect --source . --no-banner; echo "код: $?"
gitleaks detect --source . --log-opts=--all --no-banner; echo "код: $?"
```

**Проверка:** второй запуск находит секрет в истории, первый может не найти вовсе — поэтому `--log-opts=--all` в CI обязателен.

### Шаг 3. SBOM и скан без образа

```bash
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  anchore/syft:latest app:vuln -o cyclonedx-json=sbom.json
jq '{компонентов: (.components|length), первые: [.components[0:8][].name]}' sbom.json
docker run --rm -v "$PWD:/w" anchore/grype:latest sbom:/w/sbom.json --fail-on high; echo "код: $?"
```

**Проверка:** SBOM содержит десятки компонентов, grype находит уязвимости, хотя образа в команде нет. Это и есть ответ на вопрос «зачем SBOM».

### Шаг 4. Подпись по digest и подмена тега

```bash
cosign generate-key-pair
DIGEST=$(docker inspect -f '{{index .RepoDigests 0}}' app:vuln | cut -d@ -f2)
cosign sign --key cosign.key --yes "app:vuln@$DIGEST"
cosign verify --key cosign.pub "app:vuln@$DIGEST"
```

**Проверка:** `Verified OK`. Подмените содержимое под тем же тегом:

```bash
printf 'FROM busybox:1.36\nCMD ["sleep","infinity"]\n' | docker build -t app:vuln -
cosign verify --key cosign.pub app:vuln; echo "код: $?"
```

**Проверка:** проверка провалилась: подпись относилась к digest старого образа. Значит, подписывать и проверять нужно только digest.

### Шаг 5. Встроить в пайплайн

```yaml
# .github/workflows/ci.yml — фрагмент
      - name: secrets
        run: gitleaks detect --source . --log-opts=--all --exit-code 1
      - name: scan
        uses: aquasecurity/trivy-action@0.28.0
        with: {image-ref: "app:${{ github.sha }}", severity: HIGH,CRITICAL, exit-code: "1"}
      - name: sbom
        run: syft app:${{ github.sha }} -o cyclonedx-json > sbom.json
      - uses: actions/upload-artifact@v4
        with: {name: sbom, path: sbom.json}
```

**Проверка:** пайплайн падает на секрете в истории и на `CRITICAL` с исправлением, а артефакт `sbom` доступен для скачивания.

---

## 5. Частые ошибки новичков

1. **Сканировать `:latest` или локальный тег.** В проде может быть другой digest; сканируйте тот, что деплоите.
2. **Скан без `--exit-code`.** Отчёт есть, гейта нет; так и живут CVE в проде.
3. **`--ignore-unfixed` по умолчанию.** Прячет реальные находки; это решение, а не настройка.
4. **Игнор-файл без срока и обоснования.** Через год никто не помнит, откуда исключение.
5. **gitleaks только по рабочему дереву.** Секрет в истории остаётся, скан зелёный.
6. **SBOM сгенерировали и не сохранили.** Без артефакта он бесполезен через месяц.
7. **Подписали тег, проверяете тег.** Тег перевешивается; подпись должна быть на digest.
8. **Keyless-проверка без identity.** Без `--certificate-identity` принимается подпись любого аккаунта Fulcio.
9. **Dependabot без гейта.** Обновление без тестов и скана — новый риск, а не исправление.

---

## 6. Сломай и почини

### Поломка 1: Trivy CRITICAL блокирует пайплайн, исправления нет

**Симптом:** шаг `scan` падает на `CRITICAL` в системном пакете, новой версии нет, обновление базового образа не помогает.

```bash
$TRIVY image --severity CRITICAL --format json app:vuln \
  | jq -r '.[].Vulnerabilities[]? | "\(.VulnerabilityID) \(.PkgName) fixed=\(.FixedVersion)"'
```

**Разбор:** находка настоящая, закрыть нечем — `FixedVersion` пуст. Пайплайн должен остаться гейтом, а не «помигать и пропустить».

**Лечение:** осознанное исключение с владельцем, сроком и задачей вместо `--ignore-unfixed` на весь пайплайн.

```yaml
# .trivyignore.yaml
vulnerabilities:
  - id: CVE-2024-0000
    statement: "уязвимый код в неиспользуемом модуле, тикет SEC-142"
    expired_at: 2026-03-01
```

**Проверка:** код `0` до `expired_at` и снова `1` после. В журнале — кто решил, почему, когда пересмотреть.

### Поломка 2: cosign verify не находит подпись

**Симптом:** `Error: no signatures found`, хотя образ подписан; после пересборки подпись «исчезла».

```bash
printf 'FROM busybox:1.36\nCMD ["sleep","infinity"]\n' | docker build -t app:vuln -
cosign verify --key cosign.pub app:vuln; echo "код: $?"
docker inspect -f '{{index .RepoDigests 0}}' app:vuln
```

**Разбор:** подпись привязана к digest, а пересборка дала новый. Вторая причина — подпись ставилась keyless, а проверка идёт с ключом.

**Лечение:** подписывать каждую сборку по digest и проверять по digest, взяв его из registry или артефакта CI:

```bash
DIGEST=$(docker inspect -f '{{index .RepoDigests 0}}' app:vuln | cut -d@ -f2)
cosign sign --key cosign.key --yes "app:vuln@$DIGEST"
cosign verify --key cosign.pub "app:vuln@$DIGEST"
```

Для keyless проверка иная: `--certificate-identity-regexp` и `--certificate-oidc-issuer`. **Проверка:** `Verified OK` и в выводе — digest, который задеплоен.

---

## 7. Контрольные вопросы

<details><summary>1. Чем скан отличается от гейта?</summary>

Скан печатает отчёт, гейт возвращает ненулевой код и останавливает пайплайн: `--severity` + `--exit-code 1`.
</details>

<details><summary>2. Что такое CVE и fixed version?</summary>

CVE — идентификатор уязвимости. Fixed version — версия, где она закрыта; если её нет, решение принимает человек.
</details>

<details><summary>3. Зачем SBOM, если есть сканер?</summary>

SBOM описывает состав и живёт дольше образа: по нему можно сканировать без registry и отвечать «что было внутри» спустя месяцы.
</details>

<details><summary>4. CycloneDX или SPDX?</summary>

Оба описывают компоненты. CycloneDX удобнее для безопасности (Trivy, syft, grype), SPDX чаще берут для лицензий.
</details>

<details><summary>5. Почему подпись на digest, а не на тег?</summary>

Тег — изменяемый указатель, его можно перевесить. Digest — хеш содержимого; подпись на нём подтверждает именно те байты.
</details>

<details><summary>6. Чем keyless отличается от пары ключей?</summary>

Keyless не хранит ключ: cosign получает короткоживущий сертификат от Fulcio по OIDC CI и пишет подпись в Rekor. Проверять нужно identity и issuer.
</details>

<details><summary>7. Что такое provenance и зачем SLSA?</summary>

Provenance — метаданные о сборке: кто, из какого коммита, каким билдером. SLSA — уровни гарантий, что их нельзя подделать.
</details>

<details><summary>8. Как обращаться с находкой без исправления?</summary>

Проверить достижимость, зафиксировать исключение с обоснованием, владельцем и `expired_at`, завести задачу.
</details>

<details><summary>9. Почему gitleaks с `--log-opts=--all`?</summary>

По умолчанию проверяется рабочее дерево, а секрет обычно уже в истории. `--all` прогоняет все коммиты.
</details>

<details><summary>10. Что проверять в admission, если образ подписан?</summary>

Подпись по digest, identity подписавшего и что digest прошёл скан и попал в SBOM. Иначе подписанным окажется любой образ.
</details>

---

## 8. Критерий готовности

- [ ] Объясняю разницу между сканом и гейтом и показываю код возврата `1`.
- [ ] Собрал образ с известными CVE и получил отчёт по ОС и зависимостям.
- [ ] Сравнил скан с `--ignore-unfixed` и без, объяснил разницу.
- [ ] Нашёл секрет в истории Git через `gitleaks --log-opts=--all`.
- [ ] Сгенерировал SBOM через syft и просканировал его grype без образа.
- [ ] Подписал образ по digest, проверил подпись и показал провал после пересборки.
- [ ] Настроил `.trivyignore.yaml` с `statement` и `expired_at`.
- [ ] Встроил gitleaks и Trivy в CI с `exit-code: 1`, SBOM сохранён артефактом.

**Дальше:** [11.3. Политики в кластере: Kyverno](03-policy-kyverno.md) — там подпись из этого урока станет условием допуска пода.
