# Existing local lab

[Repository configured in Git](https://github.com/Jk-7bod7/wordpress-cf7-n8n-crm-integration-lab) · [Tests](TESTING.md)

Use the existing checkout and provisioned volumes. The live runner targets this Windows Docker Desktop lab with a local Docker context, Docker CLI on PATH and Python 3.11+. It does not bootstrap a fresh installation. The offline suites need Python only.

| Service | Local binding | Internal destination |
| --- | --- | --- |
| WordPress with active CF7 and integration plugin | http://127.0.0.1:8088/ | wordpress:80 |
| n8n | http://127.0.0.1:5678/ | http://n8n:5678/webhook/cf7-intake |
| Mock CRM | http://127.0.0.1:8000/health | http://mock-crm:8000/api/leads |
| Mailpit | http://127.0.0.1:8025/ and 127.0.0.1:1025 | mailpit:1025 |
| MariaDB | internal only | db:3306 |

From the lab directory, record the initial container states with `docker compose ps -a`. Use `docker compose start` only for a reserved, already provisioned lab. Confirm the home page has a single CF7 form and the required seven-node workflow is published. The active workflow can differ from the JSON on disk. Check that the CRM environment points at the internal service, the SMTP credential targets mailpit on port 1025 and no external relay or webhook is enabled. Do not send while verification is incomplete.

After testing, stop only services started for this run using `docker compose stop <service names>`. Preserve all volumes, existing records and unrelated containers. Restore Docker Desktop only if it was started for this test and no other workloads are running.
