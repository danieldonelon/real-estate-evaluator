"""Checks the rental, flip, and buy-versus-lease equations."""

import unittest

from engine import analyze_flip, analyze_occupy, analyze_rental, compare_deals, example, irr, mirr, npv, pmt


class PaymentTests(unittest.TestCase):
    def test_standard_mortgage_payment(self):
        payment = pmt(0.06 / 12, 360, 200000)
        self.assertAlmostEqual(payment, 1199.10, delta=0.01)

    def test_zero_rate(self):
        self.assertAlmostEqual(pmt(0, 10, 1000), 100)


class IrrTests(unittest.TestCase):
    def test_irr_npv_is_zero(self):
        cashflows = [-100, 30, 40, 50]
        rate = irr(cashflows)
        self.assertIsNotNone(rate)
        self.assertAlmostEqual(npv(rate, cashflows), 0, delta=1e-6)

    def test_mirr_known_value(self):
        # Excel MIRR([-100, 30, 40, 50], 0, 0.10)
        rate = mirr([-100, 30, 40, 50], 0.0, 0.10)
        self.assertAlmostEqual(rate, (130.3 / 100) ** (1 / 3) - 1, delta=1e-9)


class RentalTests(unittest.TestCase):
    def test_year_one_matches_hand_calculation(self):
        result = analyze_rental({
            "purchase_price": 200000,
            "repairs": 0,
            "arv": 200000,
            "down_payment_pct": 0.20,
            "interest_rate": 0.06,
            "loan_term_years": 30,
            "closing_cost_pct": 0,
            "hold_years": 10,
            "appreciation": 0,
            "selling_cost_pct": 0,
            "unit_rent_1": 1500,
            "vacancy_pct": 0,
            "rent_growth": 0,
            "expense_growth": 0,
            "fixed_tax": 2400,
            "target_cap": 0.05,
            "target_coc": 0.08,
            "target_irr": 0.08,
            "target_dscr": 1.2,
            "target_cash_flow": 0,
        })
        self.assertAlmostEqual(result["noi"], 15600, delta=0.01)
        self.assertAlmostEqual(result["cap_arv"], 15600 / 200000, delta=1e-9)
        self.assertAlmostEqual(result["loan"], 160000, delta=0.01)
        self.assertAlmostEqual(result["cash_invested"], 40000, delta=0.01)
        payment = pmt(0.06 / 12, 360, 160000)
        self.assertAlmostEqual(result["debt_service"], payment * 12, delta=0.05)
        self.assertAlmostEqual(result["cash_flow"], 15600 - payment * 12, delta=0.05)
        self.assertAlmostEqual(result["coc"], result["cash_flow"] / 40000, delta=1e-9)
        self.assertAlmostEqual(result["dscr"], 15600 / result["debt_service"], delta=1e-9)
        paid = sum(row["principal"] for row in result["monthly_year1"])
        self.assertAlmostEqual(result["monthly_year1"][-1]["balance"], 160000 - paid, delta=0.05)

    def test_cap_rate_max_price_is_noi_over_target(self):
        source = {
            "purchase_price": 200000,
            "arv": 200000,
            "down_payment_pct": 1,
            "interest_rate": 0,
            "loan_term_years": 0,
            "hold_years": 5,
            "unit_rent_1": 2000,
            "vacancy_pct": 0,
            "fixed_tax": 0,
            "selling_cost_pct": 0,
            "appreciation": 0,
            "target_cap": 0.08,
            "target_coc": 0,
            "target_cash_flow": -1e12,
            "target_irr": -1,
            "target_dscr": 0,
        }
        result = analyze_rental(source)
        self.assertAlmostEqual(result["noi"], 24000, delta=0.01)
        from engine import _rental_max_prices
        prices = _rental_max_prices(source, result)
        self.assertAlmostEqual(prices[0]["price"], 24000 / 0.08, delta=0.01)


