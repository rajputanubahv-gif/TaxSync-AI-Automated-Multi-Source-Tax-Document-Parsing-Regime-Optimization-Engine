"""Downloadable PDF report of one case (reportlab).  build_report(case_dict, lang="en" | "hi") -> PDF bytes.

Looks like the app ("ledger" style): navy header band, ink-blue accents, statement-style tables with a single rule
above a total and a double rule under the final figure. Fonts are bundled (IBM Plex Sans + Plex Sans Devanagari,
OFL licence, both have the rupee sign). Hindi needs text shaping (conjuncts such as क्ष), done by HarfBuzz through
reportlab; every piece of text therefore goes through a Paragraph. PAN is masked (ABCPE****F) so the report can
be shared. Amounts use Indian grouping (12,34,567).
"""
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, KeepTogether, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

# ---------------------------------------------------------------- look
NAVY = colors.HexColor("#10213a")
INK = colors.HexColor("#13202f")
SOFT = colors.HexColor("#586575")
RULE = colors.HexColor("#dfe4e6")
PANEL = colors.HexColor("#f2f4f3")
BLUE = colors.HexColor("#1f4e8c")
BLUE_SOFT = colors.HexColor("#e8eef7")
SIDE_SOFT = colors.HexColor("#9eabc0")
GREEN, GREEN_BG = colors.HexColor("#0a7a50"), colors.HexColor("#e1f1e9")
AMBER, AMBER_BG = colors.HexColor("#9a5b00"), colors.HexColor("#fbf0da")
RED, RED_BG = colors.HexColor("#b42318"), colors.HexColor("#fbe8e6")

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
W = PAGE_W - 2 * MARGIN
BAND_H = 38 * mm
FONT_DIR = Path(__file__).resolve().parent / "fonts"
FALLBACK = {"reg": "Helvetica", "med": "Helvetica", "semi": "Helvetica-Bold"}

