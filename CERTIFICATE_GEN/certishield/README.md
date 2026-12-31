# CertiShield — Institutional Certificate Registry

CertiShield is a Flask web application for issuing, signing, storing and verifying academic certificates.
Every issued certificate receives a unique ID, a canonical JSON payload signed with **RSA-2048 / RSA-PSS / SHA-256**
using the institution's private key, and a printed QR code that links to the public verification page.
Any change to a stored record invalidates the signature, so tampering is detected on verification.

---

## Features

- **Public verification** — enter a certificate ID or scan the QR code on a certificate (`/verify`, `/verify/<ID>`).
- **Single issuance** — `/certificates/new` with validation (matric format, academic year, date issued, duplicates).
- **Bulk issuance** — upload an `.xlsx` workbook; rows are validated independently and per-row errors are reported.
- **Signed PDFs** — landscape A4 certificate with institution header, QR code, verification URL, seal placeholder,
  rendered with ReportLab and downloadable per record.
- **Excel + ZIP exports** — filtered exports of records (`.xlsx`) and PDFs + manifest (`.zip`).
- **Searchable registry** — paginated list with filters for faculty, department, year and issuance source.
- **Audit trail** — every login, issuance and verification attempt (with IP and outcome) is logged.
- **JSON API** — `/api/*` endpoints for health, login, certificates, verification and audit logs.
- **Hardening** — CSRF protection on all POSTs, password hashing with bcrypt, session cookie flags,
  25 MB upload limit, bound SQL parameters, login-required admin pages.

---

## Tech stack

| Layer | Technology |
|---|---|
| Web framework | Flask 3, Flask-WTF (CSRF), Werkzeug |
| Database | SQLite via SQLAlchemy 2 + explicit schema (`instance/schema.sql`) |
| Cryptography | `cryptography` (RSA-PSS signing), `bcrypt` (password hashing) |
| PDF / QR | `reportlab` (PDF), `qrcode` + `Pillow` (QR images) |
| Excel | `openpyxl` |
| Server | Flask dev server (development) / `waitress` (production) |
| Tests | `pytest` |

Python **3.10+** is required (developed and tested on Python 3.14 on Windows).

---

## Project structure

```text
certishield/
├── app/
│   ├── __init__.py          # Flask application factory, routes, auth, API
│   ├── config.py            # Configuration loaded from environment / .env
│   ├── repositories.py      # Data access + issue_certificate / verify_certificate
│   ├── models/
│   │   └── administrator.py # Administrator model wrapper
│   ├── services/
│   │   ├── crypto_service.py     # RSA-2048 keys, signing, bcrypt hashing
│   │   ├── database_service.py   # Engine, SQLite pragmas, schema creation
│   │   ├── pdf_service.py        # Certificate PDF renderer
│   │   ├── qr_service.py         # Verification QR generator
│   │   └── bulk_service.py       # Excel import parsing, templates, ZIP/Excel exports
│   ├── utils/
│   │   ├── helpers.py       # Validation, canonical JSON, cert ID generation
│   │   └── validators.py    # Email / password validators
│   ├── templates/           # Jinja pages (index, login, dashboard, issue, bulk,
│   │                        # records, detail, verify, audit, base)
│   └── static/              # css/style.css, js/app.js
├── tests/
│   ├── conftest.py          # Isolated app/client fixtures
│   └── test_app.py          # End-to-end + unit tests
├── run.py                   # Entry point: `python run.py`
├── wsgi.py                  # WSGI entry: `wsgi:application` / `wsgi:app`
├── requirements.txt
├── .env.example
└── .gitignore
```

Runtime data (created on first start, gitignored):

| Path | Purpose |
|---|---|
| `instance/certishield.db` | SQLite database |
| `instance/schema.sql` | Generated schema snapshot |
| `secure_keys/institution_private_key.pem` | RSA private key — **keep secret** |
| `secure_keys/institution_public_key.pem` | RSA public key |
| `generated_certificates/<CERT_ID>.pdf` | Issued PDFs |
| `uploads/` | Reserved for uploads |

---

## Quick start (Windows / PowerShell)

```powershell
cd C:\Users\user\Downloads\CERTIFICATE_GEN\CERTIFICATE_GEN\certishield

# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies (a slow network may need a retry)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 3. Configure
Copy-Item .env.example .env
#    then edit .env — at minimum set SECRET_KEY, PUBLIC_BASE_URL and the admin credentials

# 4. Run
python run.py
```

Open <http://127.0.0.1:5000>.

On macOS / Linux the equivalent is `python3 -m venv .venv && source .venv/bin/activate` and then the same pip steps.

