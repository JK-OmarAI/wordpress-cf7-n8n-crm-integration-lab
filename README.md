# WordPress Contact Form 7 → n8n CRM Integration Lab — V2

![The CRM stores the lead once. Identical retries find that row. Changed submissions under the same ID return HTTP 409.](docs/overview.png)

**December 27 · V2 reliability update** — The CRM now returns HTTP 409 for a conflicting replay, without echoing stored contact details. An identical replay still receives its original receipt. Late retries in the Python model cannot undo a confirmed delivery, and the mock mirror refuses to replace a different row.

[Reproduce the checks](TESTING.md) · [Mobile preview](docs/v2-reliability/delivery-390.png) · [Four replay examples](https://github.com/JK-OmarAI/automation-portfolio-v2/tree/main/11-crm-evidence)

![Local synthetic mirror with three deliveries and one pending row](docs/v2-reliability/delivery-1440.png)

The earlier live acceptance below describes its original revision. This update was tested offline with SQLite, FastAPI and Node fixtures.

[Local setup](SETUP.md) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md) · [MIT license](LICENSE)

> [!IMPORTANT]
> **DISCLAIMER & INTEGRITY NOTICE:**  
> This repository is an **independent local technical reference implementation** developed using exclusively **synthetic test data** and a **local mock CRM service backed by SQLite**. It is **NOT** paid client work, a commercial production deployment, or an integration with any proprietary production CRM platform. It serves as an open technical demonstration of resilient webhook intake, durable outbox buffering, idempotency gating, and local email sandbox verification.

---

## PLAN X | Optional Google Sheets copy

[![One form, three deliveries. Synthetic integration lab.](docs/sheets/cover.png)](docs/sheets/README.md)

A separate CRM worker mirrors each new lead to a fixed row. The original form, n8n webhook and email path stay usable during a Sheets outage. The mirror is **off by default**. Use **mock** for the local walkthrough. [Live Google Sheets validation](docs/sheets/live.md) passed with four synthetic leads, four local notifications and four matching rows in a private sandbox.

[Setup and recovery](docs/sheets/README.md) | [Architecture](docs/sheets/architecture.svg) | [Demo](docs/sheets/demo.mp4) | [Test evidence and limitations](docs/sheets/results.md)

<!-- BW-VA1 -->
## Workflow map

A saved lead can still lose its receipt. WordPress retries the same submission ID.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/visual-architecture/workflow-dark.png">
  <img src="docs/visual-architecture/workflow-light.png" alt="WordPress to CRM · CF7 form → n8n checks → Mock CRM → Notify Mailpit" width="100%">
</picture>

[Light SVG](docs/visual-architecture/workflow-light.svg) · [Dark SVG](docs/visual-architecture/workflow-dark.svg) · [Source references](docs/visual-architecture/SOURCES.md) · [Editable data](docs/visual-architecture/diagram.json)

<details>
<summary>System architecture</summary>

![WordPress to CRM components and boundaries](docs/visual-architecture/architecture.png)

[Open architecture SVG](docs/visual-architecture/architecture.svg)

</details>

<!-- /BW-VA1 -->

## 1. Project Overview

Follow the same submission ID from WordPress to the CRM. The form plugin queues the request in its outbox. The n8n workflow checks the webhook secret and validates the lead before sending it to FastAPI. The CRM commits a SQLite record before n8n notifies the local mail sandbox. An optional worker copies the lead to a spreadsheet independently.

| Checkpoint | What to verify |
| --- | --- |
| [Form acceptance](docs/screenshots/01_landing_page_demo.svg) | The outbox holds the submitted data under a stable ID. |
| [Workflow](docs/screenshots/02_n8n_workflow_canvas.svg) | The CRM acknowledges the same submission after validation. |
| [Mailpit](docs/screenshots/03_mailpit_inbox.svg) | The local inbox contains the expected notification for that lead. |

Confirm both SMTP routes point to Mailpit before any submission. The three diagrams explain the checks. The original captures are collected below.

The SVG guides are maintained directly. The older `scripts/generate_svgs.py` script recreates historical mockups at the same paths. Run it only in a disposable checkout if you need those older illustrations.

## 2. Historical walkthrough

<details>
<summary>Inspect the five original local captures from form entry to Mailpit</summary>