# ---------------------------------------------------------------- words
TEXT = {
    "en": {
        "brand_sub": "Income-tax regime comparison report", "ay": "Assessment year {ay}", "fy": "Financial year {fy}",
        "ref": "Report {ref}, {date}", "running": "Income-tax regime comparison, AY {ay}",
        "footer": "Generated automatically from your documents. Check before filing; this is not tax advice.",
        "page": "Page {n} of {t}",
        "taxpayer": "Taxpayer", "pan": "PAN", "age": "Age on 31 March {y}", "employer": "Employer", "employers": "Employers",
        "docs_read": "Documents read", "docs_n": "{n} tax documents", "docs_1": "1 tax document", "income": "Income found",
        "head_salary": "Salary", "head_sb": "Savings interest", "head_fd": "FD interest", "head_div": "Dividend",
        "age_below_60": "Below 60", "age_60_to_80": "60 to 79 (senior citizen)", "age_above_80": "80 or older (super senior)",
        "summary": "Summary", "kicker": "Recommended for you", "regime_title": "{R} tax regime",
        "lower_by": "Your tax is lower than in the {O} regime by",
        "same": "Both regimes cost the same; the new regime is the default.",
        "refund_lbl": "Refund due to you", "pay_lbl": "Tax still to pay", "nil_lbl": "Nothing to pay or claim",
        "settle_cap": "Tax {tax} less TDS {tds}",
        "cmp_h": "Old and new regime, side by side (amounts in {rs})", "particulars": "Particulars",
        "col_old": "Old regime", "col_new": "New regime", "rec_tag": " (recommended)",
        "r_gti": "Gross total income", "r_ded": "Less: Deductions, Chapter VI-A", "r_taxable": "Taxable income",
        "r_slab": "Tax on slab rates", "r_87a": "Less: Rebate under section 87A", "r_sur": "Add: Surcharge",
        "r_cess": "Add: Health and education cess (4%)", "r_total": "Total tax liability",
        "r_tds": "Less: Tax already deducted (TDS)", "r_final": "Refund due / tax payable",
        "c_refund": "{v} refund", "c_pay": "{v} to pay",
        "src_h": "Where each number came from", "src_item": "Item", "src_amt": "Amount ({rs})", "src_from": "Taken from",
        "verified": "Verified",
        "next_h": "What to do next",
        "s_new": "File your income-tax return under the <b>new regime</b>. It is the default, so there is nothing extra to choose.",
        "s_old": "File your return under the <b>old regime</b>: in the return, choose to opt out of the new regime "
                 "(section 115BAC). Salaried taxpayers can make this choice every year in the return itself.",
        "s_form": "Likely return form: <b>{form}</b>{why}. File by the due date, normally 31 July {y}.",
        "itr1": "ITR-1 (Sahaj)", "itr2": "ITR-2", "itr2_why": ", as total income is above 50 lakh",
        "s_pay": "Pay <b>{v}</b> as self-assessment tax (challan ITNS 280, minor head 300) before filing, and enter the challan details in the return.",
        "s_refund": "A refund of <b>{v}</b> is issued after you file and e-verify the return. Keep your bank account pre-validated on the e-filing portal.",
        "s_warn": "Resolve before filing: {m}. Only TDS shown in Form 26AS is credited to you.",
        "s_match": "Match these figures with your Form 26AS and AIS on the income-tax portal before you file.",
        "docs_h": "Documents read", "d_doc": "Document", "d_file": "File", "d_key": "Key figures", "d_conf": "Confidence",
        "dt_form16": "Form 16", "dt_form26as": "Form 26AS", "dt_bank_statement": "Bank statement", "dt_other": "Not a tax document",
        "kv16": "{emp} (TAN {tan})<br/>Salary {paid}, TDS {tds}", "pb_ok": "Part B: employer totals cross-check",
        "pb_bad": "Part B: some totals did not cross-check", "kv26": "Deductors: {n}, TDS credited {tds}",
        "kvbank": "Account ending {last4}, {n} transactions<br/>Savings interest {sb}", "kvother": "Not used for tax",
        "a26_h": "Form 26AS: tax deducted at source, by deductor", "a_ded": "Deductor", "a_sec": "Section",
        "a_paid": "Paid ({rs})", "a_tds": "TDS ({rs})",
        "chk_h": "Cross-checks between your documents", "t_error": "Error", "t_warning": "Check", "t_info": "Matches", "t_note": "Note",
        "note": "Note: ", "old_r": "Old regime", "new_r": "New regime",
        "method": "How this report was made: the documents were read with OCR (Tesseract), sorted by a CNN document "
                  "classifier, and their fields extracted with LayoutLMv3 and spaCy. Form 16 Part B was checked against "
                  "the employer's own totals. Tax was computed with {engine} for AY {ay}.",
        "disclaimer": "This report was generated automatically and may contain reading errors. It is not tax, legal or "
                      "financial advice. Verify the figures on the income-tax e-filing portal or with a chartered "
                      "accountant before filing your return.",
        "no_tax": "Tax not calculated yet.", "tax_err": "Tax could not be calculated: {e}",
        "R_old": "Old", "R_new": "New", "r_old": "old", "r_new": "new",
        # summary sentences
        "sm_income": "For financial year {fy}, your documents show {income}.",
        "sm_salary": "salary of {v}{emp}", "sm_from": " from {e}", "sm_and": " and ", "sm_interest": " and interest of {v}",
        "sm_nosalary": "no salary",
        "sm_tds": "Tax of {v} has already been deducted at source",
        "sm_tds_bad": ", but Form 26AS does not match your Form 16; see the checks on page 2.",
        "sm_tds_ok": ", and Form 26AS confirms it.", "sm_end": ".",
        "sm_ded": "Deductions of {v} were read from Form 16 Part B and verified against your employer's own totals.",
        "sm_tax": "Your tax is {a} in the {r} regime and {b} in the {o} regime, so the <b>{r} regime saves {s}</b>.",
        "sm_same": "Your tax is the same in both regimes: {v}.",
        "sm_refund": "After the tax already deducted, <b>{v} comes back to you as a refund</b>.",
        "sm_pay": "After the tax already deducted, <b>{v} is still to be paid</b> before you file.",
        "sm_exact": "The tax already deducted covers your tax exactly.",
    },
    "hi": {
        "brand_sub": "आयकर व्यवस्था तुलना रिपोर्ट", "ay": "आकलन वर्ष {ay}", "fy": "वित्त वर्ष {fy}",
        "ref": "रिपोर्ट {ref}, {date}", "running": "आयकर व्यवस्था तुलना, आकलन वर्ष {ay}",
        "footer": "आपके दस्तावेज़ों से अपने-आप बनी रिपोर्ट। रिटर्न भरने से पहले जांचें; यह टैक्स सलाह नहीं है।",
        "page": "पेज {n} / {t}",
        "taxpayer": "करदाता", "pan": "PAN", "age": "31 मार्च {y} को उम्र", "employer": "नियोक्ता", "employers": "नियोक्ता",
        "docs_read": "पढ़े गए दस्तावेज़", "docs_n": "{n} टैक्स दस्तावेज़", "docs_1": "1 टैक्स दस्तावेज़", "income": "आय के स्रोत",
        "head_salary": "वेतन", "head_sb": "बचत खाते का ब्याज", "head_fd": "FD ब्याज", "head_div": "लाभांश",
        "age_below_60": "60 से कम", "age_60_to_80": "60 से 79 (वरिष्ठ नागरिक)", "age_above_80": "80 या अधिक (अति वरिष्ठ नागरिक)",
        "summary": "सारांश", "kicker": "आपके लिए सुझाव", "regime_title": "{R} टैक्स व्यवस्था",
        "lower_by": "{O} व्यवस्था की तुलना में आपका टैक्स इतना कम है",
        "same": "दोनों व्यवस्थाओं में टैक्स बराबर है; नई व्यवस्था डिफ़ॉल्ट है।",
        "refund_lbl": "आपको रिफंड मिलेगा", "pay_lbl": "अभी टैक्स भरना है", "nil_lbl": "न देना, न लेना",
        "settle_cap": "टैक्स {tax} में से TDS {tds} घटाकर",
        "cmp_h": "पुरानी और नई व्यवस्था, साथ-साथ (रकम {rs} में)", "particulars": "विवरण",
        "col_old": "पुरानी व्यवस्था", "col_new": "नई व्यवस्था", "rec_tag": " (सुझाई गई)",
        "r_gti": "कुल सकल आय", "r_ded": "घटाएं: कटौतियां, अध्याय VI-A", "r_taxable": "कर योग्य आय",
        "r_slab": "स्लैब दरों पर टैक्स", "r_87a": "घटाएं: धारा 87A की छूट", "r_sur": "जोड़ें: सरचार्ज",
        "r_cess": "जोड़ें: स्वास्थ्य और शिक्षा सेस (4%)", "r_total": "कुल टैक्स देनदारी",
        "r_tds": "घटाएं: पहले कटा टैक्स (TDS)", "r_final": "रिफंड / देय टैक्स",
        "c_refund": "{v} रिफंड", "c_pay": "{v} देना है",
        "src_h": "हर आंकड़ा कहां से आया", "src_item": "मद", "src_amt": "रकम ({rs})", "src_from": "कहां से लिया",
        "verified": "सत्यापित",
        "next_h": "आगे क्या करें",
        "s_new": "अपना इनकम टैक्स रिटर्न <b>नई व्यवस्था</b> में भरें। यह डिफ़ॉल्ट है, इसलिए अलग से कुछ चुनना नहीं है।",
        "s_old": "रिटर्न <b>पुरानी व्यवस्था</b> में भरें: रिटर्न में नई व्यवस्था (धारा 115BAC) से बाहर निकलने का विकल्प चुनें। "
                 "वेतनभोगी करदाता यह चुनाव हर साल रिटर्न में ही कर सकते हैं।",
        "s_form": "संभावित रिटर्न फ़ॉर्म: <b>{form}</b>{why}। अंतिम तारीख तक रिटर्न भरें, आमतौर पर 31 जुलाई {y}।",
        "itr1": "ITR-1 (सहज)", "itr2": "ITR-2", "itr2_why": ", क्योंकि कुल आय 50 लाख से ज़्यादा है",
        "s_pay": "रिटर्न भरने से पहले <b>{v}</b> सेल्फ-असेसमेंट टैक्स के रूप में जमा करें (चालान ITNS 280, माइनर हेड 300) और चालान की जानकारी रिटर्न में भरें।",
        "s_refund": "<b>{v}</b> का रिफंड रिटर्न भरने और ई-वेरिफ़ाई करने के बाद मिलता है। ई-फ़ाइलिंग पोर्टल पर अपना बैंक खाता प्री-वैलिडेट रखें।",
        "s_warn": "रिटर्न से पहले सुलझाएं: {m}। आपको सिर्फ वही TDS मिलता है जो Form 26AS में दिखता है।",
        "s_match": "रिटर्न भरने से पहले ये आंकड़े इनकम टैक्स पोर्टल पर अपने Form 26AS और AIS से मिला लें।",
        "docs_h": "पढ़े गए दस्तावेज़", "d_doc": "दस्तावेज़", "d_file": "फ़ाइल", "d_key": "मुख्य आंकड़े", "d_conf": "भरोसा",
        "dt_form16": "Form 16", "dt_form26as": "Form 26AS", "dt_bank_statement": "बैंक स्टेटमेंट", "dt_other": "टैक्स दस्तावेज़ नहीं",
        "kv16": "{emp} (TAN {tan})<br/>वेतन {paid}, TDS {tds}", "pb_ok": "Part B: नियोक्ता के टोटल मेल खाते हैं",
        "pb_bad": "Part B: कुछ टोटल मेल नहीं खाए", "kv26": "{n} कटौतीकर्ता, जमा TDS {tds}",
        "kvbank": "खाता, अंतिम अंक {last4}, {n} लेन-देन<br/>बचत खाते का ब्याज {sb}", "kvother": "टैक्स के लिए इस्तेमाल नहीं",
        "a26_h": "Form 26AS: स्रोत पर काटा गया टैक्स, कटौतीकर्ता के अनुसार", "a_ded": "कटौतीकर्ता", "a_sec": "धारा",
        "a_paid": "भुगतान ({rs})", "a_tds": "TDS ({rs})",
        "chk_h": "आपके दस्तावेज़ों की आपसी जांच", "t_error": "गलती", "t_warning": "जांचें", "t_info": "मेल खाता है", "t_note": "नोट",
        "note": "नोट: ", "old_r": "पुरानी व्यवस्था", "new_r": "नई व्यवस्था",
        "method": "यह रिपोर्ट कैसे बनी: दस्तावेज़ OCR (Tesseract) से पढ़े गए, CNN दस्तावेज़ क्लासिफ़ायर से उनका प्रकार पहचाना गया, "
                  "और LayoutLMv3 व spaCy से फ़ील्ड निकाले गए। Form 16 Part B को नियोक्ता के अपने टोटल से जांचा गया। "
                  "टैक्स की गणना {engine} से आकलन वर्ष {ay} के नियमों पर की गई।",
        "disclaimer": "यह रिपोर्ट अपने-आप बनी है और इसमें पढ़ने की गलतियां हो सकती हैं। यह टैक्स, कानूनी या वित्तीय सलाह "
                      "नहीं है। रिटर्न भरने से पहले आंकड़े इनकम टैक्स ई-फ़ाइलिंग पोर्टल पर या किसी चार्टर्ड अकाउंटेंट से जांच लें।",
        "no_tax": "टैक्स की गणना अभी नहीं हुई है।", "tax_err": "टैक्स की गणना नहीं हो सकी: {e}",
        "R_old": "पुरानी", "R_new": "नई", "r_old": "पुरानी", "r_new": "नई",
        "sm_income": "वित्त वर्ष {fy} के लिए आपके दस्तावेज़ों में {income} दिख रहा है।",
        "sm_salary": "{emp}{v} का वेतन", "sm_from": "{e} से ", "sm_and": " और ", "sm_interest": " और {v} का ब्याज",
        "sm_nosalary": "कोई वेतन नहीं",
        "sm_tds": "{v} का टैक्स पहले ही स्रोत पर काटा जा चुका है",
        "sm_tds_bad": ", लेकिन Form 26AS आपके Form 16 से मेल नहीं खाता; पेज 2 पर जांच देखें।",
        "sm_tds_ok": ", और Form 26AS इसकी पुष्टि करता है।", "sm_end": "।",
        "sm_ded": "Form 16 Part B से {v} की कटौतियां पढ़ी गईं और नियोक्ता के अपने टोटल से उनकी जांच हो गई।",
        "sm_tax": "आपका टैक्स {r} व्यवस्था में {a} और {o} व्यवस्था में {b} है, इसलिए <b>{r} व्यवस्था से {s} की बचत</b> होती है।",
        "sm_same": "दोनों व्यवस्थाओं में आपका टैक्स बराबर है: {v}।",
        "sm_refund": "पहले कटे टैक्स के बाद <b>{v} आपको रिफंड के रूप में वापस मिलेंगे</b>।",
        "sm_pay": "पहले कटे टैक्स के बाद भी <b>{v} टैक्स भरना बाकी है</b>; रिटर्न से पहले इसे जमा करें।",
        "sm_exact": "पहले कटा टैक्स आपके टैक्स के बिल्कुल बराबर है।",
    },
}

