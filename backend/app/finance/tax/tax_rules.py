from decimal import Decimal
from typing import List, Tuple, Dict, Any, Optional
from dataclasses import dataclass
from datetime import date
import warnings

# =====================================================================
# Centralized Financial Year <-> Assessment Year Mappings
# Mapping: FY 2023-24 = AY 2024-25, FY 2024-25 = AY 2025-26,
#          FY 2025-26 = AY 2026-27, FY 2026-27 = AY 2027-28.
# =====================================================================

FY_TO_AY_MAP: Dict[str, str] = {
    "2023-24": "2024-25",
    "2024-25": "2025-26",
    "2025-26": "2026-27",
    "2026-27": "2027-28",
}

AY_TO_FY_MAP: Dict[str, str] = {
    "2024-25": "2023-24",
    "2025-26": "2024-25",
    "2026-27": "2025-26",
    "2027-28": "2026-27",
}

SUPPORTED_FINANCIAL_YEARS: List[str] = ["2023-24", "2024-25", "2025-26", "2026-27"]
TOOL_SUPPORTED_FINANCIAL_YEARS: List[str] = ["2024-25", "2025-26", "2026-27"]
SUPPORTED_ASSESSMENT_YEARS: List[str] = ["2024-25", "2025-26", "2026-27", "2027-28"]


# =====================================================================
# Statutory Slabs & Named Constants
# =====================================================================

# FY 2023-24 (AY 2024-25) New Regime Slabs
FY_2023_24_NEW_SLABS: List[Tuple[str, Decimal, Decimal, Decimal]] = [
    ("Up to ₹3,00,000", Decimal("0"), Decimal("300000"), Decimal("0.0")),
    ("₹3,00,001 to ₹6,00,000", Decimal("300000"), Decimal("600000"), Decimal("5.0")),
    ("₹6,00,001 to ₹9,00,000", Decimal("600000"), Decimal("900000"), Decimal("10.0")),
    ("₹9,00,001 to ₹12,00,000", Decimal("900000"), Decimal("1200000"), Decimal("15.0")),
    ("₹12,00,001 to ₹15,00,000", Decimal("1200000"), Decimal("1500000"), Decimal("20.0")),
    ("Above ₹15,00,000", Decimal("1500000"), Decimal("9999999999"), Decimal("30.0")),
]

# FY 2024-25 (AY 2025-26) New Regime Slabs (Finance (No. 2) Act 2024)
FY_2024_25_NEW_SLABS: List[Tuple[str, Decimal, Decimal, Decimal]] = [
    ("Up to ₹3,00,000", Decimal("0"), Decimal("300000"), Decimal("0.0")),
    ("₹3,00,001 to ₹7,00,000", Decimal("300000"), Decimal("700000"), Decimal("5.0")),
    ("₹7,00,001 to ₹10,00,000", Decimal("700000"), Decimal("1000000"), Decimal("10.0")),
    ("₹10,00,001 to ₹12,00,000", Decimal("1000000"), Decimal("1200000"), Decimal("15.0")),
    ("₹12,00,001 to ₹15,00,000", Decimal("1200000"), Decimal("1500000"), Decimal("20.0")),
    ("Above ₹15,00,000", Decimal("1500000"), Decimal("9999999999"), Decimal("30.0")),
]

# FY 2025-26 & FY 2026-27 (AY 2026-27 & AY 2027-28) New Regime Slabs
FY_2025_26_AND_2026_27_NEW_SLABS: List[Tuple[str, Decimal, Decimal, Decimal]] = [
    ("Up to ₹4,00,000", Decimal("0"), Decimal("400000"), Decimal("0.0")),
    ("₹4,00,001 to ₹8,00,000", Decimal("400000"), Decimal("800000"), Decimal("5.0")),
    ("₹8,00,001 to ₹12,00,000", Decimal("800000"), Decimal("1200000"), Decimal("10.0")),
    ("₹12,00,001 to ₹16,00,000", Decimal("1200000"), Decimal("1600000"), Decimal("15.0")),
    ("₹16,00,001 to ₹20,00,000", Decimal("1600000"), Decimal("2000000"), Decimal("20.0")),
    ("₹20,00,001 to ₹24,00,000", Decimal("2000000"), Decimal("2400000"), Decimal("25.0")),
    ("Above ₹24,00,000", Decimal("2400000"), Decimal("9999999999"), Decimal("30.0")),
]

