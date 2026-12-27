# Local verification

## December 27 · Reliability regression suite

Use Python 3.11 in an isolated environment and Node 24. The Python test client requires the development dependencies.

```sh
python -m pip install -r requirements-dev.txt
python -B -m pytest -q tests
node --test tests/test_n8n_workflow.cjs
```

46 Python checks and 14 Node tests cover this revision. Direct CRM conflicts, delayed outbox failures and occupied mock rows are part of the suite. These offline checks do not activate n8n, send mail or write to Google. The service acceptance results below are historical.

## V2 acceptance — 2026-12-26

**Approved by JK as an independent local reference implementation.** The tested runtime baseline is [`e47a5c8b3fb342d107b8c06bd37d4293661f21ef`](https://github.com/JK-OmarAI/wordpress-cf7-n8n-crm-integration-lab/commit/e47a5c8b3fb342d107b8c06bd37d4293661f21ef). This documentation-only acceptance update does not change the tested runtime or test files.

| Layer | Result | Evidence boundary |
| --- | --- | --- |
| Python offline suite | 21/21 PASS | Independently executed against the tested commit |
| Node workflow/diagnostic fixtures | 14/14 PASS | Independently executed against the tested commit |
| PHP plugin harness | 10 isolated cases reported PASS | Earlier local runtime round; not rerun during final acceptance |
| Live E2E | 4/4 scenarios PASS, exit 0 | Codex local execution in a fresh isolated internal-only Docker lab, same tested runtime commit |

### Observed live results

| Scenario | Observed outcome |
| --- | --- |
| Normal CF7 delivery | Outbox DELIVERED; CRM ID 1; one correlated Mailpit notice |
| n8n outage/recovery | Outbox PENDING during outage, then DELIVERED; CRM ID 2; one notice |
| Same-ID replay | CRM ID 2 and original message ID retained; one row and one notice |
| SMTP failure/recovery | Outbox PENDING during forced failure; previous inbox preserved; same CRM ID 3 DELIVERED with one new correlated notice |

The reviewed workflow was the only active published workflow. Local Docker, WordPress webhook, CRM routing and effective Mailpit SMTP binding/handshake were checked before the test. Execution IDs 1, 2 and 4 succeeded; execution 3 was the expected SMTP fault at Send Mailpit Notification. The runner exited 0.

Sanitized diagnostic evidence was saved outside the disposable lab before teardown. The local file was named `CRM-V2-E47A5C8-LIVE-1226.diagnostics.jsonl`; its SHA-256 was reported as `caadc823335a220c4bc1de2a6c20228b5b375d9dc567f51c6e9e3beecc493e32`. See [PR #1](https://github.com/JK-OmarAI/wordpress-cf7-n8n-crm-integration-lab/pull/1) for the recorded result. The raw local diagnostic file is not attached to this public repository, and its hash is reported by the local operator rather than independently recomputed here. The original lab was untouched. The former blocked and failed results below are historical, not current release status.

The tested boundary is synthetic local delivery and targeted recovery, not real client production, concurrent delivery under interruption, automatic retry timing, or exactly-once notification following an acknowledgement loss.

Run from the repository root with Python 3.11+. No package installation is required for these commands.

| Layer | Command | Boundary |
| --- | --- | --- |
| Unit | `python -B -m unittest discover -s tests -p test_unit.py -v` | Negative evidence checks and masking, no I/O to services |
| Integration | `python -B -m unittest discover -s tests -p test_portfolio_024.py -v` | Python outbox model and real temporary SQLite files, mocked HTTP |
| Both offline layers | `python -B -m unittest discover -s tests -v` | Does not discover the live runner |
| Workflow and diagnostics fixtures | `node --test tests/test_n8n_workflow.cjs` | Node 22.13+ with built-in SQLite; synthetic credentials, workflow configuration, and temporary SQLite metadata only |
| PHP runtime | `php tests/cf7_php_outbox.php` | Actual plugin with synthetic WordPress database and HTTP boundaries |

The PHP cases need PHP 8.2 or the cached WordPress image. From PowerShell at the repository root, run this from an available local Docker engine. It uses a read-only bind and a network-free disposable container.

```powershell
docker run --rm --pull=never --network=none --mount "type=bind,source=$($PWD.Path),target=/lab,readonly" --entrypoint php wordpress:6.6-php8.2-apache /lab/tests/cf7_php_outbox.php
```

## Live E2E

Use an isolated disposable or reserved local lab described in [SETUP.md](SETUP.md). Reserve it for the test. Verify the active published workflow, including its code nodes, all HTTP and SMTP destinations, the effective WordPress webhook and SMTP configuration, and Mailpit relay settings. Verify the effective n8n SMTP host and port from non-secret configuration evidence or have the owner verify them. A credential label or exported workflow alone is insufficient. Stop before enabling the runner if any route remains uncertain.

Use a disposable or reserved lab whose Mailpit container is backed by the dedicated persistent volume. After confirming local routes and permission to interrupt both lab services, run

```sh
python -B tests/e2e_cf7.py --confirmed-local-routing --allow-lab-n8n-restart --allow-lab-mailpit-restart --diagnostic-file /path/outside/disposable-lab/crm-e2e-diagnostics.jsonl
```

Without all three flags the runner exits before connecting. The first flag records operator confirmation for this invocation. The runner checks local Docker ownership, port mappings, Mailpit persistence, WordPress webhook, service readiness, and that exactly one n8n workflow is active with the reviewed CF7 graph and validator. The effective SMTP host and port remain a separate prerequisite. Use a new diagnostic file path in an existing reports directory outside the disposable lab. On failure the runner also prints a DIAGNOSTIC JSON line containing the stage, synthetic marker, bounded execution IDs, status, allowlisted node name, error class and a classified error summary. It reads only selected execution metadata after preflight and never emits raw payloads, credentials, headers or raw error text. Unknown errors are labeled UNCLASSIFIED, rather than exposing arbitrary details.

1. Read the rendered CF7 hidden fields and submit multipart data to the real WordPress REST feedback handler. Require CF7 acceptance, a delivered outbox row, one matching CRM row and a Mailpit notification containing the same submission and CRM IDs. WordPress mail alone cannot satisfy this check.
2. Stop only cf7_lab_n8n. Submit a second synthetic marker. Require PENDING, no matching CRM row and no n8n notification. Restore n8n in a finally block and wait for readiness.
3. Invoke the plugin retry worker for just that ID. Check delivery, then replay the stored event through the plugin. Require the original CRM ID, one CRM row and the same single notification.
4. Stop only Mailpit and submit a third synthetic marker. Require CF7 `mail_failed`, a pending outbox row, a committed CRM row and a new failed webhook execution. Restart Mailpit in a finally block. Require the previous message to remain visible and the new marker to have no mail before targeted retry. After retry, require the same CRM ID and one correlated notification.

Use the process exit code and final PASS together. Forced termination can leave partial evidence or a service stopped. Check both service states after interruption. Record printed PlanX markers, submission IDs, CRM IDs and Mailpit IDs. Normal success creates three synthetic leads, three outbox entries, two WordPress emails, three workflow notifications and execution history. Never reset storage. Only individually confirmed synthetic records are cleanup candidates with owner approval.

## PLAN X mock Sheets extension

Run the offline discovery command above for storage, concurrency, error handling, formula safety and the simulated Google API contract. [Setup](docs/sheets/README.md) uses a reserved lab with Sheets in mock mode. The E2E runner refuses a sandbox destination. Keep the same preflight requirements and permissions as the V2 runner. Use a fresh diagnostics path.

```sh
python -B tests/e2e_cf7.py --confirmed-local-routing --allow-lab-n8n-restart --allow-lab-mailpit-restart --mock-sheets --diagnostic-file /path/outside/disposable-lab/plan-x.jsonl
```

This runs V2 first, checks those three leads against the mock, submits three more forms concurrently and then injects 429 and 503 separately. Each fault must leave an unwritten pending job while the CRM and notification are present. After recovery, the row must match the original submission ID and CRM ID, and the same notification must remain. Expect eight new leads and eight correlated n8n notifications. The mock fault affects the whole test database. Use no other traffic. The runner clears each fault in a finally block. After an abrupt termination, check the mock_fault table and clear only the reserved synthetic fixture before resuming.

[Mock results](docs/sheets/results.md) cover isolated recovery tests. [Live validation](docs/sheets/live.md) covers the separate, file-authorized Google run and API readback.

## Historical: CRM V2 initial review on 2026-12-26

| Check | Result |
| --- | --- |
| Python unit tests | 9 passed. The Mailpit evidence check now requires one complete line for each exact ID. The new fractional-ID regression failed against the prior verifier before the fix. |
| SQLite integration | 5 passed. A simulated SMTP refusal after a real temporary SQLite commit leaves the outbox pending. A simulated recovery preserves the CRM row and ID. |
| PHP plugin | Plugin and harness lint passed. Seven isolated runtime cases exercised dispatch and retry with matching, mismatched, or missing acknowledgement fields and a connection refusal. |
| Published workflow gate | Offline fixture accepted the reviewed flow and rejected an extra active workflow and validator drift. Read-only inspection of the existing lab found both blockers. |
| Live CF7, replay, outage and SMTP failure | **BLOCKED.** Two workflows were active, the published CF7 validator differed from the checked-in workflow, and the effective n8n SMTP host and port could not be verified. Zero live submissions or service fault injections. |

The prior SMTP fallback could report PASS after a simulated connection refusal. The follow-up adds the SMTP fault case to the runner. The original lab remains blocked by published workflow and routing checks, and its existing Mailpit container lacks persistent storage.

## Historical follow-up evidence

- The expanded offline suite passed 17 tests. Ten isolated PHP cases passed, including failure to persist, interruption after persistence, and delivered replay.
- A clean WordPress and MariaDB pair on a disposable network with no external route seeded the same form twice. The form rendered with the selected theme. A real MariaDB query confirmed `PENDING` before the HTTP stub was called.
- Disposable Mailpit rejected connections while stopped and retained the original message ID after restart. This checked the restart mechanism independently of CF7 and n8n. The combined live E2E scenario is still **BLOCKED** in the original lab.


## Historical independent workflow and diagnostic follow-up

The isolated live retest at `b6b490791c06783af7fcaa1b7809f8f1c1755907` reached n8n but failed before DELIVERED. The exact failed node was not preserved. Static inspection and a synthetic JavaScript fixture confirmed the checked-in validator rejected a correctly configured non-default secret. The IF v2 node also used legacy condition parameters, the CRM HTTP node suppressed non-success responses, and the SMTP text contained escaped rather than actual newlines. These have been corrected in the review branch. The publish gate now compares the exact node parameters and type versions; existing labs must use the latest reviewed workflow.

Independent offline verification: 21 Python tests and 14 Node tests passed. The Node fixtures cover valid, missing, wrong and inaccessible credentials; strict IF routing; HTTP failure behavior; exact email line formatting; diagnostic redaction, read-only SQLite metadata and published-workflow parameter drift. The unconfirmed live CLI exits 2 before opening service connections. No new live E2E or PHP runtime validation was performed in this environment. At that earlier point, the live result was FAIL; the final successful local E2E and owner approval above supersede that result.
