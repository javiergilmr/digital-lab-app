<div align="center">

# Digital Lab

### Turning messy data into decisions you can trust.

**Data & Analytics projects by Javier Gil Moreno.** Real problems, built end to end: from the data logic to the interface, account security and production deployment.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?logo=supabase&logoColor=white)
![Render](https://img.shields.io/badge/Deployed%20on-Render-46E3B7?logo=render&logoColor=white)
![Languages](https://img.shields.io/badge/UI-English%20%7C%20Spanish-blue)

</div>

---

## Why this repository exists

Small businesses run on spreadsheets. Sales get typed, pasted and exported over months and years, and the files slowly fill up with the same problems: extra spaces, the same product written five different ways, empty or negative prices, impossible dates, totals that do not add up, duplicate rows. Before anyone can answer a simple question — *which products actually make us money?* — someone has to clean all of that by hand. It is slow, boring and easy to get wrong.

**Digital Lab** is a collection of projects that attack that gap between *raw data* and *a decision*. The goal is not a toy notebook: each project is a complete product that a non-technical person can open in a browser and get value from in minutes.

| Project | What it does | Tech |
|---|---|---|
| [**Data Cleaner & Sales Report**](data-cleaner-app/) | Upload a messy sales file (CSV or Excel) and get it cleaned, explained and turned into a sales report with profit, margins and breakdowns, downloadable as PDF | Python · FastAPI · pandas · Supabase |

---

## Data Cleaner & Sales Report

> **Upload a sales file full of errors. Get back clean data, a plain-language explanation of every change, and a report that shows what really drives your sales and profit.**

<!-- Screenshot: save the image in docs/ and uncomment the next line -->
<!-- ![Sales report](docs/report.png) -->

### The idea

Most cleaning tools silently *delete* what they do not understand. This one follows a different rule: **fix before you delete, and explain everything.**

- A negative or missing price? It is replaced with the product's usual price, and the report says so.
- A quantity of 0? It is deduced from *total cost ÷ unit cost* when the numbers allow it, and only removed when they do not.
- `"Café Molido "`, `"cafe molido"` and `"CAFÉ MOLIDO"`? Unified into the most common spelling.
- A product filed under two categories? The majority wins.

Every action ends up in a **cleaning report** ("*Category fixed according to the product: 41 rows*"), so nothing happens behind your back and you can trust what the analysis is built on.

### What you get

- **Automatic column detection.** It recognizes names in English and Spanish (`date`, `fecha`, `unit_price`, `precio_unitario`…), proposes a mapping and lets you edit it before processing.
- **Smart cleaning.** Spaces, spelling variants, formats like `19,99` / `1.500,75` / `$1,500.75`, invalid dates, negative prices, zero quantities, wrong totals, empty and duplicate rows.
- **A real sales report.** Total sold, profit and margin, top products, sales by category, store and city, monthly trend chart and automatic insights written in plain language.
- **Downloads.** The clean data as **CSV** and the report as a branded **PDF**.
- **Works without an account.** Try the whole flow as a guest, or use the built-in sample data (a year of sales from 4 stores, with errors planted on purpose).
- **Optional accounts** (email + password or Google, via Supabase) with a personal dashboard: statistics, report history with re-downloadable PDFs, password change and account deletion.
- **Available in English and Spanish.** A one-click `EN | ES` switch translates the whole interface, the generated insights and cleaning reports, and the PDF.
- **Designed to be used.** Mobile-friendly, day / night theme, drag-and-drop upload with real progress, and a clear four-step flow.

### How it works

```mermaid
flowchart LR
    A[Upload CSV / Excel] --> B[Detect and map columns]
    B --> C[Clean data<br/>fix first, delete last]
    C --> D[Analyze<br/>metrics, rankings, insights]
    D --> E[Report in the browser]
    D --> F[CSV + PDF downloads]
    C -.-> G[Cleaning report:<br/>every change explained]
```

### Under the hood

| Layer | Technology |
|---|---|
| Backend | FastAPI, uvicorn |
| Data | pandas, numpy, openpyxl |
| Reports | ReportLab (PDF), Chart.js (charts in the browser) |
| Frontend | Jinja2, plain HTML, CSS and JavaScript — no frameworks — with a day / night theme |
| Auth & database | Supabase: Auth with PKCE, Postgres with Row Level Security, Storage for the PDFs |
| i18n | A small, dependency-free translation layer (English source, Spanish translation) |
| Deployment | Render ([`render.yaml`](render.yaml)) with a CI workflow for the `branch → dev → main` flow |

A few engineering decisions worth pointing out:

- **Security by design.** Row Level Security on every table, user data read and written with the *user's own* token (never an admin key), `httponly` cookies, PKCE for OAuth and email links, and `?next=` redirects restricted to internal paths.
- **Guests are first-class, but isolated.** Their files live in memory under a random id, expire after 2 hours and never touch the database.
- **Failure-tolerant.** If Supabase is down or a script was not run, uploading, cleaning and reporting keep working; only the optional features degrade.
- **Fair usage on a free tier.** A monthly file limit enforced atomically in Postgres for accounts and in memory for guests.

### Run it locally

Requires **Python 3.11+** (tested with 3.13).

```bash
git clone https://github.com/javiergilmr/digital-lab-app.git
cd digital-lab-app

python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install -r data-cleaner-app/requirements.txt
```

Create a `.env` file in the repository root with your Supabase project keys:

```env
SUPABASE_URL=https://YOUR-PROJECT.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_xxxxxxxxxxxxxxxx
```

Start the app:

```bash
cd data-cleaner-app
python main.py
```

Open **http://127.0.0.1:8000**, click **Try the sample data**, and walk through the four steps.

The full Supabase setup (allowed URLs, Google sign-in and SQL scripts), the cleaning rules, the API routes and the known limitations are documented in the [app README](data-cleaner-app/README.md).

### Repository layout

```
digital-lab-app/
├── render.yaml             # Render deployment
├── .github/workflows/      # CI: automatic PRs to dev, only dev can merge into main
└── data-cleaner-app/
    ├── main.py             # FastAPI app
    ├── routers/            # API, sign-in and page routes
    ├── services/           # Cleaning, analysis, PDF, Supabase, monthly limit and i18n
    ├── models/             # Data sent by the browser
    ├── supabase/           # SQL scripts: tables, RLS and functions
    ├── templates/          # Jinja2 pages
    └── static/             # CSS, JS and sample CSV files
```

---

## About the author

Built by **Javier Gil Moreno** as part of a professional portfolio: a demonstration of how to design and ship a complete data product — the cleaning and analysis logic, the interface, the account security and the production deployment. Questions, feedback or opportunities are welcome at [javiergilmr@gmail.com](mailto:javiergilmr@gmail.com).

---

## License

© 2026 Javier Gil Moreno. All rights reserved.

The code is published for viewing only, as part of a professional portfolio. Using it in other projects requires written permission. The full terms are in [LICENSE](LICENSE).