# Old Regime Slabs (constant across years)
OLD_REGIME_GENERAL_SLABS: List[Tuple[str, Decimal, Decimal, Decimal]] = [
    ("Up to ₹2,50,000", Decimal("0"), Decimal("250000"), Decimal("0.0")),
    ("₹2,50,001 to ₹5,00,000", Decimal("250000"), Decimal("500000"), Decimal("5.0")),
    ("₹5,00,001 to ₹10,00,000", Decimal("500000"), Decimal("1000000"), Decimal("20.0")),
    ("Above ₹10,00,000", Decimal("1000000"), Decimal("9999999999"), Decimal("30.0")),
]

OLD_REGIME_SENIOR_SLABS: List[Tuple[str, Decimal, Decimal, Decimal]] = [
    ("Up to ₹3,00,000", Decimal("0"), Decimal("300000"), Decimal("0.0")),
    ("₹3,00,001 to ₹5,00,000", Decimal("300000"), Decimal("500000"), Decimal("5.0")),
    ("₹5,00,001 to ₹10,00,000", Decimal("500000"), Decimal("1000000"), Decimal("20.0")),
    ("Above ₹10,00,000", Decimal("1000000"), Decimal("9999999999"), Decimal("30.0")),
]

OLD_REGIME_SUPER_SENIOR_SLABS: List[Tuple[str, Decimal, Decimal, Decimal]] = [
    ("Up to ₹5,00,000", Decimal("0"), Decimal("500000"), Decimal("0.0")),
    ("₹5,00,001 to ₹10,00,000", Decimal("500000"), Decimal("1000000"), Decimal("20.0")),
    ("Above ₹10,00,000", Decimal("1000000"), Decimal("9999999999"), Decimal("30.0")),
]

# Standard Deductions
STD_DEDUCTION_OLD_REGIME: Decimal = Decimal("50000.00")
STD_DEDUCTION_NEW_REGIME_2023_24: Decimal = Decimal("50000.00")
STD_DEDUCTION_NEW_REGIME_ENHANCED: Decimal = Decimal("75000.00")

# Section 87A Parameters
REBATE_87A_LIMIT_7LAKH: Decimal = Decimal("700000.00")
REBATE_87A_MAX_25K: Decimal = Decimal("25000.00")

REBATE_87A_LIMIT_12LAKH: Decimal = Decimal("1200000.00")
REBATE_87A_MAX_60K: Decimal = Decimal("60000.00")

REBATE_87A_OLD_REGIME_LIMIT: Decimal = Decimal("500000.00")
REBATE_87A_OLD_REGIME_MAX: Decimal = Decimal("12500.00")

CESS_RATE: Decimal = Decimal("0.04")


@dataclass(frozen=True)
class TaxYearRules:
    financial_year: str
    assessment_year: str
    new_regime_slabs: List[Tuple[str, Decimal, Decimal, Decimal]]
    new_regime_std_deduction: Decimal
    old_regime_std_deduction: Decimal
    rebate_87a_limit: Decimal
    rebate_87a_max: Decimal
    marginal_relief_threshold: Decimal
    has_marginal_relief: bool
    old_regime_rebate_limit: Decimal
    old_regime_rebate_max: Decimal
    cess_rate: Decimal
    citations: List[str]


# =====================================================================
# Resolution & Rule Retrieval Functions
# =====================================================================

def current_financial_year(dt: Optional[date] = None) -> str:
    """Calculates the Indian Financial Year (April 1 to March 31) for a given date."""
    if dt is None:
        dt = date.today()
    if dt.month >= 4:
        start_year = dt.year
    else:
        start_year = dt.year - 1
    end_year = (start_year + 1) % 100
    return f"{start_year}-{end_year:02d}"


def today_date_str() -> str:
    """Returns today's date formatted as Month DD, YYYY."""
    return date.today().strftime("%B %d, %Y")


