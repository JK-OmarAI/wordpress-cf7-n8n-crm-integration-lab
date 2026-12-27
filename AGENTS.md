<!-- BLACKWALL-STANDARD:BEGIN -->
# BLACKWALL Standard v1.0.0 — agent operating rules
Owner: Omar Mohamed (JK). Apply to BLACKWALL-owned projects; preserve a client's authorized identity and project constraints. Follow the user's explicit instructions, law, licenses, and permissions.

## Work rules
- Reuse first. Inspect existing instructions, repo status, architecture, tests, and current functionality; do not overwrite unrelated work, discard changes, switch branches unexpectedly, or rebuild working systems solely for style.
- For existing projects, record a baseline, preserve contracts and data, then improve in small reversible changes. Respect local AGENTS instructions and project-specific requirements; flag conflicts instead of silently overriding them.
- Use evidence, not invention. Never describe a lab/demo as client work or claim unverified deployment, metrics, tests, features, revenue, or readiness.
- Use original/licensed assets and sanitized test fixtures. No secrets, real client data, personal data, production credentials, or confidential logs in source, screenshots, posts, or handoffs.
- No payment, public publishing, deployment to production, public push, client contact, account changes, destructive action, or sensitive permission change without JK's explicit approval. Local preparation/testing is allowed; do not bypass approval.

## Visual identity (BLACKWALL-owned user-facing work)
- Default: restrained obsidian/crimson, clear grid and spacing, readable typography, meaningful data hierarchy, consistent interactive states. Use central tokens; never blanket every surface with red. Keep semantic colors and do not rely on color alone.
- Reference palette: background #060608; graphite #0d0e12; surface #13151b; hover #181b22; primary text #f4f4f6; secondary #b4b9c4; muted #848b99; crimson #c81e2b; readable crimson #f05661. Use readable accent on dark backgrounds; check contrast of actual foreground/background pairs.
- English: Space Grotesk; Arabic: Cairo with correct RTL and shaping; code/numeric technical text: JetBrains Mono. Use safe fallbacks and already licensed/self-hosted fonts where suitable.
- Show a project's actual functionality and its own distinct art/screenshots with the same visual language. Avoid fake dashboards, excessive neon, unreadable tiny labels, generic stock imagery, and decorative copy. No invented trademark/partner claims. Use project titles and approved BLACKWALL/JK attribution tastefully; do not watermark a client interface.
- Do not force a UI onto backend/CLI/library projects. Apply identity to their README, architecture diagram and evidence assets instead.

## Engineering and release
- Scope changes to actual requirements; validate input, error paths, access control, secrets, dependency safety, and privacy as applicable. Preserve backward compatibility or document and test migrations.
- Run the repo's real build/lint/type checks/tests. Test important normal and failure paths, regressions, empty/loading/error states, responsive and keyboard behavior when UI exists. For public evidence, verify sanitized screenshots/recordings match the tested state.
- Report precise commands, results, environment, commit/diff state, limitations, and remaining risks. Never mark skipped/unavailable tests as passed. Use PASS / FAIL / BLOCKED / N/A with rationale, not imaginary percentages.
- Read the bundled BRAND_GUIDELINES, ENGINEERING_STANDARDS, QUALITY_GATE and SECURITY_STANDARDS when present under .blackwall/standards/v1.0.0/; use its design-tokens.json. If the bundle is missing, use these core rules and disclose the missing material.
- Before a release, prepare a reviewable handoff: changes, screenshots/log evidence, exact test results, README/setup instructions, unresolved issues, and approval status. A failed or blocked required gate means not release-ready. No publication without JK.
<!-- BLACKWALL-STANDARD:END -->

## CRM lab scope

- Extend this lab in place. Preserve the WordPress outbox, n8n acknowledgement contract, CRM submission IDs and Mailpit routing. Use synthetic data only.
- Follow SETUP.md, TESTING.md and docs/sheets/README.md. Keep Sheets off by default. Never treat mock evidence as Google verification. Do not run failure tests on a shared installation.
- Keep the BLACKWALL 1.0.0 references under .blackwall/standards/v1.0.0 intact. Preserve the parent workspace instructions and any unrelated local work.
