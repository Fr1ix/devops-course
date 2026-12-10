# Карта курса

Сгенерировано `tools/gen_contents.py`. Не редактируйте вручную.

| Модуль | Уроков | Часов | Вопросов | Кейсов | Проект | Гейт |
|---|---|---|---|---|---|---|
| [00-intro](00-intro/README.md) | 5 | 5 | 30 | 12 | — | да |
| [01-linux](01-linux/README.md) | 10 | 70 | 40 | 13 | да | да |
| [02-network](02-network/README.md) | 10 | 45 | 40 | 12 | да | да |
| [03-git](03-git/README.md) | 8 | 28 | 40 | 12 | да | да |
| [04-bash-python](04-bash-python/README.md) | 9 | 55 | 40 | 12 | да | да |
| [05-docker](05-docker/README.md) | 10 | 55 | 40 | 12 | да | да |
| [06-cicd](06-cicd/README.md) | 9 | 70 | 40 | 12 | да | да |
| [07-cloud](07-cloud/README.md) | 8 | 60 | 40 | 12 | да | да |
| [08-iac](08-iac/README.md) | 8 | 55 | 40 | 12 | да | да |
| [09-kubernetes](09-kubernetes/README.md) | 14 | 84 | 40 | 12 | да | да |
| [10-observability](10-observability/README.md) | 9 | 55 | 40 | 12 | да | да |
| [11-devsecops](11-devsecops/README.md) | 8 | 45 | 40 | 12 | да | да |
| [12-gitops-sre](12-gitops-sre/README.md) | 9 | 45 | 40 | 12 | да | да |

## Уроки по модулям

### 00-intro

- [00.1. Кто такой DevOps: роли, рынок, что спрашивают](00-intro/01-roles-and-market.md) — 1 ч
- [00.2. Гипервизор и установка Ubuntu Server 24.04](00-intro/02-vm-setup.md) — None ч
- [00.3. Сеть VM, проброс портов и SSH по ключам](00-intro/03-network-and-ssh.md) — None ч
- [00.4. Инструменты и привычки: терминал, tmux, vim, конспект](00-intro/04-tools-and-habits.md) — 2 ч
- [00.5. Репозиторий курса, диагностический тест и гейт М0](00-intro/05-repo-and-gate.md) — 2 ч

### 01-linux

- [1.1. Файловая система, FHS, поиск, архивы](01-linux/01-filesystem.md) — 8 ч
- [1.2. Права, пользователи, sudo, SUID/sticky](01-linux/02-permissions.md) — 7 ч
- [1.3. Процессы, сигналы и job control](01-linux/03-processes.md) — 6 ч
- [1.4. Потоки ввода-вывода и обработка текста](01-linux/04-streams-and-text.md) — 8 ч
- [1.5. Пакеты, systemd и журналы](01-linux/05-systemd.md) — 8 ч
- [1.6. Диски, inodes, монтирование, LVM](01-linux/06-storage.md) — 7 ч
- [1.7. Загрузка, ядро, память, cgroups](01-linux/07-boot-memory.md) — 6 ч
- [1.8. Сеть в Linux: интерфейсы, порты, DNS, nftables](01-linux/08-linux-network.md) — 7 ч
- [1.9. Диагностика: системный подход вместо гадания](01-linux/09-diagnostics.md) — 8 ч
- [1.10. Ubuntu-специфика: netplan, ufw, man, vim](01-linux/10-ubuntu-specifics.md) — 5 ч

### 02-network

- [2.1. Модели OSI и TCP/IP, инкапсуляция](02-network/01-osi-tcpip.md) — 4 ч
- [2.2. IP-адресация и маршрутизация](02-network/02-ip-routing.md) — 5 ч
- [2.3. TCP и UDP](02-network/03-tcp-udp.md) — 5 ч
- [2.4. DNS](02-network/04-dns.md) — 5 ч
- [2.5. HTTP/1.1, HTTP/2, HTTP/3](02-network/05-http.md) — 5 ч
- [2.6. TLS и сертификаты](02-network/06-tls.md) — 5 ч
- [2.7. Nginx как reverse proxy](02-network/07-nginx.md) — 5 ч
- [2.8. Балансировка нагрузки: L4 и L7](02-network/08-balancing.md) — 4 ч
- [2.9. Диагностика сети: тайминги, tcpdump, MTU](02-network/09-network-diagnostics.md) — 4 ч
- [2.10. Firewall, NAT и security groups](02-network/10-firewall-nat.md) — 3 ч

### 03-git

- [3.1. Модель данных Git и три зоны](03-git/01-git-model.md) — 4 ч
- [3.2. Базовый цикл и ветки](03-git/02-basic-cycle.md) — 4 ч
- [3.3. Слияние, конфликты и rebase](03-git/03-merge-rebase.md) — 5 ч
- [3.4. Отмена и спасение: reset, revert, restore, reflog](03-git/04-undo.md) — 4 ч
- [3.5. Cherry-pick, stash, bisect и теги](03-git/05-selective-ops.md) — 3 ч
- [3.6. PR, ревью и trunk-based development](03-git/06-pr-review.md) — 3 ч
- [3.7. Хуки, pre-commit и секреты в истории](03-git/07-hooks-secrets.md) — 3 ч
- [3.8. История как инструмент: log, blame, поиск](03-git/08-history-tools.md) — 2 ч

