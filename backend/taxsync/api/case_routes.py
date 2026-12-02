"""Cases and documents - every endpoint needs a login and only ever sees the caller's own cases.

GET    /api/cases                                   my recent cases
POST   /api/cases                                   new case
GET    /api/cases/<id>                              case + documents + running job + last result
DELETE /api/cases/<id>                              delete case, documents and files
POST   /api/cases/<id>/documents                    upload 1-5 files (multipart "files") -> 202 + job
PUT    /api/cases/<id>/documents/<doc>              Review page edits {"fields": {...}, "form16": {...}}
POST   /api/cases/<id>/documents/<doc>/reprocess    {"doc_type": "form16"} -> 202 + job
DELETE /api/cases/<id>/documents/<doc>
PUT    /api/cases/<id>/inputs                       deductions / age band typed by the user
GET    /api/cases/<id>/deductions                   deductions found in the documents + questions
POST   /api/cases/<id>/calculate                    cross-checks + old vs new tax
POST   /api/cases/<id>/simulate                     what-if: salary / HRA / deductions -> both regimes + break-even
GET    /api/cases/<id>/documents/<doc>/pages/<n>    page image for the document viewer
GET    /api/cases/<id>/report                       PDF report
"""
import hashlib
import io
import json
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, jsonify, request, send_file
from werkzeug.utils import secure_filename

import config
from taxsync.api.common import ApiError, app_url, check_id, client_ip, current_user_id, limiter, login_required
from taxsync.db.models import Job
from taxsync.db.session import audit, create_case, get_case_for_user, list_cases, save_result, session_scope
from taxsync.extraction.fields import clean_value
from taxsync.itr.itr1 import build_itr1
from taxsync.pipeline import TAX_DOCS, recompute_from_json, review_flags
from taxsync.reports.export import to_csv as export_csv, to_xlsx as export_xlsx
from taxsync.reports.pdf_report import build_report
from taxsync.serialize import from_jsonable, to_jsonable
from taxsync.storage import delete_case_files, delete_file, save_encrypted
from taxsync.tax.deductions import suggest_deductions
from taxsync.tax.planner import hra_exemption, optimize
from taxsync.tax.simulate import DED_KEYS, deduction_advice, simulate
from taxsync.training.worker import log_corrections
from taxsync.ocr.pdf import DocumentError, is_locked, load_pages, unlock_pdf
from taxsync.storage import load_decrypted
import cv2

bp = Blueprint("cases", __name__, url_prefix="/api")

MAGIC = {".pdf": [b"%PDF"], ".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8"], ".jpeg": [b"\xff\xd8"]}
DOC_TYPES = TAX_DOCS | {"other"}
INPUT_LIMITS = {"80c": 150000, "80d": 100000, "80d_parents": 100000, "80ccd_1b": 50000, "80tta": 50000,
                "80e": 10_000_000, "80g": 10_000_000, "professional_tax": 2500,
                "hra_exempt": 100_000}                   # HRA calculator result (checked against x100 below)
AGE_BANDS = {"below_60", "60_to_80", "above_80"}
EDITABLE_TOTALS = {"form16": {"amount_paid", "tds_deducted", "tds_deposited"}}


def _case(s, case_id):
    c = get_case_for_user(s, check_id(case_id, "case"), current_user_id())
    if c is None:                                           # someone else's case looks exactly like a missing one
        raise ApiError("case not found", 404)
    return c


def _doc(case, doc_id):
    d = next((x for x in case.documents if x.id == doc_id), None)
    if d is None:
        raise ApiError("document not found", 404)
    return d


def _busy(case):
    return any(j.status in ("queued", "running") for j in case.jobs)


