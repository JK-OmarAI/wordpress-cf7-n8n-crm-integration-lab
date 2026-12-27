# BLACKWALL release quality gate v1.0.0
For each project, mark PASS, FAIL, BLOCKED, or N/A and give evidence/reason. Required applicable gates must PASS; blocked and failed gates prevent READY. N/A must be explained. Use actual project commands, not arbitrary tools.

| Gate | Required evidence |
|---|---|
| Scope & baseline | Commit/branch and baseline results; clear requirements and actual changed files |
| Functionality | Main use cases, regression and relevant bad/edge inputs, expected/observed results |
| Build & maintainability | Build/lint/type/test commands appropriate to stack; no new critical regressions |
| Integration & recovery | Real integration or explicitly labeled isolated simulation; failures, retry/idempotency/concurrency as applicable |
| Security & privacy | Input/auth/config/secrets/dependencies checks; sanitized test data and artifacts |
| UX & brand | Actual screenshots; desktop/mobile, keyboard, contrast/readability, error/loading/empty states where relevant; brand tokens or documented exception |
| Documentation | README setup/test/demo, truthful status, requirements and limitations |
| Portfolio evidence | Preview matches tested state; accurate project type, authorship, screenshots and links; no client or performance fabrication |
| Approval | Reviewable diff and handoff; JK explicitly approves any public push, post, production deployment or client contact |

## Handoff
Project/version/branch/commit; what changed; exact files and artifacts; commands + counted results where measurable; explicit failed/blocked/skipped checks; risk/limitations; rollback path; next step; publication status. A quality gate is not proof of perfection, nor a substitute for human review.
