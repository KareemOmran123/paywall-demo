# Database Paywall Demo — Version 2.0

## Project Overview

Version 2 builds upon the completed Version 1 database paywall demonstration.

The objective is to expand the original application into a more complete customer-facing platform, introducing persistent customer records, email verification, multiple diagnostic products, sandbox payments, automated email delivery and an administrative interface.

**Current status:** Milestone 1 — Development Environment Preparation

## Version Control

The project uses a milestone-based Git branching strategy.

| Branch | Purpose |
|---|---|
| `main` | Stable Version 1 |
| `development/v2` | Integration branch for completed V2 milestones |
| `milestone/01-prepare-v2` | Milestone 1 development |

Version 1 is preserved using the Git tag `v1.0.0`.

Each V2 milestone is developed independently, tested, committed and merged into `development/v2`. Once all milestones are complete, V2 will be merged into `main`.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12.10 | Backend application |
| HTML, CSS and JavaScript | Frontend |
| PostgreSQL | Persistent database |
| pgAdmin | Database management |
| Stripe | Sandbox payment processing |
| Brevo | Transactional email delivery |
| GitHub | Source control |

The application is being developed locally. The target development cost is $0.

## Development Environment

A Python virtual environment is used to isolate project dependencies.

### Create the environment

```powershell
python -m venv .venv
```

### Activate the environment (Windows PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
```

### Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### Start the application

```powershell
python server.py
```

Open the application at:

http://localhost:8000

## Configuration and Credentials

The project uses two configuration approaches:

- `config.json` will contain ordinary application settings.
- `.env` will contain private credentials and environment variables.

The `.env.example` file documents the environment variables required by the application.

Never commit actual API keys, passwords or other private credentials to GitHub.

## Planned V2 Features

1. Preserve Version 1 and prepare the development environment.
2. Introduce centralized application configuration.
3. Integrate PostgreSQL for persistent data storage.
4. Introduce real email delivery through Brevo.
5. Implement passwordless email verification and permanent customer IDs.
6. Introduce multiple diagnostic products and categories.
7. Integrate Stripe Sandbox payment processing.
8. Implement persistent purchase history and automated email fulfillment.
9. Build the administrative interface and development/customer display modes.
10. Complete integration testing and finalize Version 2.

## Customer Experience

The intended customer workflow:

1. Enter an email address.
2. Receive and verify a six-digit confirmation code.
3. Access the diagnostic product catalog.
4. Download a free diagnostic SQL script.
5. Run the script against their own database.
6. Upload the resulting diagnostic output.
7. Receive a preliminary health report.
8. Purchase a customized repair script through Stripe Sandbox.
9. Receive the repair script and receipt by email.
10. Return later to retrieve previously purchased reports.

## Security and Data Retention

The application will distinguish between unpaid and purchased reports.

- Unpaid reports expire after a configurable period, initially 60 seconds.
- Expired temporary files are deleted.
- Purchased reports and repair scripts are retained for future retrieval.
- Customer records and transaction history persist across server restarts.
- Customer access is associated with verified email addresses.

## Current Development Status

**Milestone 1 — Preserve V1 and Prepare V2**

Completed preparation work:

- V1 preserved on the `main` branch.
- V1 version tag created.
- V2 integration branch established.
- Dedicated Milestone 1 branch created.
- Python virtual environment established.
- Dependency management file created.
- Git exclusions updated.
- Environment variable template created.
- Existing V1 functionality verified inside the new environment.

**Next milestone:** Central Configuration.

Version 2 is currently under development. Planned functionality should not be considered implemented until its corresponding milestone has been completed and tested.