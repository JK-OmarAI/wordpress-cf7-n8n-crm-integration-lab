# Lead capture that survives a spreadsheet outage

I built a local WordPress and n8n lab to answer a practical question. If a spreadsheet hits its quota, can the team still receive the lead?

The form saves each enquiry before sending it. The CRM records it once per submission ID, Mailpit captures the notification, and a separate worker retries the spreadsheet copy in the same row.

In one isolated run, eight synthetic leads produced eight CRM records, eight matching notifications and eight mock spreadsheet rows. I tested concurrent submissions, replay, SMTP failure and simulated Sheets quota and outage errors.

In a separate private Google Sheets test, I dropped a successful write response locally. The worker checked the existing row before retrying. The Sheets API confirmed four rows for four leads, with all eight formula-like values stored as text.

Built with Contact Form 7, n8n, FastAPI, SQLite, MariaDB and Docker. Independent BLACKWALL lab by JK.

---

**Suggested image order** — [Cover](cover.png), [Form](form.png), [Quota retry](quota.png), [Recovery](recovered.png), [Live API report](live-rows.png). [Mobile view](form-mobile.png) and [36-second demo](demo.mp4) are also available. Draft only.

**Cover alt text** — BLACKWALL lead capture lab with the WordPress enquiry form and three destinations, a CRM, a local inbox and a mock spreadsheet.
