# TaxSync AI - backend v2.2

Reads Form 16 (Part A + B), Form 26AS and bank statements, then compares the old and new tax regime
for AY 2026-27. Flask API + background model worker + encrypted storage.

## Run

| Where | Command | Notes |
|---|---|---|
| Laptop (dev) | `python app.py` | SQLite, keys created in `.env` automatically, frontend via `npm run dev` |
| Laptop, one server | `cd ..\frontend; npm run build` then `python serve.py` | waitress serves API **and** the built frontend on :5000 |
| Server | `docker compose up --build -d` (project root) | PostgreSQL + app, models mounted read-only |

Models load in the background (~15-20 s); `/api/health` shows `"models": "loading" -> "ready"`.
API docs: **http://127.0.0.1:5000/api/docs**

## How it works

```
POST /documents --> files encrypted to uploads/<case>/ --> Job row (queued) --> 202 at once
                                                                  |
                         job-worker thread (one, models in memory) v
           OCR -> CNN + keywords -> LayoutLMv3 + spaCy -> Part B rules -> validation
                 |  progress written to the Job row  |
browser  <-- GET /api/jobs/<id>/events (Server-Sent Events, polling fallback)
```

## Security

- Accounts: scrypt password hashes, JWT in an **httpOnly, SameSite=Lax** cookie (HTTPS-only in production),
  `Authorization: Bearer` for scripts. Cookie writes need the `X-Requested-With` header (CSRF).
- Every case belongs to one user; anyone else gets 404 (not 403, so case ids reveal nothing).
- **Encrypted at rest** (Fernet/AES): document records, file names, deductions, tax results, uploaded files.
  `ENCRYPTION_KEY=new,old` rotates keys without losing data.
- Rate limits (login 10/min, uploads 60/h, everything 600/h), upload checks (type by content, size,
  page/pixel limits), security headers + CSP, `Cache-Control: no-store` on the API.
- **Retention**: cases and files are deleted automatically after `RETENTION_HOURS` (default 24);
  users can delete their account and all data (`DELETE /api/auth/me`).
- Audit log without personal data (`/api/admin/audit`, admins only: `python scripts/make_admin.py you@mail`).
- Logs mask PAN, TAN and long numbers; JSON logs with request ids in production.

## Privacy (DPDP Act 2023) and 2-step login

- Registration needs consent to the privacy notice (`GET /api/privacy/notice?lang=hi`); every consent change is a
  new row (`GET /api/me/consents`). The optional "model improvement" consent can be withdrawn at any time.
- `GET /api/me/data` downloads everything stored about the user, decrypted. `DELETE /api/auth/me` returns a
  report of what was deleted. Set `GRIEVANCE_CONTACT` in `.env`.
- 2-step login with any authenticator app (TOTP): Settings page, 8 one-time recovery codes, replay-protected.
- Forgot password: the login page sends a 30-minute, single-use link (SMTP settings in `.env`; without them, in
  development the link is printed in the backend window). On the server itself:
  `python scripts/reset_password.py you@mail.com` (add `--turn-off-2fa` if the phone is lost too).

## Corrections -> retraining

```
user corrects a field --> Correction row (field, model confidence, which model) - always, no personal data
        with consent  --> sample-worker: stored file -> OCR -> page labelled (BIO) -> encrypted sample
python scripts/export_training_data.py --mask      training_data/<date>/ (LayoutLMv3 jsonl + images, spaCy jsonl + .spacy)
python scripts/retrain_spacy.py    --data training_data/<date> --base-data <original spaCy data>
python scripts/retrain_layoutlm.py --data training_data/<date> --base-data <original LayoutLMv3 data>
```
New models go to `models/*_retrained_<date>` and are saved only if the held-out score did not drop.

## Model monitoring

Every document read adds one anonymous `model_runs` row (no user, no values). Admins see
**Model health** in the app (`GET /api/admin/models?days=7`): per document type, the fields users correct most,
per day, and alerts (confidence drop = data drift, many corrections of one field, unsure document types).
Prometheus: `taxsync_field_confidence`, `taxsync_corrections_total`, `taxsync_partb_checks_total`, ...