def _clean_inputs(raw):
    out = {}
    for k, v in (raw or {}).items():
        if k == "age_band":
            if v not in AGE_BANDS:
                raise ApiError(f"age_band must be one of {sorted(AGE_BANDS)}")
            out[k] = v
        elif k == "parents_senior":
            out[k] = bool(v)
        elif k in INPUT_LIMITS and str(v).strip().lower() == "none":
            out[k] = "none"
        elif k in INPUT_LIMITS:
            try:
                n = Decimal(str(v if v not in (None, "") else 0))
            except InvalidOperation:
                raise ApiError(f"{k} must be a number")
            if n < 0 or n > INPUT_LIMITS[k] * 100:
                raise ApiError(f"{k} out of range")
            out[k] = float(n)
        else:
            raise ApiError(f"unknown input '{k}'")
    return out


@bp.get("/cases")
@login_required
def my_cases():
    with session_scope() as s:
        return jsonify([c.to_dict(with_documents=False) for c in list_cases(s, current_user_id())])


@bp.post("/cases")
@login_required
def new_case():
    body = request.get_json(silent=True) or {}
    with session_scope() as s:
        c = create_case(s, current_user_id(), _clean_inputs(body.get("user_inputs")))
        audit(s, "case_created", current_user_id(), c.id, client_ip())
        out = c.to_dict()
    return jsonify(out), 201


@bp.get("/cases/<case_id>")
@login_required
def read_case(case_id):
    with session_scope() as s:
        return jsonify(_case(s, case_id).to_dict())


@bp.delete("/cases/<case_id>")
@login_required
def delete_case(case_id):
    with session_scope() as s:
        c = _case(s, case_id)
        audit(s, "case_deleted", current_user_id(), c.id, client_ip())
        s.delete(c)
    delete_case_files(case_id)
    return jsonify({"deleted": case_id})


@bp.post("/cases/<case_id>/documents")
@login_required
@limiter.limit(config.RATE_LIMIT_UPLOAD)
def upload(case_id):
    files = request.files.getlist("files")
    if not files:
        raise ApiError("no files - send them as multipart field 'files'")
    if len(files) > config.MAX_FILES_PER_UPLOAD:
        raise ApiError(f"at most {config.MAX_FILES_PER_UPLOAD} files at a time")
    doc_type = request.form.get("doc_type") or None
    if doc_type and doc_type not in DOC_TYPES:
        raise ApiError(f"doc_type must be one of {sorted(DOC_TYPES)}")
    password = (request.form.get("password") or "")[:64]          # only for locked PDFs; never stored

    with session_scope() as s:
        case = _case(s, case_id)
        known = {d.sha256 for d in case.documents}
        known |= {f["sha256"] for j in case.jobs if j.status in ("queued", "running") for f in j.files}
        accepted, skipped, locked = [], [], []
        for f in files:
            name = secure_filename(f.filename or "") or "upload"
            ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
            data = f.read()
            if ext not in config.ALLOWED_EXTENSIONS:
                raise ApiError(f"{name}: only PDF, JPG or PNG files are accepted", 415)
            if not any(data.startswith(m) for m in MAGIC[ext]):
                raise ApiError(f"{name}: the content is not a real {ext} file", 415)
            if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
                raise ApiError(f"{name}: larger than {config.MAX_UPLOAD_MB} MB", 413)
            if ext == ".pdf" and is_locked(data):
                locked.append(name)
                opened = unlock_pdf(data, password) if password else None
                if opened is None:
                    continue
                data = opened
            sha = hashlib.sha256(data).hexdigest()
            if sha in known:
                skipped.append({"file": name, "reason": "this file is already in this calculation"})
                continue
            known.add(sha)
            accepted.append((name, ext, sha, data))
        still_locked = [n for n in locked if not any(a[0] == n for a in accepted)]
        if still_locked:                                    # nothing is stored until every file opens
            wrong = bool(password)
            raise ApiError(("The password did not open: " if wrong else "Password needed for: ") + ", ".join(still_locked),
                           422, code="password_wrong" if wrong else "password_required", files=still_locked)
        if not accepted:
            return jsonify({"job": None, "skipped": skipped}), 200
        job = Job(case=case, user_id=current_user_id(), kind="upload", files=[], app_url=app_url()[:200])
        s.add(job)
        s.flush()
        job.files = [{"stored": save_encrypted(case.id, f"{job.id}_{i}{ext}.bin", data), "filename": name,
                      "sha256": sha, "doc_type": doc_type} for i, (name, ext, sha, data) in enumerate(accepted)]
        case.status = "processing"
        audit(s, "upload", current_user_id(), case.id, client_ip(), f"{len(accepted)} file(s)")
        jid, out_job = job.id, job.to_dict()
    current_app.config["JOBS"].submit(jid)
    with session_scope() as s:                              # in sync (test) mode the job is already done
        out_job = s.get(Job, jid).to_dict()
    return jsonify({"job": out_job, "skipped": skipped}), 202


