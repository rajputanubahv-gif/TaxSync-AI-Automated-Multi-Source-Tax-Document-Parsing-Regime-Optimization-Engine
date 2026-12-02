"""Model monitoring: how well the CNN, LayoutLMv3, spaCy and the Part B reader are doing on real uploads.

record_run()    after every document: one anonymous ModelRun row + Prometheus metrics (no user, no values)
model_report()  GET /api/admin/models: per document type, per field (from user corrections), per day, alerts

The most honest quality signal is the correction rate: how often users had to change a value a model gave.
Confidence only says how sure the model was; corrections say how often it was wrong.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

from sqlalchemy import select

from taxsync import metrics
from taxsync.db.models import Correction, ModelRun

LOW_CONF = 0.60
# alert thresholds
ALERT_CORRECTION_RATE = 0.20      # a field corrected in more than 20% of the documents that have it
ALERT_UNCERTAIN_RATE = 0.15       # document type unsure for more than 15% of uploads
ALERT_CONF_DROP = 0.05            # LayoutLMv3 mean confidence fell by more than this vs the previous window
ALERT_FAIL_RATE = 0.10
MIN_DOCS_FOR_ALERT = 10


def run_stats(rec):
    spans = rec.get("spans") or []
    layout = [s for s in spans if s.get("source") == "layoutlmv3"]
    confs = [float(s["conf"]) for s in layout if s.get("conf") is not None]
    pb = rec.get("part_b") or {}
    checks = [c for c in pb.get("checks") or [] if c.get("ok") is not None]   # None = not applicable (all zero)
    dt = rec.get("doc_type_detail") or {}
    return {
        "doc_type": rec.get("doc_type") or "other",
        "doctype_conf": dt.get("confidence"), "doctype_source": (dt.get("source") or "")[:30] or None,
        "doctype_uncertain": bool(dt.get("uncertain")),
        "seconds": rec.get("seconds"), "pages": rec.get("pages"), "words": rec.get("words"),
        "fields_found": len(rec.get("fields") or {}),
        "fields_layout": len(layout), "fields_spacy_only": sum(1 for s in spans if s.get("source") == "spacy"),
        "fields_agreed": sum(1 for s in layout if s.get("agreed")),
        "layout_conf_mean": round(mean(confs), 4) if confs else None,
        "low_conf_fields": sum(1 for c in confs if c < LOW_CONF),
        "review_flags": len((rec.get("review") or {}).get("flags") or []),
        "partb_checks_ok": sum(1 for c in checks if c.get("ok")) if checks else None,
        "partb_checks_total": len(checks) if checks else None,
        "partb_read_from": (pb.get("read_from") or "")[:40] or None,
    }


def record_run(s, rec, kind="upload"):
    st = run_stats(rec)
    s.add(ModelRun(kind=kind, **st))
    dt = st["doc_type"]
    if st["doctype_conf"] is not None:
        metrics.DOC_TYPE_CONF.labels(dt).observe(float(st["doctype_conf"]))
    if st["seconds"] is not None:
        metrics.DOC_SECONDS.labels(dt).observe(float(st["seconds"]))
    for sp in rec.get("spans") or []:
        if sp.get("source") == "layoutlmv3" and sp.get("conf") is not None:
            metrics.FIELD_CONF.labels(dt).observe(float(sp["conf"]))
        metrics.FIELDS_FOUND.labels(dt, sp.get("source") or "none").inc()
    if st["partb_checks_total"]:
        metrics.PART_B_CHECKS.labels("ok").inc(st["partb_checks_ok"])
        metrics.PART_B_CHECKS.labels("failed").inc(st["partb_checks_total"] - st["partb_checks_ok"])


def record_failure(s, kind="upload"):
    s.add(ModelRun(kind=kind, doc_type="unreadable", failed=True))


# ---------------------------------------------------------------------- report
def _avg(xs, nd=3):
    xs = [x for x in xs if x is not None]
    return round(mean(xs), nd) if xs else None


def _p95(xs):
    xs = sorted(x for x in xs if x is not None)
    return round(xs[min(len(xs) - 1, int(0.95 * len(xs)))], 2) if xs else None


def _rate(a, b):
    return round(a / b, 4) if b else None


def _block(runs):
    ok = [r for r in runs if not r.failed]
    pb = [r for r in ok if r.partb_checks_total]
    found = sum(r.fields_layout or 0 for r in ok)
    return {
        "documents": len(ok), "failed": len(runs) - len(ok),
        "doctype_conf_avg": _avg([r.doctype_conf for r in ok]),
        "doctype_uncertain_rate": _rate(sum(r.doctype_uncertain for r in ok), len(ok)),
        "seconds_avg": _avg([r.seconds for r in ok], 1), "seconds_p95": _p95([r.seconds for r in ok]),
        "pages_avg": _avg([r.pages for r in ok], 1),
        "fields_avg": _avg([r.fields_found for r in ok], 1),
        "layout_conf_avg": _avg([r.layout_conf_mean for r in ok]),
        "low_conf_share": _rate(sum(r.low_conf_fields or 0 for r in ok), found),
        "spacy_agreed_share": _rate(sum(r.fields_agreed or 0 for r in ok), found),
        "spacy_backup_fields": sum(r.fields_spacy_only or 0 for r in ok),
        "review_rate": _rate(sum(1 for r in ok if r.review_flags), len(ok)),
        "part_b": {"documents": len(pb), "checks_ok": sum(r.partb_checks_ok for r in pb),
                   "checks_total": sum(r.partb_checks_total for r in pb),
                   "fully_verified_rate": _rate(sum(1 for r in pb if r.partb_checks_ok == r.partb_checks_total), len(pb))},
    }


def model_report(s, days=7, now=None):
    now = now or datetime.now(timezone.utc)
    since, before = now - timedelta(days=days), now - timedelta(days=2 * days)
    runs = list(s.scalars(select(ModelRun).where(ModelRun.created_at >= before).order_by(ModelRun.created_at)))
    aware = lambda d: d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # noqa: E731  (SQLite drops the zone)
    cur = [r for r in runs if aware(r.created_at) >= since]
    prev = [r for r in runs if aware(r.created_at) < since]
    corr = list(s.scalars(select(Correction).where(Correction.created_at >= since)))

    by_type = defaultdict(list)
    for r in cur:
        by_type[r.doc_type].append(r)
    docs_per_type = {t: sum(1 for r in rs if not r.failed) for t, rs in by_type.items()}

    fields = defaultdict(lambda: {"corrections": 0, "confs": [], "by_source": defaultdict(int)})
    samples = defaultdict(int)
    for c in corr:
        f = fields[(c.doc_type, c.field)]
        f["corrections"] += 1
        f["by_source"][c.source or "missed"] += 1
        if c.model_conf is not None:
            f["confs"].append(c.model_conf)
        samples[c.status] += 1
    field_rows = sorted(({"doc_type": t, "field": k, "corrections": v["corrections"],
                          "documents": docs_per_type.get(t, 0),
                          "rate": _rate(v["corrections"], docs_per_type.get(t, 0)),
                          "model_conf_avg": _avg(v["confs"]), "by_source": dict(v["by_source"])}
                         for (t, k), v in fields.items()), key=lambda x: (-(x["rate"] or 0), -x["corrections"]))

    daily = defaultdict(list)
    for r in cur:
        daily[aware(r.created_at).date().isoformat()].append(r)
    corr_daily = defaultdict(int)
    for c in corr:
        corr_daily[aware(c.created_at).date().isoformat()] += 1
    days_rows = [{"date": d, "documents": sum(1 for r in rs if not r.failed), "failed": sum(r.failed for r in rs),
                  "seconds_avg": _avg([r.seconds for r in rs if not r.failed], 1),
                  "layout_conf_avg": _avg([r.layout_conf_mean for r in rs if not r.failed]),
                  "corrections": corr_daily.get(d, 0)} for d, rs in sorted(daily.items())]

    overall, previous = _block(cur), _block(prev)
    alerts = []
    if overall["documents"] >= MIN_DOCS_FOR_ALERT:
        if (overall["doctype_uncertain_rate"] or 0) > ALERT_UNCERTAIN_RATE:
            alerts.append({"level": "warning", "code": "doctype_uncertain",
                           "message": f"document type unsure for {overall['doctype_uncertain_rate']:.0%} of uploads"})
        fail = _rate(overall["failed"], overall["documents"] + overall["failed"])
        if (fail or 0) > ALERT_FAIL_RATE:
            alerts.append({"level": "error", "code": "read_failures", "message": f"{fail:.0%} of files could not be read"})
        if previous["documents"] >= MIN_DOCS_FOR_ALERT and overall["layout_conf_avg"] and previous["layout_conf_avg"]:
            drop = previous["layout_conf_avg"] - overall["layout_conf_avg"]
            if drop > ALERT_CONF_DROP:
                alerts.append({"level": "warning", "code": "confidence_drop",
                               "message": f"LayoutLMv3 confidence fell from {previous['layout_conf_avg']:.2f} to "
                                          f"{overall['layout_conf_avg']:.2f} - new document layouts? (data drift)"})
    for f in field_rows:
        if f["documents"] >= MIN_DOCS_FOR_ALERT and (f["rate"] or 0) > ALERT_CORRECTION_RATE:
            alerts.append({"level": "warning", "code": "field_corrections",
                           "message": f"{f['field']} ({f['doc_type']}) corrected in {f['rate']:.0%} of documents"})

    return {"window_days": days, "from": since.isoformat(), "to": now.isoformat(),
            "overall": overall, "previous_window": previous,
            "by_doc_type": [{"doc_type": t, **_block(rs)} for t, rs in sorted(by_type.items())],
            "corrections": {"total": len(corr), "fields": field_rows, "training_samples": dict(samples)},
            "daily": days_rows, "alerts": alerts}
