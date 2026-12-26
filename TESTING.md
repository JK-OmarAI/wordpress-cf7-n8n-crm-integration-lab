# Local verification

Run from the repository root with Python 3.11+. No package installation is required for these commands.

| Layer | Command | Boundary |
| --- | --- | --- |
| Unit | `python -B -m unittest discover -s tests -p test_unit.py -v` | Negative evidence checks and masking, no I/O to services |
| Integration | `python -B -m unittest discover -s tests -p test_portfolio_024.py -v` | Python outbox model and real temporary SQLite files, mocked HTTP |
| Both offline layers | `python -B -m unittest discover -s tests -v` | Does not discover the live runner |
| PHP runtime | `php tests/cf7_php_outbox.php` | Actual plugin with synthetic WordPress database and HTTP boundaries |

The PHP cases need PHP 8.2 or the cached WordPress image. From PowerShell at the repository root, run this from an available local Docker engine. It uses a read-only bind and a network-free disposable container.

```powershell
docker run --rm --pull=never --network=none --mount "type=bind,source=$($PWD.Path),target=/lab,readonly" --entrypoint php wordpress:6.6-php8.2-apache /lab/tests/cf7_php_outbox.php
```

## Live E2E

Use only the existing lab described in [SETUP.md](SETUP.md). Reserve it for the test. Verify the active published workflow, including its code nodes, all HTTP and SMTP destinations, the effective WordPress webhook and SMTP configuration, and Mailpit relay settings. Verify the effective n8n SMTP host and port from non-secret configuration evidence or have the owner verify them. A credential label or exported workflow alone is insufficient. Stop before enabling the runner if any route remains uncertain.

Only after confirming these routes and permission to interrupt the lab n8n container, run

```sh
python -B tests/e2e_cf7.py --confirmed-local-routing --allow-lab-n8n-restart
```

Without both flags the runner exits before connecting. The first flag records operator confirmation for this invocation. The runner checks local Docker ownership, port mappings, WordPress webhook, service readiness, and that exactly one n8n workflow is active with the reviewed CF7 graph and validator. The effective SMTP host and port remain a separate prerequisite.

1. Read the rendered CF7 hidden fields and submit multipart data to the real WordPress REST feedback handler. Require CF7 acceptance, a delivered outbox row, one matching CRM row and a Mailpit notification containing the same submission and CRM IDs. WordPress mail alone cannot satisfy this check.
2. Stop only cf7_lab_n8n. Submit a second synthetic marker. Require PENDING, no matching CRM row and no n8n notification. Restore n8n in a finally block and wait for readiness.
3. Invoke the plugin retry worker for just that ID. Check delivery, then replay the stored event through the plugin. Require the original CRM ID, one CRM row and a new correlated notification. This tests sequential CRM deduplication. It does not prove exactly-once email, automatic cron timing, browser interaction or concurrent delivery.

Use the process exit code and final PASS together. A failed or interrupted run can leave partial evidence. Check n8n state after interruption. Record printed PlanX markers, submission IDs, CRM IDs and Mailpit IDs. Normal success creates two synthetic leads, two current outbox entries, CF7 emails, three workflow notifications and execution history. Never reset storage. Only individually confirmed synthetic records are cleanup candidates with owner approval.

## CRM V2 review on 2026-12-26

| Check | Result |
| --- | --- |
| Python unit tests | 9 passed. The Mailpit evidence check now requires one complete line for each exact ID. The new fractional-ID regression failed against the prior verifier before the fix. |
| SQLite integration | 5 passed. A simulated SMTP refusal after a real temporary SQLite commit leaves the outbox pending. A simulated recovery preserves the CRM row and ID. |
| PHP plugin | Plugin and harness lint passed. Seven isolated runtime cases exercised dispatch and retry with matching, mismatched, or missing acknowledgement fields and a connection refusal. |
| Published workflow gate | Offline fixture accepted the reviewed flow and rejected an extra active workflow and validator drift. Read-only inspection of the existing lab found both blockers. |
| Live CF7, replay, outage and SMTP failure | **BLOCKED.** Two workflows were active, the published CF7 validator differed from the checked-in workflow, and the effective n8n SMTP host and port could not be verified. Zero live submissions or service fault injections. |

The prior SMTP fallback could report PASS after a simulated connection refusal. The isolated tests exercise error handling with mocked transports. The live SMTP case still requires a verified local route and a bounded fault that preserves the existing Mailpit inbox. For that case, require one CRM row, a pending outbox entry, and no notification during refusal, then verify the same CRM ID and one correlated notification after targeted retry.
