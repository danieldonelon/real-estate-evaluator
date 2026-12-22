"""Real estate purchase, flip, and lease feasibility.

The rental and flip math follows the workbooks in Financial_Spreadsheets:

* Cap rate = year-1 NOI / after-repair value
* Adjusted cap rate = (NOI - capex) / after-repair value
* Cash-on-cash = year-1 cash flow after debt / cash invested
* Mortgage payment = PMT(rate/12, (term - interest-only years) x 12, loan)
* DSCR = NOI / debt service
* Break-even ratio = (operating expenses + debt service) / gross operating income
* Levered IRR is the annual IRR of equity cash flows, including sale
* MIRR uses a 0% finance rate and the reinvestment rate you enter
* Flip profit = ARV - purchase - repairs - acquisition - holding - financing - selling
* 70% rule = (purchase + repairs) / ARV
* Flip ROI = profit / (sponsor cash + partner equity actually used)
* Simple annualized ROI = ROI x 12 / holding months
* Flip IRR is the two-date compound return, (1 + ROI) ^ (12 / months) - 1

Buy versus lease is an occupant comparison built from the same mortgage math.
It is not a sheet in those workbooks.
"""

from __future__ import annotations

import math
from typing import Any

MODES = ("rental", "flip", "occupy")


def num(data: dict, key: str, default: float = 0.0) -> float:
    value = data.get(key, default)
    if value is None or value is False or value == "":
        return float(default)
    try:
        out = float(value)
    except (TypeError, ValueError):
        return float(default)
    if math.isnan(out) or math.isinf(out):
        return float(default)
    return out


def text(data: dict, key: str, default: str = "") -> str:
    value = data.get(key, default)
    if value is None:
        return default
    return str(value).strip()


def truthy(data: dict, key: str) -> bool:
    value = data.get(key, False)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def pmt(rate: float, nper: int, pv: float) -> float:
    """Positive payment on a positive principal. Matches Excel PMT sign-flipped."""
    nper = int(nper)
    if nper <= 0 or pv == 0:
        return 0.0
    if abs(rate) < 1e-14:
        return pv / nper
    growth = (1.0 + rate) ** nper
    return pv * rate * growth / (growth - 1.0)


def npv(rate: float, cashflows: list[float]) -> float:
    return sum(cf / (1.0 + rate) ** t for t, cf in enumerate(cashflows))


def irr(cashflows: list[float]) -> float | None:
    """Annual IRR. One sign change is the pattern these deals produce."""
    if len(cashflows) < 2:
        return None
    if not any(cf > 1e-8 for cf in cashflows) or not any(cf < -1e-8 for cf in cashflows):
        return None
    low, high = -0.9, 10.0
    low_v, high_v = npv(low, cashflows), npv(high, cashflows)
    if low_v * high_v > 0:
        return None
    for _ in range(80):
        mid = (low + high) / 2.0
        value = npv(mid, cashflows)
        if abs(value) < 1e-7:
            return mid
        if value > 0:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


def mirr(cashflows: list[float], finance_rate: float, reinvest_rate: float) -> float | None:
    """Excel MIRR. Finance rate is the rate on outflows, reinvest rate on inflows."""
    n = len(cashflows)
    if n < 2:
        return None
    pv_neg = 0.0
    fv_pos = 0.0
    for t, cf in enumerate(cashflows):
        if cf < 0:
            pv_neg += cf / (1.0 + finance_rate) ** t
        elif cf > 0:
            fv_pos += cf * (1.0 + reinvest_rate) ** (n - 1 - t)
    if pv_neg >= -1e-8 or fv_pos <= 1e-8:
        return None
    return (fv_pos / -pv_neg) ** (1.0 / (n - 1)) - 1.0


def equity_multiple(cashflows: list[float]) -> float | None:
    inn = sum(cf for cf in cashflows if cf > 0)
    out = -sum(cf for cf in cashflows if cf < 0)
    if out <= 1e-8:
        return None
    return inn / out


def _clamp_year(value: float, lo: int = 1, hi: int = 40) -> int:
    if value <= 0:
        return lo
    return max(lo, min(hi, int(round(value))))


def _money_stack(pairs: list[tuple[str, float]]) -> list[dict[str, Any]]:
    return [{"label": label, "amount": amount} for label, amount in pairs]


# ---------------------------------------------------------------------------
# Rental: buy a property and lease it out
# ---------------------------------------------------------------------------

def _rental_inputs(data: dict) -> dict[str, Any]:
    price = max(num(data, "purchase_price"), 0.0)
    repairs = max(num(data, "repairs"), 0.0)
    arv_in = num(data, "arv")
    arv = arv_in if arv_in > 0 else price + repairs
    hold = _clamp_year(num(data, "hold_years", 10), 1, 40)
    units = [max(num(data, f"unit_rent_{i}"), 0.0) for i in range(1, 5)]
    return {
        "name": text(data, "name") or "Rental property",
        "address": text(data, "address"),
        "city": text(data, "city"),
        "state": text(data, "state"),
        "zip": text(data, "zip"),
        "property_type": text(data, "property_type") or "Single Family",
        "sqft": max(num(data, "sqft"), 0.0),
        "beds": num(data, "beds"),
        "baths": num(data, "baths"),
        "price": price,
        "repairs": repairs,
        "repairs_financed_pct": min(max(num(data, "repairs_financed_pct"), 0.0), 1.0),
        "purchasing_costs": max(num(data, "purchasing_costs"), 0.0),
        "holding_costs": max(num(data, "holding_costs"), 0.0),
        "other_costs": max(num(data, "other_costs"), 0.0),
        "arv": arv,
        "arv_assumed": arv_in <= 0,
        "hold": hold,
        "appreciation": num(data, "appreciation"),
        "exit_method": text(data, "exit_method") or "appreciation",
        "exit_cap": max(num(data, "exit_cap_rate"), 0.0),
        "selling_pct": min(max(num(data, "selling_cost_pct"), 0.0), 0.5),
        "sale_haircut": min(max(num(data, "sale_haircut"), 0.0), 0.9),
        "down_pct": min(max(num(data, "down_payment_pct"), 0.0), 1.0),
        "rate": max(num(data, "interest_rate"), 0.0),
        "term_years": max(num(data, "loan_term_years"), 0.0),
        "io_years": max(num(data, "io_years"), 0.0),
        "closing_pct": max(num(data, "closing_cost_pct"), 0.0),
        "roll_closing": truthy(data, "roll_closing_costs"),
        "pmi_pct": max(num(data, "pmi_pct"), 0.0),
        "pmi_cancel": num(data, "pmi_cancel_ltv", 0.80),
        "refi": truthy(data, "refi_enabled"),
        "refi_year": int(max(num(data, "refi_year"), 0)),
        "refi_ltv": min(max(num(data, "refi_ltv"), 0.0), 1.0),
        "refi_rate": max(num(data, "refi_rate"), 0.0),
        "refi_term": max(num(data, "refi_term_years"), 0.0),
        "refi_closing_pct": max(num(data, "refi_closing_pct"), 0.0),
        "units": units,
        "other_income": max(num(data, "other_income_monthly"), 0.0),
        "vacancy": min(max(num(data, "vacancy_pct"), 0.0), 0.95),
        "rent_growth": num(data, "rent_growth"),
        "expense_growth": num(data, "expense_growth"),
        "use_rot": truthy(data, "use_rule_of_thumb"),
        "rot": min(max(num(data, "rule_of_thumb_pct"), 0.0), 1.5),
        "fixed": {
            "Property tax": max(num(data, "fixed_tax"), 0.0),
            "Insurance": max(num(data, "fixed_insurance"), 0.0),
            "HOA": max(num(data, "fixed_hoa"), 0.0),
            "Utilities": max(num(data, "fixed_utilities"), 0.0),
            "Accounting": max(num(data, "fixed_accounting"), 0.0),
            "Other fixed": max(num(data, "fixed_other"), 0.0),
        },
        "variable": {
            "Repairs and maintenance": max(num(data, "var_repairs_pct"), 0.0),
            "Property management": max(num(data, "var_management_pct"), 0.0),
            "Other variable": max(num(data, "var_other_pct"), 0.0),
        },
        "capex_pct": max(num(data, "capex_pct"), 0.0),
        "capex_annual": max(num(data, "capex_annual"), 0.0),
        "reinvest": num(data, "reinvest_rate"),
        "expense_shock": num(data, "expense_shock", 1.0) or 1.0,
        "targets": {
            "cap": num(data, "target_cap", 0.05),
            "coc": num(data, "target_coc", 0.08),
            "cash_flow": num(data, "target_cash_flow", 0.0),
            "irr": num(data, "target_irr", 0.08),
            "dscr": num(data, "target_dscr", 1.20) or 1.20,
        },
    }


def _operating_month(inp: dict, year_index: int) -> dict[str, float]:
    """One representative month of operations in a given hold year (0-based)."""
    g_rent = (1.0 + inp["rent_growth"]) ** year_index
    g_exp = (1.0 + inp["expense_growth"]) ** year_index * inp["expense_shock"]
    gsi = sum(inp["units"]) * g_rent
    other = inp["other_income"] * g_rent
    vacancy = gsi * inp["vacancy"]
    goi = gsi - vacancy + other
    if inp["use_rot"]:
        opex = inp["rot"] * gsi * inp["expense_shock"]
        capex = 0.0
        fixed = opex
        variable = 0.0
    else:
        fixed = sum(inp["fixed"].values()) / 12.0 * g_exp
        variable = sum(inp["variable"].values()) * gsi * inp["expense_shock"]
        opex = fixed + variable
        # Percent of rent is shocked directly. Dollar capex is inside g_exp.
        capex = inp["capex_pct"] * gsi * inp["expense_shock"] + inp["capex_annual"] / 12.0 * g_exp
    noi = goi - opex
    return {
        "gsi": gsi,
        "other": other,
        "vacancy": vacancy,
        "goi": goi,
        "fixed": fixed,
        "variable": variable,
        "opex": opex,
        "capex": capex,
        "noi": noi,
    }