# backend labels -> Hindi (items, sources, cross-check messages, engine notes)
ITEM_HI = [("salary - ", "वेतन - {rest}"), ("exempt allowances", "धारा 10 की छूट (HRA/LTA, सिर्फ पुरानी व्यवस्था)"),
           ("tds on salary", "वेतन पर TDS"), ("other tds", "अन्य TDS"), ("fd / deposit interest", "FD / जमा पर ब्याज"),
           ("savings bank interest", "बचत खाते का ब्याज"), ("dividend", "लाभांश"), ("other sources", "अन्य स्रोत"),
           ("80ccd(1b)", "80CCD(1B): अपना NPS"), ("80c", "80C: LIC, PPF, ELSS, EPF, ट्यूशन"),
           ("80d health insurance (parents)", "80D: हेल्थ इंश्योरेंस, माता-पिता"),
           ("80d", "80D: हेल्थ इंश्योरेंस, आप और परिवार"), ("80e", "80E: एजुकेशन लोन का ब्याज"), ("80g", "80G: दान"),
           ("80tta", "80TTA / 80TTB: बैंक ब्याज"), ("professional tax", "प्रोफेशनल टैक्स")]
SOURCE_HI = [("Form 16 Part B (verified)", "Form 16 Part B"), ("entered by user", "आपने भरा"),
             ("80TTA: savings interest in bank statement", "80TTA: बैंक स्टेटमेंट का बचत ब्याज"),
             ("26AS other sections", "26AS अन्य धाराएं"), ("26AS (non-192)", "26AS (192 के अलावा)"),
             ("bank statement", "बैंक स्टेटमेंट"), (" sec ", " धारा ")]
