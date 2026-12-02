"""Tax planning helpers (nothing here is saved; the case result changes only through /calculate).

optimize()       which of 80C / NPS 80CCD(1B) / 80D still have room, what filling each would save in the old
                 regime, and whether that is enough to beat the new regime at all
hra_exemption()  section 10(13A) HRA exemption from basic salary, HRA received, rent paid and city (rule 2A)
"""
from decimal import Decimal

from taxsync.tax.deductions import resolved_inputs
from taxsync.tax.itg_adapter import build_profile, gather_inputs
from india_tax_guru.regime import compare_regimes
from india_tax_guru.rules.ay2026_27 import RULES

# order in which the room is filled when looking for the smallest investment that flips the answer
SECTIONS = ("80c", "80ccd_1b", "80d", "80d_parents")
SENIOR = ("60_to_80", "above_80")
# Rule 2A: 50% of salary in these four cities, 40% elsewhere (AY 2026-27)
METRO_CITIES = ("delhi", "new delhi", "mumbai", "kolkata", "chennai")


def _limits(user):
    senior = user.get("age_band") in SENIOR
    return {"80c": 150000, "80ccd_1b": 50000,
            "80d": 50000 if senior else 25000,                    # self, spouse, children
            "80d_parents": 50000 if user.get("parents_senior") else 25000}


def optimize(records, case_inputs=None):
    user, _, _ = resolved_inputs(records, case_inputs)
    inp = gather_inputs(records, case_inputs)
    if not inp["employers"] and not any(inp[k] for k in ("fd_interest", "sb_interest", "dividend", "other_sources")):
        return {"error": "no income found in the documents"}

    def taxes(extra=None):
        u = dict(user)
        for k, v in (extra or {}).items():
            u[k] = float(u.get(k) or 0) + float(v)
        c = compare_regimes(build_profile(inp, u), RULES)
        return int(c.old.total_tax_liability), int(c.new.total_tax_liability)

    old0, new0 = taxes()
    limits = _limits(user)
    rooms = {k: max(0, int(limits[k] - float(user.get(k) or 0))) for k in SECTIONS}
    sections = []
    for k in SECTIONS:
        if rooms[k] <= 0:
            sections.append({"section": k, "limit": limits[k], "used": int(float(user.get(k) or 0)), "room": 0,
                             "saves_in_old": 0, "per_1000": 0})
            continue
        o, _ = taxes({k: rooms[k]})
        sections.append({"section": k, "limit": limits[k], "used": int(float(user.get(k) or 0)), "room": rooms[k],
                         "old_tax_after": o, "saves_in_old": old0 - o,
                         "per_1000": round((old0 - o) / rooms[k] * 1000)})
    total_room = sum(rooms.values())
    old_all, new_all = taxes(rooms) if total_room else (old0, new0)

    def fill(amount):
        """spread an amount over the sections in order (80C first)"""
        out, left = {}, amount
        for k in SECTIONS:
            take = min(left, rooms[k])
            if take > 0:
                out[k] = take
                left -= take
        return out

    flip = None                                         # smallest extra investment at which old <= new
    if old0 > new0 and old_all <= new_all:
        lo, hi = 0, total_room
        while hi - lo > 100:
            mid = (lo + hi) // 2
            o, n = taxes(fill(mid))
            if o <= n:
                hi = mid
            else:
                lo = mid
        flip = {"invest": hi, "plan": fill(hi)}

    if old0 <= new0:
        verdict = "already_old"                         # old is cheaper: every rupee of room saves tax
    elif old_all < new_all:
        verdict = "old_becomes_better"
    else:
        verdict = "new_still_better"                    # investing only for tax would save nothing
    best_now, best_after = min(old0, new0), min(old_all, new_all)
    return {"old_tax": old0, "new_tax": new0, "best_regime_now": "old" if old0 <= new0 else "new",
            "sections": sections, "total_room": total_room,
            "all_filled": {"invest": total_room, "old_tax": old_all, "new_tax": new_all,
                           "best_regime": "old" if old_all <= new_all else "new",
                           "tax_saved": max(0, best_now - best_after)},
            "flip": flip, "verdict": verdict, "age_band": user.get("age_band", "below_60")}


def _money(v, name):
    try:
        x = Decimal(str(v if v not in (None, "") else 0))
    except Exception:
        raise ValueError(f"{name} must be a number")
    if x < 0 or x > 100_000_000:
        raise ValueError(f"{name} out of range")
    return x


def hra_exemption(basic_da, hra_received, rent_paid, metro=None, city=None):
    """Section 10(13A) + rule 2A. All amounts for the year. Exemption = the least of:
       (a) HRA actually received, (b) rent paid minus 10% of salary, (c) 50% of salary (metro) or 40% (others).
       'salary' = basic + dearness allowance (if part of retirement benefits)."""
    basic, hra, rent = _money(basic_da, "basic_da"), _money(hra_received, "hra_received"), _money(rent_paid, "rent_paid")
    if metro is None:
        metro = str(city or "").strip().lower() in METRO_CITIES
    pct = Decimal("0.50") if metro else Decimal("0.40")
    limits = [("hra_received", hra), ("rent_minus_10pct", max(Decimal(0), rent - basic / 10)), ("pct_of_salary", basic * pct)]
    rule, exempt = min(limits, key=lambda x: x[1])
    exempt = exempt.quantize(Decimal("1"))
    return {"exempt": int(exempt), "taxable_hra": int(max(Decimal(0), hra - exempt)), "applies": rule,
            "metro": bool(metro), "pct": int(pct * 100),
            "limits": [{"rule": r, "amount": int(v.quantize(Decimal("1")))} for r, v in limits],
            "note": "Only the old regime allows this exemption. No rent paid means no exemption."
                    if rent == 0 else "Only the old regime allows this exemption."}
