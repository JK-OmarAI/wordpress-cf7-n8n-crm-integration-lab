# PLAN X verification | 27 December 2026

**Local mock delivery passed.** This run used simulated Google responses. See [live validation](live.md) for the separate four-lead test with an authorized workbook. The test lab used fictional names, reserved email addresses, a local CRM and Mailpit.

[Setup](README.md) · [Demo](demo.mp4) · [Synthetic ID evidence](evidence.json) · [Full workflow log](matrix.txt)

## What happened to each lead

| Scenario | Observed outcome |
| --- | --- |
| Normal form | CRM 1, one n8n notification and mock row 2 on attempt 1. |
| n8n stopped | WordPress kept the event pending. The CRM and inbox had no matching entry until targeted recovery. |
| Same-ID replay | CRM 2, the original Mailpit ID and row 3 were unchanged. The mock job stayed at one attempt. |
| SMTP stopped | CF7 returned `mail_failed`. The outbox was pending, CRM 3 was committed, n8n reached an error and there was no matching notification. Recovery kept ID 3, preserved prior mail and produced one matching notification. |
| Concurrent forms | Three submissions in parallel produced three distinct CRM IDs (4–6), three correlated notifications and rows 5–7. |
| Mock quota | CRM 7 and its notification were present while HTTP 429 left the sheet pending. Row 8 arrived on attempt 3. |
| Mock outage | CRM 8 and its notification were present while HTTP 503 left the sheet pending. Row 9 arrived on attempt 3. |
| Final count | Eight leads, eight distinct n8n notification IDs, eight delivered mock rows. The count excludes WordPress's own emails. |

The full run used an internal-only Compose network with fresh volumes and the repository's WordPress theme, plugins, n8n workflow and CRM code. The local wrapper supplied random Docker names, a probe on the internal network, temporary credentials and an isolated SMTP binding. It verified the published graph, network boundary and local destinations. No external email relay or Google request was involved. This run exercised WordPress 6.6.2, CF7 6.2.5, n8n 2.46.6, MariaDB 11.4, FastAPI 0.162.2 and Mailpit v1.20.

## Reproduce the checks

From the repository root, use [the lab prerequisites and safety checks](../../TESTING.md). The guarded command below interrupts n8n and Mailpit and faults the entire mock. Reserve a disposable lab first.

```sh
python -B -m unittest discover -s tests -v
node --test tests/test_n8n_workflow.cjs
php -l wordpress/themes/cf7-lab-theme/index.php
php -l wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php
php tests/cf7_php_outbox.php
docker build --pull=false --progress=plain --tag plan-x-crm-review:1227 crm
python -B tests/e2e_cf7.py --confirmed-local-routing --allow-lab-n8n-restart --allow-lab-mailpit-restart --mock-sheets --diagnostic-file /path/outside/disposable-lab/plan-x.jsonl
```

- **41 Python tests passed.** The 18 Sheets tests include 48 concurrent inserts covering 12 keys, 24 worker calls, rollback, six-attempt exhaustion, lease expiry, late worker completion, HTML escaping, missing tokens, wrong destinations and a simulated timeout after a committed row. The prefix test covers 48 combinations. The HTTP contract test verifies the fixed range and RAW mode. No live Google request.
- **14 Node tests passed.** Authentication, schema validation, workflow graph, SMTP formatting, credentials configuration and safe diagnostic fixtures.
- **10 PHP cases and two syntax checks passed** using the cached WordPress image without network access.
- **Two isolated HTTP checks passed** in the built CRM image, with Sheets off and mocked. Both checked health, preview access, invalid input, creation, replay and record count.
- **Browser checks.** Chromium rendered snapshots returned by the disposable services with the lab's local assets. Tested widths of 320, 390, 768, 900 and 1440 CSS pixels. Tab reached all six labeled controls and submit on mobile and desktop. The blank form showed submitting, then three field errors via the local CF7 endpoint. The screenshots are captures of these pages. The silent video is a captioned walkthrough of captured states, with time compressed.

## Earlier failures and limits

The initial extended run missed the first 429 retry window. The probe now checks the actual error, absent row and pending state even if multiple backoff intervals elapsed. It still requires a subsequent delivered row and the original CRM and notification IDs. The second run stopped while n8n was still processing the SMTP failure. The runner now waits up to 150 seconds for an actual error before restoring Mailpit. The successful full rerun is recorded above.

A forced network-disabled Docker build missed its dependency cache and failed at apt. The normal build reused the existing dependency layers. These results do not cover a cold install, real Google permissions, spreadsheet rendering, external email delivery, load capacity or a lost SMTP acknowledgement. The [operator guide](README.md) covers the single-writer restriction, retries and recovery.