@bp.put("/cases/<case_id>/documents/<doc_id>")
@login_required
def edit_document(case_id, doc_id):
    body = request.get_json(silent=True) or {}
    with session_scope() as s:
        case = _case(s, case_id)
        doc = _doc(case, doc_id)
        rec = from_jsonable(doc.record)
        changes = []                                      # (field, model confidence, model) of real corrections
        for field, text in (body.get("fields") or {}).items():
            if not isinstance(field, str) or not field.replace("_", "").isalnum() or len(field) > 30:
                raise ApiError("bad field name")
            value, ok = clean_value(field, str(text)[:200])
            prev = rec.setdefault("fields", {}).get(field) or {}
            if str(prev.get("value")) != str(value):
                first = prev.get("model") or prev             # keep what the MODEL had, even after several edits
                changes.append((field, first.get("conf"), first.get("source")))
            rec["fields"][field] = {"value": value, "raw": str(text)[:200], "conf": 1.0, "source": "user",
                                    "valid": ok, "agreed": False,
                                    "model": prev.get("model") or ({"value": prev.get("value"), "conf": prev.get("conf"),
                                                                    "source": prev.get("source")} if prev else None)}
        for key, text in (body.get(rec["doc_type"]) or {}).items():
            if key not in EDITABLE_TOTALS.get(rec["doc_type"], set()):
                raise ApiError(f"'{key}' cannot be edited")
            try:
                new = Decimal(str(text).replace(",", ""))
            except InvalidOperation:
                raise ApiError(f"{key} must be a number")
            if Decimal(str(rec[rec["doc_type"]].get(key) or 0)) != new:
                changes.append((f"{rec['doc_type']}.{key}", None, "rules"))
            rec[rec["doc_type"]][key] = new
        rec["review"] = review_flags(rec)
        doc.record, doc.edited = to_jsonable(rec), True
        audit(s, "document_edited", current_user_id(), case.id, client_ip())
        todo = log_corrections(s, current_user_id(), case.id, doc, changes)
        out = doc.to_dict()
    current_app.config["SAMPLES"].submit(todo)            # after the commit, so the worker sees the edit
    return jsonify(out)


@bp.post("/cases/<case_id>/documents/<doc_id>/reprocess")
@login_required
@limiter.limit(config.RATE_LIMIT_UPLOAD)
def reprocess(case_id, doc_id):
    doc_type = (request.get_json(silent=True) or {}).get("doc_type")
    if doc_type not in DOC_TYPES:
        raise ApiError(f"doc_type must be one of {sorted(DOC_TYPES)}")
    with session_scope() as s:
        case = _case(s, case_id)
        doc = _doc(case, doc_id)
        if not doc.stored_file:
            raise ApiError("the original file was already deleted - upload it again", 410)
        job = Job(case=case, user_id=current_user_id(), kind="reprocess",
                  files=[{"stored": doc.stored_file, "filename": doc.filename, "sha256": doc.sha256,
                          "doc_type": doc_type, "document_id": doc.id}])
        s.add(job)
        s.flush()
        jid = job.id
    current_app.config["JOBS"].submit(jid)
    with session_scope() as s:
        return jsonify({"job": s.get(Job, jid).to_dict()}), 202


