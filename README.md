# TaxSync AI

**Automated Multi-Source Tax Document Parsing & Regime Optimization Engine**

TaxSync AI helps salaried people and multi-income earners prepare their income tax return faster. You upload your tax documents, and the system reads them, picks out the important numbers, calculates your tax under the **Old** and **New** regime, and tells you which one costs less.

> B.Tech CSE (III Year – VI Sem) mini-project, Department of Computer Science Engineering & Applications, GLA University, Mathura.

---

## Why this project?

Filing a return is harder than it should be:

- Income proofs are scattered across Form 16, bank certificates, investment statements and rent receipts.
- Choosing between the Old and New regime needs a calculation with many deductions.
- Typing numbers from PDFs into a filing website causes mistakes.
- Many people never claim deductions they are eligible for.

TaxSync AI tries to fix this by reading the documents for you and doing the comparison automatically.

## Features

| Feature | Status |
|---|---|
| User registration and login (bcrypt + JWT) | Done |
| Upload PDF / image tax documents with type and size checks | Done |
| Read text from digital PDFs (PyMuPDF) and scans (Tesseract OCR) | Done |
| Extract values from Form 16 and bank certificates (regex + spaCy rules) | Done |
| Old vs New regime tax calculation and comparison (FY 2025-26) | Done |
| Edit and confirm extracted values | In progress |
| Missed deduction suggestions (80C, 80D, 80CCD(1B), home loan interest) | Planned |
| Results dashboard (regimes side by side) | Planned |
| JSON / XML export of the final summary | Planned |
| Support for Form 26AS, dividend statements, rent receipts | Planned |

## How it works

```mermaid
flowchart TD
    A[User uploads PDF / image] --> B[Validate file type and size]
    B --> C{PDF has selectable text?}
    C -- Yes --> D[PyMuPDF reads text]
    C -- No --> E[Tesseract OCR reads text]
    D --> F[Clean text]
    E --> F
    F --> G[Extract fields: regex + spaCy]
    G --> H[(PostgreSQL)]
    H --> I[Tax engine: Old vs New regime]
    I --> J[Better regime + amount saved]
```

The tax engine is plain rule-based Python, not machine learning. Tax slabs are fixed by law, so a rule-based method gives exact answers that are easy to test and explain.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React.js (Vite), Tailwind CSS 4 |
| Backend | Python, Flask, Flask-CORS |
| Security | bcrypt, PyJWT |
| OCR / PDF | Tesseract (pytesseract), PyMuPDF |
| NLP | spaCy, regular expressions |
| Database | PostgreSQL |
| Testing | pytest |
| Version control | Git, GitHub |

## Project structure

```
TaxSync-AI/
|-- backend/
|   |-- app.py              # Flask app and API routes
|   |-- reader.py           # PDF text reading + OCR fallback
|   |-- extractor.py        # Field extraction from text
|   |-- tax_engine.py       # Old / New regime calculation
|   |-- test_tax_engine.py  # Unit tests for the tax engine
|   |-- requirements.txt
|-- frontend/
|   |-- src/                # React pages and components
|   |-- vite.config.js
|   |-- package.json
|-- .gitignore
|-- README.md
```

## Getting started

### Prerequisites

