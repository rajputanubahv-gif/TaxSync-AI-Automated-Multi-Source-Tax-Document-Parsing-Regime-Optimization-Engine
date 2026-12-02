"""'Why this result?' - the comparison told step by step, from the tax engine's own numbers.

Returns codes with numbers, not sentences: the web app turns each code into an English or Hindi sentence
(the same way as the ITR-1 warnings). Every amount here is taken from, or is a difference of, the engine's
result, so the explanation can never disagree with the calculation.

Rules used in the wording (AY 2026-27):
  new regime: standard deduction Rs 75,000; 87A rebate up to Rs 60,000 when taxable income <= Rs 12,00,000
              (marginal relief just above); most deductions (80C, 80D, ...) not allowed
  old regime: standard deduction Rs 50,000; 87A rebate up to Rs 12,500 when taxable income <= Rs 5,00,000;
              deductions and exemptions (HRA, LTA, professional tax) allowed
  both:       4% health and education cess on the tax (+ surcharge above Rs 50 lakh)
"""
from decimal import Decimal

REBATE_LIMIT = {"new": 1_200_000, "old": 500_000}
REBATE_MAX = {"new": 60_000, "old": 12_500}
DED_KEYS = ("80c", "80d", "80d_parents", "80ccd_1b", "80tta", "80e", "80g")


def _n(x):
    return int(Decimal(str(x or 0)))


def explain(result, inp, user):
    """result: compute_tax output (old/new sides); inp: gather_inputs(); user: resolved deduction inputs"""
    old, new = result["old"], result["new"]
    salary = sum(_n(e["salary"]) for e in inp["employers"])
    other = sum(_n(inp[k]) for k in ("fd_interest", "sb_interest", "dividend", "other_sources"))
    income = salary + other
    steps = [{"code": "income", "salary": salary, "other": other, "total": income}]

    if salary:
        exempt = sum(_n(e.get("exempt_10")) for e in inp["employers"])
        ptax = _n(user.get("professional_tax"))
        cut_new = income - _n(new["gross_total_income"])
        cut_old = income - _n(old["gross_total_income"])
        steps.append({"code": "standard", "new": cut_new, "old": max(0, cut_old - exempt - ptax),
                      "exempt": exempt, "ptax": ptax})

    ded_old = _n(old["deductions"])
    used = [k for k in DED_KEYS if _n(user.get(k)) > 0]
    steps.append({"code": "deductions" if ded_old else "no_deductions", "old": ded_old, "sections": used})
    steps.append({"code": "taxable", "old": _n(old["taxable_income"]), "new": _n(new["taxable_income"])})
    steps.append({"code": "slabs", "old": _n(old["slab_tax"]), "new": _n(new["slab_tax"])})

    for regime, side in (("new", new), ("old", old)):
        rebate, taxable = _n(side["rebate_87a"]), _n(side["taxable_income"])
        if not rebate:
            continue
        if taxable > REBATE_LIMIT[regime]:              # only the new regime has marginal relief
            steps.append({"code": "relief", "regime": regime, "amount": rebate, "taxable": taxable,
                          "limit": REBATE_LIMIT[regime], "above": taxable - REBATE_LIMIT[regime]})
        else:
            steps.append({"code": "rebate", "regime": regime, "amount": rebate, "limit": REBATE_LIMIT[regime],
                          "zero": _n(side["slab_tax"]) - rebate <= 0})

    for regime, side in (("old", old), ("new", new)):
        if _n(side["surcharge"]):
            steps.append({"code": "surcharge", "regime": regime, "amount": _n(side["surcharge"])})
    if _n(old["cess"]) or _n(new["cess"]):
        steps.append({"code": "cess", "old": _n(old["cess"]), "new": _n(new["cess"])})

    t_old, t_new = _n(old["total_tax"]), _n(new["total_tax"])
    steps.append({"code": "result", "old": t_old, "new": t_new, "winner": result["recommended"],
                  "difference": abs(t_old - t_new)})
    return steps