### Default administrator

The bootstrap administrator is created on first start from `.env`:

| Setting | Default |
|---|---|
| `ADMIN_BOOTSTRAP_EMAIL` | `admin@certishield.local` |
| `ADMIN_BOOTSTRAP_PASSWORD` | `ChangeThisAdminPassword!` |

Sign in at `/login`, then change the password via `POST /api/admin/password`
(current + new password, at least 10 characters with letters and numbers).

---

## Configuration

All settings are read from environment variables; `.env` is loaded automatically from the project root.

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | random per process | Flask session / CSRF signing key. **Set a fixed long random value.** |
| `SESSION_COOKIE_SECURE` | `false` | Set `true` when serving over HTTPS. |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:5000` | Base URL embedded in QR codes. **Set this before issuing certificates.** |
| `INSTITUTION_NAME` | `CertiShield Institutional Registry` | Printed on the certificate and used as PDF author. |
| `INSTITUTION_ADDRESS` | `Institutional Registry Address` | Certificate header. |
| `INSTITUTION_EMAIL` | `registry@certishield.local` | Certificate header. |
| `INSTITUTION_PHONE` | `+000 000 0000` | Certificate header. |
| `INSTITUTION_COLOR` | `#0b3d2e` | Certificate border / accent colour. |
| `INSTITUTION_LOGO` | empty | Optional path to a logo image shown in the PDF. |
| `INSTITUTION_SEAL` | empty | Optional path to a seal image (placeholder circle is drawn otherwise). |
| `INSTITUTION_REGISTRAR` | `Registrar` | Signatory label. |
| `INSTITUTION_VICE_CHANCELLOR` | `Vice-Chancellor` | Signatory label. |
| `DATABASE_URL` | `sqlite:///instance/certishield.db` | SQLAlchemy database URI. |
| `SECURE_KEYS_DIR` | `secure_keys/` | RSA key storage directory. |
| `GENERATED_CERTS_DIR` | `generated_certificates/` | Issued PDF storage directory. |
| `UPLOADS_DIR` | `uploads/` | Upload storage directory. |
| `ADMIN_BOOTSTRAP_NAME` | `System Administrator` | Bootstrap admin display name. |
| `ADMIN_BOOTSTRAP_EMAIL` | `admin@certishield.local` | Bootstrap admin login. |
| `ADMIN_BOOTSTRAP_PASSWORD` | `ChangeThisAdminPassword!` | Bootstrap admin password. |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Bind address for `run.py`. |
| `FLASK_DEBUG` | `0` | Set `1` for the Flask auto-reloader (never in production). |

> **Important:** `SECRET_KEY` defaults to a random value generated at each start. Without a fixed value in `.env`,
> sessions and login state are lost on every restart.

---

## Using the application

### Public pages

| Route | Description |
|---|---|
| `GET /` | Landing page with registry statistics and recently issued certificates |
| `GET /verify` | Verification form (`?cert_id=...`) |
| `GET /verify/<cert_id>` | Verification result for a certificate ID (URL used by QR codes) |

Verification outcomes:

| Status | Meaning |
|---|---|
| `valid` | Record found and RSA-PSS signature matches |
| `invalid_signature` | Record found but fields were altered / signature no longer matches |
| `not_found` | No certificate with that ID |

### Administrator pages (login required)

| Route | Method | Description |
|---|---|---|
| `/login` | GET, POST | Sign in |
| `/logout` | POST | Sign out |
| `/dashboard` | GET | Totals by source, recent certificates, faculty breakdown |
| `/certificates/new` | GET, POST | Issue a single certificate and render its PDF |
| `/certificates/bulk` | GET, POST | Upload `.xlsx` and issue many certificates |
| `/certificates/template.xlsx` | GET | Download the bulk import template |
| `/certificates` | GET | Search/filter records (`q`, `faculty`, `department`, `year`, `source`, `page`) |
| `/certificates/<cert_id>` | GET | Record detail with signature and live verification |
| `/certificates/<cert_id>/download` | GET | Download the signed PDF |
| `/certificates/export.xlsx` | GET | Export filtered records to Excel |
| `/certificates/export.zip` | GET | Export filtered PDFs + `manifest.txt` |
| `/audit` | GET | Recent audit log (up to 300 entries) |

### JSON API

POST endpoints require either an `X-CSRFToken` header or a valid `csrf_token` form field.
HTML pages expose the token as `<meta name="csrf-token">`; `static/js/app.js` provides a helper:

