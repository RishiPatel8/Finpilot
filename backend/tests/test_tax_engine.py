from decimal import Decimal
import pytest
from app.finance.tax.engine import IndianTaxEngine
from app.schemas.tax import TaxCalculationInput


def test_ay_2025_26_new_regime_zero_tax_up_to_7_75_lakhs():
    """Under Budget 2024 AY 2025-26, salary of 7.75L with 75k std deduction leaves 7.00L taxable, paying ZERO tax due to 87A."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("775000.00"),
    )
    res = IndianTaxEngine.calculate_new_regime(inp)
    assert res.standard_deduction == Decimal("75000.00")
    assert res.taxable_income == Decimal("700000.00")
    assert res.rebate_87a > Decimal("0")
    assert res.total_tax_liability == Decimal("0.00")


def test_ay_2025_26_new_regime_marginal_relief():
    """Test marginal relief under Section 87A when salary slightly exceeds 7.75L."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("785000.00"),
    )
    res = IndianTaxEngine.calculate_new_regime(inp)
    assert res.taxable_income == Decimal("710000.00")
    # Excess over 7L is 10,000. Tax before cess cannot exceed 10,000.
    assert res.marginal_relief > Decimal("0")
    assert res.tax_after_rebate <= Decimal("10000.00")


def test_ay_2024_25_new_regime_std_deduction_50k():
    """Under AY 2024-25, std deduction was 50,000."""
    inp = TaxCalculationInput(
        assessment_year="2024-25",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("750000.00"),
    )
    res = IndianTaxEngine.calculate_new_regime(inp)
    assert res.standard_deduction == Decimal("50000.00")
    assert res.taxable_income == Decimal("700000.00")
    assert res.total_tax_liability == Decimal("0.00")


def test_old_regime_zero_tax_up_to_5_lakhs():
    """Old regime 87A rebate gives zero tax up to 5L taxable income."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("550000.00"),  # 5.5L - 50k std deduction = 5L taxable
    )
    res = IndianTaxEngine.calculate_old_regime(inp)
    assert res.taxable_income == Decimal("500000.00")
    assert res.rebate_87a == Decimal("12500.00")
    assert res.total_tax_liability == Decimal("0.00")


def test_regime_comparison_high_deductions_favors_old():
    """When a user has high deductions (80C, 80D, 24b, HRA, NPS), Old Regime should win."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1500000.00"),
        section_80c=Decimal("150000.00"),
        section_80d=Decimal("50000.00"),
        section_80ccd_1b=Decimal("50000.00"),
        home_loan_interest_24b=Decimal("200000.00"),
        hra_exemption=Decimal("180000.00"),
    )
    comp = IndianTaxEngine.compare_regimes(inp)
    assert comp.recommended_regime == "old"
    assert comp.tax_savings > Decimal("0")


def test_regime_comparison_low_deductions_favors_new():
    """When a user has low or zero deductions, New Regime should win."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1200000.00"),
        section_80c=Decimal("20000.00"),
    )
    comp = IndianTaxEngine.compare_regimes(inp)
    assert comp.recommended_regime == "new"
    assert comp.tax_savings > Decimal("0")


def test_freelancer_presumptive_taxation_44ada():
    """Section 44ADA allows professionals to declare 50% profit."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="freelancer",
        business_turnover=Decimal("1200000.00"),
        presumptive_profit_pct=Decimal("50.0"),
    )
    res = IndianTaxEngine.calculate_new_regime(inp)
    # 50% of 12L = 6L gross income, no salary std deduction, <= 7L taxable => zero tax
    assert res.taxable_income == Decimal("600000.00")
    assert res.total_tax_liability == Decimal("0.00")


def test_section_288b_rounding():
    """Verify Section 288B rounds to multiple of 10."""
    from app.finance.tax.engine import round_to_nearest_ten
    assert round_to_nearest_ten(Decimal("1054.4")) == Decimal("1050")
    assert round_to_nearest_ten(Decimal("1055.0")) == Decimal("1060")
    assert round_to_nearest_ten(Decimal("1058.9")) == Decimal("1060")


