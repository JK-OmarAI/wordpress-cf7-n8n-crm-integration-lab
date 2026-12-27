# Security and privacy v1.0.0
- Never introduce or disclose secrets, production keys, tokens, private URLs containing credentials, private customer data or personal identifiers. Use .env.example placeholders and appropriate ignored config.
- Use least privilege, explicit authorization, safe secret storage, input validation, parameterized access, and secure error handling. Do not weaken existing protections for a demo.
- Test integrations in isolation with synthetic data or explicitly authorized sandbox. Do not call paid services, send production mail or mutate live data during tests unless specifically authorized.
- Review dependencies, licenses, config, logging and generated screenshots for exposure; note limitations of scans and avoid false claims of security.
- No public push, production deployment, posting, paying, contacting third parties, destructive actions, or permission escalation without explicit user authorization. If a serious issue appears, stop release, report it and propose a fix.