def analyze_rental(data: dict) -> dict[str, Any]:
    inp = _rental_inputs(data)
    warnings: list[str] = []
    if inp["price"] <= 0 and sum(inp["units"]) <= 0:
        warnings.append("Enter a purchase price and rent to evaluate the property.")
    if inp["arv_assumed"] and (inp["price"] or inp["repairs"]):
        warnings.append("After-repair value was blank, so it is purchase price plus repairs.")
    if inp["rate"] > 0.4:
        warnings.append("Interest rate is above 40%. The form expects 6.5 for 6.5%, not 0.065.")
    if inp["refi"] and (inp["refi_year"] < 1 or inp["refi_year"] >= inp["hold"]):
        warnings.append("Refinance year is outside the hold, so refinance was ignored.")
        inp["refi"] = False

    base_loan = inp["price"] * (1.0 - inp["down_pct"])
    closing = inp["closing_pct"] * base_loan
    repairs_debt = inp["repairs"] * inp["repairs_financed_pct"]
    loan0 = base_loan + repairs_debt + (closing if inp["roll_closing"] else 0.0)
    cash_costs = (
        inp["price"] * inp["down_pct"]
        + inp["repairs"] - repairs_debt
        + inp["purchasing_costs"]
        + inp["holding_costs"]
        + inp["other_costs"]
        + (0.0 if inp["roll_closing"] else closing)
    )
    equity_out = cash_costs
    unlevered_cost = (
        inp["price"] + inp["repairs"] + inp["purchasing_costs"] + inp["holding_costs"] + inp["other_costs"]
    )

    months_total = inp["hold"] * 12
    balance = loan0
    original = loan0
    rate_m = inp["rate"] / 12.0
    io_months = int(round(inp["io_years"] * 12))
    term_months = int(round(inp["term_years"] * 12))
    loan_age = 0
    monthly: list[dict[str, float]] = []
    noi_trail: list[float] = []

    def value_at(month: int) -> float:
        return inp["arv"] * (1.0 + inp["appreciation"]) ** (month / 12.0)

    for m in range(1, months_total + 1):
        year_index = (m - 1) // 12
        ops = _operating_month(inp, year_index)
        interest = principal = pmi = 0.0
        if balance > 0.005 and rate_m >= 0:
            interest = balance * rate_m
            in_io = loan_age < io_months
            past_term = term_months > 0 and loan_age >= term_months
            if past_term:
                principal = balance
                interest = balance * rate_m
            elif in_io or term_months <= 0:
                principal = 0.0
            else:
                amort_left = max(term_months - io_months - max(loan_age - io_months, 0), 1)
                pay = pmt(rate_m, amort_left, balance)
                principal = min(max(pay - interest, 0.0), balance)
            value = value_at(m)
            ltv = balance / value if value > 0 else 1.0
            cancel = inp["pmi_cancel"]
            charge_pmi = inp["pmi_pct"] > 0 and original > 0 and (cancel <= 0 or ltv > cancel + 1e-9)
            pmi = original * inp["pmi_pct"] / 12.0 if charge_pmi else 0.0
            balance = max(balance - principal, 0.0)
            if balance < 0.01:
                balance = 0.0
            loan_age += 1
        refi_cash = 0.0
        if (
            inp["refi"]
            and m == inp["refi_year"] * 12
            and m < months_total
        ):
            value = value_at(m)
            new_principal = inp["refi_ltv"] * value
            refi_closing = inp["refi_closing_pct"] * new_principal
            refi_cash = new_principal - balance - refi_closing
            balance = max(new_principal, 0.0)
            original = balance
            rate_m = inp["refi_rate"] / 12.0
            io_months = 0
            term_months = int(round(inp["refi_term"] * 12))
            loan_age = 0
        noi_trail.append(ops["noi"])
        sale_price = selling_costs = sale_proceeds = 0.0
        if m == months_total:
            if inp["exit_method"] == "cap_rate" and inp["exit_cap"] > 0:
                trailing = sum(noi_trail[-12:])
                sale_price = trailing / inp["exit_cap"] if trailing > 0 else 0.0
            else:
                sale_price = value_at(m)
            sale_price *= 1.0 - inp["sale_haircut"]
            selling_costs = sale_price * inp["selling_pct"]
            sale_proceeds = sale_price - selling_costs - balance
            balance_after = 0.0
        else:
            balance_after = balance
        cash = ops["noi"] - ops["capex"] - interest - principal - pmi
        monthly.append(
            {
                "month": m,
                "gsi": ops["gsi"],
                "other": ops["other"],
                "vacancy": ops["vacancy"],
                "goi": ops["goi"],
                "opex": ops["opex"],
                "noi": ops["noi"],
                "capex": ops["capex"],
                "interest": interest,
                "principal": principal,
                "pmi": pmi,
                "debt_service": interest + principal + pmi,
                "cash_flow": cash,
                "refi_cash": refi_cash,
                "balance": balance_after if m != months_total else balance,
                "value": value_at(m),
                "sale_price": sale_price,
                "selling_costs": selling_costs,
                "sale_proceeds": sale_proceeds,
            }
        )

    years: list[dict[str, Any]] = []
    for y in range(1, inp["hold"] + 1):
        chunk = monthly[(y - 1) * 12 : y * 12]
        row: dict[str, Any] = {"year": y}
        for key in (
            "gsi", "other", "vacancy", "goi", "opex", "noi", "capex",
            "interest", "principal", "pmi", "debt_service", "cash_flow",
            "refi_cash", "sale_price", "selling_costs", "sale_proceeds",
        ):
            row[key] = sum(item[key] for item in chunk)
        end = chunk[-1]
        row["balance"] = 0.0 if y == inp["hold"] else end["balance"]
        row["value"] = end["value"] if y != inp["hold"] else end["sale_price"]
        row["equity"] = row["value"] - row["balance"]
        row["ltv"] = (row["balance"] / row["value"]) if row["value"] else None
        row["dscr"] = (row["noi"] / row["debt_service"]) if row["debt_service"] > 1 else None
        row["cap_rate"] = (row["noi"] / inp["arv"]) if inp["arv"] else None
        row["total_cf"] = row["cash_flow"] + row["refi_cash"] + row["sale_proceeds"]
        years.append(row)

    y1 = years[0] if years else None
    noi = y1["noi"] if y1 else 0.0
    capex = y1["capex"] if y1 else 0.0
    debt = y1["debt_service"] if y1 else 0.0
    cf = y1["cash_flow"] if y1 else 0.0
    gsi_y = y1["gsi"] if y1 else 0.0
    goi = y1["goi"] if y1 else 0.0
    opex = y1["opex"] if y1 else 0.0
    gsi_m = gsi_y / 12.0 if y1 else 0.0

    levered = [-equity_out] + [row["total_cf"] for row in years]
    unlevered = [-unlevered_cost] + [
        row["noi"] - row["capex"] + row["sale_price"] - row["selling_costs"] for row in years
    ]
    lev_irr = irr(levered)
    unlev_irr = irr(unlevered)
    lev_mirr = mirr(levered, 0.0, inp["reinvest"])
    cash_invested = equity_out
    coc = (cf / cash_invested) if cash_invested > 1 else None
    cap_arv = (noi / inp["arv"]) if inp["arv"] else None
    cap_price = (noi / inp["price"]) if inp["price"] else None
    cap_cost = (noi / unlevered_cost) if unlevered_cost else None
    adj_cap = ((noi - capex) / inp["arv"]) if inp["arv"] else None
    dscr = (noi / debt) if debt > 1 else None
    be_ratio = ((opex + debt) / goi) if goi > 1 else None
    # Vacancy that zeros cash flow. Variable costs stay tied to scheduled rent.
    # gsi*(1-v) + other - opex - capex - debt = 0
    other_y = y1["other"] if y1 else 0.0
    if gsi_y > 1:
        be_vacancy = 1.0 - (opex + capex + debt - other_y) / gsi_y
    else:
        be_vacancy = None
    one_pct = (gsi_m / inp["price"]) if inp["price"] else None
    grm = (inp["price"] / gsi_y) if gsi_y > 1 else None
    gross_yield = (gsi_y / inp["price"]) if inp["price"] else None
    ltv0 = (loan0 / inp["price"]) if inp["price"] else None
    debt_yield = (noi / loan0) if loan0 > 1 else None
    emx = equity_multiple(levered)
    profit = sum(levered)
    unlev_profit = sum(unlevered)
    sale = years[-1] if years else None

    cumulative = 0.0
    cash_out_year = None
    for row in years:
        cumulative += row["cash_flow"] + row["refi_cash"]
        row["cumulative_cf"] = cumulative
        if cash_out_year is None and cash_invested > 0 and cumulative >= cash_invested:
            cash_out_year = row["year"]

    targets = inp["targets"]
    warnings.extend(_rental_warnings(inp, loan0))

    return {
        "mode": "rental",
        "inputs": inp,
        "warnings": warnings,
        "loan": loan0,
        "closing": closing,
        "cash_invested": cash_invested,
        "unlevered_cost": unlevered_cost,
        "equity_out": equity_out,
        "years": years,
        "monthly_year1": monthly[:12],
        "noi": noi,
        "opex": opex,
        "capex": capex,
        "gsi": gsi_y,
        "goi": goi,
        "debt_service": debt,
        "cash_flow": cf,
        "cap_arv": cap_arv,
        "cap_price": cap_price,
        "cap_cost": cap_cost,
        "adj_cap": adj_cap,
        "coc": coc,
        "dscr": dscr,
        "be_ratio": be_ratio,
        "be_vacancy": be_vacancy,
        "one_pct": one_pct,
        "grm": grm,
        "gross_yield": gross_yield,
        "ltv": ltv0,
        "debt_yield": debt_yield,
        "irr": lev_irr,
        "unlev_irr": unlev_irr,
        "mirr": lev_mirr,
        "emx": emx,
        "profit": profit,
        "unlev_profit": unlev_profit,
        "sale_proceeds": sale["sale_proceeds"] if sale else 0.0,
        "sale_price": sale["sale_price"] if sale else 0.0,
        "cash_out_year": cash_out_year,
        "levered_cfs": levered,
        "targets": targets,
    }


def _rental_warnings(inp: dict, loan: float) -> list[str]:
    notes = []
    if inp["io_years"] > inp["term_years"] > 0:
        notes.append("Interest-only period is longer than the loan term, so the loan stays interest-only until a balloon.")
    if loan > inp["price"] + inp["repairs"] + inp["purchasing_costs"] + 1:
        notes.append("The loan is larger than price plus repairs. Extra proceeds show up as cash at closing.")
    return notes


# ---------------------------------------------------------------------------
# Flip
# ---------------------------------------------------------------------------

REPAIR_KEYS = [
    ("repair_roof", "Roof"),
    ("repair_gutters", "Gutters"),
    ("repair_siding", "Siding"),
    ("repair_exterior_paint", "Exterior paint"),
    ("repair_decks", "Decks and porches"),
    ("repair_concrete", "Concrete"),
    ("repair_garage", "Garage"),
    ("repair_landscaping", "Landscaping"),
    ("repair_septic", "Septic"),
    ("repair_foundation", "Foundation"),
    ("repair_demolition", "Demolition"),
    ("repair_plumbing", "Plumbing"),
    ("repair_electrical", "Electrical"),
    ("repair_hvac", "HVAC"),
    ("repair_framing", "Framing"),
    ("repair_insulation", "Insulation"),
    ("repair_sheetrock", "Sheetrock"),
    ("repair_carpentry", "Carpentry"),
    ("repair_interior_paint", "Interior paint"),
    ("repair_cabinets", "Cabinets"),
    ("repair_flooring", "Flooring"),
    ("repair_permits", "Permits"),
    ("repair_mold", "Mold and termites"),
    ("repair_misc", "Miscellaneous"),
]