- Python 3.10 or newer
- Node.js 18 or newer
- PostgreSQL 15 or newer
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) installed and available on your PATH
  - Windows: install the build from the [UB Mannheim page](https://github.com/UB-Mannheim/tesseract/wiki) and add its folder to PATH
  - Ubuntu: `sudo apt install tesseract-ocr`
  - macOS: `brew install tesseract`

### 1. Clone the repository

```bash
git clone https://github.com/rajputanubahv-gif/TaxSync-AI-Automated-Multi-Source-Tax-Document-Parsing-Regime-Optimization-Engine.git
cd TaxSync-AI-Automated-Multi-Source-Tax-Document-Parsing-Regime-Optimization-Engine
```

### 2. Set up the database

Create an empty PostgreSQL database, for example:

```sql
CREATE DATABASE taxsync;
```

### 3. Run the backend

```bash
cd backend
python -m venv venv

# Windows (PowerShell)
venv\Scripts\activate
# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

Create a `backend/.env` file (this file is Git-ignored, never commit it):

```
DATABASE_URL=postgresql://postgres:your_password@localhost:5432/taxsync
SECRET_KEY=change-this-to-a-long-random-string
UPLOAD_FOLDER=uploads
```

Start the server:

```bash
python app.py
```

The API runs at `http://localhost:5000`. Check it with `http://localhost:5000/api/health`.

### 4. Run the frontend

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the link shown in the terminal (usually `http://localhost:5173`).

> **Tailwind CSS 4 note:** Tailwind v4 has no `tailwind.config.js` and no `npx tailwindcss init`. It is set up with the `@tailwindcss/vite` plugin in `vite.config.js` and a single `@import "tailwindcss";` line in `src/index.css`.

## Using the tax engine on its own

The calculation engine works without the rest of the app:

```python
from tax_engine import compare_regimes

result = compare_regimes(1500000, {"80C": 150000})

print(result["better_regime"])   # new
print(result["old"]["total_tax"])  # 210600
print(result["new"]["total_tax"])  # 97500
print(result["savings"])           # 113100
```

Supported deductions for the Old Regime: `80C`, `80D`, `80CCD1B`, `home_loan_interest`. Amounts above the legal limit are capped automatically.

### Tax rules used (FY 2025-26 / AY 2026-27)

| | Old Regime | New Regime |
|---|---|---|
| Standard deduction | ₹50,000 | ₹75,000 |
| Rebate (87A) | Up to ₹12,500 if taxable income ≤ ₹5 lakh | Up to ₹60,000 if taxable income ≤ ₹12 lakh |
| Cess | 4% | 4% |

All slabs and limits are constants at the top of `tax_engine.py`. **Check them against the Income Tax Department's notification each year and update them.**

## Running the tests

```bash
cd backend
python -m pytest -v
```

The tax engine has 9 unit tests covering low income, rebates, marginal relief, deduction caps and regime comparison.

## API endpoints

All endpoints except `/api/health`, register and login need an `Authorization: Bearer <token>` header.

| Method | Endpoint | Description | Status |
|---|---|---|---|
| GET | `/api/health` | Check that the backend is running | Done |
| POST | `/api/auth/register` | Create an account | Done |
| POST | `/api/auth/login` | Log in and get a JWT token | Done |
| POST | `/api/documents/upload` | Upload a tax document | Done |
| GET | `/api/documents` | List your documents | Done |
| GET | `/api/documents/:id/fields` | Values extracted from a document | Done |
| POST | `/api/tax/compute` | Compare Old and New regime | Done |
| PATCH | `/api/documents/:id/fields` | Correct and confirm extracted values | Planned |
| GET | `/api/tax/deductions` | Suggested missed deductions | Planned |
| GET | `/api/tax/export` | Download JSON/XML summary | Planned |

## Roadmap

- [x] Phase 1: Project setup (Flask, React, Tailwind, PostgreSQL)
- [x] Phase 2: Registration and login with JWT
- [x] Phase 3: Document upload and validation
- [x] Phase 4: Text reading with PyMuPDF and Tesseract
- [x] Phase 5: Field extraction (Form 16, bank certificate)
- [x] Phase 6: Tax engine and regime comparison
- [ ] Phase 7: Deduction gap detection
- [ ] Phase 8: Results dashboard
- [ ] Phase 9: JSON/XML export
- [ ] Phase 10: Integration testing, accuracy measurement, final demo

## Known limitations

- The engine covers resident salaried individuals below 60 years. Senior citizens, surcharge on very high income and special capital gains rates are not handled yet.
- HRA and other exemptions are not modelled yet, so the Old Regime can look worse than it would for a real user with large exemptions.
- OCR accuracy drops on blurry or low-resolution scans. Low-confidence values are flagged for the user to check.
- Every employer and bank prints documents differently, so extraction currently supports only the layouts we have tested.

## Disclaimer

TaxSync AI is a student project built for learning. It is **not** professional tax advice. Always check the final numbers yourself or with a chartered accountant before filing. Use only dummy or anonymised documents while developing and testing, and never commit real personal documents to this repository.

## Team

| Name | Roll No. | Focus |
|---|---|---|
| Anubhav Singh (Team Leader) | 2415500088 | Backend, database, tax engine |
| Anuj Kumar | 2415500091 | Frontend, document upload, OCR / PDF reading |
| Arun Verma | 2415500101 | Field extraction (NLP), testing, documentation |

**Mentor:** Dr. Namrata Mendiratta
**Institution:** GLA University, Mathura, Uttar Pradesh, India

## References

- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract)
- [PyMuPDF](https://pymupdf.readthedocs.io)
- [spaCy](https://spacy.io)
- [Flask](https://flask.palletsprojects.com)
- [React](https://react.dev)
- [Tailwind CSS](https://tailwindcss.com/docs)
- [PostgreSQL](https://www.postgresql.org/docs)
- [Income Tax Department, Government of India](https://www.incometax.gov.in)