## Faster LayoutLMv3 (ONNX)

`python scripts/export_layoutlm_onnx.py --quantize --pdf <a real document>` exports `models/layoutlmv3/onnx/`,
checks that it gives the same labels as PyTorch and measures the speed. With `LAYOUT_BACKEND=auto` (default)
the server uses the recommended file; `/api/health` shows `layout_runtime`.

## ITR-1 draft

`GET /api/cases/<id>/itr1?regime=new` (and `/itr1/file`): ITR-1 JSON for the department's utility, eligibility
and what the user must still fill in (address, bank account, verification). Put the official AY 2026-27 schema
in `taxsync/itr/schema/` to validate every draft against it.

## PostgreSQL and e-mail

- PostgreSQL: create a user + database, set `DATABASE_URL=postgresql+psycopg2://...` in `.env`, then
  `python scripts/copy_sqlite_to_postgres.py` copies the SQLite data across once (tables are created
  automatically). `/api/health` shows `"database_engine"`. Tests on PostgreSQL:
  `TEST_DATABASE_URL=postgresql+psycopg2://.../empty_db python -m pytest tests` (all pass on PostgreSQL 16).
- E-mail: `SMTP_*` in `.env` (or `BREVO_API_KEY` where SMTP is blocked), check with
  `python scripts/check_email.py you@gmail.com`.

## Accounts and e-mails (v2.2)

- **E-mail verification**: with e-mail set up, new accounts get a confirmation link and cannot log in before they
  open it (`REQUIRE_EMAIL_VERIFICATION`). Accounts that existed before count as confirmed; a password reset
  also confirms the address.
- **Sessions**: every login token carries the user's session version. Changing the password (Settings), a reset,
  or "Log out of all other devices" raises it, so every other device is logged out at once. The 2-step ticket
  and reset/verify links can never be used as a login token.
- **E-mails** (only with real e-mail, never with amounts or PAN): new-login alert, "documents ready",
  "password changed", ITR deadline reminders (`ITR_DEADLINES`, `REMIND_DAYS_BEFORE`; once per deadline,
  `python scripts/send_reminders.py --dry-run | --test you@gmail.com`). Users switch each one on/off in Settings.
- **Admin → Users** (`/api/admin/users`): every account with counts; delete test accounts (admins and yourself are
  protected). `ADMIN_EMAILS` makes accounts admins on login (hosted servers without a shell).
- **Why this result?** `tax.explain` in every result: the comparison as steps (income, standard deduction,
  deductions, taxable income, slabs, 87A rebate / marginal relief, surcharge, cess, result) - the app words them
  in English or Hindi.
- **Export**: `GET /api/cases/<id>/export?format=xlsx|csv` - every value read + the tax comparison
  (formula injection blocked).

## Online and CI

- Free hosting (Hugging Face Space + Neon PostgreSQL + Brevo e-mail): see `DEPLOY.md` in the project root.
- GitHub Actions (`.github/workflows/ci.yml`): backend tests on SQLite and PostgreSQL, web app build, browser tests.
- Browser tests (Playwright, `frontend/e2e/`): `cd ..\frontend; npm run build; npx playwright install chromium;
  npm run test:e2e` - they start `scripts/e2e_server.py` (temporary database, fake models, no e-mail).

## Operations

- `alembic upgrade head` runs at start-up; new migration: `alembic revision --autogenerate -m "..."`.
- Prometheus metrics at `/metrics` (localhost only, or `Authorization: Bearer $METRICS_TOKEN`).
- Settings: see `.env.example`. Production keys: `python scripts/gen_keys.py`.

## Tests

`python -m pytest tests -q` (fake and tiny models, ~1 min, never sends real e-mail even with SMTP in `.env`),
`npm run test:e2e` in `frontend` (browser) and `python scripts/test_api.py` (real models, full API flow).
