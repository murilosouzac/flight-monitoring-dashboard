# Flight Monitoring Dashboard

<p align="center">
  <img src="https://github.com/user-attachments/assets/b470b664-d404-4e6d-99a4-3eb3b67978e9" alt="Flight Monitoring Dashboard">
</p>

<p align="center">
  Automated ETL pipeline and dashboard for Brazilian flight data (scheduled flights refreshed 4× per day, plus monthly actuals), built with Python, GitHub Actions, and Supabase.
</p>

<p align="center">

![Status](https://img.shields.io/badge/status-active-brightgreen)
![CI](https://img.shields.io/badge/tests-pytest-blue)

</p>

<p align="center">
  <img width="1891" height="677" alt="Interactive route map" src="https://github.com/user-attachments/assets/7d7d103c-9f0d-4278-b678-659c4ac1f580" />
</p>

<p align="center"><i>Interactive route map</i></p>

<p align="center">

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=for-the-badge&logo=html5&logoColor=white)
![CSS3](https://img.shields.io/badge/CSS3-1572B6?style=for-the-badge&logo=css3&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)
![GitHub Pages](https://img.shields.io/badge/GitHub_Pages-Live-222222?style=for-the-badge&logo=github&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white)

</p>

<p align="center">
  <b>Click the buttons below to open the project:</b>
</p>

<p align="center">

<a href="https://murilosouzac.github.io/flight-monitoring-dashboard/">
<img src="https://img.shields.io/badge/GitHub%20Pages-Live-blue?style=for-the-badge">
</a>

<a href="https://sirosdashboard.vercel.app/">
<img src="https://img.shields.io/badge/Vercel-Live-black?style=for-the-badge">
</a>

<a href="https://github.com/murilosouzac/flight-monitoring-dashboard">
<img src="https://img.shields.io/badge/GitHub-Repository-black?style=for-the-badge">
</a>

</p>

---

# Table of Contents

- [About](#about)
- [Screenshots](#screenshots)
- [Features](#features)
- [Technology Stack](#technology-stack)
- [Architecture](#architecture)
- [Workflows](#workflows)
- [Challenges & Solutions](#challenges--solutions)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Deployment](#deployment)
- [Known Limitations](#known-limitations)
- [Roadmap](#roadmap)
- [License](#license)

---

# About

Flight Monitoring Dashboard automatically collects, processes, stores, and visualizes flight data from Brazil's SIROS/ANAC public API.

The project implements a full ETL pipeline orchestrated by two scheduled GitHub Actions workflows: one for the day's *scheduled* flights from the SIROS API (refreshed four times a day), and another for monthly historical imports from ANAC's VRA (Voo Regular Ativo) dataset, which carries the *actual* times and delays. Python handles extraction and transformation; Supabase (PostgreSQL) serves as the persistence layer. The result is a responsive dashboard that stays continuously synchronized with the latest available flight data — no manual updates required.

This project was built to explore how far a serverless, zero-cost stack (GitHub Actions + Supabase free tier) can go in delivering a production-like automated data pipeline.

---

# Screenshots

## Dashboard

![Dashboard](https://github.com/user-attachments/assets/b470b664-d404-4e6d-99a4-3eb3b67978e9)

## Flight Statistics

![Flight Statistics](https://github.com/user-attachments/assets/0e5fc7f4-c5b1-403e-8eba-61ccb7bef068)

## Flight History

![Flight History](https://github.com/user-attachments/assets/d76344e1-79fd-40e5-84bb-cf6b6e6e0638)

## Pipeline

![Pipeline](https://github.com/user-attachments/assets/a6ca3f35-0802-4dcd-9e79-ccda0dbdee92)

---

# Features

- Automated ETL pipeline with scheduled execution (4× per day)
- API failures fail the workflow (`erro_api`) instead of passing silently; each run is logged when it starts and when it ends
- Retry with backoff on HTTP calls; pure parsing logic covered by pytest; lint + tests in CI
- Retention policy for `voos`, so the free-tier database does not grow without bound
- Schedule-change tracking: a database trigger records every change of departure/arrival time between runs (`voos_mudancas`)
- On-time performance computed in SQL (`historico_stats`): % within 15 min, median and p90, for departures and arrivals separately
- Server-side pagination (the dashboard no longer truncates large airports at 1000 rows)
- Row Level Security: the public key in the browser is read-only
- Keepalive workflow so GitHub does not disable the schedules after 60 days of repository inactivity
- Monthly historical data import from ANAC VRA dataset
- SIROS/ANAC REST API integration
- Supabase PostgreSQL as the data layer with idempotent upserts
- In-flight deduplication before each batch insert
- Execution logging with status tracking (`concluido`, `erro_parcial`, `erro_critico`, `erro_api`, `sem_dados`, `em_andamento`)
- Writes are checked with `count=exact` (100 rows per request), so a batch truncated by the PostgREST `max_rows` ceiling fails loudly instead of passing as success
- Workflow concurrency control to prevent duplicate pipeline runs
- Responsive dashboard with airport and airline filtering
- Flight history tracking with delay calculations
- Continuous data synchronization — no manual intervention
- Interactive bar charts for airport movement (arrivals vs departures)
- Interactive route map with Leaflet — lines weighted by flight volume
- Dual deployment (GitHub Pages + Vercel)

---

# Technology Stack

| Layer | Technology |
| ------ | ---------- |
| ETL Scripts | Python 3.12 |
| Automation | GitHub Actions (2 scheduled workflows) |
| Database | Supabase (PostgreSQL) |
| Frontend | HTML5, CSS3, JavaScript (Chart.js and Leaflet pinned, with SRI) |
| Data Sources | SIROS API (real-time), ANAC VRA (historical) |
| Deployment | GitHub Pages, Vercel |
| Version Control | Git & GitHub |

---

# Architecture

```text
┌─────────────────────────────────────────────────┐
│              GitHub Actions                     │
│                                                 │
│  ┌─────────────────┐   ┌─────────────────────┐  │
│  │ update-flights  │   │ importar-historico  │  │
│  │  4× per day     │   │  monthly (day 3)    │  │
│  └────────┬────────┘   └──────────┬──────────┘  │
│           │                       │             │
└───────────┼───────────────────────┼─────────────┘
            │                       │
            ▼                       ▼
      SIROS API              ANAC VRA CSV
   (real-time data)       (historical data)
            │                       │
            └──────────┬────────────┘
                       │
                   Python ETL
               (extract, transform,
                deduplicate, upsert)
                       │
                       ▼
              Supabase PostgreSQL
             (voos + historico_vra
               + execucoes log)
                       │
                       ▼
               Web Dashboard
           (GitHub Pages / Vercel)
```

Two independent workflows feed a shared Supabase database. The real-time pipeline runs four times a day and inserts the current day's flights from the SIROS API. The historical pipeline runs on the 3rd of each month and imports the previous month's VRA file from ANAC, including delay calculations for each flight.

---

# Workflows

| Workflow | Schedule | Script | Source | Table |
|---|---|---|---|---|
| `update-flights.yml` | 4× per day (06h, 09h, 12h, 18h BRT) | `fetch_flights.py` | SIROS API | `voos` |
| `importar-historico.yml` | Monthly — day 3 (06h BRT) | `fetch_historico_anac.py` | ANAC VRA CSV | `historico_vra` |

Both workflows support `workflow_dispatch` for manual execution. The historical workflow accepts an optional `ano_mes` input (format: `YYYY-MM`) to import a specific month on demand.

---

# Challenges & Solutions

**Challenge 1 — Free tiers go quiet after inactivity.**

Two different things can stop the pipeline: Supabase pauses a free project after a week without activity, and GitHub disables scheduled workflows after 60 days without repository activity. The 4×-per-day pipeline keeps the database active; `keepalive.yml` re-enables the scheduled workflows twice a month so GitHub's rule does not silently stop the pipeline.

**Challenge 2 — ANAC VRA files use inconsistent encoding and column naming.**

The CSV files from ANAC mix UTF-8 and latin-1 encodings across months, and column names contain special characters that vary depending on the encoding pass (`"situação voo"` vs `"situaÃ§Ã£o voo"`). The pipeline handles this by attempting UTF-8 first and falling back to latin-1, stripping BOM characters, and resolving column names through a multi-alias mapping table rather than relying on exact string matches.

**Challenge 3 — The SIROS API can return duplicate records for the same flight.**

Handled with two layers of protection: in-memory deduplication before the batch is sent (keyed on the same composite fields as the database constraint), and idempotent upsert on conflict — so even if a duplicate slips through, the database remains consistent.

---

# Project Structure

```text
flight-monitoring-dashboard/
│
├── .github/
│   └── workflows/
│       ├── update-flights.yml       # SIROS pipeline (4× per day)
│       ├── importar-historico.yml   # historical import (monthly)
│       ├── keepalive.yml            # keeps scheduled workflows enabled
│       └── ci.yml                   # ruff + pytest
│
├── data/
│   └── airports.json                # airport reference data (source of truth for the dashboard and the pipeline)
│
├── scripts/
│   ├── common.py                    # config, HTTP session with retry, execution log, batch upsert
│   ├── parsers.py                   # pure normalization functions (unit-tested)
│   ├── fetch_flights.py             # SIROS API → Supabase (voos)
│   └── fetch_historico_anac.py      # ANAC VRA CSV → Supabase (historico_vra)
│
├── sql/
│   └── 001_melhorias.sql            # columns, indexes, RLS, trigger, historico_stats()
│
├── tests/                           # pytest (parsers + pipeline flow with a fake Supabase)
├── index.html
├── requirements.txt / requirements-dev.txt
└── README.md
```

---

# Getting Started

## Applying the migration

`sql/001_melhorias.sql` is idempotent and must be run **before** the updated scripts:

1. Open the SQL Editor in Supabase and run the whole file.
2. It adds the new columns, the VRA unique key (including the scheduled departure time), the indexes, the `voos_mudancas` trigger, `historico_stats()`, and the RLS/grants (public key reads only; writes need the service role).
3. It also strips the leading zeros from `nr_voo` in rows imported before this change, so re-importing a month updates those rows instead of colliding with them.
4. Rows imported before this change have no `partida_prevista`, so the old months are not comparable: empty `historico_vra` (there is a commented `truncate` in the file) and re-import month by month with the *Importar Histórico ANAC/VRA* workflow.
5. If a workflow fails with `ON CONFLICT DO UPDATE command cannot affect row a second time`, the table still has rows with the old flight-number format: re-run the migration.

## Prerequisites

- Python 3.12 or later
- Supabase project (run `sql/001_melhorias.sql` once in the SQL Editor **before** the first run of the updated scripts)
- GitHub account

## Installation

```bash
git clone https://github.com/murilosouzac/flight-monitoring-dashboard.git
cd flight-monitoring-dashboard
pip install -r requirements-dev.txt
pytest -q && ruff check .
```

## Configuration

The pipeline is configured via GitHub Secrets and Variables:

| Name | Type | Description |
|---|---|---|
| `SUPABASE_URL` | Secret | Your Supabase project URL |
| `SUPABASE_SERVICE_KEY` | Secret | Supabase service role key |
| `AIRPORTS` | Variable (optional) | Comma-separated ICAO codes (e.g. `SBCA,SBGR,SBCT`). Empty = every airport in `data/airports.json` |
| `RETENCAO_DIAS` | Variable (optional) | Days of flights kept in `voos` (default `60`; `0` disables cleanup) |
| `VRA_MESES_RETENCAO` | Variable (optional) | Months of history kept in `historico_vra` (empty/`0` keeps everything) |

To run a script locally, export the variables and run:

```bash
export SUPABASE_URL=...
export SUPABASE_SERVICE_KEY=...
export AIRPORTS=SBCA,SBGR

python scripts/fetch_flights.py
python scripts/fetch_historico_anac.py  # optional: ANO_MES=2026-05
```

---

# Deployment

Live on both:

- [GitHub Pages](https://murilosouzac.github.io/flight-monitoring-dashboard/)
- [Vercel](https://sirosdashboard.vercel.app/)

The ETL pipelines run automatically via scheduled GitHub Actions workflows, keeping the dashboard synchronized with the latest available flight data.

---

# Known Limitations

- Supabase's free tier automatically pauses the database after a period of inactivity. The pipeline keeps it active in normal operation; if it is ever paused, the live demo needs a few seconds to resume or a manual reactivation in the Supabase dashboard.
- `voos` holds *scheduled* times from SIROS; actual times and delays only arrive with the monthly VRA import, so the dashboard is not a live flight tracker.
- Storage (rough estimate, not measured): VRA for all 40 airports is on the order of tens of MB per month. With the 500 MB free tier, set `VRA_MESES_RETENCAO` or restrict `AIRPORTS` if the database approaches the limit.
- The first run after upgrading deletes `voos` rows older than `RETENCAO_DIAS` (default 60); set it to `0` to keep everything.
- ANAC VRA files for the current month are only published after the month closes, so the historical pipeline always targets the previous month.
- A single PostgREST response carries at most 1000 values by default (`max_rows`); the scripts keep each write under that limit and abort the batch when the database reports fewer rows than were sent.
- Deleting a large slice in one request can also be cut by `max_rows`, so `VRA_MESES_RETENCAO` deletes one month per request.

---

# Roadmap

- [x] SIROS/ANAC API integration
- [x] Automated ETL pipeline
- [x] Monthly historical data import (VRA)
- [x] GitHub Actions workflows with concurrency control
- [x] Idempotent upserts with deduplication
- [x] Execution logging with status tracking
- [x] Supabase integration
- [x] Responsive dashboard
- [x] GitHub Pages deployment
- [x] Vercel deployment
- [x] Interactive charts
- [x] Airport on-time statistics (SQL, departures and arrivals separately)
- [x] Unit tests and CI
- [x] Schedule-change tracking (database trigger)
- [ ] UI for schedule changes (`voos_mudancas`) and per-airline / per-route punctuality
- [ ] Advanced search
- [ ] User authentication

---

# License

MIT License — free to use, modify, and distribute.
