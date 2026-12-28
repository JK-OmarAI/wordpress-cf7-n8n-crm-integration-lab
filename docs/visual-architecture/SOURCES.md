# WordPress to CRM · implementation map

A saved lead can still lose its receipt. WordPress retries the same submission ID.

Based on `bdb7744a4783e7e6367cca78ed39fc1223d38917`. These diagrams summarize selected source paths. They do not certify a deployed environment.

| Diagram | PNG | Editable SVG |
| --- | --- | --- |
| Workflow Light | [Open](workflow-light.png) | [Edit](workflow-light.svg) |
| Workflow Dark | [Open](workflow-dark.png) | [Edit](workflow-dark.svg) |
| Architecture | [Open](architecture.png) | [Edit](architecture.svg) |
| Linkedin | [Open](linkedin.png) | [Edit](linkedin.svg) |

[Shared diagram data](diagram.json) defines the labels, order, branches and source keys for both themes. The SVGs retain text. The PNGs preserve the intended typography.

## Reading the arrows

The rows below pair each transition with its implementation references. Numbers refer to the source table. Dashed connectors show conditional paths or related outcomes.

| View | From | To | Condition or operation | Sources |
| --- | --- | --- | --- | --- |
| Workflow | CF7 form | n8n checks | Auth and fields | 1, 2 |
| Workflow | n8n checks | Mock CRM | Insert or replay | 2, 3 |
| Workflow | Mock CRM | Notify Mailpit | n8n sends receipt | 1, 2, 3 |
| Branch | CF7 form | Abort form | Save fails · No dispatch | 1 |
| Branch | n8n checks | Error reply | Invalid · 400, 401 or 503 | 2 |
| Branch | Mock CRM | CRM conflict | Same ID, new data · HTTP 409 | 3 |
| Branch | Notify Mailpit | Retry pending | No valid receipt · Fail on attempt 5 | 1, 2 |
| WordPress and n8n | CF7 outbox | n8n webhook | Validate the form | 1, 2, 3 |
| WordPress and n8n | n8n webhook | FastAPI + SQLite | Keep one lead | 1, 2, 3 |
| Receipt path | CRM result | n8n + Mailpit | Capture notification | 1, 2 |
| Receipt path | n8n + Mailpit | PHP outbox | Check both IDs | 1, 2 |
| Optional mirror | SQLite job | Sheet worker | Claim a fixed row | 3, 4 |
| Optional mirror | Sheet worker | Mock or sandbox | Copy synthetic data | 3, 4 |
| Overview | Capture the form | Recognize a retry | The mock CRM reuses the original lead. | 1, 2, 3 |
| Overview | Recognize a retry | Check the receipt | A lost reply leaves the submission pending. | 1, 2, 3 |

## Source references

| Key | Responsibility | Files at the reviewed revision |
| --- | --- | --- |
| 1 | WordPress outbox | [wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php L132–263](../../wordpress/plugins/cf7-n8n-integration/cf7-n8n-integration.php#L132-L263) |
| 2 | Workflow | [n8n/workflow.json L1–221](../../n8n/workflow.json#L1-L221) |
| 3 | Mock CRM | [crm/app.py L91–108](../../crm/app.py#L91-L108) · [crm/database.py L64–92](../../crm/database.py#L64-L92) |
| 4 | Sheet jobs | [crm/sheets.py L43–164](../../crm/sheets.py#L43-L164) · [crm/app.py L29–37](../../crm/app.py#L29-L37) · [crm/database.py L7–17](../../crm/database.py#L7-L17) |

## Boundaries

- **WordPress and n8n** — A matching replay reuses the row. Reusing the ID with different lead data causes a conflict.
- **Receipt path** — Only a matching COMMITTED reply and a positive lead ID mark delivery. Mail can repeat.
- **Optional mirror** — Off by default. Transient failures can retry. Occupied rows fail without overwriting data.
