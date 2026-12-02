"""OpenAPI 3.0 description of the API (served at /api/openapi.json, shown at /api/docs)."""
VERSION = "2.2.0"


def _op(summary, tag, body=None, responses=None, params=(), auth=True, form=False):
    op = {"summary": summary, "tags": [tag], "responses": responses or {"200": {"description": "OK"}}}
    if params:
        op["parameters"] = [{"name": p, "in": "path", "required": True, "schema": {"type": "string"}} for p in params]
    if body:
        ct = "multipart/form-data" if form else "application/json"
        op["requestBody"] = {"required": True, "content": {ct: {"schema": body}}}
    if not auth:
        op["security"] = []
    return op


OBJ = {"type": "object"}
CRED = {"type": "object", "required": ["email", "password"],
        "properties": {"email": {"type": "string", "format": "email"}, "password": {"type": "string", "minLength": 8}}}
REG = {"type": "object", "required": ["email", "password", "consent"],
       "properties": {**CRED["properties"],
                      "consent": {"type": "boolean", "description": "agreed to the privacy notice (DPDP Act) - must be true"},
                      "model_improvement": {"type": "boolean", "description": "optional: corrections may train the models"}}}
INPUTS = {"type": "object", "properties": {k: {"type": "number"} for k in
          ("80c", "80d", "80d_parents", "80ccd_1b", "80tta", "80e", "80g", "professional_tax", "hra_exempt")} |
          {"age_band": {"type": "string", "enum": ["below_60", "60_to_80", "above_80"]}}}
UPLOAD = {"type": "object", "properties": {"files": {"type": "array", "items": {"type": "string", "format": "binary"}},
                                          "doc_type": {"type": "string", "enum": ["form16", "form26as", "bank_statement", "other"]},
                                          "password": {"type": "string", "description": "for password-protected PDFs (never stored)"}}}
C, CD = ["case_id"], ["case_id", "doc_id"]

SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "TaxSync AI API", "version": VERSION,
             "description": "Reads Form 16, Form 26AS and bank statements (OCR + CNN + LayoutLMv3 + spaCy), "
                            "validates them and compares the old and new tax regime for AY 2026-27.\n\n"
                            "Log in with POST /api/auth/login: the browser gets an httpOnly cookie. Scripts can "
                            "send the same token as `Authorization: Bearer <token>`. Browser requests that change "
                            "data must carry the header `X-Requested-With: TaxSync` (CSRF protection)."},
    "components": {"securitySchemes": {"cookie": {"type": "apiKey", "in": "cookie", "name": "taxsync_session"},
                                       "bearer": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}},
    "security": [{"cookie": []}, {"bearer": []}],
    "paths": {
        "/api/health": {"get": _op("Server, models and queue status", "system", auth=False)},
        "/api/auth/register": {"post": _op("Create an account (sets the session cookie)", "auth", REG,
                                           {"201": {"description": "created"}, "409": {"description": "email taken"}}, auth=False)},
        "/api/auth/login": {"post": _op("Log in (sets the session cookie)", "auth", CRED,
                                        {"200": {"description": "OK, or {two_factor: true, ticket} when 2-step login is on"},
                                         "401": {"description": "wrong email or password"}}, auth=False)},
        "/api/auth/logout": {"post": _op("Log out", "auth", auth=False)},
        "/api/auth/me": {"get": _op("Current user and recent cases", "auth"),
                         "delete": _op("Delete my account and all my data", "auth",
                                       {"type": "object", "properties": {"password": {"type": "string"}}})},
        "/api/cases": {"get": _op("My recent cases", "cases"),
                       "post": _op("Start a new case", "cases", {"type": "object", "properties": {"user_inputs": INPUTS}},
                                   {"201": {"description": "created"}})},
        "/api/cases/{case_id}": {"get": _op("Case with documents, running job and result", "cases", params=C),
                                 "delete": _op("Delete the case, its documents and files", "cases", params=C)},
        "/api/cases/{case_id}/documents": {"post": _op("Upload 1-5 files; returns a job to follow", "documents", UPLOAD,
                                                       {"202": {"description": "job queued"}, "415": {"description": "not a PDF/JPG/PNG"}},
                                                       params=C, form=True)},
        "/api/cases/{case_id}/documents/{doc_id}": {
            "put": _op("Correct values on the Review page", "documents",
                       {"type": "object", "properties": {"fields": OBJ, "form16": OBJ}}, params=CD),
            "delete": _op("Remove a document", "documents", params=CD)},
        "/api/cases/{case_id}/documents/{doc_id}/reprocess": {
            "post": _op("Read again as another document type", "documents",
                        {"type": "object", "properties": {"doc_type": {"type": "string"}}}, {"202": {"description": "job queued"}}, params=CD)},
        "/api/cases/{case_id}/inputs": {"put": _op("Deductions and age band", "tax", INPUTS, params=C)},
        "/api/cases/{case_id}/deductions": {"get": _op("Deductions found in the documents + questions for the user", "tax", params=C)},
        "/api/cases/{case_id}/calculate": {"post": _op("Cross-checks and old vs new regime", "tax", params=C)},
        "/api/cases/{case_id}/simulate": {"post": _op("What-if: change salary / HRA / deductions, see both regimes and the "
                                                      "break-even amount of deductions (not saved)", "tax",
                                                      {"type": "object", "properties": {"salary": {"type": "number"},
                                                       "hra_exempt": {"type": "number"}, "deductions": INPUTS,
                                                       "age_band": {"type": "string"},
                                                       "points": {"type": "integer", "minimum": 3, "maximum": 25}}}, params=C)},
        "/api/cases/{case_id}/optimize": {"get": _op("Tax-saving optimizer: room under 80C / NPS / 80D, rupees saved by "
                                                     "filling it, smallest investment that makes the old regime cheaper",
                                                     "tax", params=C)},
        "/api/tools/hra": {"post": _op("HRA exemption calculator (section 10(13A), rule 2A)", "tax",
                                       {"type": "object", "properties": {"basic_da": {"type": "number"},
                                        "hra_received": {"type": "number"}, "rent_paid": {"type": "number"},
                                        "metro": {"type": "boolean"}, "city": {"type": "string"}}})},
        "/api/cases/{case_id}/documents/{doc_id}/pages/{page}": {
            "get": _op("Page image for the document viewer (JPEG)", "documents", params=CD + ["page"],
                       responses={"200": {"description": "image", "content": {"image/jpeg": {}}}})},
        "/api/cases/{case_id}/report": {"get": _op("PDF report (?lang=hi for Hindi)", "tax", params=C,
                                                   responses={"200": {"description": "PDF", "content": {"application/pdf": {}}}})},
        "/api/jobs/{job_id}": {"get": _op("Job status and progress", "jobs", params=["job_id"])},
        "/api/jobs/{job_id}/events": {"get": _op("Live progress (Server-Sent Events)", "jobs", params=["job_id"],
                                                 responses={"200": {"description": "event stream", "content": {"text/event-stream": {}}}})},
        "/api/cases/{case_id}/itr1": {"get": _op("ITR-1 draft (?regime=old|new) + eligibility, totals, what to complete, "
                                                 "schema check", "itr", params=C)},
        "/api/cases/{case_id}/itr1/file": {"get": _op("ITR-1 draft as a .json file for the department's utility", "itr",
                                                      params=C)},
        "/api/auth/login/2fa": {"post": _op("Second step: 6-digit code or recovery code + the ticket from /login", "auth",
                                            {"type": "object", "required": ["ticket", "code"],
                                             "properties": {"ticket": {"type": "string"}, "code": {"type": "string"}}},
                                            auth=False)},
        "/api/auth/password/forgot": {"post": _op("Send a reset link (same answer whether the e-mail has an account or not)",
                                                  "auth", {"type": "object", "properties": {"email": {"type": "string"}}},
                                                  auth=False)},
        "/api/auth/password/reset": {"post": _op("New password with the token from the link (works once, 30 minutes)",
                                                 "auth", {"type": "object", "properties": {"token": {"type": "string"},
                                                                                           "password": {"type": "string"}}},
                                                 auth=False)},
        "/api/auth/2fa/setup": {"post": _op("Start 2-step login: secret + QR code for the authenticator app", "auth")},
        "/api/auth/2fa/enable": {"post": _op("Confirm with a code; returns 8 one-time recovery codes (shown once)", "auth",
                                             {"type": "object", "properties": {"code": {"type": "string"}}})},
        "/api/auth/2fa/disable": {"post": _op("Turn 2-step login off (password + code)", "auth",
                                              {"type": "object", "properties": {"password": {"type": "string"},
                                                                                "code": {"type": "string"}}})},
        "/api/privacy/notice": {"get": _op("DPDP privacy notice (?lang=hi)", "privacy", auth=False)},
        "/api/me/consents": {"get": _op("My consents now + full history", "privacy"),
                             "put": _op("Give / withdraw the optional consent (withdrawing deletes training samples)",
                                        "privacy", {"type": "object", "properties": {"model_improvement": {"type": "boolean"}}})},
        "/api/me/data": {"get": _op("Everything stored about me, decrypted, as a JSON file", "privacy")},
        "/api/admin/models": {"get": _op("Model monitoring (?days=7): per document type, corrected fields, daily, alerts "
                                         "(admin only)", "system")},
        "/api/admin/audit": {"get": _op("Audit log (admin only)", "system")},
        "/api/admin/users": {"get": _op("All accounts with counts (admin only, no tax data)", "system")},
        "/api/admin/users/delete": {"post": _op("Delete accounts with all their data; admins and yourself are skipped",
                                                "system", {"type": "object", "properties": {
                                                    "ids": {"type": "array", "items": {"type": "string"}}}})},
        "/api/auth/verify": {"post": _op("Confirm the e-mail with the token from the link", "auth",
                                         {"type": "object", "properties": {"token": {"type": "string"}}}, auth=False)},
        "/api/auth/verify/resend": {"post": _op("Send the confirmation link again (same answer for every e-mail)", "auth",
                                                {"type": "object", "properties": {"email": {"type": "string"}}}, auth=False)},
        "/api/auth/password/change": {"post": _op("Change password (current + new); logs out every other device", "auth",
                                                  {"type": "object", "properties": {
                                                      "current_password": {"type": "string"},
                                                      "new_password": {"type": "string", "minLength": 8}}})},
        "/api/auth/sessions/revoke": {"post": _op("Log out every other device", "auth")},
        "/api/auth/me/emails": {"put": _op("E-mail settings", "auth", {"type": "object", "properties": {
            "login_alerts": {"type": "boolean"}, "notify_done": {"type": "boolean"},
            "deadline_reminders": {"type": "boolean"}}})},
        "/api/cases/{case_id}/export": {"get": _op("Extracted values + tax comparison (?format=xlsx|csv)", "documents",
                                                   params=C)},
        "/metrics": {"get": _op("Prometheus metrics (token or localhost)", "system", auth=False)},
    },
}

DOCS_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>TaxSync AI API</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui.css"></head>
<body><div id="ui"></div><script src="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui-bundle.js"></script>
<script>SwaggerUIBundle({url: "/api/openapi.json", dom_id: "#ui", withCredentials: true,
requestInterceptor: (r) => { r.headers["X-Requested-With"] = "TaxSync"; return r; }});</script></body></html>"""