def test_surcharge_marginal_relief_high_income():
    """Verify statutory marginal relief on surcharge when income just exceeds ₹50 Lakhs."""
    inp = TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="freelancer",
        other_income=Decimal("5100000.00")
    )
    res = IndianTaxEngine.calculate_new_regime(inp)
    assert res.taxable_income == Decimal("5100000.00")
    assert res.tax_on_income == Decimal("1220000.00")
    # Surcharge capped by marginal relief at 70,000 instead of nominal 1,22,000
    assert res.surcharge == Decimal("70000.00")
    assert (res.tax_after_rebate + res.surcharge) == Decimal("1290000.00")


# =====================================================================
# TASK A1 TESTS: New Regime FY 2025-26 & FY 2026-27, Shims, Validation
# =====================================================================

@pytest.mark.parametrize("fy", ["2025-26", "2026-27"])
def test_task_a1_new_regime_salaried_fy25_26_and_fy26_27(fy: str):
    """
    Test A: Slabs on taxable income for FY 2025-26 and FY 2026-27:
    - gross 12,75,000 salaried -> 0
    - gross 15,00,000 salaried -> 97,500
    - taxable 4,00,000 -> 0; taxable 8,00,000 -> 0; taxable 12,00,000 -> 0
    - taxable 12,10,000 -> 10,400
    - taxable 24,00,000 -> 3,12,000
    - taxable 30,00,000 -> 4,99,200
    - old regime: taxable 5,00,000 -> 0; taxable 10,00,000 -> 1,17,000
    """
    # 1. Gross 12,75,000 salaried -> final tax 0
    inp_1275 = TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1275000.00")
    )
    res_1275 = IndianTaxEngine.calculate_new_regime(inp_1275)
    assert res_1275.total_tax_liability == Decimal("0.00")

    # 2. Gross 15,00,000 salaried -> 97,500
    inp_1500 = TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1500000.00")
    )
    res_1500 = IndianTaxEngine.calculate_new_regime(inp_1500)
    assert res_1500.total_tax_liability == Decimal("97500.00")

    # 3. Direct taxable income checks (freelancer with no std deduction)
    # Taxable 4,00,000 -> 0
    res_4L = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("400000.00")
    ))
    assert res_4L.total_tax_liability == Decimal("0.00")

    # Taxable 8,00,000 -> 0
    res_8L = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("800000.00")
    ))
    assert res_8L.total_tax_liability == Decimal("0.00")

    # Taxable 12,00,000 -> 0
    res_12L = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("1200000.00")
    ))
    assert res_12L.total_tax_liability == Decimal("0.00")

    # Taxable 12,10,000 -> 10,400 (Marginal Relief)
    res_1210 = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("1210000.00")
    ))
    assert res_1210.total_tax_liability == Decimal("10400.00")

    # Taxable 24,00,000 -> 3,12,000
    res_24L = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("2400000.00")
    ))
    assert res_24L.total_tax_liability == Decimal("312000.00")

    # Taxable 30,00,000 -> 4,99,200
    res_30L = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("3000000.00")
    ))
    assert res_30L.total_tax_liability == Decimal("499200.00")

    # 4. Old regime checks:
    # Taxable 5,00,000 -> 0
    res_old_5L = IndianTaxEngine.calculate_old_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("500000.00")
    ))
    assert res_old_5L.total_tax_liability == Decimal("0.00")

    # Taxable 10,00,000 -> 1,17,000
    res_old_10L = IndianTaxEngine.calculate_old_regime(TaxCalculationInput(
        financial_year=fy,
        taxpayer_type="freelancer",
        other_income=Decimal("1000000.00")
    ))
    assert res_old_10L.total_tax_liability == Decimal("117000.00")