class FlipTests(unittest.TestCase):
    def test_all_cash_profit_and_rule(self):
        result = analyze_flip({
            "purchase_price": 180000,
            "arv": 300000,
            "repairs_method": "lump",
            "repairs_lump": 40000,
            "hold_months": 6,
            "purchasing_costs": 5000,
            "monthly_holding": 1000,
            "selling_cost_pct": 0.08,
            "loan1_pct": 0,
            "loan1_amount": 0,
        })
        # Profit = 300000 - 180000 - 40000 - 5000 - 6000 - 24000
        self.assertAlmostEqual(result["profit"], 45000, delta=0.01)
        self.assertAlmostEqual(result["rule"], (180000 + 40000) / 300000, delta=1e-9)
        self.assertAlmostEqual(result["equity_in"], 231000, delta=0.01)
        self.assertAlmostEqual(result["roi"], 45000 / 231000, delta=1e-9)
        self.assertAlmostEqual(result["annualized"], (45000 / 231000) * 12 / 6, delta=1e-9)
        self.assertAlmostEqual(result["irr"], (1 + 45000 / 231000) ** (12 / 6) - 1, delta=1e-9)
        self.assertAlmostEqual(result["equity_in"] + result["profit"], result["terminal"], delta=1.0)

    def test_rolled_interest_identity(self):
        result = analyze_flip({
            "purchase_price": 180000,
            "arv": 300000,
            "repairs_method": "lump",
            "repairs_lump": 40000,
            "hold_months": 12,
            "purchasing_costs": 0,
            "monthly_holding": 0,
            "selling_cost_pct": 0.10,
            "loan1_amount": 100000,
            "loan1_rate": 0.12,
            "loan1_term_years": 0,
            "loan1_interest_rolled": True,
            "loan1_points_pct": 0.02,
            "loan1_points_rolled": True,
        })
        self.assertAlmostEqual(result["interest"], 12000, delta=0.01)
        self.assertAlmostEqual(result["points"], 2000, delta=0.01)
        self.assertAlmostEqual(result["payoff"], 114000, delta=0.01)
        self.assertAlmostEqual(result["profit"], 300000 - 30000 - 180000 - 40000 - 12000 - 2000, delta=0.01)
        self.assertAlmostEqual(result["equity_in"] + result["profit"], result["terminal"], delta=1.0)

    def test_seventy_percent_offer(self):
        from engine import _flip_max_prices
        source = {
            "purchase_price": 200000,
            "arv": 300000,
            "repairs_method": "lump",
            "repairs_lump": 40000,
            "hold_months": 6,
            "loan1_pct": 0,
            "target_profit": 10000,
            "target_roi": 0.15,
            "target_annualized": 0.20,
            "target_irr": 0.15,
        }
        result = analyze_flip(source)
        prices = _flip_max_prices(source, result)
        self.assertAlmostEqual(prices[0]["price"], 0.70 * 300000 - 40000, delta=0.01)


class OccupyTests(unittest.TestCase):
    def test_expensive_rent_favors_buying(self):
        result = analyze_occupy({
            "purchase_price": 300000,
            "down_payment_pct": 0.20,
            "interest_rate": 0.06,
            "loan_term_years": 30,
            "closing_costs": 0,
            "tax_annual": 2000,
            "insurance_annual": 1000,
            "maintenance_pct": 0.005,
            "appreciation": 0.03,
            "selling_cost_pct": 0.06,
            "horizon_years": 10,
            "rent_monthly": 8000,
            "rent_growth": 0.03,
            "alt_return": 0.04,
        })
        self.assertGreater(result["final"]["advantage"], 0)
        self.assertIsNotNone(result["break_even"])

    def test_cheap_rent_favors_leasing(self):
        result = analyze_occupy({
            "purchase_price": 900000,
            "down_payment_pct": 0.20,
            "interest_rate": 0.07,
            "loan_term_years": 30,
            "closing_costs": 15000,
            "tax_annual": 12000,
            "insurance_annual": 3000,
            "maintenance_pct": 0.01,
            "appreciation": 0.0,
            "selling_cost_pct": 0.06,
            "horizon_years": 7,
            "rent_monthly": 800,
            "rent_growth": 0.0,
            "alt_return": 0.07,
        })
        self.assertLess(result["final"]["advantage"], 0)


class CompareTests(unittest.TestCase):
    def test_flip_and_rental_line_up(self):
        report = compare_deals([
            {"name": "Oak", "mode": "flip", "inputs": example("flip")},
            {"name": "Maple", "mode": "rental", "inputs": example("rental")},
        ])
        labels = [row["label"] for row in report["rows"]]
        self.assertIn("Performance", labels)
        self.assertIn("Flip profit", labels)
        self.assertIn("Year-1 cash flow", labels)
        profit = next(row for row in report["rows"] if row["label"] == "Flip profit")
        self.assertAlmostEqual(profit["values"][0], 60200, delta=1)
        self.assertIsNone(profit["values"][1])
        self.assertEqual(profit["best"], [0])
        self.assertIn("own targets", report["summary"])

    def test_needs_two_deals(self):
        with self.assertRaises(ValueError):
            compare_deals([{"name": "Only", "mode": "flip", "inputs": example("flip")}])


if __name__ == "__main__":
    unittest.main()
