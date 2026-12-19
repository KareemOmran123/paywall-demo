# Database Paywall Demo — Project Report

**Version:** 2.0.0 | **Status:** Functional proof of concept  
**Release:** December 2026

## 1. Project Overview

The Database Paywall Demo demonstrates a self-service commercial model for database diagnostics. Customers can obtain a free diagnostic script and health assessment, then purchase detailed findings and a customized SQL repair script without providing database credentials or allowing the website to connect to their database.

The objective of V2 was to evolve the original local, single-report demonstration into a complete customer journey with persistent accounts, a diagnostic catalog, verified sandbox payments, automated email delivery and local administration.

The application uses fictional SQL Server diagnostic data. It demonstrates the platform's workflow and technical feasibility, not the accuracy of real database diagnostics.

## 2. Customer Experience

1. Browse the diagnostic catalog and select a product.
2. Verify an email address using a six-digit code.
3. Download the free diagnostic SQL script and upload its matching JSON output.
4. Receive a free health score, critical issue count and warning count.
5. Initiate a Stripe sandbox purchase to unlock detailed findings and the generated repair script.
6. Download the repair script, receive a purchase receipt with a ZIP attachment, and recover previous purchases by verifying the same email address.

The initial catalog includes two diagnostic products:

| Category | Diagnostic | Example health score | Repair price |
| --- | --- | ---: | ---: |
| Performance | Index Fragmentation Analysis (v2) | 70/100 | $50 |
| Security | Database Security Assessment (v1) | 40/100 | $50 |

Scores and prices shown are based on the default demonstration configuration. All generated repair commands are commented out for safety.

## 3. Technical Architecture

| Component | Implementation |
| --- | --- |
| Customer and administrator interfaces | HTML, CSS and JavaScript |
| Application server | Python 3.12 standard-library HTTP server |
| Persistent records | PostgreSQL with Psycopg |
| Diagnostic processing | Python validation, scoring and SQL generation |
| Physical files | Private local filesystem |
| Payments | Stripe sandbox Checkout and verified webhooks |
| Transactional email | Brevo |
| Configuration | JSON settings and private environment variables |

PostgreSQL maintains customer accounts, sessions, diagnostic versions, reports, payment records and email delivery history across server restarts. Eight versioned database migrations establish the 15-table schema, including the migration ledger.

Uploads and repair scripts are stored outside the public web directory. The server checks customer ownership and confirmed payment before granting access to private findings and repairs. A checkout redirect alone does not authorize a purchase.

## 4. Report and Payment Lifecycle

- A new report captures its diagnostic version, scoring rules and purchase price.
- Customers have a configurable window (60 seconds by default) to initiate checkout. An active checkout reservation protects its files while payment is being resolved.
- Expired unpaid reports remain in history, but their uploaded and generated files are removed by automatic cleanup. Detailed findings remain locked.
- Confirmed purchases retain their files and report history for future recovery.
- Purchase confirmation triggers separate customer and administrator emails. Delivery tracking and duplicate prevention are maintained independently of payment authorization.

## 5. Administration and Presentation

The optional local administrator interface supports category and product management, pricing, SQL script version publication and activation, and application settings. New catalog versions operate within the existing diagnostic processing contracts, while historical purchases retain their original details.

Development presentation exposes backend status and storage information for demonstration. Production-style presentation hides these technical panels without changing payment, authentication or storage behavior.

## 6. Development and Verification

V1 established the core proof of concept using anonymous sessions, temporary report storage and simulated payments. V2 introduced durable storage and authentication, separate diagnostic products and versioning, Stripe sandbox Checkout, email fulfillment and an administrator interface.

Development was organized into ten milestones with dedicated Git branches, regression testing and owner acceptance. The V1 release remains available at the `v1.0.0` tag; V2 is preserved at `v2.0.0`.

| Release verification | Result |
| --- | ---: |
| Development milestones completed | 10/10 |
| Python automated checks (pytest) | 530 passed |
| Standalone JavaScript checks | 28 passed |
| Total distinct automated checks | **558 passed** |
| Manual release acceptance checks | **20/20 completed** |

The 16 unittest cases are included in the pytest total. Automated checks covered authentication, customer isolation, database migrations, file lifecycle, payment confirmation and recovery, email fulfillment and catalog management. Manual acceptance exercised the integrated website using actual Brevo email delivery and Stripe sandbox transactions.

## 7. Limitations and Future Development

V2 is a Windows-local, sandbox-only proof of concept, not a production service. Further work would include:

- Validating diagnostic algorithms and repair scripts against real supported database platforms and workloads.
- Implementing secure production hosting, HTTPS and independently authenticated administrator access.
- Completing an independent source-code and security review, along with credential rotation and operational readiness checks.
- Establishing production payment, monitoring, backup and data-retention policies.

V2 establishes a functional end-to-end demonstration of the proposed business model, while preserving a clear separation between demonstration behavior and production readiness.

## Further Documentation

- [README](README.MD) — Project introduction.
- [Technical Guide](README_V2.md) — Setup, configuration, operation and testing.
- [Development Plan](PLANS.md) — Milestones and implementation history.
- [Demo Reset Guide](DEMO_RESET.md) — Local archive and recovery procedure.