def _flip_loan(data: dict, prefix: str, price: float, repairs: float, arv: float, months: int, warnings: list[str]) -> dict[str, float] | None:
    amount = num(data, f"{prefix}_amount")
    pct = num(data, f"{prefix}_pct")
    base_name = text(data, f"{prefix}_base") or "purchase_repairs"
    if amount > 0:
        principal = amount
    else:
        base = {"purchase": price, "arv": arv}.get(base_name, price + repairs)
        principal = max(pct, 0.0) * max(base, 0.0)
    if principal <= 1:
        return None
    rate = max(num(data, f"{prefix}_rate"), 0.0)
    term_years = num(data, f"{prefix}_term_years")
    points_pct = max(num(data, f"{prefix}_points_pct"), 0.0)
    points_rolled = truthy(data, f"{prefix}_points_rolled")
    interest_rolled = truthy(data, f"{prefix}_interest_rolled")
    fees = max(num(data, f"{prefix}_fees"), 0.0)
    points = principal * points_pct
    rolled_points = points if points_rolled else 0.0
    cash_points = 0.0 if points_rolled else points
    months = max(int(months), 1)

    if interest_rolled or term_years <= 0:
        if interest_rolled and term_years > 0:
            warnings.append(f"{prefix.replace('_', ' ').title()} interest is rolled, so the hold is interest-only rather than amortizing.")
        interest = principal * rate * months / 12.0
        # Simple interest, matching monthly interest times the number of payments.
        if interest_rolled or term_years <= 0 and interest_rolled:
            cash_interest = 0.0
            rolled_interest = interest
        elif term_years <= 0 and not interest_rolled:
            cash_interest = interest
            rolled_interest = 0.0
        else:
            cash_interest = 0.0
            rolled_interest = interest
        payoff = principal + rolled_points + rolled_interest
        return {
            "principal": principal,
            "interest": interest,
            "cash_interest": cash_interest,
            "rolled_interest": rolled_interest,
            "cash_principal": 0.0,
            "points": points,
            "cash_points": cash_points,
            "rolled_points": rolled_points,
            "fees": fees,
            "payoff": payoff,
            "rate": rate,
        }

    rate_m = rate / 12.0
    nper = max(int(round(term_years * 12)), 1)
    balance = principal + rolled_points
    cash_interest = 0.0
    cash_principal = 0.0
    for k in range(months):
        interest_m = balance * rate_m
        left = max(nper - k, 1)
        pay = pmt(rate_m, left, balance)
        principal_m = min(max(pay - interest_m, 0.0), balance)
        cash_interest += interest_m
        cash_principal += principal_m
        balance = max(balance - principal_m, 0.0)
    return {
        "principal": principal,
        "interest": cash_interest,
        "cash_interest": cash_interest,
        "rolled_interest": 0.0,
        "cash_principal": cash_principal,
        "points": points,
        "cash_points": cash_points,
        "rolled_points": rolled_points,
        "fees": fees,
        "payoff": balance,
        "rate": rate,
    }


def analyze_flip(data: dict) -> dict[str, Any]:
    warnings: list[str] = []
    price = max(num(data, "purchase_price"), 0.0)
    arv = max(num(data, "arv"), 0.0)
    months = int(round(num(data, "hold_months", 6)))
    if months < 1:
        months = 1
        warnings.append("Holding period was under a month, so it was set to 1 month.")
    months = min(months, 120)
    method = text(data, "repairs_method") or "lump"
    categories = [(label, max(num(data, key), 0.0)) for key, label in REPAIR_KEYS]
    cat_total = sum(amount for _, amount in categories)
    if method == "percent":
        base_repairs = arv * max(num(data, "repairs_pct"), 0.0)
    elif method == "categories":
        base_repairs = cat_total
    else:
        base_repairs = max(num(data, "repairs_lump"), 0.0)
        if cat_total > 0 and method == "lump":
            # A filled category budget is the detailed estimate. Lump is the fallback.
            base_repairs = cat_total
            method = "categories"
    overhead = base_repairs * max(num(data, "overhead_pct"), 0.0)
    contingency = max(num(data, "contingency"), 0.0)
    repairs = base_repairs + overhead + contingency

    itemized_hold = (
        max(num(data, "hold_tax"), 0.0)
        + max(num(data, "hold_insurance"), 0.0)
        + max(num(data, "hold_utilities"), 0.0)
        + max(num(data, "hold_hoa"), 0.0)
        + max(num(data, "hold_other"), 0.0)
    )
    monthly_hold = itemized_hold if itemized_hold > 0 else max(num(data, "monthly_holding"), 0.0)
    holding = monthly_hold * months
    acq = max(num(data, "purchasing_costs"), 0.0)
    selling_fixed = max(num(data, "selling_cost_fixed"), 0.0)
    selling_pct = min(max(num(data, "selling_cost_pct"), 0.0), 0.5)
    selling = arv * selling_pct + selling_fixed

    loans = []
    for prefix in ("loan1", "loan2"):
        loan = _flip_loan(data, prefix, price, repairs, arv, months, warnings)
        if loan:
            loans.append((prefix, loan))
    principal = sum(loan["principal"] for _, loan in loans)
    interest = sum(loan["interest"] for _, loan in loans)
    points = sum(loan["points"] for _, loan in loans)
    fees = sum(loan["fees"] for _, loan in loans)
    payoff = sum(loan["payoff"] for _, loan in loans)
    cash_financing = sum(
        loan["cash_interest"] + loan["cash_principal"] + loan["cash_points"] + loan["fees"] for _, loan in loans
    )
    financing_cost = interest + points + fees

    cash_costs = price + repairs + acq + holding + cash_financing
    required_equity = cash_costs - principal
    partners = []
    for i in range(1, 4):
        amount = max(num(data, f"partner_{i}_amount"), 0.0)
        share = max(num(data, f"partner_{i}_share"), 0.0)
        name = text(data, f"partner_{i}_name") or f"Partner {i}"
        if amount > 0 or share > 0:
            partners.append({"name": name, "amount": amount, "share": share})
    share_sum = sum(p["share"] for p in partners)
    if share_sum > 1.0 + 1e-9:
        warnings.append("Partner profit shares were above 100%, so they were scaled to 100% and the sponsor share is zero.")
        for p in partners:
            p["share"] /= share_sum
        share_sum = 1.0
    sponsor_share = max(1.0 - share_sum, 0.0)
    partner_cash = sum(p["amount"] for p in partners)
    if required_equity >= 0:
        used_partner = min(partner_cash, required_equity)
        sponsor_cash = required_equity - used_partner
        if partner_cash > required_equity + 1:
            warnings.append("Partner equity is more than the cash the project needs. Extra cash is not counted in ROI.")
    else:
        used_partner = 0.0
        sponsor_cash = 0.0
        warnings.append("Loans cover more than the cash costs. The extra is cash back at closing, not profit.")
    equity_in = sponsor_cash + used_partner
    # Split used partner dollars back across partners in entry order.
    remaining = used_partner
    for p in partners:
        take = min(p["amount"], remaining)
        p["used"] = take
        remaining -= take

    profit = arv - price - repairs - acq - holding - selling - financing_cost
    terminal = arv - selling - payoff
    roi = (profit / equity_in) if equity_in > 1 else None
    annualized = (roi * 12.0 / months) if roi is not None else None
    if roi is not None and (1.0 + roi) > 0:
        compound = (1.0 + roi) ** (12.0 / months) - 1.0
    else:
        compound = None
    rule = ((price + repairs) / arv) if arv else None
    margin = (profit / arv) if arv else None
    total_cost = price + repairs + acq + holding + financing_cost + selling

    def party_row(name: str, invested: float, share: float) -> dict[str, Any]:
        part_profit = profit * share
        part_roi = (part_profit / invested) if invested > 1 else None
        if part_roi is not None and (1.0 + part_roi) > 0 and invested > 1:
            part_irr = (1.0 + part_roi) ** (12.0 / months) - 1.0
        else:
            part_irr = None
        simple = (part_roi * 12.0 / months) if part_roi is not None else None
        return {
            "name": name,
            "invested": invested,
            "share": share,
            "profit": part_profit,
            "roi": part_roi,
            "annualized": simple,
            "irr": part_irr,
        }

    people = [party_row("Sponsor", sponsor_cash, sponsor_share)]
    for p in partners:
        people.append(party_row(p["name"], p["used"], p["share"]))

    targets = {
        "profit": num(data, "target_profit", 10000),
        "roi": num(data, "target_roi", 0.15),
        "annualized": num(data, "target_annualized", 0.20),
        "irr": num(data, "target_irr", 0.15),
    }
    if price <= 0 or arv <= 0:
        warnings.append("Enter both a purchase price and an after-repair value.")

    return {
        "mode": "flip",
        "warnings": warnings,
        "name": text(data, "name") or "Flip",
        "address": text(data, "address"),
        "city": text(data, "city"),
        "state": text(data, "state"),
        "sqft": max(num(data, "sqft"), 0.0),
        "price": price,
        "arv": arv,
        "months": months,
        "repairs": repairs,
        "repair_base": base_repairs,
        "overhead": overhead,
        "contingency": contingency,
        "repair_method": method,
        "categories": [{"label": label, "amount": amount} for label, amount in categories if amount > 0],
        "holding": holding,
        "monthly_holding": monthly_hold,
        "acq": acq,
        "selling": selling,
        "financing_cost": financing_cost,
        "interest": interest,
        "points": points,
        "fees": fees,
        "principal": principal,
        "payoff": payoff,
        "cash_costs": cash_costs,
        "required_equity": required_equity,
        "sponsor_cash": sponsor_cash,
        "partner_cash": used_partner,
        "equity_in": equity_in,
        "profit": profit,
        "terminal": terminal,
        "roi": roi,
        "annualized": annualized,
        "irr": compound,
        "rule": rule,
        "margin": margin,
        "total_cost": total_cost,
        "people": people,
        "loans": [{"name": "First loan" if n == "loan1" else "Second loan", **loan} for n, loan in loans],
        "targets": targets,
        "stack": _money_stack([
            ("Purchase", price),
            ("Repairs", repairs),
            ("Acquisition", acq),
            ("Holding", holding),
            ("Financing", financing_cost),
            ("Selling", selling),
            ("Profit", profit),
        ]),
    }


# ---------------------------------------------------------------------------
# Occupy: buy versus lease
# ---------------------------------------------------------------------------

