# Engineering v1.0.0
1. Inspect repo state and instructions. Identify objective, constraints, existing tests and behavior; record baseline before edits.
2. Keep scope tight and reversible. Reuse tested modules, keep API/DB compatibility, and document changes. Avoid speculative features or unnecessary dependencies. Use configuration and environment variables for environment-specific settings.
3. Validate input, authorization and error handling; consider malformed input, timeout, retry, concurrency, replay/idempotency and recovery where relevant. Never fake integration results; mock environments must be labeled.
4. Maintain clear names, maintainable architecture, reproducible install/run/test commands, and meaningful automated tests. Keep generated/cache/output files out of source unless deliberate.
5. For UI, test core flows at small and wide layouts, keyboard/focus, accessible labels, contrast, loading/empty/error states, real data display and reduced motion. For performance, record measured environment and results only, never fabricate a score.
6. For backend/automation projects, demonstrate real supported workflows with sanitized requests, outputs, failure/recovery and defined boundaries. Do not turn a backend into a fake product interface.
7. For documentation, write what the project solves, actual implementation, prerequisites, setup, how to test, verified results, demo limitations, security considerations and release status. Distinguish roadmap from delivered features.
8. Preserve existing git work. Inspect diff and do not reset, force-push, or overwrite unrelated files. Local commit only if authorized by current task; public push, merge and deploy require explicit authorization for that action.