### 04-bash-python

- [4.1. Bash: переменные, кавычки, коды возврата](04-bash-python/01-bash-basics.md) — 6 ч
- [4.2. Bash: условия, циклы, функции, аргументы](04-bash-python/02-bash-control.md) — 6 ч
- [4.3. Bash: надёжные скрипты](04-bash-python/03-bash-robust.md) — 7 ч
- [4.4. Пайпы, find/xargs и разбор логов](04-bash-python/04-pipes-logs.md) — 6 ч
- [4.5. Python: окружение и структура проекта](04-bash-python/05-python-env.md) — 5 ч
- [4.6. Python: файлы, JSON/YAML, HTTP и API](04-bash-python/06-python-files-http.md) — 7 ч
- [4.7. Python: CLI, логирование, ошибки, ретраи](04-bash-python/07-python-cli-logging.md) — 6 ч
- [4.8. Python: subprocess и безопасность](04-bash-python/08-python-subprocess.md) — 6 ч
- [4.9. Тесты и качество: pytest, ruff, CI](04-bash-python/09-tests-quality.md) — 6 ч

### 05-docker

- [5.1. Контейнеры и виртуальные машины](05-docker/01-containers-vs-vm.md) — 5 ч
- [5.2. Образы, слои и кэш сборки](05-docker/02-images-layers.md) — 5 ч
- [5.3. Dockerfile: от «работает» до «правильно»](05-docker/03-dockerfile.md) — 7 ч
- [5.4. CMD, ENTRYPOINT, PID 1 и сигналы](05-docker/04-cmd-entrypoint-signals.md) — 5 ч
- [5.5. Данные: volumes, bind mounts и права](05-docker/05-volumes.md) — 5 ч
- [5.6. Сети: bridge, host, none и DNS](05-docker/06-networks.md) — 5 ч
- [5.7. Docker Compose: стек из четырёх сервисов](05-docker/07-compose.md) — 7 ч
- [5.8. Registry: теги, digest, GHCR](05-docker/08-registry.md) — 4 ч
- [5.9. Rootless-контейнеры и Podman](05-docker/09-rootless-podman.md) — 5 ч
- [5.10. Безопасность образа и рантайма](05-docker/10-security.md) — 7 ч

### 06-cicd

- [6.1. Принципы CI/CD](06-cicd/01-cicd-principles.md) — 6 ч
- [6.2. GitHub Actions: база](06-cicd/02-github-actions-basics.md) — 9 ч
- [6.3. GitHub Actions: продвинутое](06-cicd/03-github-actions-advanced.md) — 9 ч
- [6.4. Self-hosted runner на VM](06-cicd/04-self-hosted-runner.md) — 8 ч
- [6.5. GitLab CI](06-cicd/05-gitlab-ci.md) — 9 ч
- [6.6. Сборка, скан, push](06-cicd/06-build-scan-push.md) — 8 ч
- [6.7. Деплой и откат](06-cicd/07-deploy-rollback.md) — 9 ч
- [6.8. Стратегии выката](06-cicd/08-strategies.md) — 7 ч
- [6.9. Секреты и OIDC](06-cicd/09-secrets-oidc.md) — 5 ч

### 07-cloud

- [7.1. Модели облака, регионы, зоны и IAM](07-cloud/01-cloud-model-iam.md) — 7 ч
- [7.2. VPC, подсети, CIDR и группы безопасности](07-cloud/02-vpc-subnets.md) — 8 ч
- [7.3. VM, образы, диски и cloud-init](07-cloud/03-vm-cloudinit.md) — 8 ч
- [7.4. Managed Kubernetes](07-cloud/04-managed-k8s.md) — 8 ч
- [7.5. Managed PostgreSQL](07-cloud/05-managed-postgres.md) — 7 ч
- [7.6. Object Storage, Container Registry и секреты](07-cloud/06-storage-registry.md) — 7 ч
- [7.7. Балансировщик, домен и TLS](07-cloud/07-lb-domain-tls.md) — 7 ч
- [7.8. Стоимость, бюджет и уборка](07-cloud/08-cost-budget.md) — 8 ч

### 08-iac

- [8.1. Terraform с нуля: HCL и рабочий цикл](08-iac/01-terraform-basics.md) — 8 ч
- [8.2. State: что внутри, где хранить и как блокировать](08-iac/02-state-backend.md) — 7 ч
- [8.3. Модули: структура, входы, выходы и версии](08-iac/03-modules.md) — 6 ч
- [8.4. `count`, `for_each`, `lifecycle` и `moved`](08-iac/04-count-foreach-lifecycle.md) — 6 ч
- [8.5. Импорт, дрейф и `state rm/mv`](08-iac/05-import-drift.md) — 6 ч
- [8.6. `plan` в PR и `apply` после мёржа](08-iac/06-plan-in-ci.md) — 7 ч
- [8.7. Ansible: agentless, inventory и playbook](08-iac/07-ansible-basics.md) — 8 ч
- [8.8. Роли, шаблоны, handlers и Vault](08-iac/08-ansible-roles-vault.md) — 7 ч

