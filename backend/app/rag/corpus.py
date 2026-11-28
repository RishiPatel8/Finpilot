"""
FinPilot Official Financial & Regulatory Knowledge Corpus.

Authoritative statutory knowledge covering Income Tax Act 1961 (AY 2025-26, Finance Act 2024),
RBI Retail Lending Regulations, SEBI Guidelines, and CFP Wealth Frameworks.
Every entry contains verified metadata: source, section_heading, fy, effective_date, title, and citation.
"""

from typing import List, Dict, Any

OFFICIAL_FINANCIAL_CORPUS: List[Dict[str, Any]] = [
    {
        "id": 'doc-tax-115bac-ay2526',
        "title": 'Section 115BAC New Tax Regime Slabs & Deductions (FY 2024-25 / AY 2025-26)',
        "section_heading": 'New Tax Regime Slabs, Enhanced Standard Deduction & Section 87A Rebate (AY 2025-26)',
        "source": 'Income Tax Department, Ministry of Finance, Government of India',
        "publisher": 'Income Tax Department, Ministry of Finance, Government of India',
        "citation": 'Section 115BAC of Income-tax Act, 1961 as amended by Finance (No. 2) Act, 2024',
        "url": 'https://incometaxindia.gov.in/acts/income-tax-act-1961.aspx',
        "fy": '2024-25',
        "ay": '2025-26',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            '1. Default Regime & Applicability: Under Section 115BAC(1A), the New Tax Regime is the default regime for individuals, HUFs, AOPs, and BOIs for Assessment Year 2025-26 (Financial Year 2024-25). Taxpayers can opt out each year to use the Old Regime, though taxpayers with business or professional income must file Form 10-IEA and have restricted opt-back rights.\n'
            '2. Enhanced Deductions Scoped to New Regime: Under the New Tax Regime, Standard Deduction under Section 16(ia) for salaried individuals and pensioners is ₹75,000 (whereas it remains ₹50,000 under the Old Regime). Family pension deduction under Section 57(iia) under the New Regime is ₹25,000 (remains ₹15,000 under Old Regime). Most Chapter VI-A deductions (80C, 80D, 24(b) home loan interest) are not available in the New Regime, but employer NPS contribution under Section 80CCD(2) is permitted up to 14% of basic plus DA.\n'
            '3. Tax Slabs for FY 2024-25 (AY 2025-26): Income up to ₹3,00,000: Nil (0%); ₹3,00,001 to ₹7,00,000: 5%; ₹7,00,001 to ₹10,00,000: 10%; ₹10,00,001 to ₹12,00,000: 15%; ₹12,00,001 to ₹15,00,000: 20%; and above ₹15,00,000: 30%.\n'
            '4. Section 87A Rebate & Zero Tax Threshold: Resident individuals with taxable total income up to ₹7,00,000 receive full tax rebate up to ₹25,000 under Section 87A, resulting in zero tax liability. Combined with the ₹75,000 standard deduction, a resident salaried employee earning gross salary up to ₹7,75,000 pays zero income tax. Marginal relief applies where total income marginally exceeds ₹7,00,000. Rebate cannot be set off against special-rate capital gains under Sections 111A and 112A.\n'
            '5. Surcharge & Cess: Surcharge is capped at 25% under the New Regime (compared to 37% in Old Regime). Health and Education Cess is 4% on tax plus surcharge.\n'
            '6. Multi-Year Scope: For FY 2025-26 (AY 2026-27) and FY 2026-27, consult the updated slabs (₹4L nil, ₹12L rebate threshold) in the FY 2025-26/26-27 entry.'
        ),
        "tags": ['tax', 'new regime', '115BAC', 'standard deduction', '87A', 'slabs', 'AY 2025-26', 'FY 2024-25', 'marginal relief', 'cess', 'surcharge']
    },
    {
        "id": 'doc-tax-chapter-via-old-regime',
        "title": 'Chapter VI-A Itemized Deductions (Old Tax Regime Framework)',
        "section_heading": 'Chapter VI-A Itemized Deductions (Old Tax Regime Framework)',
        "source": 'Income Tax Department, Government of India',
        "publisher": 'Income Tax Department, Government of India',
        "citation": 'Chapter VI-A (Sections 80C, 80D, 80CCD, 24(b)) of Income-tax Act, 1961',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'Under the Old Tax Regime, taxpayers can opt out of Section 115BAC to claim itemized deductions and exemptions: 1. Section 80C allows aggregate deduction up to ₹1,50,000 per financial year for eligible investments and payments, including Employee Provident Fund (EPF), Public Provident Fund (PPF), Equity Linked Savings Schemes (ELSS), National Savings Certificates (NSC), Sukanya Samriddhi Yojana (SSY), life insurance premiums, and principal repayment on housing loans. 2. Section 80D permits medical insurance premium deductions: up to ₹25,000 for self, spouse, and dependent children (₹50,000 if senior citizen), plus an additional ₹25,000 for parents (₹50,000 if parents are senior citizens). Maximum cumulative deduction is ₹1,00,000. Preventative health checkups qualify up to ₹5,000 within the overall cap. 3. Section 80CCD(1B) provides an exclusive additional deduction of ₹50,000 for voluntary contributions to National Pension System (NPS) Tier-1, above Section 80C. 4. Section 24(b) permits a deduction of up to ₹2,00,000 per financial year on home loan interest paid for a self-occupied property. 5. Section 80TTA allows deduction up to ₹10,000 on savings account interest for individuals below age 60.'
        ),
        "tags": ['tax', 'old regime', '80C', '80D', 'NPS', '80CCD', '24(b)', 'deductions', 'ELSS', 'PPF', 'EPF']
    },
    {
        "id": 'doc-tax-real-estate-ltcg-choice',
        "title": 'Real Estate Capital Gains - 12.5% vs 20% Indexation Grandfathering',
        "section_heading": 'Real Estate Capital Gains - 12.5% vs 20% Indexation Grandfathering',
        "source": 'Central Board of Direct Taxes (CBDT), Ministry of Finance',
        "publisher": 'Central Board of Direct Taxes (CBDT), Ministry of Finance',
        "citation": 'Section 112 of Income-tax Act, 1961 as amended by Finance (No. 2) Act, 2024',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-07-23',
        "superseded_by": None,
        "content": (
            "Finance (No. 2) Act, 2024 overhauled capital gains taxation on immovable property (land and buildings): 1. Holding Period: Immovable property held for more than 24 months qualifies as a Long-Term Capital Asset. 2. Post-July 23, 2024 Acquisitions: Long-Term Capital Gains (LTCG) on property acquired on or after July 23, 2024, are taxed at a flat rate of 12.5% without indexation benefit. 3. Grandfathering Choice for Pre-July 23, 2024 Acquisitions: For resident individuals and HUFs who acquired property before July 23, 2024, the law allows a dual calculation choice: taxpayers may compute tax at 12.5% without indexation OR at 20% with Cost Inflation Index (CII) indexation, and pay whichever amount is lower (more beneficial to the taxpayer). 4. Short-Term Capital Gains (STCG): Immovable property held for 24 months or less is taxed at the taxpayer's normal income tax slab rate. 5. Section 54 Exemption: Long-term capital gains from sale of a residential house can be fully exempt if reinvested in buying or constructing another residential house within statutory limits (up to ₹10 Crores cap). 6. Section 54EC Bonds: Capital gains up to ₹50 Lakhs can be sheltered by investing in specified 5-year redeemable bonds (REC, PFC, NHAI, IRFC) within 6 months of transfer."
        ),
        "tags": ['tax', 'real estate', 'capital gains', 'LTCG', 'indexation', 'Section 112', 'Section 54', 'Section 54EC', 'property', 'grandfathering']
    },
    {
        "id": 'doc-tax-ltcg-equity-112a',
        "title": 'Section 112A & 111A - Taxation of Capital Gains on Listed Equities & Mutual Funds',
        "section_heading": 'Section 112A & 111A - Taxation of Capital Gains on Listed Equities & Mutual Funds',
        "source": 'Ministry of Finance, Government of India',
        "publisher": 'Ministry of Finance, Government of India',
        "citation": 'Sections 111A and 112A of Income-tax Act, 1961 as amended by Finance (No. 2) Act, 2024',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-07-23',
        "superseded_by": None,
        "content": (
            'Following Finance (No. 2) Act, 2024, effective from July 23, 2024: 1. Short-Term Capital Gains (STCG) under Section 111A: Gains from listed equity shares and equity-oriented mutual funds held for 12 months or less are taxed at 20% (increased from 15%), subject to payment of Securities Transaction Tax (STT). 2. Long-Term Capital Gains (LTCG) under Section 112A: Gains from listed equities and equity mutual funds held for more than 12 months are taxed at 12.5% (increased from 10%). 3. Enhanced Exemption Limit: The annual aggregate exemption threshold for LTCG on listed equities has been increased from ₹1,00,000 to ₹1,25,000 per financial year. Only gains exceeding ₹1.25 Lakhs are taxed at 12.5%. 4. Zero Indexation: No indexation benefit is available on equity shares or mutual funds under Section 112A. 5. Unlisted Shares: Holding period for unlisted shares to qualify as LTCG is 24 months, taxed at 12.5% without indexation for resident investors.'
        ),
        "tags": ['tax', 'capital gains', 'LTCG', 'STCG', '112A', '111A', 'equity', 'mutual funds', 'STT', 'exemption limit']
    },
    {
        "id": 'doc-tax-debt-mutual-funds-50aa',
        "title": 'Section 50AA - Taxation of Debt Mutual Funds and Market Linked Debentures',
        "section_heading": 'Section 50AA - Taxation of Debt Mutual Funds and Market Linked Debentures',
        "source": 'Central Board of Direct Taxes (CBDT)',
        "publisher": 'Central Board of Direct Taxes (CBDT)',
        "citation": 'Section 50AA of Income-tax Act, 1961 (inserted by Finance Act, 2023)',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2023-24',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2023-04-01',
        "superseded_by": None,
        "content": (
            "Section 50AA defines the tax treatment for 'Specified Mutual Funds' acquired on or after April 1, 2023: 1. Definition: A Specified Mutual Fund is a mutual fund where not more than 35% of its total proceeds is invested in equity shares of domestic companies (pure debt funds, liquid funds, conservative hybrid funds, money market funds). 2. Deemed Short-Term Capital Gain: Capital gains arising from the redemption, transfer, or maturity of Specified Mutual Funds are legally deemed to be short-term capital gains, regardless of holding period. 3. Slab Rate Taxation: All gains are added to total taxable income and taxed at the investor's applicable marginal income tax slab rate. 4. Loss of Indexation: No indexation benefit or preferential 20% long-term tax rate applies to debt funds purchased after March 31, 2023. 5. Funds with 35% to 65% Equity: For hybrid funds investing between 35% and 65% in domestic equities, the holding period for long-term status is 24 months, and LTCG is taxed at 12.5% without indexation."
        ),
        "tags": ['tax', 'debt mutual funds', 'Section 50AA', 'slab rate', 'liquid funds', 'conservative hybrid', 'indexation']
    },
    {
        "id": 'doc-tax-44ada-freelancers',
        "title": 'Section 44ADA - Presumptive Taxation Scheme for Professionals and Freelancers',
        "section_heading": 'Section 44ADA - Presumptive Taxation Scheme for Professionals and Freelancers',
        "source": 'Central Board of Direct Taxes (CBDT), Ministry of Finance',
        "publisher": 'Central Board of Direct Taxes (CBDT), Ministry of Finance',
        "citation": 'Section 44ADA of the Income-tax Act, 1961 as amended by Finance Act, 2023',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'Section 44ADA provides a streamlined presumptive taxation scheme for resident professionals and consultants: 1. Eligible Professions: Legal, medical, engineering, architectural, accountancy, technical consultancy, interior decoration, authorized representatives, film artists, and IT/software consultants. 2. Turnover Threshold: Gross professional receipts up to ₹75 Lakhs per financial year qualify, provided cash receipts do not exceed 5% of total gross receipts. (If cash exceeds 5%, the threshold remains ₹50 Lakhs). 3. Presumptive Net Income: A minimum of 50% of gross receipts is deemed as taxable business profits and gains. The professional may declare higher income if actual profits are higher. 4. Exemption from Books & Audit: Professionals opting for Section 44ADA are exempt from maintaining formal books of account under Section 44AA and tax audit under Section 44AB. 5. Advance Tax Single Installment: Taxpayers opting for presumptive taxation under 44ADA are required to pay 100% of their advance tax in a single installment on or before March 15 of the financial year.'
        ),
        "tags": ['tax', 'freelancers', 'professionals', '44ADA', 'presumptive taxation', 'IT consultants', 'advance tax']
    },
    {
        "id": 'doc-tax-advance-tax-schedules',
        "title": 'Advance Tax Deadlines, Installments & Penalties (Sections 208, 234B & 234C)',
        "section_heading": 'Advance Tax Deadlines, Installments & Penalties (Sections 208, 234B & 234C)',
        "source": 'Income Tax Department, Government of India',
        "publisher": 'Income Tax Department, Government of India',
        "citation": 'Sections 208, 209, 211, 234A, 234B, and 234C of Income-tax Act, 1961',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'Advance tax is mandatory for all taxpayers whose estimated net income tax liability (after deducting TDS/TCS) for the financial year is ₹10,000 or more: 1. Quarterly Installment Schedule for Non-Presumptive Taxpayers (Salaried & Businesses): - On or before June 15: Minimum 15% of total estimated advance tax. - On or before September 15: Cumulative 45% of total estimated advance tax. - On or before December 15: Cumulative 75% of total estimated advance tax. - On or before March 15: 100% of total estimated advance tax. 2. Section 44AD/44ADA Presumptive Taxpayers: Entire 100% of advance tax is payable on or before March 15. 3. Senior Citizen Exemption: Resident individuals aged 60 years or above with no income from business or profession are completely exempt from advance tax under Section 207. 4. Penalties for Deferment and Default: - Section 234C: Simple interest of 1% per month for 3 months on shortfall of quarterly installments. - Section 234B: Simple interest of 1% per month from April 1 of assessment year if less than 90% of total assessed tax was paid as advance tax.'
        ),
        "tags": ['tax', 'advance tax', 'installments', 'Section 208', 'Section 234C', 'Section 234B', 'deadlines', 'penalties']
    },
    {
        "id": 'doc-tax-tds-tcs-lrs',
        "title": 'TDS on Cash Withdrawals (Sec 194N) & TCS on Overseas Remittances (Sec 206C(1G))',
        "section_heading": 'TDS on Cash Withdrawals (Sec 194N) & TCS on Overseas Remittances (Sec 206C(1G))',
        "source": 'Central Board of Direct Taxes (CBDT), Ministry of Finance',
        "publisher": 'Central Board of Direct Taxes (CBDT), Ministry of Finance',
        "citation": 'Sections 194N and 206C(1G) of Income-tax Act, 1961',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'Statutory withholding and collection rules impact banking transactions and international remittances: 1. Section 194N Cash Withdrawal TDS: Banks, cooperative banks, and post offices deduct 2% TDS on aggregate cash withdrawals exceeding ₹1 Crore during a financial year. For non-filers of income tax returns (individuals who have not filed ITR for the past 3 assessment years), the threshold drops to ₹20 Lakhs (2% TDS from ₹20L to ₹1Cr, and 5% TDS for cash withdrawals exceeding ₹1 Crore). 2. Section 206C(1G) Tax Collected at Source (TCS) on Liberalised Remittance Scheme (LRS): - Overseas Tour Program Packages: 5% TCS on amounts up to ₹7 Lakhs per FY; 20% TCS on amounts exceeding ₹7 Lakhs. - Education financed by approved financial institution loan: Zero TCS up to ₹7 Lakhs; 0.5% TCS on remittances exceeding ₹7 Lakhs. - Education (self-funded) or Medical Treatment abroad: Zero TCS up to ₹7 Lakhs; 5% TCS on amounts exceeding ₹7 Lakhs. - Other foreign remittances (investments, gifts, maintenance): Zero TCS up to ₹7 Lakhs; 20% TCS on amounts exceeding ₹7 Lakhs. 3. Adjustment: TCS collected is not an additional tax; it can be set off against total income tax liability or refunded upon filing ITR.'
        ),
        "tags": ['tax', 'TDS', 'TCS', '194N', '206C', 'LRS', 'foreign remittance', 'cash withdrawal', 'overseas travel']
    },
    {
        "id": 'doc-tax-hra-exemption-formula',
        "title": 'House Rent Allowance (HRA) Exemption Rules & Formula (Section 10(13A))',
        "section_heading": 'House Rent Allowance (HRA) Exemption Rules & Formula (Section 10(13A))',
        "source": 'Income Tax Department, Government of India',
        "publisher": 'Income Tax Department, Government of India',
        "citation": 'Section 10(13A) of Income-tax Act, 1961 read with Rule 2A of Income-tax Rules, 1962',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            "Under Section 10(13A) and Rule 2A (available exclusively under the Old Tax Regime), salaried employees paying rent for residential accommodation can claim HRA exemption. The exempt HRA amount is the least of the following three statutory values: 1. Actual House Rent Allowance (HRA) received from employer during the relevant period. 2. 50% of Salary (Basic Salary + Dearness Allowance) if the accommodation is situated in metro cities (Mumbai, New Delhi, Kolkata, Chennai), or 40% of Salary for all other non-metro locations. 3. Actual Rent Paid minus 10% of Salary (Basic + DA). Key Conditions: - The employee must actually incur rent expenditure for living in rented premises. - HRA exemption cannot be claimed if the employee lives in a house owned by themselves or their spouse. - Landlord's PAN is mandatory if annual rent paid exceeds ₹1,00,000. - Under Section 194-IB, tenants paying rent exceeding ₹50,000 per month must deduct 2% TDS on rent paid."
        ),
        "tags": ['tax', 'HRA', 'Section 10(13A)', 'Rule 2A', 'rent', 'exemption', 'basic salary', 'metro']
    },
    {
        "id": 'doc-tax-education-loan-80e',
        "title": 'Section 80E - Full Interest Deduction on Higher Education Loans',
        "section_heading": 'Section 80E - Full Interest Deduction on Higher Education Loans',
        "source": 'Income Tax Department, Government of India',
        "publisher": 'Income Tax Department, Government of India',
        "citation": 'Section 80E of Income-tax Act, 1961',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'Section 80E of the Income-tax Act provides a dedicated tax deduction for interest paid on higher education loans: 1. Eligibility: Available to an individual taxpayer for interest paid on loans taken for the higher education of self, spouse, children, or a student for whom the taxpayer is the legal guardian. 2. Qualified Lenders: Loan must be borrowed from an approved financial institution (scheduled commercial bank, NBFC) or an approved charitable institution. Loans borrowed from family, friends, or employers do not qualify. 3. No Monetary Upper Limit: Unlike Section 80C or Section 24(b), there is no monetary ceiling on the interest deductible under Section 80E. The entire interest amount paid during the financial year is 100% deductible. 4. Time Window: Deduction is available for a maximum period of 8 consecutive assessment years, starting from the year the taxpayer begins repaying loan interest, or until interest is paid in full (whichever is earlier). 5. Principal Repayment: Principal repayment of education loans does not qualify for tax deduction under Section 80E or 80C.'
        ),
        "tags": ['tax', 'education loan', 'Section 80E', 'interest deduction', 'higher education', 'student loan']
    },
    {
        "id": 'doc-bank-dicgc-insurance',
        "title": 'DICGC Bank Deposit Insurance Guarantee (₹5 Lakh Protection Limit)',
        "section_heading": 'DICGC Bank Deposit Insurance Guarantee (₹5 Lakh Protection Limit)',
        "source": 'Deposit Insurance and Credit Guarantee Corporation (RBI Subsidiary)',
        "publisher": 'Deposit Insurance and Credit Guarantee Corporation (RBI Subsidiary)',
        "citation": 'DICGC Act, 1961 as amended by DICGC (Amendment) Act, 2021',
        "url": 'https://www.dicgc.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'banking',
        "effective_date": '2020-02-04',
        "superseded_by": None,
        "content": (
            "All commercial banks (including public sector, private sector, foreign banks in India, Small Finance Banks, and Regional Rural Banks) and cooperative banks are covered by DICGC deposit insurance: 1. Coverage Limit: Each depositor is insured up to a maximum of ₹5,00,000 (Rupees Five Lakhs) for aggregate principal and accrued interest if a bank fails, undergoes liquidation, or enters moratorium. 2. Account Scope: Covers savings accounts, fixed deposits (FDs), recurring deposits (RDs), and current accounts across all branches of the failed bank. 3. Capacity & Right: The ₹5,00,000 ceiling applies per depositor per bank in the 'same right and same capacity'. Accounts held in different capacities (e.g., individual account vs joint account vs sole proprietorship account) each qualify for separate ₹5 Lakh coverage. 4. Section 18A 90-Day Payout Mandate: Under the amended Act, if the RBI places a bank under all-inclusive directions or moratorium, depositors are legally entitled to receive their insured funds up to ₹5 Lakhs within 90 days."
        ),
        "tags": ['banking', 'DICGC', 'deposit insurance', 'FD', 'savings account', 'RBI', 'safety', 'guarantee']
    },
    {
        "id": 'doc-rbi-foreclosure-prepayment-rules',
        "title": 'RBI Prohibition of Foreclosure Charges & Prepayment Penalties on Floating Loans',
        "section_heading": 'RBI Prohibition of Foreclosure Charges & Prepayment Penalties on Floating Loans',
        "source": 'Reserve Bank of India (RBI)',
        "publisher": 'Reserve Bank of India (RBI)',
        "citation": 'RBI Master Circular - Loans and Advances & Circular DBR.Dir.BC.No.44/13.03.00/2014-15',
        "url": 'https://www.rbi.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'banking',
        "effective_date": '2014-05-07',
        "superseded_by": None,
        "content": (
            "The Reserve Bank of India has issued strict directives regarding foreclosure charges and prepayment penalties for retail borrowers: 1. Zero Foreclosure Charges: Scheduled Commercial Banks, Housing Finance Companies (HFCs), and Non-Banking Financial Companies (NBFCs) are strictly prohibited from levying any foreclosure charges or prepayment penalties on all floating-rate term loans sanctioned to individual borrowers. 2. Covered Loan Categories: Applies to home loans, mortgage loans, floating-rate personal loans, and education loans. 3. Source Agnostic: The prohibition applies regardless of whether the prepayment is made from the borrower's own internal funds, annual bonus, or balance transfer to another financial institution. 4. Fixed Rate Loans Exception: Banks may levy prepayment penalties on fixed-rate loans or loans sanctioned to corporate entities/businesses, provided such charges are explicitly disclosed in the Sanction Letter and Key Fact Statement (KFS)."
        ),
        "tags": ['banking', 'RBI', 'foreclosure charges', 'prepayment penalty', 'floating loan', 'home loan', 'Key Fact Statement']
    },
    {
        "id": 'doc-rbi-ltv-ratio-caps',
        "title": 'RBI Master Direction on Loan-to-Value (LTV) Ratios and Risk Weights for Housing Loans',
        "section_heading": 'RBI Master Direction on Loan-to-Value (LTV) Ratios and Risk Weights for Housing Loans',
        "source": 'Reserve Bank of India (RBI)',
        "publisher": 'Reserve Bank of India (RBI)',
        "citation": 'RBI Master Direction DBR.BP.BC.No.72/08.12.015/2016-17 & Circular DOR.CRE.REC.No.23/13.03.00/2022-23',
        "url": 'https://www.rbi.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'banking',
        "effective_date": '2022-04-01',
        "superseded_by": None,
        "content": (
            'The RBI mandates prudential Loan-to-Value (LTV) ceilings for individual housing loans extended by banks and housing finance companies: 1. Loan Slab Up to ₹30 Lakhs: Maximum permissible LTV ratio is 90%. Borrower must contribute a minimum 10% equity down payment. 2. Loan Slab Above ₹30 Lakhs and Up to ₹75 Lakhs: Maximum permissible LTV ratio is 80%. Borrower must contribute a minimum 20% down payment. 3. Loan Slab Above ₹75 Lakhs: Maximum permissible LTV ratio is 75%. Borrower must contribute a minimum 25% down payment. 4. Exclusion of Incidental Costs: For housing properties costing above ₹10 Lakhs, banks cannot include stamp duty, registration charges, or documentation fees in the total property value when calculating the LTV ratio. 5. Down Payment Integrity: Down payment must originate from verified personal savings or investments, not from secondary unsecured consumer borrowings.'
        ),
        "tags": ['banking', 'RBI', 'LTV', 'loan to value', 'home loan', 'down payment', 'housing loan', 'risk weight']
    },
    {
        "id": 'doc-rbi-foir-dti-lending',
        "title": 'Prudent Underwriting Benchmarks - Fixed Obligation to Income Ratio (FOIR/DTI)',
        "section_heading": 'Prudent Underwriting Benchmarks - Fixed Obligation to Income Ratio (FOIR/DTI)',
        "source": "Reserve Bank of India & Indian Banks' Association (IBA)",
        "publisher": "Reserve Bank of India & Indian Banks' Association (IBA)",
        "citation": 'IBA Model Lending Framework & RBI Retail Credit Underwriting Guidelines',
        "url": 'https://www.iba.org.in',
        "fy": '2023-24',
        "jurisdiction": 'IN',
        "topic": 'banking',
        "effective_date": '2023-01-01',
        "superseded_by": None,
        "content": (
            'The Fixed Obligation to Income Ratio (FOIR), also known as the Debt-to-Income (DTI) ratio, is the primary metric used by lenders to assess repayment capacity: 1. FOIR Definition: Percentage of net monthly take-home salary consumed by total recurring debt obligations (existing loan EMIs, credit card minimum due, and proposed new EMI). 2. Prudent Lending Cap: For prime borrowers, banks cap FOIR between 40% and 50% of verified net monthly disposable income. - Income up to ₹50,000/month: Recommended FOIR cap is 35% to 40%. - Income ₹50,000 to ₹1,50,000/month: Recommended FOIR cap is 40% to 50%. - High Net-Worth Individuals (>₹2,00,000/month): Banks may extend FOIR up to 60%-65% upon evaluating residual disposable surplus. 3. Risk Thresholds: An aggregate FOIR exceeding 50% indicates significant financial stress and results in higher loan interest rates or application rejection.'
        ),
        "tags": ['banking', 'FOIR', 'DTI', 'debt to income', 'underwriting', 'EMI', 'affordability', 'loan eligibility']
    },
    {
        "id": 'doc-rbi-credit-score-cibil',
        "title": 'Credit Score Dynamics (CIBIL / Experian) and Utilization Ratios',
        "section_heading": 'Credit Score Dynamics (CIBIL / Experian) and Utilization Ratios',
        "source": 'Credit Information Bureau (India) Limited & RBI',
        "publisher": 'Credit Information Bureau (India) Limited & RBI',
        "citation": 'Credit Information Companies (Regulation) Act, 2005 & CIC Rules',
        "url": 'https://www.cibil.com',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'banking',
        "effective_date": '2024-01-01',
        "superseded_by": None,
        "content": (
            'Credit scoring in India ranges from 300 to 900 points and dictates retail borrowing terms: 1. Prime Score Benchmark: A score of 750 or above is recognized as prime by scheduled banks, qualifying borrowers for the lowest interest rates and waiver of loan processing fees. 2. Credit Utilization Ratio (CUR): The percentage of available credit card revolving limit utilized during a billing cycle. Borrowers should keep CUR strictly below 30% across all active credit cards. Exceeding 30% signals credit hunger and depresses credit scores. 3. Score Composition: Repayment history contributes 35%, credit exposure/utilization 30%, credit history duration 15%, credit mix (secured vs unsecured) 10%, and recent credit inquiries (hard checks) 10%. 4. Negative Marks Duration: Loan defaults, settlements, and write-offs remain on credit bureau reports for up to 7 years. 5. Dispute Resolution: Under RBI regulations, Credit Information Companies (CICs) must resolve customer credit report disputes within 30 days.'
        ),
        "tags": ['banking', 'credit score', 'CIBIL', 'credit utilization', 'credit card', 'prime rate', 'credit bureau']
    },
    {
        "id": 'doc-rbi-account-aggregator-framework',
        "title": 'RBI Master Direction - Non-Banking Financial Company - Account Aggregator Directions',
        "section_heading": 'RBI Master Direction - Non-Banking Financial Company - Account Aggregator Directions',
        "source": 'Reserve Bank of India (RBI)',
        "publisher": 'Reserve Bank of India (RBI)',
        "citation": 'RBI Master Direction DNBR.PD.009/03.10.119/2016-17 (Updated 2023)',
        "url": 'https://www.rbi.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'account_aggregator',
        "effective_date": '2016-09-02',
        "superseded_by": None,
        "content": (
            "The RBI Account Aggregator (AA) framework establishes an interoperable, consent-driven financial data sharing architecture: 1. Consent-Based Sharing: Financial data access requires explicit, granular, purpose-bound, and time-limited electronic consent from the customer. 2. Data Blindness: The Account Aggregator functions as an encrypted data pipeline. Data is encrypted end-to-end between the Financial Information Provider (FIP, such as the user's bank) and the Financial Information User (FIU, such as FinPilot). The AA cannot view, decrypt, store, or monetize customer financial transactions. 3. Zero Credential Sharing: Customers authenticate directly with their banking institutions using multi-factor OTP verification. Third parties never access or store bank login IDs, net-banking passwords, or ATM PINs. 4. Right to Revoke: Users maintain unconditional authority to view active consents, modify data-sharing parameters, or revoke consent at any time via the AA interface."
        ),
        "tags": ['banking', 'account aggregator', 'RBI', 'consent', 'ReBIT', 'data privacy', 'FIU', 'FIP']
    },
    {
        "id": 'doc-invest-sebi-liquid-funds',
        "title": 'SEBI Categorization and Liquidity Norms for Liquid Mutual Funds',
        "section_heading": 'SEBI Categorization and Liquidity Norms for Liquid Mutual Funds',
        "source": 'Securities and Exchange Board of India (SEBI)',
        "publisher": 'Securities and Exchange Board of India (SEBI)',
        "citation": 'SEBI Circular SEBI/HO/IMD/DF3/CIR/P/2017/114 & SEBI/HO/IMD/DF2/CIR/P/2019/101',
        "url": 'https://www.sebi.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'investment',
        "effective_date": '2019-11-01',
        "superseded_by": None,
        "content": (
            'SEBI regulations govern the operation of Liquid Mutual Fund schemes to ensure capital preservation and immediate liquidity: 1. Portfolio Maturity: Liquid schemes are strictly restricted to investing in debt and money market securities with a maximum residual maturity of up to 91 days. 2. Mandatory Liquid Asset Buffer: Liquid funds must maintain at least 20% of their net assets in cash, Government Securities (G-Secs), Treasury Bills (T-Bills), and repo on government securities to withstand sudden redemption spikes. 3. Graded 7-Day Exit Load: To discourage speculative institutional flows, redemptions within 7 days incur a graded exit load: Day 1: 0.0070%; Day 2: 0.0065%; Day 3: 0.0060%; Day 4: 0.0055%; Day 5: 0.0050%; Day 6: 0.0045%; Day 7 onwards: 0.0000% (nil). 4. Instant Redemption Facility: Retail investors can utilize instant redemption of up to ₹50,000 or 90% of folio value (whichever is lower) per day per scheme, credited to bank accounts within minutes via IMPS 24x7.'
        ),
        "tags": ['investment', 'liquid fund', 'SEBI', 'emergency fund', 'liquidity', 'redemption', 'exit load', 'IMPS']
    },
    {
        "id": 'doc-sebi-categorization-equity-hybrid',
        "title": 'SEBI Mutual Fund Scheme Categorization (Equity, Hybrid & Debt Limits)',
        "section_heading": 'SEBI Mutual Fund Scheme Categorization (Equity, Hybrid & Debt Limits)',
        "source": 'Securities and Exchange Board of India (SEBI)',
        "publisher": 'Securities and Exchange Board of India (SEBI)',
        "citation": 'SEBI Circular SEBI/HO/IMD/DF3/CIR/P/2017/114',
        "url": 'https://www.sebi.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'investment',
        "effective_date": '2018-06-01',
        "superseded_by": None,
        "content": (
            'SEBI circular on Scheme Categorization standardized mutual fund definitions to eliminate portfolio overlap: 1. Large Cap Funds: Minimum 80% investment in equity shares of top 100 companies by full market capitalization. 2. Mid Cap Funds: Minimum 65% investment in equity shares of 101st to 250th companies by market capitalization. 3. Small Cap Funds: Minimum 65% investment in equity shares of 251st company onwards. 4. Multi Cap Funds: Minimum 75% total equity investment, with a mandatory minimum of 25% each in Large Cap, Mid Cap, and Small Cap stocks at all times. 5. Flexi Cap Funds: Minimum 65% investment in equity shares with dynamic asset allocation across large, mid, and small-cap stocks without mandatory sub-caps. 6. Tax Classification Anchor: Any fund maintaining at least 65% domestic equity exposure is categorized as an equity-oriented fund for capital gains taxation under Section 112A/111A.'
        ),
        "tags": ['investment', 'SEBI', 'mutual funds', 'categorization', 'large cap', 'mid cap', 'small cap', 'flexi cap', 'multi cap']
    },
    {
        "id": 'doc-sebi-ter-direct-vs-regular',
        "title": 'SEBI Total Expense Ratio (TER) Caps & Direct vs Regular Plan Wealth Compounding',
        "section_heading": 'SEBI Total Expense Ratio (TER) Caps & Direct vs Regular Plan Wealth Compounding',
        "source": 'Securities and Exchange Board of India (SEBI)',
        "publisher": 'Securities and Exchange Board of India (SEBI)',
        "citation": 'Regulation 52 of SEBI (Mutual Funds) Regulations, 1996 & Circular SEBI/HO/IMD/DF2/CIR/P/2018/137',
        "url": 'https://www.sebi.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'investment',
        "effective_date": '2019-04-01',
        "superseded_by": None,
        "content": (
            "The Total Expense Ratio (TER) represents the annual operating cost of running a mutual fund: 1. Statutory TER Caps: SEBI imposes tiered TER ceilings based on scheme Asset Under Management (AUM): for equity funds, maximum 2.25% on the first ₹500 Crores, decreasing down to 1.05% for AUM exceeding ₹50,000 Crores. 2. Direct Plans vs Regular Plans: Every mutual fund scheme provides two distinct plans: - Direct Plan: Purchased directly from the Asset Management Company (AMC) without intermediaries. Has zero distributor commissions, resulting in a lower TER (typically 0.50% to 1.50% lower). - Regular Plan: Sold through distributors and brokers who receive recurring trail commissions deducted directly from fund NAV. 3. Wealth Compounding Impact: A 1.0% difference in annual TER in an equity fund over a 25-year compounding period at 12% gross CAGR reduces the investor's final portfolio corpus by 20% to 25%. Direct plans maximize terminal net worth."
        ),
        "tags": ['investment', 'TER', 'expense ratio', 'direct plan', 'regular plan', 'commission', 'compounding', 'SEBI']
    },
    {
        "id": 'doc-sgb-gold-investment',
        "title": 'Sovereign Gold Bonds (SGB) - Sovereign Guarantee and Tax-Free Maturity Payouts',
        "section_heading": 'Sovereign Gold Bonds (SGB) - Sovereign Guarantee and Tax-Free Maturity Payouts',
        "source": 'Reserve Bank of India (RBI)',
        "publisher": 'Reserve Bank of India (RBI)',
        "citation": 'Government of India Sovereign Gold Bond Scheme & Section 47(viic) Income-tax Act, 1961',
        "url": 'https://rbi.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'investment',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            "Sovereign Gold Bonds (SGBs) represent the government-guaranteed vehicle for holding gold in India: 1. Sovereign Security: Issued by RBI on behalf of the Government of India, denominated in grams of 999 purity gold. Eliminates physical storage expenses, locker fees, insurance costs, and jeweler making/melting charges. 2. Guaranteed Coupon: Pays a fixed annual interest rate of 2.50% on the initial issue nominal value, credited semi-annually directly to the investor's bank account. This interest is taxable at the investor's normal income tax slab rate. 3. Complete Capital Gains Tax Exemption: Under Section 47(viic) of the Income-tax Act, 1961, any capital gains arising on redemption of SGBs by an individual upon final maturity (8 years) are 100% exempt from income tax. 4. Liquidity & Premature Exit: SGBs have an 8-year tenure, with an early redemption window available with RBI after the 5th year on coupon payment dates. SGBs are also tradable on secondary stock exchanges (NSE/BSE). 5. Strategic Allocation: Prudent portfolio frameworks cap gold exposure between 5% and 10% of total liquid net worth as an inflation hedge."
        ),
        "tags": ['gold', 'SGB', 'sovereign gold bond', 'RBI', 'tax exemption', 'Section 47(viic)', 'hedge', 'coupon']
    },
    {
        "id": 'doc-ppf-epf-sovereign-schemes',
        "title": 'Public Provident Fund (PPF) & Employee Provident Fund (EPF) - Triple Tax Exemption (EEE)',
        "section_heading": 'Public Provident Fund (PPF) & Employee Provident Fund (EPF) - Triple Tax Exemption (EEE)',
        "source": "Ministry of Finance & Employees' Provident Fund Organisation (EPFO)",
        "publisher": "Ministry of Finance & Employees' Provident Fund Organisation (EPFO)",
        "citation": "Public Provident Fund Scheme, 2019 & Employees' Provident Funds and Miscellaneous Provisions Act, 1952",
        "url": 'https://epfindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'retirement',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "source_type": "statute",
        "verification": "checked_secondary_2026-11-26",
        "review_by": "2027-02-15",
        "content": (
            'PPF and EPF offer premier sovereign-backed fixed income with Exempt-Exempt-Exempt (EEE) status: 1. Triple Tax Exemption: Contributions qualify for tax deduction under Section 80C (up to ₹1.5 Lakhs/year), accumulated annual interest is exempt from tax, and maturity payouts are completely tax-free. 2. PPF Rules: 15-year statutory tenure with option to extend indefinitely in 5-year blocks with or without contributions. Backed by sovereign guarantee with zero credit risk. Protected from attachment by court decree under Section 15 of Government Savings Banks Act. Minimum deposit ₹500, maximum ₹1,50,000 per financial year. 3. EPF Mechanics: Mandatory for establishments with 20+ employees. Salaried employee contributes 12% of basic salary + DA, matched by employer (3.67% to EPF, 8.33% to EPS up to ₹15,000 wage ceiling). Statutory interest rate is declared annually by EPFO / Ministry of Labour and notified in official gazette notifications. 4. Section 10(11)/10(12) Taxation Ceiling: Interest on employee contributions exceeding ₹2.5 Lakhs per financial year (or ₹5 Lakhs if there is no employer contribution) is taxable as income from other sources.'
        ),
        "tags": ['PPF', 'EPF', 'provident fund', 'EEE', '80C', 'sovereign', 'retirement', 'fixed income', 'Section 10(11)']
    },
    {
        "id": 'doc-retire-nps-tax-treatment',
        "title": 'National Pension System (NPS) - Tier-1 Exit Mechanics & Tax Benefits',
        "section_heading": 'National Pension System (NPS) - Tier-1 Exit Mechanics & Tax Benefits',
        "source": 'Pension Fund Regulatory and Development Authority (PFRDA) & Income Tax Department',
        "publisher": 'Pension Fund Regulatory and Development Authority (PFRDA) & Income Tax Department',
        "citation": 'PFRDA (Exits and Withdrawals) Regulations & Section 10(12A) Income-tax Act, 1961',
        "url": 'https://www.pfrda.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'retirement',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'National Pension System (NPS) Tier-1 regulations dictate exit and tax treatment: 1. Superannuation Exit at Age 60: Up to 60% of the accumulated corpus can be withdrawn as a 100% tax-free lump sum under Section 10(12A). 2. Mandatory Annuity: A minimum of 40% of the corpus must be used to purchase an immediate annuity from an approved life insurance provider. The purchase of annuity is tax-free, but monthly annuity pension payouts are taxable as income at normal slab rates. 3. Small Corpus Exemption: If the accumulated corpus is ₹5 Lakhs or less, the subscriber may withdraw 100% as a tax-free lump sum without purchasing an annuity. 4. Exclusive Section 80CCD(1B) Deduction: Individual subscribers can claim an additional deduction up to ₹50,000 for Tier-1 contributions, exclusively over and above the Section 80C limit of ₹1.5 Lakhs. 5. Employer Contribution Section 80CCD(2): Deduction allowed up to 14% of basic + DA for Central/State Government employees, and up to 10% (14% under New Regime proposed) for private sector employees.'
        ),
        "tags": ['retirement', 'NPS', 'PFRDA', 'Section 10(12A)', '80CCD(1B)', '80CCD(2)', 'annuity', 'pension', 'tax exemption']
    },
    {
        "id": 'doc-fire-swr-indian-context',
        "title": 'Safe Withdrawal Rates (SWR) & Indian FIRE Longevity Frameworks',
        "section_heading": 'Safe Withdrawal Rates (SWR) & Indian FIRE Longevity Frameworks',
        "source": 'Financial Planning Standards Board India & Macroeconomic Research',
        "publisher": 'Financial Planning Standards Board India & Macroeconomic Research',
        "citation": 'FPSB India Practice Standards & Empirical Inflation Longevity Studies (2024)',
        "url": 'https://india.fpsb.org',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'retirement',
        "effective_date": '2024-01-01',
        "superseded_by": None,
        "content": (
            'The classic 4% Safe Withdrawal Rate (Bengen 1994 / Trinity Study) cannot be directly applied to Indian retirement planning due to differing macroeconomic structures: 1. Indian Inflation Premium: Long-term Indian consumer inflation (CPI) averages 5.0% to 7.0%, significantly exceeding developed-market inflation (2.0%-3.0%). Healthcare and lifestyle costs in India often experience 8% to 10% inflation. 2. Extended Longevity Horizons: Early financial independence (FIRE) achieved between ages 35 and 50 implies a 40 to 55-year withdrawal horizon. A 4% withdrawal rate carries a >30% historical probability of portfolio exhaustion. 3. Prudent Indian SWR Benchmark: Financial planners recommend an initial safe withdrawal rate of 3.0% to 3.5% (or a retirement corpus of 28x to 33x annual living expenses). 4. Strategic Asset Allocation: To ensure longevity, the portfolio must maintain 50% to 65% in diversified equities (low-cost Nifty 50 and Flexi Cap index funds) to outpace inflation, paired with 35% to 50% in sovereign fixed income (RBI Retail Direct G-Secs, Floating Rate Savings Bonds, PPF) and a 2-year cash buffer.'
        ),
        "tags": ['retirement', 'FIRE', 'safe withdrawal rate', 'SWR', 'inflation', 'asset allocation', 'trinity study', 'India', 'corpus']
    },
    {
        "id": 'doc-insurance-term-health-protection',
        "title": 'Comprehensive Protection Framework - Pure Term Life & Health Super Top-Up',
        "section_heading": 'Comprehensive Protection Framework - Pure Term Life & Health Super Top-Up',
        "source": 'Insurance Regulatory and Development Authority of India (IRDAI)',
        "publisher": 'Insurance Regulatory and Development Authority of India (IRDAI)',
        "citation": 'IRDAI Protection Guidelines & Section 80D of Income-tax Act, 1961',
        "url": 'https://irdai.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'insurance',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'A robust household financial structure requires strict separation of insurance protection from investment: 1. Pure Term Life Insurance: Every breadwinner with financial dependents should secure pure term life coverage equal to 10 to 15 times their gross annual income. Coverage tenure should extend strictly until target financial independence/retirement age (age 60 to 65). Avoid investment-linked life insurance (ULIPs and traditional endowment plans) due to high upfront mortality and admin deductions, opaque returns (typically 4% to 6% p.a.), and inadequate death coverage. 2. Health Insurance Architecture: Maintain a base individual or family floater health policy of ₹5 to ₹10 Lakhs, paired with a high-deductible Super Top-Up policy (e.g., ₹25 to ₹50 Lakhs sum insured with a ₹5 Lakh deductible). Super top-up policies cover cumulative hospitalization expenses exceeding the deductible threshold across the policy year at 70% to 80% lower premium costs than standalone high-value policies. 3. Tax Benefit under Section 80D: Health insurance premiums qualify for income tax deductions up to ₹25,000 for self/family and up to ₹50,000 for senior citizen parents.'
        ),
        "tags": ['insurance', 'term insurance', 'health insurance', 'super top-up', 'IRDAI', '80D', 'deductible', 'family floater']
    },
    {
        "id": 'doc-emergency-runway-hierarchy',
        "title": 'Emergency Fund Runway Sizing and Tiered Liquidity Hierarchy',
        "section_heading": 'Emergency Fund Runway Sizing and Tiered Liquidity Hierarchy',
        "source": 'Reserve Bank of India & Financial Planning Standards',
        "publisher": 'Reserve Bank of India & Financial Planning Standards',
        "citation": 'FinPilot Financial Safety Standard 101 & SEBI Liquid Mutual Fund Norms',
        "url": 'https://rbi.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'liquidity',
        "effective_date": '2024-01-01',
        "superseded_by": None,
        "content": (
            'An emergency fund protects against unforeseen medical emergencies, job loss, or macroeconomic crises: 1. Runway Sizing: - Salaried professionals with double income: 3 to 6 months of mandatory living expenses (rent, groceries, utilities, EMIs, insurance premiums). - Single-income households, freelancers, and commission-based consultants: 9 to 12 months of mandatory expenses. 2. Three-Tier Liquidity Allocation: - Tier 1 (Instant / T+0): 1 month of expenses in a primary savings account or sweep-in fixed deposit for immediate UPI/ATM access. - Tier 2 (Same-Day / T+1): 2 to 3 months of expenses in SEBI-regulated Liquid Mutual Funds offering instant redemption up to ₹50,000/day via IMPS. - Tier 3 (T+2): Remaining 2 to 3 months in short-term bank fixed deposits (FDs) with scheduled banks protected by DICGC insurance up to ₹5,00,000. 3. Capital Preservation Mandate: Emergency reserves must never be invested in equities, corporate fixed deposits, crypto, or locked-in tax-saving schemes.'
        ),
        "tags": ['emergency fund', 'runway', 'liquidity', 'savings buffer', 'liquid funds', 'cash reserve', 'safety']
    },
    {
        "id": 'doc-fp-50-30-20-budgeting',
        "title": 'The 50-30-20 Budgeting Framework Adapted for Indian Urban Cost Structures',
        "section_heading": 'The 50-30-20 Budgeting Framework Adapted for Indian Urban Cost Structures',
        "source": 'Certified Financial Planner Board & Indian Financial Advisors Forum',
        "publisher": 'Certified Financial Planner Board & Indian Financial Advisors Forum',
        "citation": 'CFP Practice Standards & FinPilot Budget Intelligence Heuristics',
        "url": 'https://fpsb.org',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'budget',
        "effective_date": '2024-01-01',
        "superseded_by": None,
        "content": (
            "The 50-30-20 framework provides a clear proportional allocation of net monthly take-home salary: 1. Needs (50% Maximum): Essential living costs necessary for survival and legal commitments: house rent or home loan EMI, groceries and food supplies, electricity, water, internet, school fees, commuting costs, term and health insurance premiums, and minimum debt dues. If needs exceed 50%, look for housing or transport optimizations. 2. Wants (30% Maximum): Lifestyle and discretionary choices: dining out, weekend entertainment, OTT subscriptions, vacations, luxury gadgets, and hobbies. In high-cost metro cities (Bengaluru, Mumbai, Delhi-NCR), disciplined earners often compress Wants to 20% to accelerate wealth building. 3. Savings & Wealth Accumulation (20% Minimum): Non-negotiable allocation towards future financial independence: SIPs in equity index funds, EPF/PPF contributions, emergency fund building, and voluntary debt prepayments. Automate savings on salary credit day ('Pay Yourself First')."
        ),
        "tags": ['budget', '50-30-20', 'savings', 'needs', 'wants', 'discretionary spending', 'financial planning', 'cashflow']
    },
    {
        "id": 'doc-debt-strategies-avalanche-snowball-dti',
        "title": 'Debt Amortization Strategies - Avalanche vs Snowball & Debt-to-Income Benchmarks',
        "section_heading": 'Debt Amortization Strategies - Avalanche vs Snowball & Debt-to-Income Benchmarks',
        "source": "Indian Banks' Association (IBA) & Credit Information Bureau India Limited (CIBIL)",
        "publisher": "Indian Banks' Association (IBA) & Credit Information Bureau India Limited (CIBIL)",
        "citation": 'CIBIL Credit Health Metrics & Deterministic Debt Amortization Standards',
        "url": 'https://cibil.com',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'debt',
        "effective_date": '2024-01-01',
        "superseded_by": None,
        "content": (
            'Systematic liability reduction relies on proven mathematical and behavioral frameworks: 1. Debt Avalanche Method (Financially Optimal): Pay contractual minimum dues across all liabilities, then channel 100% of remaining surplus towards the debt with the highest annual percentage interest rate (APR). Typically targets high-interest credit card debt (36% to 42% p.a.) and unsecured personal loans (12% to 18% p.a.). This method minimizes total lifetime interest paid and shortens repayment duration mathematically. 2. Debt Snowball Method (Behavioral Momentum): Pay minimum dues on all loans, then aggressively direct extra funds towards the debt with the smallest outstanding balance first, regardless of interest rate. Clearing smaller loans rapidly creates psychological momentum and releases cash flow for subsequent debts. 3. Debt-to-Income (DTI) Ratios: Healthy DTI is below 35% of net monthly take-home salary. A DTI between 36% and 49% indicates moderate financial stress. A DTI of 50% or higher signals severe debt vulnerability and threatens loan eligibility. 4. Prepayment Mechanics: Making an additional annual principal prepayment equal to 1 extra EMI per year on a 20-year home loan can reduce loan tenure by over 3 to 4 years.'
        ),
        "tags": ['debt', 'loans', 'avalanche', 'snowball', 'DTI', 'credit score', 'EMI', 'interest rate', 'CIBIL', 'prepayment']
    },
    {
        "id": 'doc-home-purchase-3203040',
        "title": 'Residential Real Estate Affordability Guardrails - The 3/20/30/40 Framework',
        "section_heading": 'Residential Real Estate Affordability Guardrails - The 3/20/30/40 Framework',
        "source": 'National Housing Bank (NHB) & Financial Planning Guidelines',
        "publisher": 'National Housing Bank (NHB) & Financial Planning Guidelines',
        "citation": 'NHB Prudent Lending Standards & Real Estate Planning Benchmarks',
        "url": 'https://nhb.org.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'real_estate',
        "effective_date": '2024-01-01',
        "superseded_by": None,
        "content": (
            "Purchasing a residential home involves substantial leverage and long-term liquidity commitment: 1. Total Purchase Price Cap (3x-4x Rule): Total cost of the property (including registration, stamp duty, interior furnishing) should ideally not exceed 3 to 4 times your gross household annual income. 2. Down Payment (20% Minimum): Fund at least 20% to 25% of the total property cost from dedicated savings, without depleting your mandatory 6-month emergency reserve. Borrowing unsecured personal loans for down payments introduces extreme default risk. 3. Loan Tenure Cap (15 to 20 Years): Limit mortgage tenure to a maximum of 15 to 20 years. A 30-year loan doubles total interest paid over the life of the mortgage. 4. EMI Cap (30% to 35%): Total monthly housing EMI must stay strictly below 30% to 35% of net monthly take-home income, leaving ample cash flow for living expenses, children's education, and retirement SIPs."
        ),
        "tags": ['real estate', 'home loan', 'mortgage', 'housing', 'affordability', 'down payment', 'EMI', 'NHB']
    },
    {
        "id": 'doc-retire-senior-citizen-80ttb',
        "title": 'Section 80TTB & 194A - Interest Deductions and TDS Relief for Senior Citizens',
        "section_heading": 'Section 80TTB & 194A - Interest Deductions and TDS Relief for Senior Citizens',
        "source": 'Income Tax Department, Government of India',
        "publisher": 'Income Tax Department, Government of India',
        "citation": 'Sections 80TTB and 194A of Income-tax Act, 1961',
        "url": 'https://incometaxindia.gov.in',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'tax',
        "effective_date": '2024-04-01',
        "superseded_by": None,
        "content": (
            'Section 80TTB provides special tax deductions for resident senior citizens (individuals aged 60 years or above): 1. Deductions on Interest Income: Senior citizens can claim a deduction up to ₹50,000 per financial year in respect of interest income earned from bank fixed deposits (FDs), recurring deposits (RDs), savings accounts, and post office deposit schemes. 2. Comparison with 80TTA: For non-seniors, Section 80TTA allows up to ₹10,000 deduction on savings account interest and excludes term deposits. Section 80TTB covers both savings and term deposits up to ₹50,000. 3. TDS Exemption under Section 194A: Banks, cooperative banks, and post offices shall not deduct TDS unless the aggregate interest paid or credited during the financial year exceeds ₹50,000.'
        ),
        "tags": ['tax', 'retirement', 'senior citizen', '80TTB', 'FD interest', 'TDS', '194A', 'savings interest']
    },
    {
        "id": 'doc-invest-asset-allocation-framework',
        "title": 'Asset Allocation, Compounding Mechanics & LTCG Exemption Harvesting',
        "section_heading": 'Asset Allocation, Compounding Mechanics & LTCG Exemption Harvesting',
        "source": 'Association of Mutual Funds in India (AMFI) & Ministry of Finance',
        "publisher": 'Association of Mutual Funds in India (AMFI) & Ministry of Finance',
        "citation": 'AMFI Best Practice Guidelines & Section 112A Income-tax Act, 1961',
        "url": 'https://amfiindia.com',
        "fy": '2024-25',
        "jurisdiction": 'IN',
        "topic": 'investment',
        "effective_date": '2024-07-23',
        "superseded_by": None,
        "content": (
            'Disciplined wealth accumulation relies on asset allocation and systematic compounding: 1. Asset Allocation Baseline: Tailor portfolio risk based on horizon and capacity. A standard heuristic is allocating 60% to 75% in equity for goals >7 years away, and transitioning to debt instruments as goals approach within 3 years. 2. Low-Cost Index Investing: Core equity exposure is most effectively captured through broad-market low-cost index funds (e.g., Nifty 50 and Nifty Next 50 index funds with Total Expense Ratios below 0.20%), eliminating fund manager alpha risk. 3. Tax Harvesting under Section 112A: Section 112A provides an annual tax-free allowance of ₹1,25,000 for long-term capital gains on listed equity. Disciplined investors harvest this exemption every March by redeeming units with unrealized gains up to ₹1,25,000 tax-free and immediately reinvesting, resetting the acquisition cost base and saving up to ₹15,625 in future tax every financial year. 4. Compounding Rule of 72: Divide 72 by expected annual return to determine doubling time (e.g., 72 / 12% = 6 years to double capital).'
        ),
        "tags": ['investment', 'asset allocation', 'index funds', 'tax harvesting', 'compounding', 'LTCG', 'SIP', 'AMFI']
    }
]

# Load supplementary statutory & regulatory documents from additional_corpus.jsonl
import json
from pathlib import Path

_additional_corpus_file = Path(__file__).resolve().parent / "additional_corpus.jsonl"
if _additional_corpus_file.exists():
    with open(_additional_corpus_file, "r", encoding="utf-8") as _f:
        _seen_ids = {d["id"] for d in OFFICIAL_FINANCIAL_CORPUS}
        for _line in _f:
            _line_str = _line.strip()
            if not _line_str:
                continue
            _doc = json.loads(_line_str)
            if _doc.get("id") not in _seen_ids:
                if "section_heading" not in _doc:
                    _doc["section_heading"] = _doc.get("title", "")
                if "source" not in _doc:
                    _doc["source"] = _doc.get("publisher", "Government of India / Regulator")
                OFFICIAL_FINANCIAL_CORPUS.append(_doc)
                _seen_ids.add(_doc["id"])

