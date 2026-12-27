# Lead capture with an optional Sheets copy

A website visitor submits one form. The CRM keeps the lead, Mailpit captures the team notification, and a background worker copies the lead to a spreadsheet. If the spreadsheet is unavailable, the team can still follow up from the CRM.

**Synthetic demonstration only.** The walkthrough uses a local mock. [Separate Google Sheets validation](live.md) confirmed four physical rows. No Google account is required for this walkthrough.

[Watch the short demo](demo.mp4) · [See the measured results](results.md) · [Inspect the architecture](architecture.svg)

[Desktop form](form.png) | [Mobile form](form-mobile.png) | [Portfolio description](linkedin.md)

![Lead routing and separate retries](architecture.svg)

## Try the local demo

1. Start with a **fresh, dedicated lab**. Follow [V2 setup](../../SETUP.md) to create the local `.env` file. Before starting Compose, change `SHEETS_MODE=off` to `SHEETS_MODE=mock`. Leave all credentials for Google absent.
2. Run `docker compose up -d --build` from the repository root. Complete the WordPress, CF7 and n8n setup in the same guide. Keep the CRM and SMTP targets inside the lab. Confirm Mailpit has no relay.
3. Open the [form](http://127.0.0.1:8088/). Use **Demo Rowan**, **rowan@example.invalid**, **n8n Workflow Automation** and **Please send a synthetic quote**. Submit once.
4. Open [CRM leads](http://127.0.0.1:8000/api/leads) and [Mailpit](http://127.0.0.1:8025/). Match the CRM ID and submission ID to the message titled **New Lead Captured: Demo Rowan**. WordPress may send its own separate form email.
5. Refresh the [mock sheet](http://127.0.0.1:8000/mock-sheet) after a few seconds. Find the same submission ID. CRM lead 1 uses spreadsheet row 2 because the first row is reserved for headings. The preview shows the latest 50 jobs and totals across all mock jobs.

![Mock sheet waiting for a quota retry](quota.png)

**Waiting or writing** means the worker still has work to do. A dash in the name column means the row has not arrived yet. **Needs review** means automatic attempts stopped. Check the error before taking action.

![Mock sheet after recovery](recovered.png)

## What happens during a failure

| What you see | What the system does | What to do |
| --- | --- | --- |
| n8n offline | WordPress keeps the submission in its existing outbox. | Restore n8n and let the existing retry worker handle that ID. |
| Notification refused | The CRM record survives. WordPress keeps its job pending and the Sheets copy can complete. | Restore SMTP. Retry the pending ID and check the matching Mailpit notification. |
| Sheets quota or outage | Only the Sheets worker backs off. It reuses the same row. | Leave the form alone. Check the preview after recovery. |
| A job stays failed | A permission, configuration or row conflict stops automatic writes. Six unsuccessful attempts also stop the job. | Inspect that job and the intended row. Resolve the cause before authorizing a targeted retry. |

To inspect job status without printing lead data, run this inside the lab from the repository root.

```sh
docker compose exec -T mock-crm sqlite3 /app/data/crm_leads.sqlite3 "SELECT lead_id,state,attempts,error,datetime(due,'unixepoch') FROM sheet_jobs ORDER BY lead_id DESC LIMIT 20"
```

For an approved recovery of **one failed mock job**, substitute the verified CRM ID for 17. This grants a fresh attempt budget. Never reset a delivered row or resubmit the form to repair the mirror.

```sh
docker compose exec -T mock-crm sqlite3 /app/data/crm_leads.sqlite3 "UPDATE sheet_jobs SET state='PENDING',due=0,attempts=0,error=NULL WHERE lead_id=17 AND target='mock' AND state='FAILED'; SELECT changes();"
```

To disable the mirror, set `SHEETS_MODE=off` and run `docker compose up -d --no-deps mock-crm`. Jobs remain in the CRM volume. Re-enabling the same destination resumes eligible pending jobs. Leads captured while off and historical records are never backfilled. Stop only the services you started and preserve the volumes.

## Optional Google sandbox after approval

Use a dedicated test spreadsheet and grant access only to that file. The following configuration is for an operator after approval. Keep the standard lab on `mock`.

1. Use a disposable, unshared test workbook with a tab named exactly `Leads`. Reserve columns A through I in row 1 for `submission_id | id | created_at | full_name | email | phone | company | service_required | message`. Allocate enough rows for the highest CRM ID plus one. Use one database per tab. Keep the tab exclusive to this worker. Sorting, inserting, deleting or manually editing rows breaks the mapping.
2. Use a short-lived access token authorized only for the test file, such as a properly granted [drive.file scope](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/update). Keep the token file outside this checkout and the build context. Never put it in Git, a workflow export, a command line or the local environment file. There is no automatic token refresh.
3. Set `SHEETS_SANDBOX_ID` to the workbook ID and `SHEETS_MODE=sandbox` in the private lab environment. Use a local override file outside the repository to mount the approved token. Replace the sample path and supply this override whenever starting or updating the sandbox.

```yaml
services:
  mock-crm:
    secrets:
      - sheets_sandbox_token
secrets:
  sheets_sandbox_token:
    file: /absolute/private/path/to/sandbox-token
```

```sh
docker compose -f docker-compose.yml -f /absolute/private/path/to/sandbox.yml up -d --build --no-deps mock-crm
```

4. Verify the destination and network policy before sending any data. Use fictional form content and an `@example.invalid` email. Check one new lead against the actual row and a separate readback. Confirm the notification and check that retrying a stored ID creates no additional row. Remove the mount and restore mock or off mode after testing. The local fault runner refuses sandbox mode.

## Design and assets

The English form and delivery view use the BLACKWALL 1.0.0 palette. The lab serves the Latin web fonts locally. The typefaces are [Space Grotesk](../../wordpress/themes/cf7-lab-theme/fonts/spacegrotesk-OFL.txt) and [JetBrains Mono](../../wordpress/themes/cf7-lab-theme/fonts/jetbrainsmono-OFL.txt), distributed under the SIL Open Font License. If the optional font mount is absent, the preview uses system fonts.

## Limits and safeguards

- The CRM and queue share a SQLite transaction. A local storage failure can prevent intake. Remote Sheets calls run after commit. A successful WordPress acknowledgement covers CRM and notification delivery, independently of spreadsheet progress.
- The worker writes the same A–I range on every attempt with [RAW input](https://developers.google.com/workspace/sheets/api/reference/rest/v4/ValueInputOption). It also adds a visible apostrophe before potentially executable values, including leading spaces, control characters, invisible format characters and full-width formula operators. A phone number starting with + can therefore show an apostrophe. Original CRM fields are preserved.
- A sandbox read checks the destination first. Identical values count as delivered and conflicting values stop the job. A read and write are separate requests. Another editor can race those requests. Do not share the tab with other writers.
- One worker per lab. Temporary transport errors and HTTP 408, 429, 500, 502, 503 and 504 receive [exponential backoff](https://developers.google.com/workspace/sheets/api/limits) starting at four seconds plus jitter, with a 64-second base cap and numeric Retry-After support. A crashed worker's claim expires after 60 seconds. Missing tokens, 401 and 403 need operator attention. Invalid mode or workbook ID disables new jobs and logs an error.
- This is a local reference implementation. The mock stores rows in SQLite and simulates provider status codes. It cannot verify Google's OAuth grants, cell rendering or live quotas. SMTP may duplicate if a server accepts mail but loses the acknowledgement. A new form submission gets a new ID. Keep all records synthetic and keep the unauthenticated lab off public networks.