def analyze_occupy(data: dict) -> dict[str, Any]:
    warnings: list[str] = []
    price = max(num(data, "purchase_price"), 0.0)
    down_pct = min(max(num(data, "down_payment_pct"), 0.0), 1.0)
    rate = max(num(data, "interest_rate"), 0.0)
    term_years = max(num(data, "loan_term_years", 30), 0.0)
    closing = max(num(data, "closing_costs"), 0.0)
    pmi_pct = max(num(data, "pmi_pct"), 0.0)
    pmi_cancel = num(data, "pmi_cancel_ltv", 0.80)
    tax = max(num(data, "tax_annual"), 0.0)
    insurance = max(num(data, "insurance_annual"), 0.0)
    hoa = max(num(data, "hoa_annual"), 0.0)
    maint_pct = max(num(data, "maintenance_pct"), 0.0)
    appreciation = num(data, "appreciation")
    selling_pct = min(max(num(data, "selling_cost_pct"), 0.0), 0.5)
    horizon = _clamp_year(num(data, "horizon_years", 7), 1, 40)
    rent = max(num(data, "rent_monthly"), 0.0)
    rent_growth = num(data, "rent_growth")
    renter_ins = max(num(data, "renter_insurance_annual"), 0.0)
    alt = num(data, "alt_return", 0.05)
    bracket = min(max(num(data, "tax_bracket"), 0.0), 0.6)
    deduct = truthy(data, "deduct") and bracket > 0
    if deduct:
        warnings.append("Tax savings are mortgage interest and property tax times your bracket. The standard deduction is not modeled.")
    if price <= 0 or rent <= 0:
        warnings.append("Enter a purchase price and a comparable rent.")

    loan = price * (1.0 - down_pct)
    initial = price * down_pct + closing
    rate_m = rate / 12.0
    term_m = int(round(term_years * 12))
    rm = (1.0 + alt) ** (1.0 / 12.0) - 1.0
    balance = loan
    original = loan
    renter = initial
    buyer_side = 0.0
    interest_paid = principal_paid = tax_savings = 0.0
    years = []
    buyer_pay = renter_pay = 0.0

    def home_value(month: int) -> float:
        return price * (1.0 + appreciation) ** (month / 12.0)

    for m in range(1, horizon * 12 + 1):
        renter *= 1.0 + rm
        buyer_side *= 1.0 + rm
        year_index = (m - 1) // 12
        rent_m = rent * (1.0 + rent_growth) ** year_index
        interest = balance * rate_m if balance > 0 else 0.0
        if balance > 0 and term_m > 0 and m <= term_m:
            pay = pmt(rate_m, max(term_m - m + 1, 1), balance)
            principal = min(max(pay - interest, 0.0), balance)
        elif balance > 0 and term_m == 0:
            principal = 0.0
        else:
            principal = 0.0
            if m > term_m > 0 and balance > 0:
                principal = balance
                interest = balance * rate_m
        value = home_value(m)
        ltv = balance / value if value else 1.0
        pmi = original * pmi_pct / 12.0 if pmi_pct > 0 and balance > 0 and (pmi_cancel <= 0 or ltv > pmi_cancel) else 0.0
        maint = price * maint_pct / 12.0
        own = interest + principal + pmi + tax / 12.0 + insurance / 12.0 + hoa / 12.0 + maint
        save = (interest + tax / 12.0) * bracket if deduct else 0.0
        own -= save
        lease = rent_m + renter_ins / 12.0
        diff = own - lease
        if diff >= 0:
            renter += diff
        else:
            buyer_side += -diff
        balance = max(balance - principal, 0.0)
        interest_paid += interest
        principal_paid += principal
        tax_savings += save
        buyer_pay += own
        renter_pay += lease
        if m % 12 == 0:
            equity = value * (1.0 - selling_pct) - balance
            buyer_wealth = equity + buyer_side
            years.append({
                "year": m // 12,
                "value": value,
                "balance": balance,
                "equity": equity,
                "buyer_wealth": buyer_wealth,
                "renter_wealth": renter,
                "advantage": buyer_wealth - renter,
                "own_payment": own,
                "rent_payment": rent_m + renter_ins / 12.0,
            })

    break_even = next((row["year"] for row in years if row["advantage"] >= 0), None)
    final = years[-1] if years else None
    return {
        "mode": "occupy",
        "warnings": warnings,
        "name": text(data, "name") or "Buy versus lease",
        "address": text(data, "address"),
        "city": text(data, "city"),
        "price": price,
        "loan": loan,
        "initial": initial,
        "payment": pmt(rate_m, term_m, loan) if term_m and loan else (loan * rate_m),
        "horizon": horizon,
        "years": years,
        "final": final,
        "break_even": break_even,
        "interest_paid": interest_paid,
        "principal_paid": principal_paid,
        "tax_savings": tax_savings,
        "buyer_paid": buyer_pay,
        "renter_paid": renter_pay,
        "rent": rent,
        "alt": alt,
        "appreciation": appreciation,
    }


# ---------------------------------------------------------------------------
# Scores, shocks, max price
# ---------------------------------------------------------------------------

def _tone_high(actual: float | None, target: float, watch_gap: float) -> str:
    if actual is None:
        return "neutral"
    if actual >= target:
        return "good"
    if actual >= target - watch_gap:
        return "watch"
    return "bad"


def _check(name: str, status: str, detail: str, weight: float = 1.0) -> dict[str, Any]:
    return {"name": name, "status": status, "detail": detail, "weight": weight}


def _score_checks(checks: list[dict[str, Any]]) -> float | None:
    scored = [c for c in checks if c["status"] in {"pass", "watch", "fail"}]
    if not scored:
        return None
    mapping = {"pass": 1.0, "watch": 0.5, "fail": 0.0}
    weight = sum(c["weight"] for c in scored)
    if weight <= 0:
        return None
    return 100.0 * sum(mapping[c["status"]] * c["weight"] for c in scored) / weight


def _ratio_score(actual: float | None, target: float) -> float | None:
    if actual is None or target is None or target <= 0:
        return None
    return max(0.0, min(actual / target, 1.25)) / 1.25


def _present_rental(result: dict, source: dict) -> dict[str, Any]:
    t = result["targets"]
    checks = []
    cf_status = "pass" if result["cash_flow"] >= t["cash_flow"] else "fail"
    checks.append(_check("Year-1 cash flow", cf_status, f"Target {t['cash_flow']:,.0f}.", 2))
    if result["dscr"] is None:
        checks.append(_check("DSCR", "pass", "No debt service.", 2))
    elif result["dscr"] >= t["dscr"]:
        checks.append(_check("DSCR", "pass", f"Target {t['dscr']:.2f}.", 2))
    elif result["dscr"] >= 1:
        checks.append(_check("DSCR", "watch", f"Covers the payment, under the {t['dscr']:.2f} target.", 2))
    else:
        checks.append(_check("DSCR", "fail", "NOI does not cover debt service.", 2))
    checks.append(_check(
        "Cap rate",
        {"good": "pass", "watch": "watch", "bad": "fail", "neutral": "fail"}[_tone_high(result["cap_arv"], t["cap"], 0.005)],
        "Year-1 NOI divided by after-repair value.",
        1,
    ))
    coc_tone = _tone_high(result["coc"], t["coc"], 0.01)
    checks.append(_check(
        "Cash-on-cash",
        {"good": "pass", "watch": "watch", "bad": "fail", "neutral": "fail"}[coc_tone],
        "Year-1 cash flow divided by cash invested.",
        2,
    ))
    irr_tone = _tone_high(result["irr"], t["irr"], 0.01)
    checks.append(_check(
        "Levered IRR",
        {"good": "pass", "watch": "watch", "bad": "fail", "neutral": "fail"}[irr_tone],
        "Equity cash flows through sale.",
        2,
    ))
    if result["be_ratio"] is None:
        checks.append(_check("Break-even ratio", "fail", "No operating income.", 1))
    elif result["be_ratio"] <= 0.85:
        checks.append(_check("Break-even ratio", "pass", "Expenses and debt are at or under 85% of income.", 1))
    elif result["be_ratio"] <= 1:
        checks.append(_check("Break-even ratio", "watch", "Income covers costs with a thin margin.", 1))
    else:
        checks.append(_check("Break-even ratio", "fail", "Income does not cover operating costs and debt.", 1))
    if result["ltv"] is None or result["loan"] <= 1:
        checks.append(_check("Loan to value", "pass", "No loan, or price is zero.", 1))
    elif result["ltv"] <= 0.80:
        checks.append(_check("Loan to value", "pass", "At or under 80% of price.", 1))
    elif result["ltv"] <= 0.90:
        checks.append(_check("Loan to value", "watch", "Between 80% and 90% of price.", 1))
    else:
        checks.append(_check("Loan to value", "fail", "Above 90% of price.", 1))

    perf_parts = [
        _ratio_score(result["cap_arv"], t["cap"]),
        _ratio_score(result["coc"], t["coc"]),
        _ratio_score(result["irr"], t["irr"]),
    ]
    perf_parts = [p for p in perf_parts if p is not None]
    performance = 100.0 * sum(perf_parts) / len(perf_parts) if perf_parts else None

    stresses = []
    shocks = [
        ("Rent −10%", {"unit_rent_1": num(source, "unit_rent_1") * 0.9, "unit_rent_2": num(source, "unit_rent_2") * 0.9, "unit_rent_3": num(source, "unit_rent_3") * 0.9, "unit_rent_4": num(source, "unit_rent_4") * 0.9, "other_income_monthly": num(source, "other_income_monthly") * 0.9}),
        ("Vacancy +5 points", {"vacancy_pct": min(num(source, "vacancy_pct") + 0.05, 0.95)}),
        ("Expenses +15%", {"expense_shock": 1.15}),
        ("Rate +1 point", {"interest_rate": num(source, "interest_rate") + 0.01}),
        ("Repairs +20%", {"repairs": num(source, "repairs") * 1.2}),
        ("No appreciation", {"appreciation": 0.0}),
        ("Sale price −10%", {"sale_haircut": 0.10}),
    ]
    for label, patch in shocks:
        shocked = dict(source)
        shocked.update(patch)
        out = analyze_rental(shocked)
        holds = out["cash_flow"] >= -1 and (out["dscr"] is None or out["dscr"] >= 1.0) and (out["irr"] is None or out["irr"] >= 0)
        stresses.append({
            "name": label,
            "cash_flow": out["cash_flow"],
            "dscr": out["dscr"],
            "irr": out["irr"],
            "holds": holds,
        })
    reliability = 100.0 * sum(1 for s in stresses if s["holds"]) / len(stresses)

    brief = bool(source.get("_brief"))
    max_prices = [] if brief else _rental_max_prices(source, result)
    cards = [
        {"label": "Year-1 cash flow", "value": result["cash_flow"], "format": "money", "primary": True, "tone": "good" if result["cash_flow"] >= t["cash_flow"] else "bad", "hint": "NOI minus capex and debt service"},
        {"label": "Cash-on-cash", "value": result["coc"], "format": "pct", "primary": True, "tone": coc_tone if coc_tone != "neutral" else "bad", "hint": "Year-1 cash flow / cash invested"},
        {"label": "Cap rate", "value": result["cap_arv"], "format": "pct", "primary": True, "tone": _tone_high(result["cap_arv"], t["cap"], 0.005), "hint": "Year-1 NOI / after-repair value"},
        {"label": "DSCR", "value": result["dscr"], "format": "x", "primary": True, "tone": "good" if result["dscr"] is None or result["dscr"] >= t["dscr"] else ("watch" if result["dscr"] >= 1 else "bad"), "hint": "NOI / debt service"},
        {"label": "Levered IRR", "value": result["irr"], "format": "pct", "primary": True, "tone": irr_tone, "hint": "Equity cash flows through sale"},
        {"label": "Cash invested", "value": result["cash_invested"], "format": "money", "primary": True, "tone": "neutral", "hint": "Down payment, repairs not financed, closing, and other cash"},
        {"label": "NOI", "value": result["noi"], "format": "money", "hint": "Year 1, after vacancy and operating expenses"},
        {"label": "Cap rate on price", "value": result["cap_price"], "format": "pct", "hint": "Year-1 NOI / purchase price"},
        {"label": "Adjusted cap rate", "value": result["adj_cap"], "format": "pct", "hint": "(NOI − capex) / after-repair value"},
        {"label": "Unlevered IRR", "value": result["unlev_irr"], "format": "pct", "hint": "All-cash project, no loan"},
        {"label": "MIRR", "value": result["mirr"], "format": "pct", "hint": "Finance rate 0%, reinvestment at your rate"},
        {"label": "Equity multiple", "value": result["emx"], "format": "x", "hint": "Inflows / outflows"},
        {"label": "1% rule", "value": result["one_pct"], "format": "pct", "hint": "Monthly scheduled rent / purchase price"},
        {"label": "Gross yield", "value": result["gross_yield"], "format": "pct", "hint": "Annual scheduled rent / purchase price"},
        {"label": "GRM", "value": result["grm"], "format": "x", "hint": "Purchase price / annual scheduled rent"},
        {"label": "Break-even ratio", "value": result["be_ratio"], "format": "pct", "hint": "(Operating expenses + debt) / gross income"},
        {"label": "Break-even vacancy", "value": result["be_vacancy"], "format": "pct", "hint": "Vacancy rate that zeros year-1 cash flow"},
        {"label": "LTV", "value": result["ltv"], "format": "pct", "hint": "Loan / purchase price"},
        {"label": "Debt yield", "value": result["debt_yield"], "format": "pct", "hint": "NOI / loan amount"},
        {"label": "Net sale proceeds", "value": result["sale_proceeds"], "format": "money", "hint": "Sale price minus selling costs and loan balance"},
        {"label": "Levered profit", "value": result["profit"], "format": "money", "hint": "Sum of equity cash flows, undiscounted"},
    ]
    feasibility = _score_checks(checks)
    verdict = _verdict("rental", performance, reliability, feasibility, result)
    chart = {
        "labels": [f"Y{row['year']}" for row in result["years"]],
        "cash_flow": [row["total_cf"] for row in result["years"]],
        "value": [row["value"] for row in result["years"]],
        "debt": [row["balance"] for row in result["years"]],
    }
    tables = [
        _year_table(result["years"]),
        _monthly_table(result["monthly_year1"]),
    ]
    sensitivity = None if brief else _rent_sensitivity(source)
    return _package("rental", result, cards, checks, stresses, max_prices, tables, chart, sensitivity, performance, reliability, feasibility, verdict)