def resolve_financial_year(
    financial_year: Optional[str] = None,
    assessment_year: Optional[str] = None,
    tax_year: Optional[str] = None
) -> str:
    """
    Resolves financial_year strictly with validation.
    Handles assessment_year and tax_year as deprecated shims.
    Raises ValueError if none provided, if unsupported, or if conflicting.
    """
    # Legacy alias tax_year meant assessment_year in older code
    if tax_year and not assessment_year and not financial_year:
        assessment_year = tax_year

    if not financial_year and not assessment_year:
        raise ValueError("financial_year is required. Please specify a financial year (e.g. '2024-25', '2025-26', '2026-27').")

    if assessment_year and not financial_year:
        warnings.warn(
            "assessment_year is deprecated. Please use financial_year instead.",
            DeprecationWarning,
            stacklevel=2
        )
        cleaned_ay = assessment_year.replace("AY", "").replace("ay", "").strip()
        if cleaned_ay not in AY_TO_FY_MAP:
            raise ValueError(f"Unsupported assessment_year '{assessment_year}'. Supported AYs are {SUPPORTED_ASSESSMENT_YEARS}.")
        return AY_TO_FY_MAP[cleaned_ay]

    if financial_year:
        cleaned_fy = financial_year.replace("FY", "").replace("fy", "").strip()
        if cleaned_fy not in SUPPORTED_FINANCIAL_YEARS:
            raise ValueError(f"Unsupported financial_year '{financial_year}'. Supported financial years are {SUPPORTED_FINANCIAL_YEARS}.")
        if assessment_year:
            cleaned_ay = assessment_year.replace("AY", "").replace("ay", "").strip()
            expected_ay = FY_TO_AY_MAP.get(cleaned_fy)
            if cleaned_ay != expected_ay:
                raise ValueError(
                    f"Conflicting parameters: financial_year '{financial_year}' corresponds to assessment_year '{expected_ay}', "
                    f"but assessment_year '{assessment_year}' was provided."
                )
        return cleaned_fy

    raise ValueError("financial_year is required.")


def get_rules(financial_year: str) -> TaxYearRules:
    """
    Returns the statutory tax rules for the given financial year.
    Single Source of Truth; no fallback branch.
    """
    cleaned_fy = financial_year.replace("FY", "").replace("fy", "").strip()
    if cleaned_fy not in SUPPORTED_FINANCIAL_YEARS:
        raise ValueError(
            f"Unsupported financial_year '{financial_year}'. "
            f"Supported financial years are {SUPPORTED_FINANCIAL_YEARS}."
        )

    ay = FY_TO_AY_MAP[cleaned_fy]

    if cleaned_fy == "2023-24":
        return TaxYearRules(
            financial_year="2023-24",
            assessment_year=ay,
            new_regime_slabs=FY_2023_24_NEW_SLABS,
            new_regime_std_deduction=STD_DEDUCTION_NEW_REGIME_2023_24,
            old_regime_std_deduction=STD_DEDUCTION_OLD_REGIME,
            rebate_87a_limit=REBATE_87A_LIMIT_7LAKH,
            rebate_87a_max=REBATE_87A_MAX_25K,
            marginal_relief_threshold=REBATE_87A_LIMIT_7LAKH,
            has_marginal_relief=True,
            old_regime_rebate_limit=REBATE_87A_OLD_REGIME_LIMIT,
            old_regime_rebate_max=REBATE_87A_OLD_REGIME_MAX,
            cess_rate=CESS_RATE,
            citations=[
                "Income Tax Act 1961 Section 115BAC (Finance Act 2023)",
                "Section 87A - Rebate up to ₹25,000 for taxable income up to ₹7,00,000",
                "Standard Deduction ₹50,000 under Section 16(ia)",
                "Section 288B - Rounding off of tax liability to nearest ₹10"
            ]
        )
    elif cleaned_fy == "2024-25":
        return TaxYearRules(
            financial_year="2024-25",
            assessment_year=ay,
            new_regime_slabs=FY_2024_25_NEW_SLABS,
            new_regime_std_deduction=STD_DEDUCTION_NEW_REGIME_ENHANCED,
            old_regime_std_deduction=STD_DEDUCTION_OLD_REGIME,
            rebate_87a_limit=REBATE_87A_LIMIT_7LAKH,
            rebate_87a_max=REBATE_87A_MAX_25K,
            marginal_relief_threshold=REBATE_87A_LIMIT_7LAKH,
            has_marginal_relief=True,
            old_regime_rebate_limit=REBATE_87A_OLD_REGIME_LIMIT,
            old_regime_rebate_max=REBATE_87A_OLD_REGIME_MAX,
            cess_rate=CESS_RATE,
            citations=[
                "Income Tax Act 1961 Section 115BAC(1A) (Finance (No. 2) Act 2024)",
                "Section 87A - Rebate up to ₹25,000 for taxable income up to ₹7,00,000 with marginal relief",
                "Enhanced Standard Deduction of ₹75,000 under Section 16(ia)",
                "Section 288B - Rounding off of tax liability to nearest ₹10"
            ]
        )
    elif cleaned_fy in ["2025-26", "2026-27"]:
        return TaxYearRules(
            financial_year=cleaned_fy,
            assessment_year=ay,
            new_regime_slabs=FY_2025_26_AND_2026_27_NEW_SLABS,
            new_regime_std_deduction=STD_DEDUCTION_NEW_REGIME_ENHANCED,
            old_regime_std_deduction=STD_DEDUCTION_OLD_REGIME,
            rebate_87a_limit=REBATE_87A_LIMIT_12LAKH,
            rebate_87a_max=REBATE_87A_MAX_60K,
            marginal_relief_threshold=REBATE_87A_LIMIT_12LAKH,
            has_marginal_relief=True,
            old_regime_rebate_limit=REBATE_87A_OLD_REGIME_LIMIT,
            old_regime_rebate_max=REBATE_87A_OLD_REGIME_MAX,
            cess_rate=CESS_RATE,
            citations=[
                f"Income Tax Act 1961 Section 115BAC - FY {cleaned_fy} (AY {ay})",
                "Section 87A - Rebate up to ₹60,000 for taxable income up to ₹12,00,000 with marginal relief",
                "Enhanced Standard Deduction of ₹75,000 under Section 16(ia)",
                "Section 288B - Rounding off of tax liability to nearest ₹10"
            ]
        )
    else:
        raise ValueError(f"Unsupported financial_year '{financial_year}'. Supported financial years are {SUPPORTED_FINANCIAL_YEARS}.")


