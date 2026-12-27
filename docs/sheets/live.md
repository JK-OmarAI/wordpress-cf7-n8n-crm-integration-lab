# Google Sheets sandbox validation · 27 December 2026

**PASS for the synthetic sandbox.** Four Contact Form 7 submissions reached the local CRM through n8n. Four distinct n8n notifications arrived in Mailpit. The Google Sheets API returned the header and exactly four data rows in `Leads!A1:I1000`. All 36 exported fields matched the expected CRM values after export escaping.

[Sanitized worker and delivery log](live-result.json) · [Setup](README.md) · [Separate local recovery tests](results.md)

## How the run was checked

1. Use the [sandbox setup](README.md#optional-google-sandbox-after-approval) with a fresh database and a dedicated, header-only tab. The operator selected only the private workbook through file-scoped OAuth. Check the published n8n graph, SMTP destination and internal network before submitting. Only the CRM container had external network access.
2. Submit one synthetic form and three more in parallel with distinct names. Match each WordPress submission ID to its CRM record and Mailpit notification. Replay the first stored payload through WordPress. The original CRM ID and notification ID remained unchanged.
3. Observe the worker's row reads and RAW writes. A disposable test wrapper discarded the successful nine-cell response for row 2 by raising a local timeout after the real PUT returned. The second attempt read the same values and skipped the write. The other three jobs succeeded on their first attempts.
4. Read the range independently with the Sheets API using `valueRenderOption=FORMULA`. Compare every row by CRM ID and submission ID. Request grid data for A2:I5 and inspect both `userEnteredValue` and `effectiveValue` in columns G and I. All eight values were strings with literal leading apostrophes. No formula cells were found in those columns. The CRM retained the original `@Fixture` and `=1+2 synthetic` values.

| Check | Observed |
| --- | --- |
| Unique IDs after one replay | 4 WordPress, 4 CRM, 4 n8n notifications |
| Worker calls excluding independent verification | 5 GET, 4 RAW PUT, one PUT per physical row |
| Sheet job attempts in CRM ID order | 2, 1, 1, 1. All delivered |
| Physical rows | 2–5, no duplicate submission IDs |

These screenshots show reports rendered from the API and local delivery evidence. The private Google interface and credentials are excluded.

![Sheet readback with escaped text and matching IDs](live-rows.png)

![CRM, Mailpit and Sheets job correlation](live-delivery.png)

## Limits and cleanup

The timeout was injected locally. No Google quota error or outage was induced or observed. HTTP 429, HTTP 503, SMTP interruption and n8n interruption were tested separately in an isolated local lab. Email remained local. This is a single-writer test with short-lived credentials. It does not establish production throughput, automatic renewal or protection from concurrent human edits.

The live operator harness and its credentials are excluded. The repository's fault runner refuses live destinations. The disposable lab was removed and the temporary token file deleted. The four synthetic rows remain for review. Keep the mirror off or use mock mode for ordinary use. To roll back, stop the worker and restore the prior application version with its matching database backup. Preserve pending jobs for reconciliation.