These earlier screenshots preserve the original software interfaces. They document the captured run only.

### Step 1: WordPress Contact Form 7 Intake
The user fills out the responsive lead intake form rendered on the WordPress landing page (`http://127.0.0.1:8088/`):

![WordPress Contact Form 7 Form](docs/screenshots/01_wordpress_cf7_form.png)

### Step 2: Form Submission Confirmation
Contact Form 7 confirms form acceptance (`"Thank you for your message. It has been sent."`), while the custom plugin intercepts the submission and attempts delivery to n8n. The form message alone is not evidence of CRM delivery:

![Form Submission Success Notice](docs/screenshots/02_cf7_submission_success.png)

### Step 3: n8n Workflow Automation Execution
The 7-node published pipeline in **n8n 2.46.6** validates the webhook secret, normalizes the data, checks schema requirements, dispatches the lead to the CRM, and sends an SMTP notification:

![n8n Workflow Execution Pipeline](docs/screenshots/03_n8n_workflow_execution.png)

### Step 4: Mock CRM REST API & SQLite Record
The FastAPI mock CRM receives the lead at `POST /api/leads`, validates it via Pydantic, and commits it into SQLite under a unique idempotency key:

![Mock CRM Leads REST API Record](docs/screenshots/04_mock_crm_leads_record.png)

### Step 5: Mailpit Sandbox Lead Notification Capture
Mailpit inspects the notification email sent by n8n via SMTP (`mailpit:1025`):

![Mailpit Captured Email Notification](docs/screenshots/05_mailpit_captured_email.png)

</details>

---

## 3. Technology Stack

| Tier / Component | Technology | Version | Purpose |
| :--- | :--- | :--- | :--- |
| **CMS Platform** | WordPress (Apache) | `6.6.2` (PHP 8.2) | Demonstration landing page & form host |
| **Form Engine** | Contact Form 7 | `6.2.5` | Lead intake form handler with compatibility polyfill |
| **Custom Integration** | WordPress Plugin (`PHP`) | `1.0.0` | Idempotency generation, local outbox table, webhook dispatch |
| **Relational Store** | MariaDB | `11.4` | WordPress database & durable outbox queue |
| **Orchestration** | n8n Automation Engine | `2.46.6 Stable` | Webhook receiver, mutual auth, schema check, CRM dispatcher |
| **Mock CRM Service** | FastAPI + Uvicorn | `0.162.2` | REST API, Pydantic schema validation, idempotency gate |
| **CRM Database** | SQLite 3 | `3.46.1` | Embedded transactional store for synthetic CRM leads |
| **Email Sandbox** | Axllent Mailpit | `v1.20` | Local SMTP capture (`:1025`) and web inspection API (`:8025`) |
| **Containerization** | Docker & Docker Compose | `v2 (Compose v5.7)` | Isolated multi-service stack bound strictly to `127.0.0.1` |
| **Browser Testing** | Chrome DevTools Protocol | `Chrome/157` | DOM verification, synthetic typing, network and console capture |

---

## 4. Integration Architecture & Reliability Mechanisms

The plugin saves the outbox row as `PENDING` before the first webhook attempt. A matching `COMMITTED` response with the submission ID and a positive integer CRM ID is required for `DELIVERED`. If PHP terminates during the HTTP call, the pending row remains retryable. WP-Cron retries up to five recorded attempts including the original. Timing depends on the scheduler.

An already delivered submission ID short-circuits in WordPress. The SQLite unique key also protects against reprocessing the CRM record when the response to a completed delivery is lost. Notification delivery can still repeat if the recipient accepted it before the webhook acknowledgement was lost.

## 5. V2 verification

