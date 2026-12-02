"""What-if simulator: change salary, HRA exemption or deductions and see both regimes at once,
plus where the old regime starts to beat the new one (the break-even amount of deductions).

Nothing is saved - the case result only changes through /calculate."""
from copy import deepcopy
from decimal import Decimal

from india_tax_guru.regime import compare_regimes
from india_tax_guru.rules.ay2026_27 import RULES

from taxsync.tax.deductions import resolved_inputs
from taxsync.tax.itg_adapter import _side, build_profile, gather_inputs, rupees

DED_KEYS = ("80c", "80d", "80d_parents", "80ccd_1b", "80tta", "80e", "80g", "professional_tax")


def _run(inp, user, extra_via=0):
    prof = build_profile(inp, user)
    if extra_via:
        prof.deductions.other_chapter_via = int(extra_via)        # uncapped, used only for the curve
    return compare_regimes(prof, RULES)


def simulate(records, case_inputs=None, salary=None, hra_exempt=None, deductions=None, age_band=None, points=13):
    user, _, _ = resolved_inputs(records, case_inputs)
    inp = gather_inputs(records, case_inputs)
    if not inp["employers"]:
        return {"error": "no salary found in the documents"}
    inp = deepcopy(inp)
    base_salary = sum(Decimal(str(e["salary"])) for e in inp["employers"])
    if salary is not None and base_salary > 0:                    # scale every employer proportionally
        f = Decimal(str(salary)) / base_salary
        for e in inp["employers"]:
            e["salary"] = (Decimal(str(e["salary"])) * f).quantize(Decimal("1"))
    if hra_exempt is not None:
        for i, e in enumerate(inp["employers"]):
            e["exempt_10"] = Decimal(str(hra_exempt)) if i == 0 else Decimal(0)
    user = dict(user)
    for k, v in (deductions or {}).items():
        if k in DED_KEYS:
            user[k] = max(0, float(v or 0))
    if age_band:
        user["age_band"] = age_band

    c = _run(inp, user)
    now_ded = c.old.deductions_claimed
    hra_total = int(sum(rupees(e.get("exempt_10") or 0) for e in inp["employers"]))   # x-axis = deductions + exemptions
    new_tax = c.new.total_tax_liability

    # tax in the old regime as the deductions grow (new regime does not change with them)
    top = max(500000, int(now_ded * 1.6), 100000)
    step = top / (points - 1)
    curve = []
    for i in range(points):
        d = int(round(i * step))
        r = _run(inp, {k: v for k, v in user.items() if k not in DED_KEYS or k == "professional_tax"}, d)
        curve.append({"deductions": d + hra_total, "old": r.old.total_tax_liability, "new": r.new.total_tax_liability})

    # break-even: smallest total deduction where old <= new (binary search)
    base_user = {k: v for k, v in user.items() if k not in DED_KEYS or k == "professional_tax"}
    if _run(inp, base_user, 0).old.total_tax_liability <= new_tax:
        breakeven = 0
    elif _run(inp, base_user, 5_000_000).old.total_tax_liability > new_tax:
        breakeven = None                                          # old never wins
    else:
        lo, hi = 0, 5_000_000
        while hi - lo > 100:
            mid = (lo + hi) // 2
            if _run(inp, base_user, mid).old.total_tax_liability <= new_tax:
                hi = mid
            else:
                lo = mid
        breakeven = hi
    return {"old": _side(c.old), "new": _side(c.new), "recommended": c.recommended, "savings": c.savings,
            "salary": int(sum(rupees(e["salary"]) for e in inp["employers"])),
            "hra_exempt": hra_total,
            "deductions_now": now_ded,
            # Chapter VI-A deductions + HRA/LTA exemption at which the old regime stops being dearer
            "breakeven_deductions": None if breakeven is None else breakeven + hra_total, "curve": curve,
            "inputs": {k: user.get(k, 0) for k in DED_KEYS} | {"age_band": user.get("age_band", "below_60")}}


# room left under the common limits: 80C, 80D (self + parents, senior parents assumed), own NPS
ROOM_LIMITS = {"80c": 150000, "80ccd_1b": 50000}
ROOM_80D = 100000


def deduction_advice(records, case_inputs=None):
    """Do the deduction questions matter for this person?
       old_wins  the old regime is already cheaper: deductions decide by how much -> check them
       close     a reachable amount of extra deductions would flip the answer -> worth filling in
       far       it would take more than the room left under 80C + 80D + NPS -> nothing to fill in, normally
       never     no amount of deductions makes the old regime cheaper (e.g. new regime tax is 0)"""
    try:
        sim = simulate(records, case_inputs, points=3)
    except Exception:                                   # advice is a convenience; never break the page for it
        return None
    if "error" in sim:
        return None
    new_tax, old_tax = sim["new"]["total_tax"], sim["old"]["total_tax"]
    now = int(sim["deductions_now"]) + int(sim["hra_exempt"])
    be = sim["breakeven_deductions"]
    base = {"now": now, "breakeven": be, "old_tax": old_tax, "new_tax": new_tax}
    if old_tax <= new_tax:
        return base | {"needed": True, "reason": "old_wins"}
    if be is None or new_tax == 0:                       # old can at best tie a zero new-regime tax
        return base | {"needed": False, "reason": "never", "new_zero": new_tax == 0}
    inp = sim["inputs"]
    room = sum(max(0, cap - int(inp.get(k) or 0)) for k, cap in ROOM_LIMITS.items()) + \
        max(0, ROOM_80D - int(inp.get("80d") or 0) - int(inp.get("80d_parents") or 0))
    gap = int(be) - now
    if gap > room:
        return base | {"needed": False, "reason": "far", "gap": gap, "room": room}
    return base | {"needed": True, "reason": "close", "gap": gap, "room": room}
