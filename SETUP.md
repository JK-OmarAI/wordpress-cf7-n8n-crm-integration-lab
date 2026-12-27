# Run the local CRM demo

[Repository configured in Git](https://github.com/Jk-7bod7/wordpress-cf7-n8n-crm-integration-lab) · [Tests](TESTING.md)

Use Docker Engine or Docker Desktop with Compose v2 and Python 3.11+. The offline Python suites need no Docker services.

| Service | Local binding | Internal destination |
| --- | --- | --- |
| WordPress with active CF7 and integration plugin | http://127.0.0.1:8088/ | wordpress:80 |
| n8n | http://127.0.0.1:5678/ | http://n8n:5678/webhook/cf7-intake |
| Mock CRM | http://127.0.0.1:8000/health | http://mock-crm:8000/api/leads |
| Mailpit | http://127.0.0.1:8025/ and 127.0.0.1:1025 | mailpit:1025 |
| MariaDB | internal only | db:3306 |

For the [optional Sheets walkthrough](docs/sheets/README.md), choose mock mode before starting the stack. Default mode keeps spreadsheet delivery disabled.

## Fresh demo

1. Use a fresh clone on a local Docker context where the listed ports and the fixed `cf7_lab_*` Docker names are free. Run commands from the repository root. Create `.env` from `.env.example` with unique local values using the following command. It refuses to overwrite an existing file.

   ```sh
   python -c "from pathlib import Path; from secrets import token_urlsafe; keys={'DB_PASSWORD','DB_ROOT_PASSWORD','WEBHOOK_SECRET','N8N_ENCRYPTION_KEY'}; lines=Path('.env.example').read_text().splitlines(); f=Path('.env').open('x'); f.write(chr(10).join(k+'='+token_urlsafe(24) if (k:=line.split('=',1)[0]) in keys else line for line in lines)+chr(10)); f.close()"
   docker compose up -d --build
   ```

2. Open WordPress at `http://127.0.0.1:8088/` and complete the initial installer with a local admin account. Run `python -B scripts/setup_wordpress_cf7.py --fresh-lab`. The script activates the bundled plugins, creates the lab form and outbox, and configures WordPress to use the same webhook secret as the Compose n8n service. Compose requires a nonempty `WEBHOOK_SECRET`; the n8n validator reads the configured value and has no hardcoded fallback. Never print or commit the value. Reload the home page and confirm that the Lead Intake Form is visible.
3. Open n8n at `http://127.0.0.1:5678/` and finish local owner setup. Import `n8n/workflow.json` into a workflow. In **Send Mailpit Notification**, create or select an SMTP credential named **Mailpit Local SMTP** with host `mailpit`, port `1025`, blank authentication, and SSL/TLS disabled. Save and publish this workflow as the only active workflow. For an existing lab, re-import/re-publish the reviewed JSON and verify the actual active version before testing; the gate checks node parameters and versions as well as the graph. Confirm the HTTP Request node targets `http://mock-crm:8000/api/leads` and there is no Mailpit relay.
4. Check `http://127.0.0.1:8000/health` and the Mailpit inbox at `http://127.0.0.1:8025/`. Verify the live route before using a unique synthetic name and an `example.invalid` email in the form. Compare the matching CRM row and notification. For automated fault tests, follow [TESTING.md](TESTING.md).

Mailpit in the fresh demo stores messages in the dedicated `cf7_lab_mailpit_data` volume, which lets the fault test restart it while preserving the inbox.

## Existing lab

Record the initial states with `docker compose ps -a`. Use `docker compose start` for a reserved, provisioned lab. Verify the home page has one CF7 form, only the reviewed workflow is published, and all effective destinations are local. A previously created Mailpit container with in-memory storage does not qualify for the SMTP fault test. Preserve its inbox and use a fresh or separately migrated persistent lab for that test.

After testing, stop only services started for this run using `docker compose stop <service names>`. Preserve all volumes, existing records and unrelated containers. Restore Docker Desktop only if it was started for this test and no other workloads are running.