@bp.delete("/cases/<case_id>/documents/<doc_id>")
@login_required
def delete_document(case_id, doc_id):
    with session_scope() as s:
        case = _case(s, case_id)
        doc = _doc(case, doc_id)
        delete_file(doc.stored_file)
        s.delete(doc)
    return jsonify({"deleted": doc_id})


@bp.put("/cases/<case_id>/inputs")
@login_required
def set_inputs(case_id):
    with session_scope() as s:
        case = _case(s, case_id)
        case.user_inputs = _clean_inputs(request.get_json(silent=True) or {})
        return jsonify(case.to_dict(with_documents=False))


@bp.get("/cases/<case_id>/deductions")
@login_required
def deductions(case_id):
    with session_scope() as s:
        case = _case(s, case_id)
        records = [from_jsonable(d.record) for d in case.documents]
        inputs = case.user_inputs
    out = suggest_deductions(records, inputs)
    out["advice"] = deduction_advice(records, inputs)          # do the questions matter for this person at all?
    return jsonify(to_jsonable(out))


@bp.post("/cases/<case_id>/calculate")
@login_required
def calculate(case_id):
    with session_scope() as s:
        case = _case(s, case_id)
        if _busy(case):
            raise ApiError("documents are still being read - wait for the progress bar to finish", 409)
        if not case.documents:
            raise ApiError("upload at least one document first")
        res = recompute_from_json({"documents": [d.record for d in case.documents]}, case.user_inputs)
        for d, r in zip(case.documents, res["documents"]):
            d.record = r
        save_result(s, case, res, "review" if res["needs_review"] else "done")
        # encrypted copies stay until the retention job deletes the case (document viewer, re-reading)
        audit(s, "calculated", current_user_id(), case.id, client_ip())
        return jsonify({**case.to_dict(), "needs_review": res["needs_review"]})


@bp.get("/cases/<case_id>/report")
@login_required
def report(case_id):
    with session_scope() as s:
        case = _case(s, case_id)
        if not case.tax_result:
            raise ApiError("calculate the tax first", 409)
        lang = request.args.get("lang", "en")
        if lang not in ("en", "hi"):
            raise ApiError("lang must be 'en' or 'hi'")
        pdf = build_report(case.to_dict(), lang)
        audit(s, "report_downloaded", current_user_id(), case.id, client_ip())
    return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                     download_name=f"TaxSync_report_{case_id[:8]}{'_hindi' if lang == 'hi' else ''}.pdf")