def test_task_a1_snapshot_existing_behaviour_legacy_shim():
    """
    Test B: Snapshot tests of EXISTING behaviour through the legacy shim (must not change):
    - assessment_year '2025-26': gross 12,75,000 -> 83,200; gross 15,00,000 -> 1,30,000; taxable 12,10,000 -> 85,280
    - assessment_year '2024-25': gross 12,75,000 -> 98,800; gross 15,00,000 -> 1,45,600
    """
    # AY 2025-26 (= FY 2024-25)
    r_ay25_1275 = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1275000.00")
    ))
    assert r_ay25_1275.total_tax_liability == Decimal("83200.00")

    r_ay25_1500 = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1500000.00")
    ))
    assert r_ay25_1500.total_tax_liability == Decimal("130000.00")

    r_ay25_1210 = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        assessment_year="2025-26",
        taxpayer_type="freelancer",
        other_income=Decimal("1210000.00")
    ))
    assert r_ay25_1210.total_tax_liability == Decimal("85280.00")

    # AY 2024-25 (= FY 2023-24)
    r_ay24_1275 = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        assessment_year="2024-25",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1275000.00")
    ))
    assert r_ay24_1275.total_tax_liability == Decimal("98800.00")

    r_ay24_1500 = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        assessment_year="2024-25",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1500000.00")
    ))
    assert r_ay24_1500.total_tax_liability == Decimal("145600.00")


def test_task_a1_shim_validation_and_error_handling():
    """
    Test C: Shim and validation:
    - assessment_year '2026-27' gives the same result as financial_year '2025-26'
    - conflicting year parameters raise
    - no year raises
    - unsupported year ('2030-31') raises
    - tools accept financial_year and reject missing year
    """
    from app.finance.tax.tax_rules import resolve_financial_year

    # AY 2026-27 maps to FY 2025-26
    r_ay = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        assessment_year="2026-27",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1500000.00")
    ))
    r_fy = IndianTaxEngine.calculate_new_regime(TaxCalculationInput(
        financial_year="2025-26",
        taxpayer_type="salaried",
        gross_annual_salary=Decimal("1500000.00")
    ))
    assert r_ay.total_tax_liability == r_fy.total_tax_liability == Decimal("97500.00")

    # Conflicting year parameters raise ValueError
    with pytest.raises(ValueError, match="Conflicting"):
        TaxCalculationInput(financial_year="2025-26", assessment_year="2025-26")

    # No year raises ValidationError / ValueError
    with pytest.raises(ValueError, match="financial_year is required"):
        resolve_financial_year(None, None, None)

    # Unsupported year raises
    with pytest.raises(ValueError, match="Unsupported"):
        resolve_financial_year(financial_year="2030-31")

    # Tool execution with financial_year
    from app.ai.tools_registry import execute_core_tool
    res_tool = execute_core_tool(
        tool_name="run_tax_comparison",
        args_dict={"financial_year": "2025-26", "gross_income": 1500000.0}
    )
    assert res_tool["status"] == "success"
    assert res_tool["new_regime"]["total_tax"] == 97500.0

    # Tool execution with missing financial_year raises/returns error
    res_tool_missing = execute_core_tool(
        tool_name="run_tax_comparison",
        args_dict={"gross_income": 1500000.0}
    )
    assert res_tool_missing["status"] == "error"


def test_task_a1_tax_rules_and_engine_consistency():
    """Test D: Consistency: tax_rules constants and engine results agree for every supported year."""
    from app.finance.tax.tax_rules import get_rules, SUPPORTED_FINANCIAL_YEARS

    for fy in SUPPORTED_FINANCIAL_YEARS:
        rules = get_rules(fy)
        inp = TaxCalculationInput(financial_year=fy, taxpayer_type="salaried", gross_annual_salary=Decimal("1000000.00"))
        res_new = IndianTaxEngine.calculate_new_regime(inp)
        res_old = IndianTaxEngine.calculate_old_regime(inp)

        # Standard deduction agreement
        assert res_new.standard_deduction == rules.new_regime_std_deduction
        assert res_old.standard_deduction == rules.old_regime_std_deduction

        # Slab agreement
        assert len(res_new.slab_details) <= len(rules.new_regime_slabs)