**Approved local reference implementation — 2026-12-26.** The independently checked runtime code at [`e47a5c8`](https://github.com/JK-OmarAI/wordpress-cf7-n8n-crm-integration-lab/commit/e47a5c8b3fb342d107b8c06bd37d4293661f21ef) passed 21 Python tests and 14 Node workflow/diagnostic fixtures. The full live integration matrix subsequently passed in a separate disposable internal-only Docker lab (runner exit code 0). The earlier local PHP harness reported 10 passing isolated cases; those were not rerun in the final round.

| Live scenario | Verified result |
| --- | --- |
| Normal CF7 delivery | Outbox DELIVERED, one CRM row, one matching Mailpit notice |
| n8n outage and recovery | Outbox PENDING while unavailable, then DELIVERED after targeted retry |
| Same-ID replay | Original CRM row and Mailpit message ID retained; no extra notice |
| SMTP failure and recovery | Original inbox retained; PENDING during failure; same CRM row DELIVERED after recovery with one matching notice |

Routing and SMTP checks were completed before sending synthetic data. An expected n8n SMTP-node error was captured during fault injection and recovery was proven. Earlier failed or blocked runs are kept as historical evidence; the original lab was not modified.

See [verification commands, baseline and limits](TESTING.md), [PR #1 with the recorded live evidence](https://github.com/JK-OmarAI/wordpress-cf7-n8n-crm-integration-lab/pull/1), and the [historical evidence summary](docs/screenshots/17_plan_x_crm_v2_evidence.png).

## 6. Limitations & Operational Boundaries

To maintain technical accuracy and integrity, this reference implementation has the following documented boundaries:

1. **Synthetic Data Only:** All demonstration leads (e.g., `Elena Rostova`, `TechCorp Solutions Ltd`) are purely synthetic test records.
2. **Local Mock CRM:** The CRM service is an independent FastAPI + SQLite microservice. It is not connected to commercial SaaS CRMs (such as Salesforce, HubSpot, or Zoho).
3. **Sandbox email only.** Confirm the active n8n SMTP destination before testing.
4. **Local Reference Architecture:** This project was developed as a standalone engineering reference to evaluate integration patterns; it does not represent paid client deliverables or commercial client deployments.
5. **Delivery bounds:** The live matrix established targeted retry and sequential replay behavior, not automatic scheduler timing, concurrent handoff behavior, or exactly-once email under lost acknowledgements.

---

## 7. Local Setup & Quick Start Guide

[Local setup and ports](SETUP.md) · [Repository](https://github.com/JK-OmarAI/wordpress-cf7-n8n-crm-integration-lab)

## 8. Repository Structure

```
├── docker-compose.yml          # Container orchestration definition
├── .env.example                # Documented configuration variables
├── README.md                   # Project overview & architectural guide
├── ARCHITECTURE.md             # Detailed engineering diagrams & schema
├── SETUP.md                    # Environment installation runbook
├── TESTING.md                  # Test execution logs & assertions
├── SECURITY.md                 # Threat model & secret handling policy
├── TROUBLESHOOTING.md          # Diagnostic runbook for edge cases
├── docs/
│   └── screenshots/            # Visual telemetry and genuine screenshots
│       ├── 01_wordpress_cf7_form.png
│       ├── 02_cf7_submission_success.png
│       ├── 03_n8n_workflow_execution.png
│       ├── 04_mock_crm_leads_record.png
│       └── 05_mailpit_captured_email.png
├── scripts/
│   ├── setup_wordpress_cf7.py  # Automated WP & CF7 initialization script
│   └── check_outbox.py         # Outbox queue diagnostic utility
├── wordpress/
│   ├── plugins/
│   │   ├── cf7-n8n-integration/ # Custom reliable outbox plugin
│   │   └── contact-form-7/     # Contact Form 7 plugin
│   ├── themes/cf7-lab-theme/   # Landing page theme
│   ├── cf7-form-template.html  # Form field markup definition
│   └── cf7_outbox_harness.py   # Test client harness
├── n8n/
│   ├── workflow.json           # 7-node automation pipeline export
│   └── credentials.json        # Mailpit SMTP credential configuration
├── crm/
│   ├── app.py                  # FastAPI CRM application
│   ├── database.py             # SQLite persistence & idempotency gate
│   ├── models.py               # Pydantic schema validation
│   ├── requirements.txt        # CRM Python dependencies
│   └── Dockerfile              # CRM container image definition
└── tests/
    ├── test_unit.py
    ├── test_portfolio_024.py   # Offline integration
    ├── test_n8n_workflow.cjs   # Offline workflow and diagnostic fixtures
    ├── n8n_diagnostics.cjs     # Bounded sanitized execution metadata
    └── e2e_cf7.py              # Explicit local Docker test
```

---

## 9. License

This technical reference implementation is licensed under the [MIT License](LICENSE).
