# Database Paywall Demo V2

A local demonstration of a database diagnostic application with a simulated paywall, configurable application settings, and environment variable management.

## Project Overview

The application allows a customer to:

1. Access a free database diagnostic SQL script.
2. Run the script against their database.
3. Upload the resulting JSON output.
4. Receive a brief diagnostic preview.
5. Purchase access to the complete report.
6. Download a generated SQL repair script.

The application currently uses simulated payments and temporary in-memory report storage.

## Technology

- Python 3.12+
- Standard Python HTTP server
- HTML, CSS and JavaScript
- JSON configuration
- python-dotenv
- Python unittest

## Project Structure

```text
paywall-demo/
│
├── server.py
├── config.json
├── requirements.txt
├── .env
├── .env.example
├── README.md
├── README_V2.md
├── test_config.py
│
├── public/
│   └── index.html
│
├── samples/
│   ├── database_output.json
│   └── scoring_test.json
│
└── storage/
    ├── diagnostic_scripts/
    ├── uploads/
    └── repair_scripts/
```

## Getting Started

### 1. Create a virtual environment

```powershell
python -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

Create a local `.env` file using `.env.example` as the template.

```powershell
Copy-Item .env.example .env
```

Actual credentials should be entered into `.env`, never committed to GitHub.

### 4. Configure application settings

Edit `config.json` to control application behavior.

Example:

```json
{
  "reports": {
    "unpaid_expiry_seconds": 60,
    "paid_retention_seconds": 300
  },
  "uploads": {
    "max_size_mb": 5
  },
  "diagnostics": {
    "critical_threshold": 70,
    "warning_threshold": 30,
    "critical_score_deduction": 20,
    "warning_score_deduction": 10
  },
  "server": {
    "host": "127.0.0.1",
    "port": 8000
  }
}
```

### 5. Start the application

```powershell
python server.py
```

Open:

http://127.0.0.1:8000

## Configuration Management

Application settings are maintained separately from the application code.

The `config.json` file controls:

| Section | Settings |
|---|---|
| Reports | Unpaid expiration and paid retention |
| Uploads | Maximum upload size |
| Diagnostics | Critical and warning thresholds and score deductions |
| Server | Hosting address and port |

Configuration is loaded when the application starts.

The application validates configuration values before using them and raises descriptive errors when invalid settings are detected.

## Environment Variables

Private credentials and environment-specific settings are stored in `.env`.

| Variable | Purpose |
|---|---|
| DATABASE_URL | PostgreSQL connection |
| STRIPE_SECRET_KEY | Stripe payment credentials |
| STRIPE_WEBHOOK_SECRET | Stripe webhook verification |
| BREVO_API_KEY | Brevo email delivery |
| SENDER_EMAIL | Customer email sender |
| ADMIN_EMAIL | Administrator email |
| APP_SECRET_KEY | Application security |

These variables are prepared for future integrations. PostgreSQL, Stripe and Brevo are not yet connected.

The `.env` file is excluded from Git through `.gitignore`.

## Automated Testing

Configuration and environment variable validation tests are maintained in `test_config.py`.

Run the complete test suite:

```powershell
python -m unittest test_config -v
```

The current test suite includes 13 automated tests covering:

- Valid configuration.
- Missing configuration sections.
- Missing individual settings.
- Invalid data types.
- Invalid report expiration settings.
- Invalid upload limits.
- Invalid diagnostic thresholds.
- Incorrect threshold relationships.
- Invalid server ports.
- Empty server addresses.
- Optional environment variables.
- Missing required environment variables.
- Existing environment variables.

## Current Application Architecture

### Configuration

Application settings are loaded from `config.json` at startup.

### Temporary Report Storage

Reports are currently maintained in Python memory using an in-memory dictionary.

Uploaded output files and generated repair scripts are physically stored in their respective backend folders.

### Paywall

The application uses a simulated payment endpoint.

Unpaid reports are retained for the configured expiration period. Paid reports receive an extended retention period.

### File Cleanup

Expired reports and their associated physical files are automatically deleted.

The current implementation also removes leftover customer files when the server restarts because report metadata is not yet persisted.

## Current Limitations

The following V2 features remain under development:

- PostgreSQL customer and report persistence.
- Customer email verification.
- Unique customer identification.
- Stripe sandbox payment processing.
- Brevo email delivery.
- Customer email receipts and repair script delivery.
- Administrator email notifications.
- Multiple diagnostic products.
- Performance and security diagnostic categories.
- Administrative product management interface.
- Historical report retrieval.

## Development Notes

V2 development takes place on the `development/v2` branch.

Each milestone is developed on its own branch and merged into `development/v2` after completion.

The `development/v2` branch will eventually be merged into `main` once all V2 milestones are complete.
