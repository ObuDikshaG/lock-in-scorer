# Lock-In Scorer

A Flask web application that rates the **vendor lock-in risk** of a software architecture from the services it uses.

> Problem statement: *"A script rating a design's vendor lock-in by the services it uses."*

You list the services in a design (databases, storage, compute, networking, authentication, messaging, monitoring, or your own custom services). The tool returns a **0 to 100 score**, a **Low / Medium / High** classification, a per-service explanation, a risk breakdown and recommendations. You can compare two architectures and download a report.

## Features

- Architecture input with application name, provider, a 36-service catalog and custom services
- Deterministic, documented weighted scoring (below and on the in-app **Methodology** page)
- Provider-neutral: being an Azure, AWS or Google service never raises the score by itself
- Unknown services are **flagged for manual assessment**, never guessed; a best/worst-case range is shown
- Dashboard: overall score, classification, factor and category breakdown, per-service analysis, recommendations
- Compare two architectures side by side
- Download an assessment report (HTML; print to PDF from the browser) or the raw data (JSON)
- Security: no secrets in code, input validation, request size limit, HTML escaping, CSP and other headers
- No paid APIs, no external network calls, no database server (JSON catalog)

## Scoring methodology

Each service is rated on six factors. Each choice has a fixed level: 0 (low lock-in), 0.5 or 1 (high lock-in).

| Factor | Weight |
|---|---|
| Vendor-specific dependency | 20% |
| Portability | 20% |
| Availability of alternatives | 15% |
| Data portability | 15% |
| Migration complexity | 15% |
| Proprietary API dependency | 15% |

```
Service score      = sum( weight x level x 100 )                       (0..100)
Architecture score = sum( category weight x service score ) / sum( category weight )
```

Category weights: database 1.5, storage 1.25, authentication 1.25, compute 1.0, messaging 1.0, other 1.0, networking 0.75, monitoring 0.5 (data and identity are harder to move than observability or networking).

Classification (score rounded to a whole number): **0-30 Low**, **31-60 Medium**, **61-100 High**.

Each service's contribution (its share of category weight times its score) adds up exactly to the architecture score. Unknown services are excluded from the score and listed for manual assessment. All weights are constants in `lockin/scoring.py`.

### Honest limitations

- The catalog ratings in `lockin/data/services.json` are **analyst-assigned** with the rubric, from publicly known characteristics. Each entry has a `basis` sentence. **Verify them against current provider documentation before presenting**, and edit any rating you disagree with.
- The score does not model cost, egress fees, contracts, data volume, team skills or regulations.
- It measures how hard leaving would be, not whether leaving is wise.

## Project structure

```
lock-in-scorer/
├── lockin/
│   ├── __init__.py          # app factory + security headers
│   ├── config.py            # environment-based configuration
│   ├── scoring.py           # scoring engine (formula, weights, recommendations)
│   ├── validation.py        # input validation
│   ├── routes.py            # pages, JSON API, report download, error handlers
│   ├── data/services.json   # service catalog (edit me)
│   ├── data/examples.json   # demo architectures
│   ├── templates/           # base, index, methodology, report, error
│   └── static/              # css/styles.css, js/app.js
├── tests/                   # pytest suite
├── .github/workflows/ci-cd.yml
├── infra/azure-setup.ps1    # optional Azure CLI helper
├── startup.sh               # Azure startup command
├── wsgi.py                  # gunicorn entry point
├── requirements.txt, requirements-dev.txt, pytest.ini, .gitignore, .env.example
```

## Run locally (Windows, PowerShell in VS Code)

```powershell
cd lock-in-scorer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python wsgi.py
```

Open http://127.0.0.1:5000. If PowerShell blocks activation, run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Run the tests

```powershell
python -m pytest -v
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/api/catalog` | Providers, categories, factors, services |
| POST | `/api/assess` | Score one architecture |
| POST | `/api/compare` | Body `{"a": {...}, "b": {...}}` |
| POST | `/api/report?format=html` or `json` | Download a report |

```json
{"name": "Shop", "provider": "Microsoft Azure",
 "services": [{"service_id": "azure-postgresql"},
              {"name": "Internal billing gateway", "category": "other"}]}
```

A custom service with no `attributes` is flagged for manual assessment. To score it, send all six: `vendor_availability`, `runtime_portability`, `alternatives_availability`, `data_portability`, `migration_effort`, `api_openness` (allowed values are listed by `/api/catalog`).

## Publish to GitHub

Create an empty repository on github.com first (no README, no .gitignore), then:

```powershell
git init
git add .
git commit -m "Initial commit: Lock-In Scorer"
git branch -M main
git remote add origin https://github.com/<your-username>/lock-in-scorer.git
git push -u origin main
```

## Deploy to Azure App Service

1. **Create the web app** (Azure Portal > Create a resource > Web App): Publish = *Code*, Runtime stack = *Python 3.12*, OS = *Linux*, Free F1 plan if offered. The name becomes `https://<name>.azurewebsites.net`.
2. **App settings** (Web App > Settings > Environment variables > App settings): `SCM_DO_BUILD_DURING_DEPLOYMENT` = `true` (Azure installs `requirements.txt`) and `SECRET_KEY` = a long random string.
3. **Startup command** (Settings > Configuration > Stack settings): `bash startup.sh`
4. **HTTPS Only**: turn it on under Settings > Configuration (General settings) or TLS/SSL settings.
5. **Allow publish-profile deployment**: Settings > Configuration > General settings > set **SCM Basic Auth Publishing Credentials** to *On*, then Save.
6. **Download the publish profile**: Web App > Overview > *Get publish profile*.
7. **GitHub repository** > Settings > Secrets and variables > Actions: secret `AZURE_WEBAPP_PUBLISH_PROFILE` = the full contents of the downloaded file; variable `AZURE_WEBAPP_NAME` = your web app name.
8. Push to `main`. The workflow tests (Python 3.11 and 3.12), packages, deploys, then calls `/health`. Watch it under the repository's **Actions** tab.

The deploy job is skipped until `AZURE_WEBAPP_NAME` exists, so tests still run before Azure is ready. `infra/azure-setup.ps1` is an optional Azure CLI alternative to steps 1-4 (not tested by the author).

## Screenshots to capture for submission

From your live Azure URL: (1) assessment form with an example loaded, (2) results dashboard, (3) an expanded service analysis, (4) the manual-assessment warning, (5) Compare results, (6) Methodology page, (7) a passing GitHub Actions run, (8) Azure Web App overview showing the URL.

## Extending the catalog

Add an object to `lockin/data/services.json` with a unique `id`, a `category` from the list above, `aliases`, six `attributes` (valid values in `lockin/scoring.py`) and a `basis` sentence. `tests/test_catalog.py` checks every entry.