def normalize_assessment_year(year_str: str) -> str:
    """[Deprecated] Validates and normalizes Assessment Year string."""
    cleaned = year_str.replace("AY", "").replace("ay", "").strip()
    if cleaned in SUPPORTED_ASSESSMENT_YEARS:
        return cleaned
    if cleaned in AY_TO_FY_MAP:
        return cleaned
    raise ValueError(f"Assessment Year '{year_str}' is unsupported. Supported AYs are {SUPPORTED_ASSESSMENT_YEARS}.")


class TaxRules:
    """Versioned statutory constants and rules for Indian Income Tax."""

    @staticmethod
    def get_standard_deduction(year_str: str, regime: str, is_salaried: bool) -> Decimal:
        if not is_salaried:
            return Decimal("0.00")
        fy = resolve_financial_year(
            financial_year=year_str if year_str in SUPPORTED_FINANCIAL_YEARS else None,
            assessment_year=year_str if year_str not in SUPPORTED_FINANCIAL_YEARS else None
        )
        rules = get_rules(fy)
        return rules.new_regime_std_deduction if regime.lower() == "new" else rules.old_regime_std_deduction

    @staticmethod
    def get_new_regime_slabs(year_str: str) -> List[Tuple[str, Decimal, Decimal, Decimal]]:
        fy = resolve_financial_year(
            financial_year=year_str if year_str in SUPPORTED_FINANCIAL_YEARS else None,
            assessment_year=year_str if year_str not in SUPPORTED_FINANCIAL_YEARS else None
        )
        return get_rules(fy).new_regime_slabs

    @staticmethod
    def get_old_regime_slabs(
        year_str: str,
        taxpayer_category: str,
        residence_status: str
    ) -> List[Tuple[str, Decimal, Decimal, Decimal]]:
        cat = taxpayer_category.lower()
        is_resident = residence_status.lower() != "non_resident"

        if is_resident and (cat in ["super_senior", "super_senior_citizen"]):
            return OLD_REGIME_SUPER_SENIOR_SLABS
        elif is_resident and (cat in ["senior_citizen", "senior"]):
            return OLD_REGIME_SENIOR_SLABS
        else:
            return OLD_REGIME_GENERAL_SLABS

    @staticmethod
    def get_capital_gains_rates(year_str: str) -> Dict[str, Any]:
        fy = resolve_financial_year(
            financial_year=year_str if year_str in SUPPORTED_FINANCIAL_YEARS else None,
            assessment_year=year_str if year_str not in SUPPORTED_FINANCIAL_YEARS else None
        )
        if fy in ["2024-25", "2025-26", "2026-27"]:
            return {
                "stcg_111a_rate": Decimal("20.0"),
                "ltcg_112a_rate": Decimal("12.5"),
                "ltcg_112a_exemption": Decimal("125000.00"),
                "ltcg_112_rate": Decimal("12.5"),
            }
        else:
            return {
                "stcg_111a_rate": Decimal("15.0"),
                "ltcg_112a_rate": Decimal("10.0"),
                "ltcg_112a_exemption": Decimal("100000.00"),
                "ltcg_112_rate": Decimal("20.0"),
            }
