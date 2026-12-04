<div align="center">

# QC Fleet Ops

**Operations tooling for a data center of trapped-ion quantum computers:**
health checks, alerting with flapping protection, canary rollouts with automatic rollback,
backups with restore tests and a public status page with uptime and MTTR.

[![CI](https://github.com/vladimirmilivojevic-creator/qc-fleet-ops/actions/workflows/ci.yml/badge.svg)](https://github.com/vladimirmilivojevic-creator/qc-fleet-ops/actions/workflows/ci.yml)
![Coverage](https://img.shields.io/badge/coverage-99%25-brightgreen)
[![Live demo](https://img.shields.io/badge/live%20demo-online-22c55e?logo=vercel&logoColor=white)](https://qc-fleet-ops.vercel.app)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js_16-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Ansible](https://img.shields.io/badge/Ansible-EE0000?logo=ansible&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-Proxmox-7B42BC?logo=terraform&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

### [▶ Open the live demo](https://qc-fleet-ops.vercel.app)

[API docs](https://qc-fleet-ops-api.vercel.app/docs) · [Status page](https://qc-fleet-ops.vercel.app/status) · [How it works](#how-the-pieces-work)

One click logs you in as an operator. Start the simulated outage and watch the alert fire about 15 seconds later.

<img src="docs/demo.gif" alt="Simulated outage: alert fires, incident opens, Slack and Discord messages, canary rollout rolled back, restore tests, status page" width="960">

</div>

---

## Contents

- [Highlights](#highlights)
- [What it does](#what-it-does)
- [Try the demo in two minutes](#try-the-demo-in-two-minutes)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [How the pieces work](#how-the-pieces-work)
- [Infrastructure as code](#infrastructure-as-code)
- [Tests and CI](#tests-and-ci)
- [Run it locally](#run-it-locally)
- [API](#api)
- [Design decisions](#design-decisions)
- [Project structure](#project-structure)
- [Roadmap](#roadmap)

## Highlights

| 🚨 Alerting | 🐤 Canary rollouts | 💾 Backups |
| --- | --- | --- |
| Threshold rules, fire after N bad checks, flapping protection, Slack and Discord messages through an outbox. | Lab canary first, manual approval, one system per wave, automatic rollback on a failed health check. | Real archives with sha256 manifests, daily + weekly retention, a daily restore test that can fail. |
| **📈 Status page** | **🛠 Infrastructure as code** | **✅ Tested** |
| Public uptime (24 h / 7 d / 30 d) and MTTR per system, 30-day bars, incident history. | Terraform for Proxmox VE and Ansible playbooks, validated in CI with `ansible-lint --profile production`. | 67 backend tests on PostgreSQL (99 % coverage), Playwright end-to-end, Docker smoke test. |

## What it does

The fleet is simulated: four quantum computers (a lab test bench and three production systems) with one
rack each. Every rack holds a **control PC** (runs the ARTIQ master), an **FPGA controller** (the core device
with its 10 MHz reference clock), a **top-of-rack switch** and a **PDU** (power, inlet temperature, humidity).

| Area | What is implemented |
| --- | --- |
| **Inventory** | 4 systems, 16 nodes with rack unit, IP, model and software version. Exported as an **Ansible dynamic inventory**. |
| **Health checks and metrics** | Every 5 s each node gets a check (ping + SSH + systemd unit, SNMP, core device RPC) and a metrics sample. Prometheus endpoint at `/metrics`. |
| **Alert engine** | Threshold rules per node kind. An alert fires after *N* bad checks and clears after *N* good ones. **Flapping protection**: 4 state changes in 60 checks send one "flapping" message and mute the rest until it is stable. |
| **Notifications** | Slack (Block Kit) and Discord (embeds), sent through an **outbox** after the transaction commits. Without a webhook URL the exact payload is stored as a dry run, so you can inspect it. |
| **Incidents, uptime, MTTR** | A critical alert opens an incident; uptime (24 h / 7 d / 30 d) and MTTR are computed from incidents. |
| **Staged updates** | **Canary first** (the lab system), then a person approves, then one production system per wave. A failed post-update health check **rolls the node back automatically** and stops the rollout. |
| **Backups** | Real `tar.gz` archives with a sha256 manifest, scheduled like anacron, **retention** of N daily + N weekly (restic semantics). |
| **Restore tests** | Daily: archive checksum, extraction, per-file checksums and a database snapshot row count. A corrupted archive in the demo history shows how a failed test looks. |
| **Status page** | Public page with 30-day downtime bars, uptime and MTTR per system and recent incidents. |
| **IaC** | Terraform for Proxmox VE (VMs, cloud-init, HA) and Ansible playbooks (baseline, staged update with rollback, restic backup, restore test). **Validated in CI only**: no real infrastructure. |

## Try the demo in two minutes

1. Open **[qc-fleet-ops.vercel.app](https://qc-fleet-ops.vercel.app)** and click **Log in as Operator**.
2. Click **▶ Start simulated outage**. Three faults are injected: the FPGA controller of `qc-inn-02` loses its
   reference clock, its rack gets too warm, and the uplink of `qc-inn-03` starts flapping.
3. After ~15 s `qc-inn-02` turns red. **Alerts** shows the firing alerts and the Slack/Discord messages
   (open one to see the JSON payload). The flaky uplink gets marked *flapping* instead of spamming the channel.
4. **Updates**: roll out FPGA gateware `8.1.0-rc1`. It fails its health check on the canary and is rolled back;
   production is never touched. Roll out `8.0.5` instead: it waits for your approval after the canary.
5. **Backups**: run a restore test. The history contains one archive that failed its restore test.
6. **[Status page](https://qc-fleet-ops.vercel.app/status)** (no login): uptime and MTTR per system.

| Account | Email | Can |
| --- | --- | --- |
| Operator | `operator@fleet.demo` | outage, rollouts, backups, acknowledge alerts |
| Admin | `admin@fleet.demo` | everything, plus alert rules, test notification, **Reset demo** |
| Viewer | `viewer@fleet.demo` | read only |

Password for all three: `demo1234`. Faults clear by themselves after about two minutes.

> [!NOTE]
> The demo runs on free tiers (Vercel Functions and a Neon database that scales to zero). The first request after a
> quiet period can take a few seconds while the database wakes up; the login page shows "Waking up the API…" until
> it answers. The simulation does not run while nobody is looking, so the first visit skips the quiet time instead
> of replaying hours of ticks.

## Screenshots

| Fleet during the outage | System detail with sparklines |
| --- | --- |
| ![Fleet](docs/screenshots/fleet-outage.png) | ![System](docs/screenshots/system.png) |
| **Alerts and Slack/Discord messages** | **Canary rolled back** |
| ![Alerts](docs/screenshots/alerts.png) | ![Updates](docs/screenshots/updates.png) |
| **Backups, retention, restore tests** | **Public status page** |
| ![Backups](docs/screenshots/backups.png) | ![Status](docs/screenshots/status.png) |

## Architecture

```mermaid
flowchart TB
    user["Operator browser"] --> web["Next.js dashboard<br/>Vercel"]
    anyone["Anyone"] -->|"status page"| web
    web -->|"REST + JWT"| routes
    prom["Prometheus"] -->|"scrape /metrics"| routes
    ansible["Ansible"] -->|"dynamic inventory"| routes
    subgraph backend["FastAPI on Vercel Functions, fra1"]
        routes["API routes"] --> clock["Simulated clock<br/>5 s ticks"]
        clock --> checks["Health checks"] --> alerts["Alert engine"] --> incidents["Incidents"]
        clock --> rollouts["Rollout engine"]
        clock --> backups["Backup scheduler"]
        alerts --> outbox["Notification outbox"]
    end
    routes --> db[("PostgreSQL<br/>Neon, Frankfurt")]
    outbox -->|"after commit"| chat["Slack / Discord<br/>webhooks"]
```

The same stack runs on one machine with `docker compose up` (PostgreSQL, API, dashboard). Terraform describes
where it would run in a real data center: VMs on Proxmox VE next to the quantum computers.

## Tech stack

| Layer | Technology | Why |
| --- | --- | --- |
| API | Python 3.12, FastAPI, Pydantic v2, async SQLAlchemy 2.0, Alembic | Typed request/response models, async database access, migrations checked in CI |
| Database | PostgreSQL (Neon in the demo, `postgres:17` in Docker) | Row-level claims with `UPDATE ... RETURNING` for ticks and notifications |
| Dashboard | Next.js 16 (App Router), React 19, TanStack Query, Tailwind CSS 4 | Polls every 4 s, so the outage is visible without a refresh |
| Auth | JWT (PyJWT), bcrypt, three roles | Role checks as FastAPI dependencies |
| Notifications | Slack Block Kit, Discord embeds | Dry run without a webhook, so the payload is visible in the demo |
| Metrics | Prometheus text format at `/metrics` | Can be scraped by an existing Prometheus |
| IaC | Terraform (`bpg/proxmox`), Ansible (`ansible-lint` production profile) | Validated in CI only |
| CI/CD | GitHub Actions, Docker Compose, Playwright | Five jobs on every push; Vercel deploys `main` |

## How the pieces work

### A simulation without background workers

Serverless functions cannot run a loop in the background, so the clock is **advanced lazily**: every API
request first simulates all 5-second ticks that have passed since the last one (capped at 60). Ticks are claimed with
an optimistic `UPDATE sim_state SET tick = :new WHERE tick = :old`, so two requests arriving at the same time never
simulate the same tick twice. This works on PostgreSQL and SQLite and is covered by a parallel test on PostgreSQL.
If nobody visits, nothing runs, and the free database can scale to zero.

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant D as PostgreSQL
    B->>A: GET /api/fleet (every 4 s)
    A->>D: UPDATE sim_state SET tick=t+n WHERE tick=t
    alt claimed
        A->>A: n ticks: checks, alerts, rollouts, backups
        A->>D: samples, alerts, incidents, outbox rows (one transaction)
        A-->>A: after commit: deliver Slack / Discord messages
    else another request was faster
        A->>A: skip, data is already current
    end
    A->>B: fleet state
```

### Alert states and flapping

```mermaid
stateDiagram-v2
    [*] --> ok
    ok --> pending: bad check
    pending --> ok: good check
    pending --> firing: N bad checks in a row
    firing --> ok: N good checks in a row
```

On top of these states, an alert that fired and cleared 4 times within 60 checks is marked **flapping**:
one "flapping" message, then silence, then one "stable" message when it calms down.

All alert, uptime, MTTR and retention logic lives in pure functions in [`backend/app/domain.py`](backend/app/domain.py),
so it is unit-tested without a database.

### Staged rollout with automatic rollback

```mermaid
flowchart TB
    start(["Start rollout"]) --> canary["Wave 0: lab canary<br/>install, reboot, health check"]
    canary -->|"healthy"| approve{"Operator approves?"}
    canary -->|"check fails"| rb["Roll back the node<br/>stop, notify"]
    approve -->|"yes"| w1["Wave 1: qc-inn-01"] --> w2["Wave 2: qc-inn-02"] --> w3["Wave 3: qc-inn-03"] --> done(["Completed"])
    w1 & w2 & w3 -->|"check fails"| rb
    approve -->|"abort"| ab["Restore previous versions"]
```

A node in an update is in *maintenance*: its checks pause, so an update does not page anybody. The Ansible
playbook [`update-control-pcs.yml`](infra/ansible/playbooks/update-control-pcs.yml) follows the same rules on real
hosts: `serial: 1`, `max_fail_percentage: 0`, a `block`/`rescue` that switches back to the previous release.

### Backups are only proven by a restore

Each backup job builds a real archive (database snapshot as JSON, `chrony.conf`, ARTIQ `device_db.py`,
calibration files, switch running-configs) and stores its sha256 and a manifest. Retention keeps the newest
backup of each of the last *N* days and *N* weeks, the way `restic forget --keep-daily --keep-weekly` does. The daily
restore test reads the newest archive back and checks four things; a failure is a critical event with a notification.

## Infrastructure as code

These files are validated in CI (`terraform validate`, `ansible-lint` with the **production** profile,
`ansible-playbook --syntax-check`). They are not applied anywhere: this is a portfolio project without
real hardware.

| Path | What it describes |
| --- | --- |
| [`infra/terraform`](infra/terraform) | Proxmox VE with the `bpg/proxmox` provider: Fleet Ops VM (registered as an **HA resource**), backup server with a separate data disk, a VM copy of the lab control PC; cloud-init network and SSH keys. |
| [`infra/ansible/site.yml`](infra/ansible/site.yml) | Baseline role: admin users and keys, SSH hardening (validated with `sshd -t`), chrony to the GPS NTP servers, no unattended upgrades on control PCs. |
| [`playbooks/update-control-pcs.yml`](infra/ansible/playbooks/update-control-pcs.yml) | Canary on the lab, pause for approval, then one system at a time with automatic rollback. |
| [`playbooks/backup.yml`](infra/ansible/playbooks/backup.yml) | `pg_dump`, control PC configs and switch configs to restic, with the same retention as the app. |
| [`playbooks/restore-test.yml`](infra/ansible/playbooks/restore-test.yml) | `restic check`, restore into a scratch database, row counts, cleanup in `always`. |
| [`inventory/fleet_ops.py`](infra/ansible/inventory/fleet_ops.py) | Dynamic inventory: Fleet Ops is the source of truth for hosts and groups (`control_pcs`, `switches`, `production`, `lab`, ...). |

## Tests and CI

| Job | What it proves |
| --- | --- |
| **Backend** | `ruff`, `alembic upgrade` + `alembic check` (migrations match the models), 67 pytest tests on **PostgreSQL**, coverage ≥ 85 % (currently 99 %). |
| **Frontend** | ESLint, TypeScript, Prettier, production build. |
| **End-to-end** | Playwright against the real API: login and roles, outage → firing alert → Slack/Discord message → acknowledge, bad release rolled back on the canary, good release with approval, restore test. |
| **Docker** | Builds both images, starts the whole stack with `docker compose up --wait`, smoke-tests it and runs the Ansible dynamic inventory against the running API. |
| **Infra** | `terraform fmt/init/validate` and `ansible-lint` + syntax check. |

```mermaid
flowchart LR
    push(["git push"]) --> backend["Backend<br/>ruff, migrations, pytest on PostgreSQL"]
    push --> frontend["Frontend<br/>ESLint, tsc, Prettier, build"]
    push --> e2e["End-to-end<br/>Playwright + real API"]
    push --> docker["Docker<br/>compose up, smoke test, inventory"]
    push --> infra["Infra<br/>terraform validate, ansible-lint"]
    push --> vercel(["Vercel deploys main"])
```

## Run it locally

<details>
<summary><b>With Docker or without it (SQLite, no setup)</b></summary>

With Docker:

```bash
docker compose up --build
# dashboard http://localhost:3000, API docs http://localhost:8000/docs
```

Without Docker (SQLite, no setup):

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt   # Windows: .venv\Scripts\pip
.venv/bin/python -m app.prestart          # migrations + demo data
.venv/bin/uvicorn app.main:app --reload   # http://localhost:8000
.venv/bin/pytest                          # tests

cd ../frontend
npm ci && npm run dev                     # http://localhost:3000
npm run test:e2e                          # Playwright (starts the API itself)
```

Configuration is in [`backend/.env.example`](backend/.env.example). Set `SLACK_WEBHOOK_URL` or
`DISCORD_WEBHOOK_URL` to send real messages.

</details>

## API

Interactive docs: [`/docs`](https://qc-fleet-ops-api.vercel.app/docs). Main endpoints:

| Method | Path | Role |
| --- | --- | --- |
| `POST` | `/api/auth/login` | – |
| `GET` | `/api/fleet`, `/api/systems/{code}`, `/api/nodes/{id}/metrics`, `/api/events` | any |
| `POST` | `/api/simulation/outage` | operator |
| `GET` | `/api/alerts`, `/api/alert-rules`, `/api/incidents`, `/api/notifications` | any |
| `POST` | `/api/alerts/{id}/ack` | operator |
| `PATCH` | `/api/alert-rules/{id}` | admin |
| `GET` / `POST` | `/api/releases`, `/api/rollouts`, `/api/rollouts/{id}/approve`, `/api/rollouts/{id}/abort` | operator |
| `GET` / `POST` | `/api/backup-jobs`, `/api/backup-jobs/{id}/run`, `/api/backup-jobs/{id}/restore-test`, `/api/restore-tests` | operator |
| `GET` | `/api/inventory/ansible` | any |
| `GET` | `/api/status`, `/metrics`, `/health` | public |

## Design decisions

- **Request-driven clock instead of a worker.** Free hosting has no always-on process, and a keep-alive ping would
  burn the database's free compute hours. Catch-up ticks are capped, so a cold visit skips the quiet time
  and records "Simulation resumed: 3.5 h of quiet time skipped".
- **Outbox for notifications.** Messages are rows written in the same transaction as the alert. They are sent only
  after the commit and claimed with `UPDATE ... RETURNING`, so a rollback never sends a message and two requests never send the same one.
- **Deterministic simulator.** Readings come from a random generator seeded with `hostname:tick`, so a test can
  ask what happens at tick 37 and always get the same answer.
- **Restore tests over backup counts.** A green "backup succeeded" says nothing; the catalog marks every
  archive as verified or failed by an actual restore.
- **Same rules in the app and in Ansible.** Canary, approval, one host at a time, rollback on a failed check:
  the dashboard shows the process, the playbook does it on real hosts.

Problems met while building it:

- **Two requests, one tick.** Without a claim, two dashboards polling at the same moment would both simulate the
  same tick and fire every alert twice. The fix is the conditional `UPDATE ... WHERE tick = :old`; a test that sends two requests
  in parallel runs on PostgreSQL in CI (SQLite cannot reproduce it, so it is skipped there).
- **`switchs`.** The dynamic inventory first built group names as `kind + "s"`, which gave `switchs`, so
  `group_vars/switches.yml` would silently never apply. Groups now come from an explicit mapping, and a test checks it.
- **The infra job.** `ansible==15.1.0` needs Python 3.13; the first CI run of the infra job failed on Python 3.12
  before any playbook was checked. The job now pins Python 3.13.

## Project structure

```
backend/                FastAPI app, SQLAlchemy models, Alembic migrations, pytest
  app/domain.py         pure logic: alert states, flapping, uptime, MTTR, retention, waves
  app/simulator.py      deterministic readings and fault injection
  app/monitoring.py     checks, alerts, incidents
  app/rollouts.py       staged rollout engine
  app/backups.py        archives, retention, restore tests
  app/clock.py          lazy simulated clock
frontend/               Next.js 16 dashboard, Tailwind, TanStack Query, Playwright e2e
infra/terraform/        Proxmox VE definitions
infra/ansible/          baseline, update, backup and restore-test playbooks, dynamic inventory
docker-compose.yml      PostgreSQL + API + dashboard
.github/workflows/      CI
```

## Roadmap

- [x] Health checks, metrics and threshold alerts with flapping protection
- [x] Slack and Discord notifications through an outbox
- [x] Canary rollouts with approval and automatic rollback
- [x] Backups with retention and restore tests
- [x] Public status page with uptime and MTTR
- [x] Terraform (Proxmox VE) and Ansible, validated in CI
- [ ] Maintenance windows that silence alerts on a schedule
- [ ] SNMP traps from switches and PDUs as an extra input
- [ ] Prometheus Alertmanager as an optional alert sink
- [ ] Network documentation page generated from the inventory (VLANs, ports, IPs)

## License

[MIT](LICENSE) © Vladimir Milivojevic

<div align="center"><sub>Built by <b>Vladimir Milivojevic</b> · <a href="https://github.com/vladimirmilivojevic-creator">github.com/vladimirmilivojevic-creator</a></sub></div>
