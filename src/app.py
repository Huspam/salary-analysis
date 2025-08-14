import math
from typing import List, Tuple, Optional

import streamlit as st
import plotly.graph_objects as go
import pandas as pd

# ---------------------- CONFIG ----------------------
STANDARD_DEDUCTION = {
    "single": 14600,
    "mfj": 29200,
}

FEDERAL_BRACKETS = {
    "single": [
        (11600, 0.10),
        (47150, 0.12),
        (100525, 0.22),
        (191950, 0.24),
        (243725, 0.32),
        (609350, 0.35),
        (None, 0.37),
    ],
    "mfj": [
        (23200, 0.10),
        (94300, 0.12),
        (201050, 0.22),
        (383900, 0.24),
        (487450, 0.32),
        (731200, 0.35),
        (None, 0.37),
    ],
}

NO_INCOME_TAX_STATES = {"AK", "FL", "NV", "SD", "TX", "WA", "WY", "TN", "NH"}

STATE_TAX_TABLES = {
    # California
    "CA": [
        (10412, 0.01),
        (24684, 0.02),
        (38959, 0.04),
        (54081, 0.06),
        (68350, 0.08),
        (349137, 0.093),
        (418961, 0.1023),
        (698271, 0.1133),
        (1000000, 0.123),
        (None, 0.123),
    ],
    # New York
    "NY": [
        (8500, 0.04),
        (11700, 0.045),
        (13900, 0.0525),
        (80650, 0.0585),
        (215400, 0.0625),
        (1077550, 0.0685),
        (5000000, 0.0965),
        (25000000, 0.103),
        (None, 0.109),
    ],
}

CA_MENTAL_HEALTH_SURTAX_THRESHOLD = 1_000_000
CA_MENTAL_HEALTH_SURTAX_RATE = 0.01

SOC_SEC_RATE = 0.062
SOC_SEC_WAGE_BASE = 168_600
MEDICARE_RATE = 0.0145
ADDl_MEDICARE_RATE = 0.009
ADDl_MEDICARE_THRESHOLD = {
    "single": 200_000,
    "mfj": 250_000,
}

# ---------------------- TAX HELPERS ----------------------
def progressive_tax(taxable: float, brackets: List[Tuple[Optional[float], float]]) -> float:
    if taxable <= 0:
        return 0.0
    tax = 0.0
    lower = 0.0
    for upper, rate in brackets:
        if upper is None:
            tax += (taxable - lower) * rate
            break
        if taxable > upper:
            tax += (upper - lower) * rate
            lower = upper
        else:
            tax += (taxable - lower) * rate
            break
    return tax


def state_tax(state: str, taxable_income: float) -> float:
    st_code = (state or "").strip().upper()
    if st_code in NO_INCOME_TAX_STATES:
        return 0.0
    if st_code in STATE_TAX_TABLES:
        t = progressive_tax(taxable_income, STATE_TAX_TABLES[st_code])
        if st_code == "CA" and taxable_income > CA_MENTAL_HEALTH_SURTAX_THRESHOLD:
            t += (taxable_income - CA_MENTAL_HEALTH_SURTAX_THRESHOLD) * CA_MENTAL_HEALTH_SURTAX_RATE
        return t
    # Fallback: flat 5%
    return max(taxable_income, 0) * 0.05


def federal_tax(filing_status: str, taxable_income: float) -> float:
    status = (filing_status or "single").lower()
    if status not in FEDERAL_BRACKETS:
        status = "single"
    return progressive_tax(taxable_income, FEDERAL_BRACKETS[status])


def fica_taxes(filing_status: str, wages_after_pre_tax: float) -> float:
    ss_taxable = min(max(wages_after_pre_tax, 0), SOC_SEC_WAGE_BASE)
    ss = ss_taxable * SOC_SEC_RATE
    medicare = max(wages_after_pre_tax, 0) * MEDICARE_RATE
    addl_threshold = ADDl_MEDICARE_THRESHOLD.get((filing_status or "single").lower(), ADDl_MEDICARE_THRESHOLD["single"])
    addl = max(wages_after_pre_tax - addl_threshold, 0) * ADDl_MEDICARE_RATE
    return ss + medicare + addl


# ---------------------- SAVINGS SIM ----------------------
def months_to_goal(monthly_contrib: float, apy: float, goal: float, start_balance: float = 0.0, max_months: int = 6000):
    """Simulate month-by-month contributions with monthly compounding.
    Returns (months, balances_list)
    """
    if goal <= start_balance:
        return 0, [start_balance]

    if monthly_contrib <= 0 and apy <= 0:
        return math.inf, [start_balance]

    r = apy / 12.0
    bal = float(start_balance)
    months = 0
    balances = [bal]

    while bal < goal and months < max_months:
        bal += monthly_contrib
        bal *= (1.0 + r)
        months += 1
        balances.append(bal)

    if months >= max_months and bal < goal:
        return math.inf, balances

    return months, balances