def _year_table(years: list[dict]) -> dict[str, Any]:
    columns = [
        ("year", "Year", "number"),
        ("gsi", "Gross rent", "money"),
        ("vacancy", "Vacancy", "money"),
        ("goi", "Gross income", "money"),
        ("opex", "Expenses", "money"),
        ("noi", "NOI", "money"),
        ("capex", "Capex", "money"),
        ("debt_service", "Debt service", "money"),
        ("cash_flow", "Cash flow", "money"),
        ("refi_cash", "Refi cash", "money"),
        ("sale_proceeds", "Sale proceeds", "money"),
        ("total_cf", "Total cash", "money"),
        ("value", "Value", "money"),
        ("balance", "Loan balance", "money"),
        ("dscr", "DSCR", "x"),
        ("cap_rate", "Cap rate", "pct"),
    ]
    return {"id": "projection", "title": "Hold period", "columns": [{"key": k, "label": lab, "format": fmt} for k, lab, fmt in columns], "rows": years}


def _monthly_table(months: list[dict]) -> dict[str, Any]:
    columns = [
        ("month", "Month", "number"),
        ("gsi", "Rent", "money"),
        ("opex", "Expenses", "money"),
        ("noi", "NOI", "money"),
        ("interest", "Interest", "money"),
        ("principal", "Principal", "money"),
        ("pmi", "PMI", "money"),
        ("cash_flow", "Cash flow", "money"),
        ("balance", "Balance", "money"),
    ]
    return {"id": "monthly", "title": "First year, month by month", "columns": [{"key": k, "label": lab, "format": fmt} for k, lab, fmt in columns], "rows": months}


def _rental_max_prices(source: dict, base: dict) -> list[dict[str, Any]]:
    t = base["targets"]
    out = []
    noi = base["noi"]
    if t["cap"] > 0 and noi > 0:
        out.append({"metric": "Cap rate", "price": noi / t["cap"], "note": "Purchase price = year-1 NOI / target cap rate. This is the max-price formula on the rental dashboard."})
    else:
        out.append({"metric": "Cap rate", "price": None, "note": "Need NOI and a cap-rate target."})

    def metric_at(price: float, key: str) -> float | None:
        trial = dict(source)
        trial["purchase_price"] = price
        trial["sale_haircut"] = 0
        trial["expense_shock"] = 1
        result = analyze_rental(trial)
        return result[key]

    out.append({"metric": "Cash-on-cash", "price": _max_price(lambda p: metric_at(p, "coc"), t["coc"]), "note": "Highest price that still hits the cash-on-cash target."})
    out.append({"metric": "Year-1 cash flow", "price": _max_price(lambda p: metric_at(p, "cash_flow"), t["cash_flow"]), "note": "Highest price that still hits the cash-flow target."})
    out.append({"metric": "Levered IRR", "price": _max_price(lambda p: metric_at(p, "irr"), t["irr"]), "note": "Highest price that still hits the levered IRR target."})
    prices = [row["price"] for row in out if row["price"]]
    if prices:
        out.append({"metric": "Average of the prices found", "price": sum(prices) / len(prices), "note": "Blank targets are left out of the average."})
    return out


def _max_price(fn, target: float) -> float | None:
    if target is None:
        return None
    grid = [25000 * (1.15 ** i) for i in range(0, 32)]
    lo = None
    hi = None
    for price in grid:
        value = fn(price)
        if value is not None and value >= target:
            lo = price
        elif lo is not None:
            hi = price
            break
    if lo is None:
        return None
    if hi is None:
        return lo
    for _ in range(28):
        mid = (lo + hi) / 2.0
        value = fn(mid)
        if value is not None and value >= target:
            lo = mid
        else:
            hi = mid
    return lo


def _rent_sensitivity(source: dict) -> dict[str, Any]:
    price0 = max(num(source, "purchase_price"), 0.0)
    rent0 = max(num(source, "unit_rent_1"), 0.0)
    factors = [-0.15, -0.10, -0.05, 0.0, 0.05, 0.10, 0.15]
    cols = [price0 * (1 + f) if price0 else 0 for f in factors]
    rows = []
    for rf in factors:
        cells = []
        for cf in factors:
            trial = dict(source)
            trial["purchase_price"] = price0 * (1 + cf) if price0 else 0
            if rent0:
                trial["unit_rent_1"] = rent0 * (1 + rf)
            result = analyze_rental(trial)
            cells.append(result["irr"])
        rows.append({"label": f"{rf:+.0%}" if rf else "Rent", "cells": cells})
    return {
        "title": "Levered IRR by rent and purchase price",
        "corner": "Rent \\ price",
        "cols": cols,
        "col_format": "money",
        "cell_format": "pct",
        "rows": rows,
    }


def _present_flip(result: dict, source: dict) -> dict[str, Any]:
    t = result["targets"]
    checks = []
    checks.append(_check("Profit", "pass" if result["profit"] >= t["profit"] else "fail", f"Target ${t['profit']:,.0f}.", 2))
    checks.append(_check(
        "ROI",
        {"good": "pass", "watch": "watch", "bad": "fail", "neutral": "fail"}[_tone_high(result["roi"], t["roi"], 0.02)],
        "Profit / cash and partner equity used.",
        2,
    ))
    checks.append(_check(
        "Annualized ROI",
        {"good": "pass", "watch": "watch", "bad": "fail", "neutral": "fail"}[_tone_high(result["annualized"], t["annualized"], 0.03)],
        "Simple annualization: ROI × 12 / months.",
        1,
    ))
    checks.append(_check(
        "IRR",
        {"good": "pass", "watch": "watch", "bad": "fail", "neutral": "fail"}[_tone_high(result["irr"], t["irr"], 0.02)],
        "Two-date compound return used by the flip workbook.",
        2,
    ))
    if result["rule"] is None:
        checks.append(_check("70% rule", "fail", "Need an after-repair value.", 1.5))
    elif result["rule"] <= 0.70:
        checks.append(_check("70% rule", "pass", "(Purchase + repairs) / ARV is at or under 70%.", 1.5))
    elif result["rule"] <= 0.80:
        checks.append(_check("70% rule", "watch", "(Purchase + repairs) / ARV is between 70% and 80%.", 1.5))
    else:
        checks.append(_check("70% rule", "fail", "(Purchase + repairs) / ARV is above 80%.", 1.5))
    if result["margin"] is None:
        checks.append(_check("Profit margin", "fail", "Need an after-repair value.", 1))
    elif result["margin"] >= 0.10:
        checks.append(_check("Profit margin", "pass", "Profit is at least 10% of ARV.", 1))
    elif result["margin"] >= 0.05:
        checks.append(_check("Profit margin", "watch", "Profit is 5% to 10% of ARV.", 1))
    else:
        checks.append(_check("Profit margin", "fail", "Profit is under 5% of ARV.", 1))

    perf_parts = [p for p in (
        _ratio_score(result["profit"], t["profit"]) if t["profit"] > 0 else (1.0 if result["profit"] > 0 else 0.0),
        _ratio_score(result["roi"], t["roi"]),
        _ratio_score(result["irr"], t["irr"]),
    ) if p is not None]
    performance = 100.0 * sum(perf_parts) / len(perf_parts) if perf_parts else None

    shocks = [
        ("ARV −10%", {"arv": num(source, "arv") * 0.9}),
        ("Repairs +15%", {"repairs_lump": num(source, "repairs_lump") * 1.15, "contingency": num(source, "contingency") * 1.15, **{key: num(source, key) * 1.15 for key, _ in REPAIR_KEYS}}),
        ("Two more months", {"hold_months": num(source, "hold_months", 6) + 2}),
        ("Rate +1 point", {"loan1_rate": num(source, "loan1_rate") + 0.01, "loan2_rate": num(source, "loan2_rate") + 0.01}),
        ("Selling cost +2 points", {"selling_cost_pct": num(source, "selling_cost_pct") + 0.02}),
        ("ARV −5% and repairs +10%", {"arv": num(source, "arv") * 0.95, "repairs_lump": num(source, "repairs_lump") * 1.10, **{key: num(source, key) * 1.10 for key, _ in REPAIR_KEYS}}),
    ]
    stresses = []
    for label, patch in shocks:
        trial = dict(source)
        trial.update(patch)
        out = analyze_flip(trial)
        holds = out["profit"] > 0 and (out["roi"] is None or out["roi"] > 0)
        stresses.append({"name": label, "cash_flow": out["profit"], "dscr": None, "irr": out["irr"], "holds": holds, "roi": out["roi"]})
    reliability = 100.0 * sum(1 for s in stresses if s["holds"]) / len(stresses)

    brief = bool(source.get("_brief"))
    max_prices = [] if brief else _flip_max_prices(source, result)
    cards = [
        {"label": "Profit", "value": result["profit"], "format": "money", "primary": True, "tone": "good" if result["profit"] >= t["profit"] else "bad", "hint": "ARV minus every project cost"},
        {"label": "ROI", "value": result["roi"], "format": "pct", "primary": True, "tone": _tone_high(result["roi"], t["roi"], 0.02), "hint": "Profit / equity used"},
        {"label": "Annualized ROI", "value": result["annualized"], "format": "pct", "primary": True, "tone": _tone_high(result["annualized"], t["annualized"], 0.03), "hint": "ROI × 12 / months"},
        {"label": "IRR", "value": result["irr"], "format": "pct", "primary": True, "tone": _tone_high(result["irr"], t["irr"], 0.02), "hint": "(1 + ROI) ^ (12 / months) − 1"},
        {"label": "70% rule", "value": result["rule"], "format": "pct", "primary": True, "tone": "good" if result["rule"] is not None and result["rule"] <= 0.70 else ("watch" if result["rule"] is not None and result["rule"] <= 0.80 else "bad"), "hint": "(Purchase + repairs) / ARV"},
        {"label": "Equity in", "value": result["equity_in"], "format": "money", "primary": True, "tone": "neutral", "hint": "Sponsor cash plus partner cash actually used"},
        {"label": "Repairs", "value": result["repairs"], "format": "money", "hint": "Base plus overhead and contingency"},
        {"label": "Holding", "value": result["holding"], "format": "money", "hint": "Monthly holding cost × months"},
        {"label": "Financing cost", "value": result["financing_cost"], "format": "money", "hint": "Interest, points, and lender fees"},
        {"label": "Selling cost", "value": result["selling"], "format": "money", "hint": "Percent of ARV plus fixed costs"},
        {"label": "Loan payoff", "value": result["payoff"], "format": "money", "hint": "Balance due at sale, including rolled interest and points"},
        {"label": "Profit margin", "value": result["margin"], "format": "pct", "hint": "Profit / ARV"},
        {"label": "Total cost", "value": result["total_cost"], "format": "money", "hint": "Everything subtracted from ARV"},
        {"label": "Cash back at sale", "value": result["terminal"], "format": "money", "hint": "ARV minus selling costs and loan payoff"},
    ]
    feasibility = _score_checks(checks)
    verdict = _verdict("flip", performance, reliability, feasibility, result)
    people_table = {
        "id": "people",
        "title": "Who gets paid",
        "columns": [
            {"key": "name", "label": "Party", "format": "text"},
            {"key": "invested", "label": "Cash in", "format": "money"},
            {"key": "share", "label": "Profit share", "format": "pct"},
            {"key": "profit", "label": "Profit", "format": "money"},
            {"key": "roi", "label": "ROI", "format": "pct"},
            {"key": "annualized", "label": "Annualized", "format": "pct"},
            {"key": "irr", "label": "IRR", "format": "pct"},
        ],
        "rows": result["people"],
    }
    sensitivity = None if brief else _flip_sensitivity(source)
    return _package(
        "flip", result, cards, checks, stresses, max_prices, [people_table],
        None, sensitivity, performance, reliability, feasibility, verdict,
        stack=result["stack"],
    )