### 09-kubernetes

- [9.1. Архитектура кластера: control plane, worker и reconciliation](09-kubernetes/01-architecture.md) — 6 ч
- [9.2. Pod и рабочие нагрузки: от ReplicaSet до CronJob](09-kubernetes/02-pods-workloads.md) — 6 ч
- [9.3. Service, Endpoints и CoreDNS](09-kubernetes/03-services-dns.md) — 6 ч
- [9.4. Ingress и Gateway API](09-kubernetes/04-ingress-gateway.md) — 5 ч
- [9.5. ConfigMap и Secret](09-kubernetes/05-config-secrets.md) — 5 ч
- [9.6. Probes, requests/limits и graceful shutdown](09-kubernetes/06-probes-resources.md) — 6 ч
- [9.7. Планирование, HPA и PDB](09-kubernetes/07-scheduling-hpa-pdb.md) — 7 ч
- [9.8. Хранилище: PV, PVC и StorageClass](09-kubernetes/08-storage.md) — 6 ч
- [9.9. RBAC, NetworkPolicy и Pod Security](09-kubernetes/09-rbac-networkpolicy.md) — 6 ч
- [9.10. Helm: чарт, values и релизы](09-kubernetes/10-helm.md) — 7 ч
- [9.11. Отладка: 12 сценариев](09-kubernetes/11-debugging.md) — 8 ч
- [9.12. Жизненный цикл кластера](09-kubernetes/12-cluster-lifecycle.md) — 6 ч
- [9.13. Сеть кластера: CNI и eBPF](09-kubernetes/13-cni-cilium.md) — 5 ч
- [9.14. Локальный кластер: kind и k3s в VM](09-kubernetes/14-local-cluster-kind-k3s.md) — 5 ч

### 10-observability

- [10.1. Три столпа: метрики, логи, трейсы](10-observability/01-three-pillars.md) — 6 ч
- [10.2. Prometheus: pull-модель, scrape и exporters](10-observability/02-prometheus.md) — 7 ч
- [10.3. PromQL: запросы, которые отвечают на вопросы](10-observability/03-promql.md) — 7 ч
- [10.4. Alertmanager: чтобы алерт не был шумом](10-observability/04-alertmanager.md) — 6 ч
- [10.5. Grafana: дашборд как код](10-observability/05-grafana.md) — 5 ч
- [10.6. Логи: Loki, Alloy и LogQL](10-observability/06-logs-loki.md) — 6 ч
- [10.7. Трейсы: OpenTelemetry, Collector и Tempo](10-observability/07-tracing-otel.md) — 7 ч
- [10.8. SLO и error budget: сколько минут можно ломаться](10-observability/08-slo-burnrate.md) — 6 ч
- [10.9. Стоимость наблюдаемости: кардинальность и ретенция](10-observability/09-cost-cardinality.md) — 5 ч

### 11-devsecops

- [11.1. Секреты: Vault, External Secrets и SOPS](11-devsecops/01-secrets-vault.md) — 7 ч
- [11.2. Сканирование, SBOM и подпись образов](11-devsecops/02-scanning-sbom.md) — 7 ч
- [11.3. Политики в кластере: Kyverno](11-devsecops/03-policy-kyverno.md) — 5 ч
- [11.4. Безопасность Kubernetes](11-devsecops/04-k8s-security.md) — 5 ч
- [11.5. PostgreSQL: SQL, роли и соединения](11-devsecops/05-postgres-sql.md) — 6 ч
- [11.6. PostgreSQL: эксплуатация](11-devsecops/06-postgres-ops.md) — 5 ч
- [11.7. Бэкапы и восстановление](11-devsecops/07-backup-restore.md) — 5 ч
- [11.8. cert-manager и TLS в Kubernetes](11-devsecops/08-cert-manager.md) — 5 ч

### 12-gitops-sre

- [12.1. GitOps и Argo CD](12-gitops-sre/01-gitops-argocd.md) — 5 ч
- [12.2. ApplicationSet, Projects и секреты](12-gitops-sre/02-argocd-applicationset.md) — 5 ч
- [12.3. Progressive delivery: Argo Rollouts](12-gitops-sre/03-progressive-delivery.md) — 5 ч
- [12.4. SLI, SLO, SLA и error budget](12-gitops-sre/04-sli-slo-sla.md) — 5 ч
- [12.5. Инциденты: роли, severity и коммуникация](12-gitops-sre/05-incidents.md) — 5 ч
- [12.6. Blameless-постмортем](12-gitops-sre/06-postmortem.md) — 5 ч
- [12.7. Runbooks на каждый алерт](12-gitops-sre/07-runbooks.md) — 5 ч
- [12.8. Chaos engineering и game day](12-gitops-sre/08-chaos-game-day.md) — 5 ч
- [12.9. FinOps: где деньги в облаке](12-gitops-sre/09-finops.md) — 5 ч

