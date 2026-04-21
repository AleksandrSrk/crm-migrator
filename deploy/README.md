## Production deploy (Cloud.ru VM)

This repo ships:
- FastAPI backend (widget API + amo webhooks receiver)
- Postgres
- Caddy reverse-proxy (HTTPS via Let's Encrypt)

### Required before deploy
- DNS: `PUBLIC_HOST` (e.g. `crm.alfa-1.ru`) points to VM public IP
- VM security group: allow inbound TCP 80/443, and SSH from your IP range

### Quick start (on server)
1) Put project into `/opt/crm-migrator/repo`
2) Create `/opt/crm-migrator/repo/.env` (copy from `.env.example`)
3) Run:

```bash
cd /opt/crm-migrator/repo/deploy
PUBLIC_HOST=crm.alfa-1.ru docker compose -f docker-compose.prod.yml up -d --build
```

### Notes
- Only ports 80/443 are exposed publicly (Caddy). App and Postgres are internal.
- Webhooks destination should be:
  `https://PUBLIC_HOST/amocrm/webhook?secret=AMOCRM_WEBHOOK_SECRET`