def _flip_max_prices(source: dict, result: dict) -> list[dict[str, Any]]:
    t = result["targets"]
    arv = result["arv"]
    repairs = result["repairs"]
    rows = []
    if arv > 0:
        offer = 0.70 * arv - repairs
        rows.append({"metric": "70% rule", "price": offer, "note": "0.70 × ARV − repairs. Financing is not part of this rule."})
    else:
        rows.append({"metric": "70% rule", "price": None, "note": "Need an after-repair value."})

    def at(price: float, key: str) -> float | None:
        trial = dict(source)
        trial["purchase_price"] = max(price, 0)
        return analyze_flip(trial)[key]

    rows.append({"metric": "Profit", "price": _max_price(lambda p: at(p, "profit"), t["profit"]), "note": "Highest price that still hits the profit target."})
    rows.append({"metric": "ROI", "price": _max_price(lambda p: at(p, "roi"), t["roi"]), "note": "Highest price that still hits the ROI target."})
    rows.append({"metric": "Annualized ROI", "price": _max_price(lambda p: at(p, "annualized"), t["annualized"]), "note": "Highest price that still hits the simple annualized ROI."})
    rows.append({"metric": "IRR", "price": _max_price(lambda p: at(p, "irr"), t["irr"]), "note": "Highest price that still hits the two-date IRR."})
    found = [r["price"] for r in rows if r["price"] is not None and r["price"] > 0]
    if found:
        rows.append({"metric": "Average of the prices found", "price": sum(found) / len(found), "note": "Negative offers are left out."})
    return rows


def _flip_sensitivity(source: dict) -> dict[str, Any]:
    price0 = max(num(source, "purchase_price"), 0.0)
    arv0 = max(num(source, "arv"), 0.0)
    factors = [-0.10, -0.05, 0.0, 0.05, 0.10]
    cols = [arv0 * (1 + f) if arv0 else 0 for f in factors]
    rows = []
    for pf in factors:
        cells = []
        for af in factors:
            trial = dict(source)
            trial["purchase_price"] = price0 * (1 + pf) if price0 else 0
            trial["arv"] = arv0 * (1 + af) if arv0 else 0
            cells.append(analyze_flip(trial)["profit"])
        rows.append({"label": f"{pf:+.0%}" if pf else "Price", "cells": cells})
    return {
        "title": "Profit by purchase price and after-repair value",
        "corner": "Price \\ ARV",
        "cols": cols,
        "col_format": "money",
        "cell_format": "money",
        "rows": rows,
    }


def _present_occupy(result: dict, source: dict) -> dict[str, Any]:
    final = result["final"] or {}
    advantage = final.get("advantage")
    checks = []
    if advantage is None:
        checks.append(_check("Wealth at the horizon", "fail", "Need a price and a rent.", 2))
    elif advantage > 0:
        checks.append(_check("Wealth at the horizon", "pass", "Buying leaves you ahead if you sell then.", 2))
    else:
        checks.append(_check("Wealth at the horizon", "fail", "Leasing leaves you ahead if you sell then.", 2))
    if result["break_even"] is None:
        checks.append(_check("Break-even year", "fail", "Buying does not catch leasing inside the horizon.", 2))
    elif result["break_even"] <= 5:
        checks.append(_check("Break-even year", "pass", "Buying is ahead within 5 years.", 2))
    elif result["break_even"] <= 10:
        checks.append(_check("Break-even year", "watch", "Buying takes 6 to 10 years to get ahead.", 2))
    else:
        checks.append(_check("Break-even year", "watch", "Buying takes more than 10 years to get ahead.", 2))
    # Payment burden: owning payment vs rent in year 1
    y1 = result["years"][0] if result["years"] else None
    if y1:
        if y1["own_payment"] <= y1["rent_payment"] * 1.15:
            checks.append(_check("Monthly carrying cost", "pass", "Year-1 ownership cost is within 15% of rent.", 1))
        elif y1["own_payment"] <= y1["rent_payment"] * 1.4:
            checks.append(_check("Monthly carrying cost", "watch", "Ownership costs more each month. The gap has to be earned back in equity.", 1))
        else:
            checks.append(_check("Monthly carrying cost", "fail", "Ownership costs more than 40% above rent in year 1.", 1))
    stresses = []
    shocks = [
        ("Appreciation 0%", {"appreciation": 0.0}),
        ("Rate +1 point", {"interest_rate": num(source, "interest_rate") + 0.01}),
        ("Rent −10%", {"rent_monthly": num(source, "rent_monthly") * 0.9}),
        ("Sale cost +2 points", {"selling_cost_pct": num(source, "selling_cost_pct") + 0.02}),
        ("Alt. return +2 points", {"alt_return": num(source, "alt_return", 0.05) + 0.02}),
    ]
    for label, patch in shocks:
        trial = dict(source)
        trial.update(patch)
        out = analyze_occupy(trial)
        adv = (out["final"] or {}).get("advantage")
        holds = adv is not None and adv >= 0
        stresses.append({"name": label, "cash_flow": adv, "dscr": None, "irr": None, "holds": holds})
    reliability = 100.0 * sum(1 for s in stresses if s["holds"]) / len(stresses) if stresses else None
    feasibility = _score_checks(checks)
    # Performance: how large the advantage is versus the cash required.
    if advantage is None or result["initial"] <= 1:
        performance = None
    else:
        performance = max(0.0, min((advantage / result["initial"] + 1.0) / 2.0, 1.0)) * 100.0
    cards = [
        {"label": "Advantage of buying", "value": advantage, "format": "money", "primary": True, "tone": "good" if advantage and advantage > 0 else "bad", "hint": "Buyer wealth minus renter wealth at the horizon, if sold"},
        {"label": "Break-even year", "value": result["break_even"], "format": "year", "primary": True, "tone": "good" if result["break_even"] and result["break_even"] <= 7 else "watch", "hint": "First year buying is ahead, selling costs included"},
        {"label": "Buyer wealth", "value": final.get("buyer_wealth"), "format": "money", "primary": True, "tone": "neutral", "hint": "Equity after selling costs, plus cash the buyer saved"},
        {"label": "Renter wealth", "value": final.get("renter_wealth"), "format": "money", "primary": True, "tone": "neutral", "hint": "Down payment and closing invested, plus rent savings"},
        {"label": "Loan payment", "value": result["payment"], "format": "money", "primary": True, "tone": "neutral", "hint": "Principal and interest only"},
        {"label": "Cash to close", "value": result["initial"], "format": "money", "primary": True, "tone": "neutral", "hint": "Down payment plus closing costs"},
        {"label": "Interest paid", "value": result["interest_paid"], "format": "money", "hint": "Over the whole horizon"},
        {"label": "Principal paid", "value": result["principal_paid"], "format": "money", "hint": "Over the whole horizon"},
        {"label": "Tax savings", "value": result["tax_savings"], "format": "money", "hint": "Only if the deduction switch is on"},
        {"label": "Owner cash paid", "value": result["buyer_paid"], "format": "money", "hint": "Payments, tax, insurance, HOA, upkeep, PMI, minus tax savings"},
        {"label": "Renter cash paid", "value": result["renter_paid"], "format": "money", "hint": "Rent and renter insurance"},
    ]
    table = {
        "id": "wealth",
        "title": "Wealth if you sold at each year",
        "columns": [
            {"key": "year", "label": "Year", "format": "number"},
            {"key": "value", "label": "Home value", "format": "money"},
            {"key": "balance", "label": "Loan balance", "format": "money"},
            {"key": "equity", "label": "Equity after costs", "format": "money"},
            {"key": "buyer_wealth", "label": "Buyer wealth", "format": "money"},
            {"key": "renter_wealth", "label": "Renter wealth", "format": "money"},
            {"key": "advantage", "label": "Buy minus lease", "format": "money"},
            {"key": "own_payment", "label": "Owner / month", "format": "money"},
            {"key": "rent_payment", "label": "Rent / month", "format": "money"},
        ],
        "rows": result["years"],
    }
    chart = {
        "labels": [f"Y{row['year']}" for row in result["years"]],
        "cash_flow": [row["advantage"] for row in result["years"]],
        "value": [row["buyer_wealth"] for row in result["years"]],
        "debt": [row["renter_wealth"] for row in result["years"]],
    }
    verdict = _verdict("occupy", performance, reliability, feasibility, result)
    return _package("occupy", result, cards, checks, stresses, [], [table], chart, None, performance, reliability, feasibility, verdict)


def _verdict(mode: str, performance, reliability, feasibility, result) -> str:
    bits = []
    if mode == "rental":
        if result["inputs"]["price"] <= 0:
            return "Enter the purchase price, rent, expenses, and loan to score this rental."
        bits.append("Buying to rent out.")
        if result["cash_flow"] >= 0:
            bits.append("Year-1 cash flow is positive.")
        else:
            bits.append("Year-1 cash flow is negative, so the hold depends on payoff, tax treatment, or a higher rent.")
        if result["irr"] is not None:
            bits.append(f"Levered IRR is {result['irr'] * 100:.1f}%.")
    elif mode == "flip":
        if result["arv"] <= 0 or result["price"] <= 0:
            return "Enter the purchase price and after-repair value to score this flip."
        if result["profit"] >= 0:
            bits.append(f"The flip profit is ${result['profit']:,.0f}.")
        else:
            bits.append(f"The flip loses ${-result['profit']:,.0f} at these numbers.")
        if result["rule"] is not None:
            bits.append(f"Purchase plus repairs is {result['rule'] * 100:.1f}% of ARV.")
    else:
        final = result["final"] or {}
        adv = final.get("advantage")
        if adv is None:
            return "Enter the price and the rent of a comparable home."
        if adv >= 0:
            bits.append(f"Buying is ahead by ${adv:,.0f} if you sell at year {result['horizon']}.")
        else:
            bits.append(f"Leasing is ahead by ${-adv:,.0f} if you would have sold at year {result['horizon']}.")
        if result["break_even"]:
            bits.append(f"Buying breaks even in year {result['break_even']}.")
        else:
            bits.append("Buying does not catch leasing inside the horizon.")
    if feasibility is not None:
        bits.append(f"Feasibility score {feasibility:.0f} / 100.")
    if reliability is not None:
        bits.append(f"Reliability score {reliability:.0f} / 100 under the stress tests.")
    return " ".join(bits)