@bp.get("/cases/<case_id>/export")
@login_required
def export(case_id):
    """everything read from the documents (+ the tax comparison) as ?format=csv or ?format=xlsx (Excel)"""
    fmt = request.args.get("format", "xlsx")
    if fmt not in ("csv", "xlsx"):
        raise ApiError("format must be 'csv' or 'xlsx'")
    with session_scope() as s:
        case = _case(s, case_id)
        if not case.documents:
            raise ApiError("upload at least one document first", 409)
        data = case.to_dict()
        audit(s, "export_downloaded", current_user_id(), case.id, client_ip(), fmt)
    if fmt == "csv":
        return send_file(io.BytesIO(export_csv(data)), mimetype="text/csv; charset=utf-8", as_attachment=True,
                         download_name=f"TaxSync_values_{case_id[:8]}.csv")
    return send_file(io.BytesIO(export_xlsx(data)), as_attachment=True, download_name=f"TaxSync_values_{case_id[:8]}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _num(v, lo, hi, name):
    if v in (None, ""):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ApiError(f"{name} must be a number")
    if not lo <= x <= hi:
        raise ApiError(f"{name} out of range")
    return x


@bp.post("/cases/<case_id>/simulate")
@login_required
def what_if(case_id):
    body = request.get_json(silent=True) or {}
    ded = {k: _num(v, 0, 10_000_000, k) for k, v in (body.get("deductions") or {}).items() if k in DED_KEYS}
    age = body.get("age_band")
    if age is not None and age not in AGE_BANDS:
        raise ApiError("bad age_band")
    with session_scope() as s:
        case = _case(s, case_id)
        records = [from_jsonable(d.record) for d in case.documents]
        inputs = case.user_inputs
    out = simulate(records, inputs, salary=_num(body.get("salary"), 0, 100_000_000, "salary"),
                   hra_exempt=_num(body.get("hra_exempt"), 0, 10_000_000, "hra_exempt"),
                   deductions={k: v for k, v in ded.items() if v is not None}, age_band=age,
                   points=int(_num(body.get("points"), 3, 25, "points") or 13))
    if "error" in out:
        raise ApiError(out["error"], 409)
    return jsonify(to_jsonable(out))


@bp.get("/cases/<case_id>/optimize")
@login_required
def tax_optimizer(case_id):
    """room left under 80C / NPS / 80D, what filling it saves, and whether it can beat the new regime"""
    with session_scope() as s:
        case = _case(s, case_id)
        records = [from_jsonable(d.record) for d in case.documents]
        inputs = case.user_inputs
    out = optimize(records, inputs)
    if "error" in out:
        raise ApiError(out["error"], 409)
    return jsonify(to_jsonable(out))


def _itr1(case_id):
    regime = request.args.get("regime") or None
    if regime not in (None, "old", "new"):
        raise ApiError("regime must be 'old' or 'new'")
    with session_scope() as s:
        case = _case(s, case_id)
        records = [from_jsonable(d.record) for d in case.documents]
        inputs = case.user_inputs
    out = build_itr1(records, inputs, regime)
    if "error" in out:
        raise ApiError(out["error"], 409)
    return out


@bp.get("/cases/<case_id>/itr1")
@login_required
def itr1_draft(case_id):
    """ITR-1 draft + eligibility, totals, what is missing and (if the official schema is installed) validation"""
    return jsonify(to_jsonable(_itr1(case_id)))


@bp.get("/cases/<case_id>/itr1/file")
@login_required
def itr1_file(case_id):
    """the draft as a .json file for the department's ITR-1 utility (Import pre-filled data)"""
    out = _itr1(case_id)
    with session_scope() as s:
        audit(s, "itr1_downloaded", current_user_id(), case_id, client_ip())
    body = json.dumps(to_jsonable(out["itr"]), indent=1, ensure_ascii=False)
    return send_file(io.BytesIO(body.encode()), mimetype="application/json", as_attachment=True,
                     download_name=f"ITR1_AY2026-27_draft_{out['check']['regime']}_regime.json")


@bp.post("/tools/hra")
@login_required
def hra_tool():
    """HRA exemption calculator (section 10(13A)); send the result to PUT /inputs as hra_exempt to use it"""
    b = request.get_json(silent=True) or {}
    metro = b.get("metro")
    try:
        out = hra_exemption(b.get("basic_da"), b.get("hra_received"), b.get("rent_paid"),
                            None if metro is None else bool(metro), b.get("city"))
    except ValueError as e:
        raise ApiError(str(e))
    return jsonify(out)


@bp.get("/cases/<case_id>/documents/<doc_id>/pages/<int:page>")
@login_required
def page_image(case_id, doc_id, page):
    with session_scope() as s:
        doc = _doc(_case(s, case_id), doc_id)
        stored, name, pages = doc.stored_file, doc.filename, doc.pages
    if not stored:
        raise ApiError("the original file was already deleted", 410)
    if not 0 <= page < max(1, pages):
        raise ApiError("page not found", 404)
    try:
        img = load_pages(load_decrypted(stored), name, max_pages=page + 1)[page]
    except (DocumentError, FileNotFoundError, ValueError):
        raise ApiError("the page could not be rendered", 410)
    h, w = img.shape[:2]
    if w > 1200:                                         # smaller image; boxes are scaled in the browser
        img = cv2.resize(img, (1200, round(h * 1200 / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return send_file(io.BytesIO(buf.tobytes()), mimetype="image/jpeg", max_age=0)
