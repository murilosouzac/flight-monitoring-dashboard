# Flight Monitoring Dashboard

<p align="center">
  <img src="https://github.com/user-attachments/assets/b470b664-d404-4e6d-99a4-3eb3b67978e9" alt="Flight Monitoring Dashboard">
</p>

<p align="center">
  Automated ETL pipeline and real-time dashboard for flight data, built with Python, GitHub Actions, and Supabase.
</p>

<p align="center">

![Status](https://img.shields.io/badge/status-completed-brightgreen)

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
![GitHub Pages](https://img.shields.io/badge/GitHub%20Pages-121013?style=for-the-badge&logo=github&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white)

</p>

<p align="center">
  <b>Click the buttons below to open the project:</b>
</p>

<p align="center">

<a href="https://sn-2026-murilosc.github.io/1-A-A-2Tri-MuriloSouzaC/">
<img src="https://img.shields.io/badge/GitHub%20Pages-Live-blue?style=for-the-badge">
</a>

<a href="https://sirosdashboard.vercel.app/">
<img src="https://img.shields.io/badge/Vercel-Live-black?style=for-the-badge">
</a>

<a href="https://github.com/murilotecoteco/flight-monitoring-dashboard">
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

The project implements a full ETL pipeline orchestrated by two scheduled GitHub Actions workflows: one for real-time daily data from the SIROS API, and another for monthly historical imports from ANAC's VRA (Voo Regular Ativo) dataset. Python handles extraction and transformation; Supabase (PostgreSQL) serves as the persistence layer. The result is a responsive dashboard that stays continuously synchronized with the latest available flight data — no manual updates required.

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
- Monthly historical data import from ANAC VRA dataset
- SIROS/ANAC REST API integration
- Supabase PostgreSQL as the data layer with idempotent upserts
- In-flight deduplication before each batch insert
- Execution logging with status tracking (`concluido`, `erro_parcial`, `erro_critico`)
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
| Frontend | HTML5, CSS3, JavaScript |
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

**Challenge 1 — Supabase free tier pauses after inactivity.**

The real-time pipeline runs 4× per day, which keeps the database active during normal operation. The limitation is documented transparently (see [Known Limitations](#known-limitations)), with two production-ready mitigations outlined: upgrading to a paid tier, or adding a keep-alive ping to the existing workflow.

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
│       ├── update-flights.yml       # real-time pipeline (4× per day)
│       └── importar-historico.yml   # historical import (monthly)
│
├── data/
│   └── airports.json                # airport reference data
│
├── scripts/
│   ├── fetch_flights.py             # SIROS API → Supabase (voos)
│   └── fetch_historico_anac.py      # ANAC VRA CSV → Supabase (historico_vra)
│
├── index.html
├── requirements.txt
└── README.md
```

---

# Getting Started

## Prerequisites

- Python 3.12 or later
- Supabase project
- GitHub account

## Installation

```bash
git clone https://github.com/murilotecoteco/flight-monitoring-dashboard.git
cd flight-monitoring-dashboard
pip install -r requirements.txt
```

## Configuration

The pipeline is configured via GitHub Secrets and Variables:

| Name | Type | Description |
|---|---|---|
| `SUPABASE_URL` | Secret | Your Supabase project URL |
| `SUPABASE_SERVICE_KEY` | Secret | Supabase service role key |
| `AIRPORTS` | Variable | Comma-separated ICAO codes (e.g. `SBCA,SBGR,SBCT`) |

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

- GitHub Pages
- Vercel

The ETL pipelines run automatically via scheduled GitHub Actions workflows, keeping the dashboard synchronized with the latest available flight data.

---

# Known Limitations

- Supabase's free tier automatically pauses the database after a period of inactivity. If the live demo appears unresponsive, the database may need a few seconds to resume, or manual reactivation via the Supabase dashboard. In production, this would be mitigated by upgrading to a paid tier or adding a scheduled keep-alive ping to the existing GitHub Actions workflow.
- ANAC VRA files for the current month are only published after the month closes, so the historical pipeline always targets the previous month.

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
- [ ] Airport statistics
- [ ] Advanced search
- [ ] User authentication

---

# License

MIT License — free to use, modify, and distribute.