CHECK_HI = [
    (r"TAN (\w+): Form 16 TDS (\S+) matches 26AS \((\S+)\)", r"TAN \1: Form 16 का TDS 26AS से मेल खाता है (\3)"),
    (r"TAN (\w+): Form 16 TDS (\S+) vs 26AS TDS (\S+) \(difference (\S+)\)",
     r"TAN \1: Form 16 में TDS \2, जबकि 26AS में \3 (अंतर \4)"),
    (r"employer TAN (\w+) \(Form 16 TDS (\S+)\) not found in Form 26AS", r"नियोक्ता का TAN \1 (Form 16 TDS \2) Form 26AS में नहीं मिला"),
    (r"bank statement shows savings interest (\S+) \(taxable under 'other sources'\)",
     r"बैंक स्टेटमेंट में बचत खाते का ब्याज \1 है (अन्य स्रोतों की आय में टैक्स योग्य)"),
    (r"interest in 26AS \(194A\) (\S+) vs bank statement (\S+)", r"26AS (194A) में ब्याज \1, बैंक स्टेटमेंट में \2"),
    (r"documents belong to different PANs: (.+)", r"दस्तावेज़ अलग-अलग PAN के हैं: \1"),
    (r"name differs: (.+)", r"नाम अलग है: \1"),
    (r"(\w+) is for AY (\S+), but the calculation is for AY (\S+)", r"\1 आकलन वर्ष \2 का है, जबकि गणना आकलन वर्ष \3 की है"),
]
NEW_REGIME_NOTE_HI = ("नई व्यवस्था (धारा 115BAC) में HRA/LTA की छूट, प्रोफेशनल टैक्स और अध्याय VI-A की ज़्यादातर "
                      "कटौतियां (जैसे 80C, 80D, 80TTA) नहीं मिलतीं, इसलिए उन्हें हटाया गया है।")


def inr(x):
    """1234567.5 -> '12,34,568' (whole rupees, Indian grouping)"""
    if x in (None, ""):
        return "-"
    try:
        n = int(Decimal(str(x)).quantize(Decimal("1")))
    except (InvalidOperation, ValueError):
        return str(x)
    sign, s = ("-" if n < 0 else ""), str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return sign + s


def num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def mask_pan(p):
    p = str(p or "")
    return p[:5] + "****" + p[-1] if len(p) == 10 else (p or "-")


def _val(rec, field):
    return ((rec.get("fields") or {}).get(field) or {}).get("value")


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- fonts
_FONTS = {}


def _fonts(lang):
    """-> ({reg, med, semi}, rupee-sign, shaping on?) for the language; falls back to Helvetica if files are missing"""
    if lang in _FONTS:
        return _FONTS[lang]
    files = ({"reg": "IBMPlexSansDevanagari-Regular", "med": "IBMPlexSansDevanagari-Medium",
              "semi": "IBMPlexSansDevanagari-SemiBold"} if lang == "hi" else
             {"reg": "IBMPlexSans-Regular", "med": "IBMPlexSans-Medium", "semi": "IBMPlexSans-SemiBold"})
    try:
        names = {}
        for key, f in files.items():
            if f not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(f, str(FONT_DIR / f"{f}.ttf")))
            names[key] = f
        pdfmetrics.registerFontFamily(names["reg"], normal=names["reg"], bold=names["semi"],
                                      italic=names["reg"], boldItalic=names["semi"])
        shaping = lang == "hi" and bool(pdfmetrics.getFont(names["reg"]).shapable)
        _FONTS[lang] = (names, "₹", shaping)
    except Exception:
        _FONTS[lang] = (dict(FALLBACK), "Rs. ", False)
    return _FONTS[lang]


