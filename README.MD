# Database Paywall Demo

A self-service database diagnostic and repair platform that allows customers to assess database health, identify issues and purchase customized SQL repair scripts without sharing database credentials.

**Version:** 2.0.0 | **Status:** Functional proof of concept

## How It Works

1. Verify your email address.
2. Select and download a free diagnostic script.
3. Upload the diagnostic output.
4. Receive a free database health assessment.
5. Purchase detailed findings and a customized repair script.
6. Download or recover purchased reports at any time.

## Key Features

- Email verification and persistent customer accounts
- Performance and security diagnostics
- Dynamic SQL repair script generation
- Stripe sandbox payment integration
- Automated email delivery and purchase recovery
- Administrator interface for managing diagnostic products
- Persistent database storage and automated file cleanup

## Technology Stack

| Component | Technology |
| --- | --- |
| Frontend | HTML, CSS, JavaScript |
| Backend | Python |
| Database | PostgreSQL |
| Payments | Stripe |
| Email | Brevo |
| Testing | Pytest, unittest, Node.js |

## Documentation

- [Project Report](PROJECT_REPORT.md) — Project overview, architecture, implementation and testing results.
- [Technical Guide](README_V2.md) — Installation, configuration and local operation.
- [Demo Reset Guide](DEMO_RESET.md) — Environment reset and recovery procedures.
- [Development Plan](PLANS.md) — Development milestones and implementation history.

## Project Status

Version 2 is functionally complete, with all 10 development milestones, 558 distinct automated checks and 20 manual acceptance checks completed.

This application is intended for local demonstration purposes. Payments operate in Stripe sandbox mode, and diagnostic methodologies require further validation before production use.
