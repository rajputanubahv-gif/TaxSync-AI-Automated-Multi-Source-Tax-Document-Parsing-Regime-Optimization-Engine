"""DPDP Act 2023 (India's Digital Personal Data Protection Act):
  notice    what is collected, why, for how long, and the user's rights (English / Hindi)
  consents  the user's current choices + full history; the optional purpose can be withdrawn any time
  my data   everything stored about the user, decrypted, as one JSON download (right to access)
Erasure is DELETE /api/auth/me (returns a report of what was deleted)."""
import json
from datetime import datetime, timezone

from flask import Blueprint, Response, jsonify, request

import config
from taxsync.api.common import ApiError, client_ip, current_user_id, login_required
from taxsync.db.models import AuditLog, Consent, User
from taxsync.db.session import audit, session_scope
from taxsync.training.worker import withdraw_samples

bp = Blueprint("privacy", __name__, url_prefix="/api")

PURPOSES = {"processing": True, "model_improvement": False}        # purpose -> required?

NOTICE = {
    "en": {
        "title": "Privacy notice",
        "intro": "TaxSync AI reads the tax documents you upload to compare the old and new income-tax regimes for you.",
        "sections": [
            ["What we collect", "Your email and password (stored as a one-way hash), the documents you upload, the "
                                "values read from them (name, PAN, employer, salary, TDS, interest, deductions) and "
                                "the numbers you type."],
            ["Why", "Required: to read your documents and calculate your tax. Optional, only if you agree: to use the "
                    "corrections you make on the Check numbers page to train better models."],
            ["How it is protected", "Documents and every personal value are encrypted on the server. Nothing is sold "
                                    "or shared. Reports mask your PAN."],
            ["How long", f"Calculations and documents are deleted automatically after {config.RETENTION_HOURS} hours. "
                         "Training samples (only with your consent) stay until you withdraw consent or delete the account."],
            ["Your rights", "See and download all your data, withdraw the optional consent at any time, correct "
                            "values, and delete your account with everything in it (Settings)."],
        ],
        "contact": "Grievance officer: " + (config.GRIEVANCE_CONTACT or "the administrator of this TaxSync AI installation"),
    },
    "hi": {
        "title": "गोपनीयता सूचना",
        "intro": "TaxSync AI आपके अपलोड किए टैक्स दस्तावेज़ पढ़कर पुरानी और नई टैक्स व्यवस्था की तुलना करता है।",
        "sections": [
            ["हम क्या लेते हैं", "आपका ईमेल और पासवर्ड (एकतरफा हैश के रूप में), आपके अपलोड किए दस्तावेज़, उनसे पढ़ी गई "
                                 "जानकारी (नाम, PAN, नियोक्ता, वेतन, TDS, ब्याज, कटौतियां) और आपके भरे आंकड़े।"],
            ["क्यों", "ज़रूरी: आपके दस्तावेज़ पढ़ने और टैक्स की गणना के लिए। वैकल्पिक, सिर्फ आपकी सहमति से: आंकड़े जांचें "
                      "पेज पर आपके किए सुधारों से बेहतर मॉडल बनाने के लिए।"],
            ["सुरक्षा", "दस्तावेज़ और हर निजी जानकारी सर्वर पर एन्क्रिप्टेड रहती है। कुछ बेचा या साझा नहीं किया जाता। "
                        "रिपोर्ट में PAN छिपा रहता है।"],
            ["कितने समय तक", f"गणनाएं और दस्तावेज़ {config.RETENTION_HOURS} घंटे बाद अपने-आप हट जाते हैं। ट्रेनिंग सैंपल "
                             "(सिर्फ सहमति से) तब तक रहते हैं जब तक आप सहमति वापस न लें या खाता न हटाएं।"],
            ["आपके अधिकार", "अपना सारा डेटा देखें और डाउनलोड करें, वैकल्पिक सहमति कभी भी वापस लें, आंकड़े सुधारें, और "
                            "अपना खाता सब कुछ समेत हटाएं (सेटिंग्स)।"],
        ],
        "contact": "शिकायत अधिकारी: " + (config.GRIEVANCE_CONTACT or "इस TaxSync AI इंस्टॉलेशन के व्यवस्थापक"),
    },
}


@bp.get("/privacy/notice")
def notice():
    lang = request.args.get("lang", "en")
    body = NOTICE.get(lang, NOTICE["en"])
    return jsonify({"version": config.PRIVACY_NOTICE_VERSION, "purposes": PURPOSES, **body})


def _state(u):
    return {p: u.consent_now(p) for p in PURPOSES}


@bp.get("/me/consents")
@login_required
def my_consents():
    with session_scope() as s:
        u = s.get(User, current_user_id())
        return jsonify({"current": _state(u), "history": [c.to_dict() for c in u.consents],
                        "notice_version": config.PRIVACY_NOTICE_VERSION})


@bp.put("/me/consents")
@login_required
def set_consents():
    body = request.get_json(silent=True) or {}
    with session_scope() as s:
        u = s.get(User, current_user_id())
        state = _state(u)
        for purpose, granted in body.items():
            if purpose not in PURPOSES:
                raise ApiError(f"unknown purpose '{purpose}'")
            if PURPOSES[purpose] and not granted:
                raise ApiError("reading your documents is needed for the app to work - delete the account instead",
                               code="required_purpose")
            if bool(granted) != state[purpose]:
                s.add(Consent(user_id=u.id, purpose=purpose, granted=bool(granted),
                              notice_version=config.PRIVACY_NOTICE_VERSION))
                audit(s, "consent_given" if granted else "consent_withdrawn", u.id, ip=client_ip(), detail=purpose)
                if purpose == "model_improvement" and not granted:
                    n = withdraw_samples(u)               # withdrawing removes the training samples made so far
                    audit(s, "training_samples_deleted", u.id, detail=f"{n} sample(s)")
        s.flush()
        s.refresh(u)
        return jsonify({"current": _state(u), "history": [c.to_dict() for c in u.consents]})


@bp.get("/me/data")
@login_required
def my_data():
    """everything stored about the user, decrypted, as a JSON file"""
    with session_scope() as s:
        u = s.get(User, current_user_id())
        data = {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "notice_version": config.PRIVACY_NOTICE_VERSION,
            "account": {**u.to_dict(), "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                        "password": "stored only as a one-way hash", "two_factor": bool(u.totp_enabled)},
            "consents": [c.to_dict() for c in u.consents],
            "cases": [c.to_dict() for c in u.cases],
            "training_samples": [c.to_dict(with_sample=True) for c in u.corrections],
            "security_log": [a.to_dict() for a in s.query(AuditLog).filter(AuditLog.user_id == u.id)
                             .order_by(AuditLog.ts).all()],
        }
        audit(s, "data_exported", u.id, ip=client_ip())
    body = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    return Response(body, mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=TaxSync_my_data.json"})