# ---------------------------------------------------------------- the report
def build_report(case: dict, lang: str = "en") -> bytes:
    lang = lang if lang in TEXT else "en"
    F, RS, SHAPE = _fonts(lang)
    if lang == "hi" and not SHAPE:                     # without HarfBuzz, Hindi would print broken letters
        lang = "en"
        F, RS, SHAPE = _fonts("en")
    T = TEXT[lang]

    def t(key, **kw):
        s = T[key]
        return s.format(**kw) if kw else s

    def money(x):
        return RS + inr(x)

    def pretty(msg):
        """'TDS 120000.00 vs 90000.00' -> 'TDS ₹1,20,000 vs ₹90,000' for messages written by the checks"""
        return re.sub(r"(?<![\w.])(\d{3,})\.\d{2}(?!\d)", lambda m: money(m.group(1)), str(msg))

    def style(name, **kw):
        base = dict(fontName=F["reg"], fontSize=9, leading=13 if lang == "en" else 14.5, textColor=INK, shaping=int(SHAPE))
        base.update(kw)
        return ParagraphStyle(name, **base)

    S = {
        "b": style("b"),
        "small": style("small", fontSize=7.6, leading=10.5 if lang == "en" else 11.2, textColor=SOFT),
        "cell": style("cell", fontSize=8.6, leading=11.5 if lang == "en" else 12.4),
        "cell_r": style("cell_r", fontSize=8.6, leading=11.5 if lang == "en" else 12.4, alignment=TA_RIGHT),
        "cell_rs": style("cell_rs", fontName=F["semi"], fontSize=9.2, leading=12 if lang == "en" else 13.5, alignment=TA_RIGHT),
        "cell_s": style("cell_s", fontName=F["semi"], fontSize=9.2, leading=12 if lang == "en" else 13.5),
        "head": style("head", fontName=F["med"], fontSize=7.8, leading=10 if lang == "en" else 12, textColor=SOFT),
        "head_r": style("head_r", fontName=F["med"], fontSize=7.8, leading=10 if lang == "en" else 12, textColor=SOFT, alignment=TA_RIGHT),
        "h": style("h", fontName=F["semi"], fontSize=11.5, leading=15 if lang == "en" else 16,
                   spaceBefore=16 if lang == "en" else 12, spaceAfter=6 if lang == "en" else 4),
        "label": style("label", fontSize=7.8, leading=10 if lang == "en" else 12, textColor=SOFT),
        "value": style("value", fontName=F["med"], fontSize=9.6, leading=12.5 if lang == "en" else 14),
        "kicker": style("kicker", fontName=F["med"], fontSize=8.8, leading=11 if lang == "en" else 13, textColor=BLUE),
        "verdict": style("verdict", fontName=F["semi"], fontSize=20, leading=24 if lang == "en" else 28),
        "verdict_sub": style("verdict_sub", fontSize=10, leading=14 if lang == "en" else 16, textColor=SOFT),
        "summary": style("summary", fontSize=9.8, leading=14.5 if lang == "en" else 16),
    }

    def P(text, st="cell"):
        return Paragraph(text if isinstance(text, str) and "<" in text else _esc(text), S[st])

    def draw(c, text, x, y, font, size, color, align="left"):
        """canvas text that is shaped like the rest (Hindi): a one-line Paragraph placed on its baseline"""
        p = Paragraph(_esc(text), ParagraphStyle("d", fontName=font, fontSize=size, leading=size * 1.25, textColor=color,
                                                 shaping=int(SHAPE), alignment=TA_RIGHT if align == "right" else TA_LEFT))
        width = 120 * mm
        _, h = p.wrap(width, size * 3)
        p.drawOn(c, x - width if align == "right" else x, y - size * 0.28)

    class LedgerAmount(Flowable):
        """an amount with the accounting double rule under it - the report's one bold element"""

        def __init__(self, text, size=26, color=INK):
            super().__init__()
            self.text, self.size, self.color = text, size, color
            self.tw = pdfmetrics.stringWidth(text, F["semi"], size)

        def wrap(self, aw, ah):
            return min(aw, self.tw + 2), self.size * 1.05 + 7

        def draw(self):
            c = self.canv
            c.setFillColor(self.color)
            c.setFont(F["semi"], self.size)
            c.drawString(0, 7, self.text)                   # digits and the rupee sign need no shaping
            c.setStrokeColor(self.color)
            c.setLineWidth(0.9)
            c.line(0, 3.4, self.tw, 3.4)
            c.line(0, 0.9, self.tw, 0.9)

    class Tag(Flowable):
        """small coloured label (Verified, Check ...)"""

        def __init__(self, text, fg, bg):
            super().__init__()
            self.p = Paragraph(_esc(text), ParagraphStyle("tag", fontName=F["med"], fontSize=7.2, leading=9, textColor=fg,
                                                          shaping=int(SHAPE)))
            self.bg = bg
            self.tw = pdfmetrics.stringWidth(text, F["med"], 7.2) + 9

        def wrap(self, aw, ah):
            return self.tw, 12.5

        def draw(self):
            self.canv.setFillColor(self.bg)
            self.canv.roundRect(0, 0, self.tw, 12.5, 2, stroke=0, fill=1)
            self.p.wrap(self.tw, 12)
            self.p.drawOn(self.canv, 4.5, 2.2)

    def grid(rows, widths, header=True, right_cols=()):
        out = []
        for r_i, row in enumerate(rows):
            cells = []
            for c_i, cell in enumerate(row):
                if isinstance(cell, (str, int, float)) or cell is None:
                    right = c_i in right_cols
                    st = ("head_r" if right else "head") if header and r_i == 0 else ("cell_r" if right else "cell")
                    cell = P("" if cell is None else str(cell), st)
                cells.append(cell)
            out.append(cells)
        tb = Table(out, colWidths=widths, repeatRows=1 if header else 0)
        st = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
              ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
              ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6)]
        if header:
            st.append(("LINEBELOW", (0, 0), (-1, 0), 0.8, INK))
        tb.setStyle(TableStyle(st))
        return tb

    # ------------------------------------------------------------ data
    docs = [d["record"] if "record" in d else d for d in case.get("documents", [])]
    tax = case.get("tax") or {}
    inputs = case.get("user_inputs") or {}
    ay = case.get("assessment_year") or tax.get("assessment_year") or "2026-27"
    fy = f"{int(ay[:4]) - 1}-{ay[2:4]}"
    ref = f"TS-{str(case.get('id', '-'))[:8].upper()}"
    made = datetime.now()
    name = next((_val(r, k) for r in docs for k in ("EMPLOYEE_NAME", "ASSESSEE_NAME", "ACCOUNT_NAME") if _val(r, k)), None)
    pan = next((_val(r, k) for r in docs for k in ("EMPLOYEE_PAN", "PAN") if _val(r, k)), None)
    employers = list(dict.fromkeys(_val(r, "EMPLOYER_NAME") for r in docs
                                   if r.get("doc_type") == "form16" and _val(r, "EMPLOYER_NAME")))
    used = tax.get("inputs_used", [])
    R = {"old": t("R_old"), "new": t("R_new")}
    r_ = {"old": t("r_old"), "new": t("r_new")}

    def item_name(item):
        if lang == "en":
            return item
        low = str(item).lower()
        for prefix, hi in ITEM_HI:
            if low.startswith(prefix):
                return hi.format(rest=str(item)[len(prefix):])
        return item

    def source_name(src):
        src = str(src or "-")
        if lang == "hi":
            for a, b in SOURCE_HI:
                src = src.replace(a, b)
        return src.replace("(verified)", "").strip()

    def check_msg(msg):
        msg = str(msg)
        if lang == "hi":
            for pat, rep in CHECK_HI:
                msg = re.sub(pat, rep, msg)
        return pretty(msg)

    # ------------------------------------------------------------ page furniture
    def footer(c):
        c.saveState()
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        c.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
        draw(c, t("footer"), MARGIN, 10 * mm, F["reg"], 7.5, SOFT)
        c.restoreState()

    def first_page(c, d):
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, PAGE_H - BAND_H, PAGE_W, BAND_H, stroke=0, fill=1)
        top = PAGE_H - 15 * mm
        c.setFillColor(colors.HexColor("#eef2f7"))
        c.roundRect(MARGIN, top - 6.2 * mm, 10.5 * mm, 10.5 * mm, 1.6 * mm, stroke=0, fill=1)
        c.setFillColor(NAVY)
        c.setFont(F["semi"], 15 if RS == "₹" else 10)
        c.drawCentredString(MARGIN + 5.25 * mm, top - 3 * mm, "₹" if RS == "₹" else "Rs")
        c.setFillColor(colors.white)
        c.setFont(F["semi"], 15)
        c.drawString(MARGIN + 14.5 * mm, top - 0.6 * mm, "TaxSync AI")
        draw(c, t("brand_sub"), MARGIN + 14.5 * mm, top - 5.6 * mm, F["reg"], 9, SIDE_SOFT)
        right = PAGE_W - MARGIN
        draw(c, t("ay", ay=ay), right, top - 0.6 * mm, F["med"], 9.5, colors.white, "right")
        draw(c, t("fy", fy=fy), right, top - 5.3 * mm, F["reg"], 8.2, SIDE_SOFT, "right")
        draw(c, t("ref", ref=ref, date=made.strftime("%d %b %Y" if lang == "en" else "%d-%m-%Y")), right, top - 9.8 * mm, F["reg"], 8.2, SIDE_SOFT, "right")
        c.restoreState()
        footer(c)

    def later_pages(c, d):
        c.saveState()
        c.setFont(F["semi"], 8.5)
        c.setFillColor(INK)
        c.drawString(MARGIN, PAGE_H - 12 * mm, "TaxSync AI")
        draw(c, t("running", ay=ay), MARGIN + 19 * mm, PAGE_H - 12 * mm, F["reg"], 8.2, SOFT)
        who = ", ".join(x for x in (name, f"PAN {mask_pan(pan)}" if pan else None) if x)
        draw(c, who, PAGE_W - MARGIN, PAGE_H - 12 * mm, F["reg"], 8.2, SOFT, "right")
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        c.line(MARGIN, PAGE_H - 14.5 * mm, PAGE_W - MARGIN, PAGE_H - 14.5 * mm)
        c.restoreState()
        footer(c)

    class NumberedCanvas(rl_canvas.Canvas):
        """'Page 1 of 2' needs the page count, known only at the end"""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                draw(self, t("page", n=self._pageNumber, t=total), PAGE_W - MARGIN, 10 * mm, F["reg"], 7.5, SOFT, "right")
                super().showPage()
            super().save()

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=20 * mm,
                          bottomMargin=20 * mm, title=f"TaxSync AI report {ref}", author="TaxSync AI",
                          subject=f"Old vs new tax regime, AY {ay}", lang="hi-IN" if lang == "hi" else "en-IN")
    first = Frame(MARGIN, 18 * mm, W, PAGE_H - BAND_H - 7 * mm - 18 * mm, id="first")
    rest = Frame(MARGIN, 18 * mm, W, PAGE_H - 20 * mm - 18 * mm, id="rest")
    doc.addPageTemplates([PageTemplate("first", [first], onPage=first_page, autoNextPageTemplate="rest"),
                          PageTemplate("rest", [rest], onPage=later_pages)])
    story = []

    # ------------------------------------------------------------ taxpayer panel
    def pair(label, value):
        return [P(label, "label"), P(value or "-", "value")]

    n_docs = sum(1 for r in docs if r.get("doc_type") in ("form16", "form26as", "bank_statement"))
    heads = []
    for i in used:
        item = str(i.get("item", "")).lower()
        head = ("head_salary" if item.startswith("salary") else "head_sb" if "savings" in item
                else "head_fd" if ("fd" in item or "deposit" in item) else "head_div" if "dividend" in item else None)
        if head and num(i.get("amount")) and t(head) not in heads:
            heads.append(t(head))
    panel = Table([
        [pair(t("taxpayer"), name), pair(t("pan"), mask_pan(pan)),
         pair(t("age", y=ay[:4]), t("age_" + inputs.get("age_band", "below_60")) if ("age_" + inputs.get("age_band", "below_60")) in T else t("age_below_60"))],
        [pair(t("employers") if len(employers) > 1 else t("employer"), ", ".join(employers) or "-"),
         pair(t("docs_read"), t("docs_1") if n_docs == 1 else t("docs_n", n=n_docs)), pair(t("income"), ", ".join(heads) or "-")],
    ], colWidths=[W * .44, W * .28, W * .28])
    panel.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 9)]))
    story += [panel]

    if tax and "old" in tax:
        o, n = tax["old"], tax["new"]
        rec = tax["recommended"]
        best = tax[rec]
        other = "old" if rec == "new" else "new"
        save = num(tax.get("savings"))
        refund, payable = num(best.get("refund")), num(best.get("payable"))
        checks = case.get("cross_checks") or []

        # -------------------------------------------------------- summary: the whole result in a few sentences
        amt = lambda pred: sum(num(i.get("amount")) for i in used if pred(str(i.get("item", "")).lower()))
        salary = amt(lambda x: x.startswith("salary"))
        interest = amt(lambda x: "interest" in x and not x.startswith("80tt"))
        tds = amt(lambda x: x.startswith("tds") or x == "other tds")
        verified = [i for i in used if "verified" in str(i.get("source", "")).lower()
                    and not str(i.get("item", "")).lower().startswith("exempt")]
        emp = t("sm_from", e=t("sm_and").join(employers)) if employers else ""
        income = t("sm_salary", v=money(salary), emp=emp) if salary else t("sm_nosalary")
        if interest:
            income += t("sm_interest", v=money(interest))
        mismatch = [c for c in checks if c.get("level") in ("warning", "error") and "tds" in str(c.get("message", "")).lower()]
        matched = any(c.get("level") == "info" and "matches 26as" in str(c.get("message", "")).lower() for c in checks)
        sm = [t("sm_income", fy=fy, income=_esc(income)),
              t("sm_tds", v=money(tds)) + (t("sm_tds_bad") if mismatch else t("sm_tds_ok") if matched else t("sm_end"))]
        if verified:
            sm.append(t("sm_ded", v=money(sum(num(i.get("amount")) for i in verified))))
        sm.append(t("sm_tax", a=money(best.get("total_tax")), b=money(tax[other].get("total_tax")), r=r_[rec], o=r_[other],
                    s=money(save)) if save > 0 else t("sm_same", v=money(best.get("total_tax"))))
        sm.append(t("sm_refund", v=money(refund)) if refund > 0 else t("sm_pay", v=money(payable)) if payable > 0 else t("sm_exact"))
        summ = Table([[[Paragraph(_esc(t("summary")), ParagraphStyle("sh", parent=S["h"], spaceBefore=0, spaceAfter=3)),
                        Paragraph(" ".join(sm), S["summary"])]]], colWidths=[W])
        summ.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 2.5, BLUE), ("LEFTPADDING", (0, 0), (-1, -1), 12),
                                  ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story += [Spacer(1, 14), summ]

        # -------------------------------------------------------- verdict
        left = [P(t("kicker"), "kicker"), Spacer(1, 4), P(t("regime_title", R=R[rec]), "verdict"), Spacer(1, 3),
                P(t("lower_by", O=r_[other]) if save > 0 else t("same"), "verdict_sub")]
        if save > 0:
            left += [Spacer(1, 10), LedgerAmount(money(save), 28, BLUE)]
        settle_label, settle_amt, settle_col = ((t("refund_lbl"), refund, GREEN) if refund > 0 else
                                                (t("pay_lbl"), payable, RED) if payable > 0 else (t("nil_lbl"), 0, INK))
        right = [P(settle_label, "label"), Spacer(1, 3), LedgerAmount(money(settle_amt), 18, settle_col), Spacer(1, 4),
                 P(t("settle_cap", tax=money(best.get("total_tax")), tds=money(best.get("tds_paid"))), "small")]
        box = Table([[right]], colWidths=[W * .34])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 11), ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                                 ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 11)]))
        verdict = Table([[left, box]], colWidths=[W * .62, W * .38])
        verdict.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                     ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
        story += [Spacer(1, 16), verdict]

        # -------------------------------------------------------- comparison statement
        lines = [("r_gti", "gross_total_income"), ("r_ded", "deductions"), ("r_taxable", "taxable_income"),
                 ("r_slab", "slab_tax"), ("r_87a", "rebate_87a"), ("r_sur", "surcharge"), ("r_cess", "cess")]
        rc = 1 if rec == "old" else 2
        hdr_old = t("col_old") + (t("rec_tag") if rec == "old" else "")
        hdr_new = t("col_new") + (t("rec_tag") if rec == "new" else "")
        head_blue = style("hb", fontName=F["med"], fontSize=8.2, textColor=BLUE, alignment=TA_RIGHT,
                          leading=10.5 if lang == "en" else 12.5)
        rows = [[P(t("particulars"), "head"), Paragraph(_esc(hdr_old), head_blue if rc == 1 else S["head_r"]),
                 Paragraph(_esc(hdr_new), head_blue if rc == 2 else S["head_r"])]]
        for key, field in lines:
            rows.append([P(t(key)), P(inr(o.get(field)), "cell_r"), P(inr(n.get(field)), "cell_r")])
        i_total = len(rows)
        rows.append([P(t("r_total"), "cell_s"), P(inr(o.get("total_tax")), "cell_rs"), P(inr(n.get("total_tax")), "cell_rs")])
        rows.append([P(t("r_tds")), P(inr(o.get("tds_paid")), "cell_r"), P(inr(n.get("tds_paid")), "cell_r")])

        def settle(side):
            col = GREEN if num(side.get("refund")) > 0 else RED if num(side.get("payable")) > 0 else INK
            txt = (t("c_refund", v=inr(side.get("refund"))) if num(side.get("refund")) > 0
                   else t("c_pay", v=inr(side.get("payable"))) if num(side.get("payable")) > 0 else "0")
            return Paragraph(_esc(txt), ParagraphStyle("st", parent=S["cell_rs"], textColor=col))
        i_final = len(rows)
        rows.append([P(t("r_final"), "cell_s"), settle(o), settle(n)])
        rows.append(["", "", ""])                                   # carries the second line of the double rule
        tb = Table(rows, colWidths=[W * .5, W * .25, W * .25], rowHeights=[None] * (len(rows) - 1) + [2.2])
        tb.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -2), 4), ("BOTTOMPADDING", (0, 0), (-1, -2), 4),
            ("TOPPADDING", (0, -1), (-1, -1), 0), ("BOTTOMPADDING", (0, -1), (-1, -1), 0),
            ("LINEBELOW", (0, 1), (-1, i_total - 2), 0.5, RULE), ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
            ("BACKGROUND", (rc, 0), (rc, -2), BLUE_SOFT),
            ("LINEABOVE", (0, i_total), (-1, i_total), 0.8, INK), ("LINEBELOW", (0, i_total), (-1, i_total), 0.5, RULE),
            ("LINEABOVE", (0, i_final), (-1, i_final), 0.8, INK), ("LINEBELOW", (0, i_final), (-1, i_final), 0.8, INK),
            ("LINEBELOW", (0, -1), (-1, -1), 0.8, INK)]))
        story += [P(t("cmp_h", rs=RS.strip()), "h"), tb]

        # -------------------------------------------------------- sources
        rows = [[t("src_item"), t("src_amt", rs=RS.strip()), t("src_from"), ""]]
        for i in used:
            if num(i.get("amount")) == 0:
                continue
            src = str(i.get("source") or "-")
            rows.append([item_name(i.get("item")), inr(i.get("amount")), source_name(src),
                         Tag(t("verified"), GREEN, GREEN_BG) if "verified" in src.lower() else ""])
        story += [CondPageBreak(45 * mm), P(t("src_h"), "h"), grid(rows, [W * .40, W * .16, W * .31, W * .13], right_cols=[1])]

        # -------------------------------------------------------- next steps (a real sequence -> numbered)
        warnings = [c for c in checks if c.get("level") in ("warning", "error")]
        small_case = num(best.get("taxable_income")) <= 5_000_000
        steps = [t("s_new") if rec == "new" else t("s_old"),
                 t("s_form", form=t("itr1") if small_case else t("itr2"), why="" if small_case else t("itr2_why"), y=ay[:4])]
        if payable > 0:
            steps.append(t("s_pay", v=money(payable)))
        if refund > 0:
            steps.append(t("s_refund", v=money(refund)))
        for w in warnings[:3]:
            steps.append(t("s_warn", m=_esc(check_msg(w.get("message")))))
        steps.append(t("s_match"))
        rows = [[P(f"{k}.", "b"), Paragraph(s, S["b"])] for k, s in enumerate(steps, 1)]
        steps_t = Table(rows, colWidths=[7 * mm, W - 7 * mm - 26])
        steps_t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        box = Table([[[Paragraph(_esc(t("next_h")), ParagraphStyle("nx", parent=S["h"], spaceBefore=0)), steps_t]]], colWidths=[W])
        box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, RULE), ("LINEBEFORE", (0, 0), (0, -1), 2.5, BLUE),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 13), ("TOPPADDING", (0, 0), (-1, -1), 10),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        story += [Spacer(1, 16), KeepTogether([box])]
    elif tax.get("error"):
        story += [Spacer(1, 12), P(t("tax_err", e=tax["error"]), "b")]
    else:
        story += [Spacer(1, 12), P(t("no_tax"), "b")]

    # ------------------------------------------------------------ documents
    rows = [[t("d_doc"), t("d_file"), t("d_key"), t("d_conf")]]
    for r in docs:
        dt = r.get("doc_type")
        if dt == "form16":
            x = r.get("form16") or {}
            kv = t("kv16", emp=_esc(_val(r, "EMPLOYER_NAME") or "-"), tan=_esc(_val(r, "TAN") or "-"),
                   paid=money(x.get("amount_paid")), tds=money(x.get("tds_deducted")))
            if r.get("part_b"):
                kv += "<br/>" + (t("pb_ok") if r["part_b"].get("verified") else t("pb_bad"))
        elif dt == "form26as":
            x = r.get("form26as") or {}
            kv = t("kv26", n=len(x.get("deductors", [])), tds=money(x.get("total_tds")))
        elif dt == "bank_statement":
            x = r.get("bank_statement") or {}
            kv = t("kvbank", last4=_esc(str(_val(r, "ACCOUNT_NO") or "")[-4:] or "-"), n=len(x.get("transactions", [])),
                   sb=money(x.get("savings_interest")))
        else:
            kv = t("kvother")
        conf = (r.get("doc_type_detail") or {}).get("confidence")
        key = "dt_" + str(dt)
        rows.append([t(key) if key in T else str(dt), str(r.get("file", "-")), Paragraph(kv, S["cell"]),
                     f"{conf:.0%}" if isinstance(conf, (int, float)) else "-"])
    story += [CondPageBreak(40 * mm), P(t("docs_h"), "h"), grid(rows, [W * .17, W * .25, W * .44, W * .14], right_cols=[3])]

    for r in docs:
        if r.get("doc_type") != "form26as":
            continue
        rows = [[t("a_ded"), "TAN", t("a_sec"), t("a_paid", rs=RS.strip()), t("a_tds", rs=RS.strip())]]
        for d in (r.get("form26as") or {}).get("deductors", []):
            rows.append([d.get("name") or "-", d.get("tan") or "-", ", ".join(d.get("sections") or []) or "-",
                         inr(d.get("total_paid")), inr(d.get("total_tds"))])
        story += [KeepTogether([P(t("a26_h"), "h"),
                                grid(rows, [W * .36, W * .17, W * .13, W * .17, W * .17], right_cols=[3, 4])])]

    # ------------------------------------------------------------ checks
    checks = list(case.get("cross_checks") or [])
    for r in docs:
        for i in r.get("issues", []):
            if i["level"] in ("error", "warning"):
                checks.append({"level": i["level"], "message": f"{r.get('file')}: {i['message']}"})
    if checks:
        look = {"error": ("t_error", RED, RED_BG), "warning": ("t_warning", AMBER, AMBER_BG), "info": ("t_info", GREEN, GREEN_BG)}
        rows = []
        for c in checks:
            key, fg, bg = look.get(c.get("level"), ("t_note", SOFT, PANEL))
            rows.append([Tag(t(key), fg, bg), check_msg(c.get("message"))])
        story += [KeepTogether([P(t("chk_h"), "h"), grid(rows, [W * .15, W * .85], header=False)])]

    notes = list(tax.get("notes") or [])
    if lang == "hi":
        notes = [NEW_REGIME_NOTE_HI] if (tax.get("new") or {}).get("notes") else []
        notes += [f"{t('old_r')}: {x}" for x in (tax.get("old") or {}).get("notes", [])]
    else:
        for side in ("old", "new"):
            notes += [f"{t(side + '_r')}: {x}" for x in (tax.get(side) or {}).get("notes", [])]
    story += [Spacer(1, 16)] + [P(t("note") + x, "small") for x in notes[:8]] + [
        Spacer(1, 4), P(t("method", engine=tax.get("engine", "-"), ay=ay), "small"), Spacer(1, 4), P(t("disclaimer"), "small")]

    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()