```js
CertiShield.api("/api/verify", { method: "POST", json: { cert_id: "PSC12345678" } })
  .then((res) => console.log(res.status, res.message));
```

| Endpoint | Auth | Description |
|---|---|---|
| `GET /api/health` | – | `{ ok, service, institution }` |
| `POST /api/verify` | – | Verify a certificate (`{ cert_id }`) |
| `POST /api/login` | – | Sign in (`{ email, password }`) |
| `POST /api/logout` | admin | Sign out |
| `GET /api/certificates` | admin | Paginated/filtered list (`page`, `per_page`, `q`, `faculty`, `department`, `year`, `source`) |
| `POST /api/certificates` | admin | Issue a certificate (JSON payload, 201) |
| `GET /api/certificates/<cert_id>` | admin | Record + verification status |
| `GET /api/certificates/<cert_id>/verify` | – | Public verification as JSON |
| `GET /api/admin/profile` | admin | Current administrator |
| `POST /api/admin/password` | admin | Change password (`current_password`, `new_password`, `confirm_password`) |
| `GET /api/audit` | admin | Recent audit entries |

---

## Bulk import workbook

The workbook must have a header row in its first sheet with these columns (case-insensitive; spaces become underscores):

| Column | Example | Rules |
|---|---|---|
| `student_name` | `Adebayo Olamiji` | required, up to 180 chars |
| `matric_number` | `FUTA/2020/1042` | 4–40 of `A-Z 0-9 . / _ -`; uppercased |
| `faculty` | `School of Engineering and Engineering Technology` | required |
| `department` | `Computer Engineering` | required |
| `degree` | `Bachelor of Engineering (B.Eng.)` | required |
| `grade` | `First Class Honours` | required |
| `year` | `2024-2025` | `YYYY-YYYY`; `/` is normalised to `-` |
| `date_issued` | `2025-07-15` | `YYYY-MM-DD`, past or present (Excel date cells are supported) |

Download a ready-made template from **Bulk → Download template**. A row is rejected when the payload is invalid or the
`(matric_number, year)` pair already exists in the registry. Valid rows are still issued if other rows fail.

---

## How signing works

1. `Helpers.validate_certificate_payload` cleans and validates the submitted fields.
2. `Helpers.canonical_certificate_json` serialises the signed fields
   (`cert_id, student_name, matric_number, faculty, department, degree, grade, year, date_issued`)
   as sorted-key JSON with no whitespace.
3. `DigitalSignature.sign_certificate_metadata` signs those bytes with the institution's RSA-2048 private key
   using RSA-PSS, MGF1-SHA256, salt length 32, SHA-256.
4. The signature (base64) is stored in `certificates.signature`.
5. On verification the same canonical JSON is rebuilt from the database row and checked against the signature with
   the public key.

Keys are generated on first start in `secure_keys/`. **Back up the keys together with the database.**
Rotating or deleting the private key makes every previously issued certificate fail verification.
The private key is written with `0o600` permissions where the OS honours it; remove the certificate download
endpoint's unauthenticated access by keeping the admin account protected in any production deployment.

---

## Running in production

```powershell
# Production WSGI server (waitress)
python run.py --production --host 0.0.0.0 --port 8000

# or with any WSGI server pointing at wsgi:application
```

Production checklist:

- Set a fixed, random `SECRET_KEY`.
- Set `PUBLIC_BASE_URL` to the public HTTPS address **before** issuing any certificates.
- Set `SESSION_COOKIE_SECURE=true` when served over HTTPS.
- Change the bootstrap administrator password and remove the default from `.env`.
- Keep `secure_keys/`, the database and generated PDFs on persistent, backed-up storage.
- Run behind a TLS-terminating reverse proxy (nginx, Caddy, IIS).

---

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The suite (15 tests) uses an isolated temporary database, key directory and certificate directory for every test.
It covers public pages, authentication, CSRF rejection, issuance + PDF generation, duplicate/invalid payload
rejection, valid / tampered / unknown verification, the JSON API flow, bulk template + partial-failure import,
wrong-column rejection, Excel/ZIP exports, the audit log, and signature round-trips.

### Troubleshooting pip timeouts

A slow or flaky connection can interrupt a package download (for example `cryptography` at ~1.3 MB of 4.0 MB).
Retry with longer timeouts; pip resumes where it left off:

```powershell
python -m pip install --retries 5 --timeout 60 -r requirements.txt
```

The `[notice] A new release of pip is available` line is informational only — run
`python -m pip install --upgrade pip` inside the virtual environment if you want to silence it.

---

## License

Proprietary — issued for the CertiShield institution. Replace this section with your own licensing terms.