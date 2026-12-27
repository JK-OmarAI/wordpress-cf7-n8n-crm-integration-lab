# Visual system v1.0.0
## Source of truth
Core color and font values are copied from the existing BLACKWALL hub source, src/index.css, blob f808d6644c8f20bb7af283efcb917f21bf816a14 (read 2026-12-27). Live deployed appearance was not inspected. New design recommendations are intentional extensions, not claims about existing branding.

## Identity
- Brand: BLACKWALL; owner: JK / Omar Mohamed. For public work use existing approved names, logo and attribution; do not invent brand claims or a new logo without review.
- Use color roles from design-tokens.json. Crimson is an accent, not the primary text. Use bright crimson for readable short accent labels on dark surfaces; verify contrast with actual rendered backgrounds. Keep functional success/warning/error distinct and use icons or words alongside color.
- Space Grotesk for English, Cairo for Arabic, JetBrains Mono for code/technical data; retain font licenses and use fallbacks. Arabic uses proper direction and no forced letter spacing. Prefer a calm dark interface, strong hierarchy, generous whitespace, subtle borders; restrained atmospheric effects only. Avoid unnecessary gradients, glowing text and animation. Respect reduced motion.
- Use shared components for cards, inputs, tables, buttons, focus rings, dialogs, loading and error states. A compact responsive dashboard may differ from a marketing page. Prefer responsive layouts using semantic HTML/accessible native components.
- Art direction: project-specific, authentic content; consistent frame, margins, typography and color treatment. Do not copy another project's cover, include fake metrics or expose credentials. Use the actual product screenshot where available; labels, units and outcomes must be legible.
- Suggested portfolio export: 1200x627 px cover (landscape), with separate native-resolution screenshots; optionally 1080x1080 square or 1080x1920 vertical. These are working template sizes, not claims of platform requirements. Test crop and readability.
- Signature: restrained BLACKWALL label and authorship when appropriate, not a distracting watermark. Do not brand client products without permission; personal/religious publishing remains separate.