# ---------------------- UI ----------------------
st.set_page_config(page_title="Take-Home & HYSA Savings Planner", page_icon="💸", layout="centered")
st.title("💸 Take-Home & HYSA Savings Planner")
st.caption("Estimates US taxes (federal, state, FICA), then projects how long it takes to save your annual salary in a HYSA.")

with st.sidebar:
    st.header("Inputs")
    salary = st.number_input("Annual gross salary ($)", min_value=0.0, value=115000.0, step=1000.0, format="%0.2f")

    state = st.text_input("State (2-letter code)", value="CA").upper()
    filing_status = st.selectbox("Filing status", ["single", "mfj"], index=0)

    pre_tax_pct = st.slider("Pre-tax retirement % (traditional 401k)", 0.0, 100.0, 5.0, step=0.5) / 100.0
    post_tax_pct = st.slider("Post-tax retirement % (Roth/after-tax)", 0.0, 100.0, 0.0, step=0.5) / 100.0

    save_pct = st.slider("% of take-home saved to HYSA", 0.0, 100.0, 50.0, step=1.0) / 100.0
    hysa_apy = st.slider("HYSA APY (%)", 0.0, 15.0, 4.5, step=0.1) / 100.0
    start_balance = st.number_input("Starting HYSA balance ($)", min_value=0.0, value=0.0, step=100.0, format="%0.2f")

# ---- CALCULATION ----
pre_tax_contrib = salary * pre_tax_pct
wages_after_pre_tax = max(salary - pre_tax_contrib, 0.0)

std_ded = STANDARD_DEDUCTION.get(filing_status, STANDARD_DEDUCTION["single"])
federal_taxable = max(wages_after_pre_tax - std_ded, 0.0)

fed = federal_tax(filing_status, federal_taxable)
st_tax = state_tax(state, wages_after_pre_tax)
fica = fica_taxes(filing_status, wages_after_pre_tax)

total_tax = fed + st_tax + fica
net_after_tax_annual = max(salary - pre_tax_contrib - total_tax, 0.0)
post_tax_contrib = net_after_tax_annual * post_tax_pct
final_take_home_annual = max(net_after_tax_annual - post_tax_contrib, 0.0)
monthly_take_home = final_take_home_annual / 12.0

monthly_save = monthly_take_home * save_pct

# Project savings to reach the goal (annual salary)
goal_amount = salary
months, balances = months_to_goal(monthly_save, hysa_apy, goal_amount, start_balance=start_balance)

# ---- OUTPUT ----
st.subheader("Results")
col1, col2, col3 = st.columns(3)
col1.metric("Monthly take-home", f"${monthly_take_home:,.0f}")
col2.metric("Monthly HYSA save", f"${monthly_save:,.0f}")
col3.metric("Goal (1× salary)", f"${goal_amount:,.0f}")

st.write("\n")

if months == math.inf:
    st.warning("With the current inputs, you will not reach the goal (monthly savings and APY are too low). Increase the save % or APY.")
else:
    st.success(f"Estimated time to save your annual salary: **{months} months** (≈ {months/12:.2f} years)")

# ---- CHART ----
if balances and len(balances) > 1:
    months_idx = list(range(len(balances)))
    # Cumulative contributions: starting balance + monthly save * months elapsed
    contribs = [start_balance + monthly_save * i for i in months_idx]

    fig = go.Figure()
    fig.add_bar(x=months_idx, y=balances, name="HYSA Balance")
    fig.add_trace(
        go.Scatter(
            x=months_idx,
            y=contribs,
            name="Total Contributions",
            mode="lines",
        )
    )
    fig.update_layout(
        title="Projected HYSA Balance vs. Contributions",
        xaxis_title="Month",
        yaxis_title="Dollars",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

# ---- DETAILS ----
with st.expander("Tax & contribution breakdown"):
    st.write(
        f"""
        **Federal taxable income:** ${federal_taxable:,.2f}  
        **Federal income tax:** ${fed:,.2f}  
        **State income tax ({state}):** ${st_tax:,.2f}  
        **FICA (SS + Medicare):** ${fica:,.2f}  
        **Pre-tax retirement contributions:** ${pre_tax_contrib:,.2f}  
        **Post-tax retirement contributions:** ${post_tax_contrib:,.2f}  
        **Net after-tax (annual):** ${net_after_tax_annual:,.2f}  
        **Final take-home (annual):** ${final_take_home_annual:,.2f}  
        """
    )

st.caption("This is an estimate only. Local/city taxes, itemized deductions, credits, and exact state rules are not included.")