def _package(mode, result, cards, checks, stresses, max_prices, tables, chart, sensitivity, performance, reliability, feasibility, verdict, stack=None) -> dict[str, Any]:
    name = result.get("name") or result["inputs"]["name"] if "inputs" in result else result.get("name")
    if mode == "rental":
        name = result["inputs"]["name"]
        place = ", ".join(p for p in (result["inputs"]["address"], result["inputs"]["city"], result["inputs"]["state"]) if p)
    else:
        name = result.get("name")
        place = ", ".join(p for p in (result.get("address"), result.get("city"), result.get("state")) if p)
    return {
        "mode": mode,
        "name": name,
        "place": place,
        "verdict": verdict,
        "scores": {"performance": performance, "reliability": reliability, "feasibility": feasibility},
        "cards": cards,
        "checks": [{k: v for k, v in c.items() if k != "weight"} for c in checks],
        "stress": stresses,
        "max_prices": max_prices,
        "tables": tables,
        "chart": chart,
        "sensitivity": sensitivity,
        "stack": stack or [],
        "warnings": result.get("warnings") or [],
        "equations": EQUATIONS[mode],
    }


EQUATIONS = {
    "rental": [
        "Gross scheduled income = sum of monthly rents × 12, grown each year.",
        "Vacancy loss = gross scheduled income × vacancy rate.",
        "Gross operating income = scheduled rent − vacancy + other income.",
        "Operating expenses = fixed dollars grown by the expense rate, plus variable items as a percent of scheduled rent. The rule of thumb replaces both operating expenses and capex with one percent of scheduled rent.",
        "NOI = gross operating income − operating expenses.",
        "Cap rate = NOI / after-repair value. Cap rate on price = NOI / purchase price.",
        "Adjusted cap rate = (NOI − capex) / after-repair value.",
        "Loan payment = PMT(annual rate / 12, (term − interest-only years) × 12, loan). Interest-only months pay balance × rate / 12.",
        "PMI = original loan × PMI rate / 12 while loan / value is above the cancel point.",
        "Cash flow = NOI − capex − interest − principal − PMI.",
        "Cash-on-cash = year-1 cash flow / cash invested.",
        "DSCR = NOI / debt service. Debt yield = NOI / loan amount.",
        "Break-even ratio = (operating expenses + debt service) / gross operating income.",
        "1% rule = monthly scheduled rent / purchase price. GRM = price / annual scheduled rent.",
        "Value at month m = after-repair value × (1 + appreciation) ^ (m / 12). Exit-cap sale value = trailing-twelve NOI / exit cap rate.",
        "Levered IRR discounts equity cash flows: cash invested up front, annual cash flow, refinance cash, and sale proceeds.",
        "MIRR compounds positive cash flows at the reinvestment rate and does not charge a finance rate on outflows.",
        "Max price at a cap rate = year-1 NOI / target cap rate.",
    ],
    "flip": [
        "Repairs = category total or lump sum or percent of ARV, then plus overhead and contingency.",
        "Holding cost = monthly taxes, insurance, utilities, HOA, and other × months.",
        "Selling cost = percent of ARV + fixed selling costs.",
        "Interest-only financing uses simple interest: principal × rate × months / 12. Rolled interest and rolled points are added to the payoff instead of cash.",
        "An amortizing loan uses the standard payment on the stated term and counts only the payments during the hold.",
        "Profit = ARV − purchase − repairs − acquisition − holding − interest − points − fees − selling.",
        "70% rule = (purchase + repairs) / ARV. Max offer at 70% = 0.70 × ARV − repairs.",
        "ROI = profit / (sponsor cash + partner equity used).",
        "Annualized ROI = ROI × 12 / holding months.",
        "IRR = (1 + ROI) ^ (12 / months) − 1. That is the two-date return in the flip workbook.",
        "Each party's profit is total profit × that party's share.",
    ],
    "occupy": [
        "Loan = price × (1 − down payment). Cash to close = down payment + closing costs.",
        "Owner month = principal and interest + tax + insurance + HOA + upkeep + PMI − tax savings.",
        "Upkeep = purchase price × maintenance rate / 12.",
        "PMI drops when the balance / value falls through the cancel point.",
        "Renter month = grown rent + renter insurance.",
        "The down payment and closing costs are invested at the alternative return if you lease.",
        "Each month, whoever pays less invests the difference at that same return.",
        "Buyer wealth if sold = value × (1 − selling cost) − loan balance + cash the buyer saved.",
        "Break-even year is the first year buyer wealth is at least renter wealth.",
    ],
}


def present(mode: str, result: dict, source: dict) -> dict[str, Any]:
    if mode == "rental":
        return _present_rental(result, source)
    if mode == "flip":
        return _present_flip(result, source)
    return _present_occupy(result, source)


# label, card or score key, format, and whether a larger number is the stronger deal.
# "low" means the smaller number is stronger (70% rule, break-even year).
COMPARE_ROWS = [
    ("score", "performance", "Performance", "number", "high"),
    ("score", "reliability", "Reliability", "number", "high"),
    ("score", "feasibility", "Feasibility", "number", "high"),
    ("input", "purchase_price", "Purchase price", "money", None),
    ("card", "Year-1 cash flow", "Year-1 cash flow", "money", "high"),
    ("card", "Cash-on-cash", "Cash-on-cash", "pct", "high"),
    ("card", "Cap rate", "Cap rate", "pct", "high"),
    ("card", "DSCR", "DSCR", "x", "high"),
    ("card", "Levered IRR", "Levered IRR", "pct", "high"),
    ("card", "Cash invested", "Cash invested", "money", None),
    ("card", "Profit", "Flip profit", "money", "high"),
    ("card", "ROI", "Flip ROI", "pct", "high"),
    ("card", "Annualized ROI", "Annualized ROI", "pct", "high"),
    ("card", "IRR", "Flip IRR", "pct", "high"),
    ("card", "70% rule", "70% rule", "pct", "low"),
    ("card", "Equity in", "Flip equity in", "money", None),
    ("card", "Advantage of buying", "Buy vs lease advantage", "money", "high"),
    ("card", "Break-even year", "Break-even year", "year", "low"),
    ("card", "Buyer wealth", "Buyer wealth", "money", "high"),
    ("card", "Renter wealth", "Renter wealth", "money", None),
    ("card", "Cash to close", "Cash to close", "money", None),
]


def _metric_value(kind: str, key: str, report: dict, inputs: dict):
    if kind == "score":
        return (report.get("scores") or {}).get(key)
    if kind == "input":
        value = inputs.get(key)
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    for card in report.get("cards") or []:
        if card.get("label") == key:
            return card.get("value")
    return None


def _best_indexes(values: list, better: str | None) -> list[int]:
    if better not in {"high", "low"}:
        return []
    nums = [
        (i, value)
        for i, value in enumerate(values)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    if not nums:
        return []
    target = max(value for _, value in nums) if better == "high" else min(value for _, value in nums)
    span = max(1.0, abs(target))
    return [i for i, value in nums if abs(value - target) <= 1e-6 * span]


def compare_deals(deals: list[dict]) -> dict[str, Any]:
    """Score saved deals side by side. Each deal is judged on its own targets."""
    if not isinstance(deals, list) or len(deals) < 2:
        raise ValueError("Choose at least two deals.")
    if len(deals) > 8:
        raise ValueError("Compare up to 8 deals at a time.")
    columns = []
    reports = []
    inputs_used = []
    for deal in deals:
        if not isinstance(deal, dict):
            raise ValueError("Each deal must be an object.")
        inputs = dict(deal.get("inputs") or {})
        mode = text(deal, "mode") or text(inputs, "mode") or "rental"
        if mode not in MODES:
            mode = "rental"
        inputs["mode"] = mode
        inputs["_brief"] = True
        name = text(deal, "name") or text(inputs, "name") or "Deal"
        report = analyze(inputs)
        columns.append({
            "name": name,
            "mode": mode,
            "mode_label": FORM_SPEC.get(mode, {}).get("title", mode),
            "place": report.get("place") or "",
            "verdict": report.get("verdict") or "",
        })
        reports.append(report)
        inputs_used.append(inputs)
    rows = []
    for kind, key, label, fmt, better in COMPARE_ROWS:
        values = [_metric_value(kind, key, report, inputs) for report, inputs in zip(reports, inputs_used)]
        present_value = any(value is not None for value in values)
        if kind != "score" and not present_value:
            continue
        rows.append({
            "label": label,
            "format": fmt,
            "better": better,
            "values": values,
            "best": _best_indexes(values, better),
        })

    def rank(report: dict) -> tuple:
        scores = report.get("scores") or {}

        def number(key: str) -> float:
            value = scores.get(key)
            return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else -1.0

        return (number("feasibility"), number("reliability"), number("performance"))

    leader_rank = max(rank(report) for report in reports)
    leaders = [columns[i]["name"] for i, report in enumerate(reports) if rank(report) == leader_rank]
    if len(leaders) == 1:
        lead = leaders[0]
    else:
        lead = ", ".join(leaders[:-1]) + " and " + leaders[-1]
    feas = next(report["scores"].get("feasibility") for report in reports if rank(report) == leader_rank)
    feas_text = f" ({feas:.0f})" if isinstance(feas, (int, float)) and not isinstance(feas, bool) else ""
    if len(leaders) == 1:
        summary = f"{lead} leads on feasibility{feas_text}. Scores judge each deal against its own targets."
    else:
        summary = f"{lead} tie on the three scores. Scores judge each deal against its own targets."
    return {"columns": columns, "rows": rows, "summary": summary}


def analyze(data: dict) -> dict[str, Any]:
    mode = text(data, "mode") or "rental"
    if mode not in MODES:
        mode = "rental"
    source = dict(data)
    source["mode"] = mode
    if mode == "rental":
        result = analyze_rental(source)
    elif mode == "flip":
        result = analyze_flip(source)
    else:
        result = analyze_occupy(source)
    return present(mode, result, source)


def example(mode: str) -> dict[str, Any]:
    mode = mode if mode in FORM_SPEC else "rental"
    data: dict[str, Any] = {"mode": mode}
    for section in FORM_SPEC[mode]["sections"]:
        for field in section["fields"]:
            if "default" in field:
                data[field["key"]] = field["default"]
    return data


def _f(key, label, kind, default, **extra):
    field = {"key": key, "label": label, "type": kind, "default": default}
    field.update(extra)
    return field


def _repair_fields():
    fields = []
    for key, label in REPAIR_KEYS:
        fields.append(_f(key, label, "money", 0, show_if=["repairs_method", "categories"]))
    return fields


FORM_SPEC = {
    "rental": {
        "title": "Buy and rent out",
        "blurb": "Purchase a property and lease it. Cap rate, cash-on-cash, DSCR, and IRR follow the rental workbook.",
        "sections": [
            {"title": "Property", "fields": [
                _f("name", "Project name", "text", "Maple Street rental"),
                _f("address", "Address", "text", "120 Maple Street", wide=True),
                _f("city", "City", "text", ""),
                _f("state", "State", "text", ""),
                _f("property_type", "Type", "select", "Single Family", options=["Single Family", "Duplex", "Triplex", "Fourplex", "Small multifamily", "Condo", "Other"]),
                _f("sqft", "Square feet", "number", 1600),
                _f("beds", "Bedrooms", "number", 3),
                _f("baths", "Bathrooms", "number", 2),
            ]},
            {"title": "Purchase", "fields": [
                _f("purchase_price", "Purchase price", "money", 350000),
                _f("repairs", "Repairs", "money", 20000),
                _f("repairs_financed_pct", "Repairs financed", "percent", 0),
                _f("purchasing_costs", "Purchasing costs", "money", 7000, hint="Title, lender, inspection, and other cash at closing, excluding the loan fee below."),
                _f("holding_costs", "Carry during rehab", "money", 0, hint="Taxes, insurance, and utilities before rent starts. One-time, not annual."),
                _f("other_costs", "Other acquisition costs", "money", 0),
                _f("arv", "After-repair value", "money", 380000, hint="Blank uses purchase plus repairs. Cap rate uses this value."),
                _f("hold_years", "Hold, years", "int", 10),
                _f("appreciation", "Appreciation", "percent", 0.03, hint="Per year, on top of the after-repair value."),
                _f("exit_method", "Sale value", "select", "appreciation", options=[{"value": "appreciation", "label": "Appreciation"}, {"value": "cap_rate", "label": "Exit cap rate"}]),
                _f("exit_cap_rate", "Exit cap rate", "percent", 0.06, show_if=["exit_method", "cap_rate"]),
                _f("selling_cost_pct", "Selling cost", "percent", 0.06),
            ]},
            {"title": "Loan", "fields": [
                _f("down_payment_pct", "Down payment", "percent", 0.25),
                _f("interest_rate", "Interest rate", "percent", 0.065),
                _f("loan_term_years", "Term, years", "int", 30),
                _f("io_years", "Interest-only years", "int", 0),
                _f("closing_cost_pct", "Loan closing cost", "percent", 0.02, hint="Percent of the loan on price, not including financed repairs."),
                _f("roll_closing_costs", "Roll loan closing costs into the loan", "bool", False),
                _f("pmi_pct", "PMI", "percent", 0, hint="Percent of the original loan per year."),
                _f("pmi_cancel_ltv", "PMI cancels at LTV", "percent", 0.80),
                _f("refi_enabled", "Refinance during the hold", "bool", False),
                _f("refi_year", "Refinance at end of year", "int", 5, show_if=["refi_enabled", True]),
                _f("refi_ltv", "New LTV", "percent", 0.75, show_if=["refi_enabled", True]),
                _f("refi_rate", "New rate", "percent", 0.06, show_if=["refi_enabled", True]),
                _f("refi_term_years", "New term, years", "int", 30, show_if=["refi_enabled", True]),
                _f("refi_closing_pct", "Refi closing cost", "percent", 0.02, show_if=["refi_enabled", True]),
            ]},
            {"title": "Rent", "fields": [
                _f("unit_rent_1", "Unit 1 rent / month", "money", 3200),
                _f("unit_rent_2", "Unit 2 rent / month", "money", 0),
                _f("unit_rent_3", "Unit 3 rent / month", "money", 0),
                _f("unit_rent_4", "Unit 4 rent / month", "money", 0),
                _f("other_income_monthly", "Other income / month", "money", 0),
                _f("vacancy_pct", "Vacancy", "percent", 0.05),
                _f("rent_growth", "Rent growth", "percent", 0.03),
            ]},
            {"title": "Expenses", "fields": [
                _f("use_rule_of_thumb", "Use one expense ratio instead of line items", "bool", False),
                _f("rule_of_thumb_pct", "Expenses including capex", "percent", 0.50, hint="Percent of scheduled rent. Replaces the lines below.", show_if=["use_rule_of_thumb", True]),
                _f("fixed_tax", "Property tax / year", "money", 4200),
                _f("fixed_insurance", "Insurance / year", "money", 1600),
                _f("fixed_hoa", "HOA / year", "money", 0),
                _f("fixed_utilities", "Utilities / year", "money", 0, hint="What the owner pays: electric, gas, water, trash."),
                _f("fixed_accounting", "Accounting / year", "money", 0),
                _f("fixed_other", "Other fixed / year", "money", 0),
                _f("var_management_pct", "Management", "percent", 0.08, hint="Percent of scheduled rent."),
                _f("var_repairs_pct", "Repairs and maintenance", "percent", 0.05),
                _f("var_other_pct", "Other variable", "percent", 0),
                _f("capex_pct", "Capex percent of rent", "percent", 0.05),
                _f("capex_annual", "Capex extra / year", "money", 0),
                _f("expense_growth", "Fixed expense growth", "percent", 0.02),
            ]},
            {"title": "Targets", "fields": [
                _f("target_cap", "Cap rate", "percent", 0.05),
                _f("target_coc", "Cash-on-cash", "percent", 0.08),
                _f("target_cash_flow", "Year-1 cash flow", "money", 0),
                _f("target_irr", "Levered IRR", "percent", 0.08),
                _f("target_dscr", "DSCR", "number", 1.20),
                _f("reinvest_rate", "Reinvestment rate for MIRR", "percent", 0.05),
            ]},
        ],
    },
    "flip": {
        "title": "Flip",
        "blurb": "Buy, repair, and sell. Profit, the 70% rule, ROI, and the two-date IRR follow the flip workbook.",
        "sections": [
            {"title": "Property", "fields": [
                _f("name", "Project name", "text", "Oak Avenue flip"),
                _f("address", "Address", "text", "48 Oak Avenue", wide=True),
                _f("city", "City", "text", ""),
                _f("state", "State", "text", ""),
                _f("sqft", "Square feet", "number", 1400),
                _f("beds", "Bedrooms", "number", 3),
                _f("baths", "Bathrooms", "number", 2),
            ]},
            {"title": "Deal", "fields": [
                _f("purchase_price", "Purchase price", "money", 160000),
                _f("arv", "After-repair value", "money", 300000),
                _f("hold_months", "Hold, months", "int", 5),
                _f("purchasing_costs", "Acquisition costs", "money", 5000, hint="Broker, title, appraisal, inspection, and other buying costs."),
                _f("selling_cost_pct", "Selling cost", "percent", 0.07, hint="Percent of ARV: commission, title, concessions."),
                _f("selling_cost_fixed", "Extra selling cost", "money", 0),
                _f("monthly_holding", "Holding cost / month", "money", 800, hint="Used when the line items below are zero."),
                _f("hold_tax", "Tax / month", "money", 0),
                _f("hold_insurance", "Insurance / month", "money", 0),
                _f("hold_utilities", "Utilities / month", "money", 0),
                _f("hold_hoa", "HOA / month", "money", 0),
                _f("hold_other", "Other holding / month", "money", 0),
            ]},
            {"title": "Repairs", "fields": [
                _f("repairs_method", "Estimate", "select", "lump", options=[{"value": "lump", "label": "Lump sum"}, {"value": "percent", "label": "Percent of ARV"}, {"value": "categories", "label": "By category"}]),
                _f("repairs_lump", "Repair budget", "money", 40000, show_if=["repairs_method", "lump"]),
                _f("repairs_pct", "Percent of ARV", "percent", 0.15, show_if=["repairs_method", "percent"]),
                _f("overhead_pct", "Contractor overhead", "percent", 0),
                _f("contingency", "Contingency", "money", 0),
                *_repair_fields(),
            ]},
            {"title": "First loan", "fields": [
                _f("loan1_amount", "Dollar amount", "money", 0, hint="If this is filled in, the percent is ignored."),
                _f("loan1_pct", "Or percent of base", "percent", 0.70),
                _f("loan1_base", "Base", "select", "purchase_repairs", options=[{"value": "purchase", "label": "Purchase price"}, {"value": "purchase_repairs", "label": "Purchase + repairs"}, {"value": "arv", "label": "After-repair value"}]),
                _f("loan1_rate", "Interest rate", "percent", 0.12),
                _f("loan1_term_years", "Amortization, years", "int", 0, hint="0 means interest-only for the hold."),
                _f("loan1_interest_rolled", "Roll interest into the payoff", "bool", True),
                _f("loan1_points_pct", "Points", "percent", 0.02),
                _f("loan1_points_rolled", "Roll points into the payoff", "bool", True),
                _f("loan1_fees", "Other lender fees", "money", 0),
            ]},
            {"title": "Second loan", "fields": [
                _f("loan2_amount", "Dollar amount", "money", 0),
                _f("loan2_pct", "Or percent of base", "percent", 0),
                _f("loan2_base", "Base", "select", "purchase", options=[{"value": "purchase", "label": "Purchase price"}, {"value": "purchase_repairs", "label": "Purchase + repairs"}, {"value": "arv", "label": "After-repair value"}]),
                _f("loan2_rate", "Interest rate", "percent", 0.12),
                _f("loan2_term_years", "Amortization, years", "int", 0),
                _f("loan2_interest_rolled", "Roll interest into the payoff", "bool", True),
                _f("loan2_points_pct", "Points", "percent", 0),
                _f("loan2_points_rolled", "Roll points into the payoff", "bool", False),
                _f("loan2_fees", "Other lender fees", "money", 0),
            ]},
            {"title": "Partners", "fields": [
                _f("partner_1_name", "Partner 1", "text", "Investor"),
                _f("partner_1_amount", "Partner 1 cash", "money", 0),
                _f("partner_1_share", "Partner 1 profit share", "percent", 0),
                _f("partner_2_name", "Partner 2", "text", ""),
                _f("partner_2_amount", "Partner 2 cash", "money", 0),
                _f("partner_2_share", "Partner 2 profit share", "percent", 0),
                _f("partner_3_name", "Partner 3", "text", ""),
                _f("partner_3_amount", "Partner 3 cash", "money", 0),
                _f("partner_3_share", "Partner 3 profit share", "percent", 0),
            ]},
            {"title": "Targets", "fields": [
                _f("target_profit", "Profit", "money", 10000),
                _f("target_roi", "ROI", "percent", 0.15),
                _f("target_annualized", "Annualized ROI", "percent", 0.20),
                _f("target_irr", "IRR", "percent", 0.15),
            ]},
        ],
    },
    "occupy": {
        "title": "Buy versus lease",
        "blurb": "Occupy the home yourself. This comparison is not a workbook tab. It uses the same mortgage math to weigh buying against leasing a similar home.",
        "sections": [
            {"title": "Home", "fields": [
                _f("name", "Project name", "text", "Primary home"),
                _f("address", "Address", "text", "", wide=True),
                _f("city", "City", "text", ""),
                _f("purchase_price", "Purchase price", "money", 500000),
                _f("down_payment_pct", "Down payment", "percent", 0.20),
                _f("interest_rate", "Interest rate", "percent", 0.065),
                _f("loan_term_years", "Term, years", "int", 30),
                _f("closing_costs", "Closing costs", "money", 10000),
                _f("pmi_pct", "PMI", "percent", 0),
                _f("pmi_cancel_ltv", "PMI cancels at LTV", "percent", 0.80),
            ]},
            {"title": "Ownership", "fields": [
                _f("tax_annual", "Property tax / year", "money", 6000),
                _f("insurance_annual", "Insurance / year", "money", 1800),
                _f("hoa_annual", "HOA / year", "money", 0),
                _f("maintenance_pct", "Upkeep", "percent", 0.01, hint="Percent of the purchase price per year."),
                _f("appreciation", "Appreciation", "percent", 0.03),
                _f("selling_cost_pct", "Selling cost when you exit", "percent", 0.06),
                _f("horizon_years", "Years to compare", "int", 7),
                _f("tax_bracket", "Tax bracket", "percent", 0, hint="Used only if the deduction below is on."),
                _f("deduct", "Deduct mortgage interest and property tax", "bool", False),
            ]},
            {"title": "Leasing the alternative", "fields": [
                _f("rent_monthly", "Comparable rent / month", "money", 2800),
                _f("rent_growth", "Rent growth", "percent", 0.03),
                _f("renter_insurance_annual", "Renter insurance / year", "money", 250),
                _f("alt_return", "Return if you invest the down payment", "percent", 0.05),
            ]},
        ],
    },
}
