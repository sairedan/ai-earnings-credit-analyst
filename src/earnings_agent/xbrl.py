"""Reported accounting figures from SEC XBRL "company facts".

This is the ground truth the LLM is checked against, and the source of every credit ratio.
Two things make it trickier than it looks:
  * Income and cash-flow items are often filed year-to-date (6 or 9 months) or for the
    full year only. Single quarters are derived by differencing, e.g. Q4 = FY - 9M.
  * A fact is only usable in a backtest from the day it was filed. `as_of` drops every
    fact filed after a date, so a ratio computed "as of" a release date uses only what
    the market could have read that day.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from . import config, sec

SPLITS_FILE = config.ROOT / "universe" / "splits.csv"

@lru_cache(maxsize=1)
def _all_splits() -> dict[str, list[tuple[pd.Timestamp, float]]]:
    # splits.csv is rewritten from Yahoo at every update; splits_manual.csv holds those Yahoo gets
    # wrong (a reverse split merged with a spin-off), checked against the share counts in XBRL.
    files = [p for p in (SPLITS_FILE, SPLITS_FILE.with_name("splits_manual.csv")) if p.exists()]
    if not files:
        return {}
    d = pd.concat([pd.read_csv(p) for p in files])
    return {t: [(pd.Timestamp(x), float(r)) for x, r in zip(g["date"], g["ratio"])] for t, g in d.groupby("ticker")}


# First concept that has a value for the period wins, so order matters.
DURATION = {
    # "Revenues" is total revenue when a company files both (Walmart: net sales + membership income).
    # A bank's or card issuer's revenue is net of interest expense; its "contract revenue" is only fees,
    # so it comes before that tag (American Express: 20.1 bn, not 11.2).
    "revenue": ["Revenues", "RevenuesNetOfInterestExpense", "RegulatedAndUnregulatedOperatingRevenue", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "net_interest_income": ["InterestIncomeExpenseNet"],
    "noninterest_income": ["NoninterestIncome"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "eps_diluted": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
    "operating_income": ["OperatingIncomeLoss"],
    "d_and_a": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                "DepreciationAmortizationAndAccretionNet"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt",
                         "InterestAndDebtExpense"],
    "interest_paid": ["InterestPaidNet", "InterestPaid"],
    "pretax_income": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                      "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "lease_income": ["OperatingLeaseLeaseIncome", "OperatingLeasesIncomeStatementLeaseRevenue", "LeaseIncome"],
    "income_all_holders": ["ProfitLoss", "IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest", "NetIncomeLoss"],
    "income_tax": ["IncomeTaxExpenseBenefit"],
    "income_common": ["NetIncomeLossAvailableToCommonStockholdersDiluted", "NetIncomeLossAvailableToCommonStockholdersBasic", "NetIncomeLoss"],
    "diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted"],
    "depreciation_only": ["Depreciation"],
    "intangible_amortization": ["AdjustmentForAmortization", "AmortizationOfIntangibleAssets"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
}
DEBT_TYPES = {
    "convertible": ["ConvertibleDebt", "ConvertibleNotesPayable", "ConvertibleDebtNoncurrent", "ConvertibleLongTermNotesPayable"],
    "convertible_current": ["ConvertibleNotesPayableCurrent", "ConvertibleDebtCurrent"],
    "senior": ["SeniorNotes", "SeniorLongTermNotes"],
    "unsecured": ["UnsecuredDebt", "UnsecuredLongTermDebt"],
    "secured": ["SecuredDebt", "SecuredLongTermDebt"],
    "credit_line": ["LongTermLineOfCredit", "LineOfCredit", "LinesOfCreditCurrent"],
    "loans": ["LoansPayable", "LongTermLoansPayable"],
    "other": ["OtherLongTermDebtNoncurrent", "OtherBorrowings", "OtherLoansPayable"],
    "short": ["ShortTermBorrowings", "CommercialPaper"],
    "current": ["LongTermDebtCurrent", "DebtCurrent"],
}
_DEBT_BALANCE = (r"^(?!.*(?:AvailableForSale|DebtSecurities|HeldToMaturity|Receivable|Capacity|Unamortized|IssuanceC|FairValue|Collateral|DeferredTax|Covenant))"
                 r".*(?:LongTermDebt|DebtCurrent|DebtInstrumentCarrying|DebtInstrumentFace|Borrowings|NotesPayable|SeniorNotes|SecuredDebt|ConvertibleDebt|LineOfCredit|LoansPayable|CommercialPaper|DebtAndCapital)")
_DEBT_FLOW = (r"^(?:RepaymentsOf|ProceedsFrom(?:Issuance|Repayments|Notes|Loans|Convertible|Bank|Other|Secured|Lines|Long|Short|Debt))\w*"
              r"(?:Debt|Borrow|NotesPayable|SeniorNotes|LinesOfCredit|CommercialPaper)(?!.*Securities)")
INSTANT = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "short_term_investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
                               "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "debt_current": ["DebtCurrent", "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent",
                     "NotesPayableCurrent"],
    "debt_noncurrent": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations",
                        "LongTermNotesAndLoans", "LongTermNotesPayable"],
    # One figure for current + non-current long-term debt, and one for all borrowings.
    "debt_long_total": ["LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities", "LongTermDebt"],
    "debt_all": ["DebtLongtermAndShorttermCombinedAmount"],
    "debt_and_leases": ["DebtAndCapitalLeaseObligations"],
    "notes_payable": ["NotesPayable"],
    "debt_principal": ["DebtInstrumentCarryingAmount"],
    "commercial_paper": ["CommercialPaper", "ShortTermBorrowings"],
    "total_assets": ["Assets"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
}
UNIT = {"eps_diluted": "USD/shares", "diluted_shares": "shares"}


def _day(as_of) -> pd.Timestamp:
    """Calendar day of `as_of` in New York. Facts count only if filed strictly before it:
    XBRL gives a filing date without a time, so a same-day 10-Q might come after the release."""
    ts = pd.Timestamp(as_of)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("America/New_York").tz_localize(None)
    return ts.normalize()


@dataclass
class Fact:
    name: str
    value: float
    end: pd.Timestamp
    concept: str
    accession: str
    form: str
    filed: pd.Timestamp
    derived: str = ""  # how a quarter was obtained if it was not filed directly

    def source_url(self, cik: int) -> str:
        return f"https://www.sec.gov/Archives/edgar/data/{cik}/{self.accession.replace('-', '')}/"


class FactStore:
    def __init__(self, cik: int, raw: dict, splits: list | None = None):
        self.cik = cik
        self.entity = raw.get("entityName", "")
        gaap = raw.get("facts", {}).get("us-gaap", {})
        frames = []
        for concept, body in gaap.items():
            for unit, rows in body.get("units", {}).items():
                df = pd.DataFrame(rows)
                df["concept"], df["unit"] = concept, unit
                frames.append(df)
        df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
            columns=["start", "end", "val", "accn", "fy", "fp", "form", "filed", "concept", "unit"])
        if "start" not in df:
            df["start"] = np.nan
        df["end"] = pd.to_datetime(df["end"])
        df["start"] = pd.to_datetime(df["start"])
        df["filed"] = pd.to_datetime(df["filed"])
        df["days"] = (df["end"] - df["start"]).dt.days
        # Per-share figures are restated to today's share count: a figure filed before a split is
        # divided by its ratio. Surprises and growth rates are ratios, so this adds no hindsight.
        per_share = df["unit"] == "USD/shares"
        for day, ratio in splits or []:
            before = per_share & (df["filed"] < day)
            df.loc[before, "val"] = df.loc[before, "val"].astype(float) / ratio
        self._df = df.sort_values("filed")
        self._by = {k: g for k, g in self._df.groupby(["concept", "unit"], sort=False)}
        self._empty = self._df.iloc[:0]

    @classmethod
    def load(cls, cik: int, ticker: str | None = None) -> "FactStore":
        raw = json.loads(sec._get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))
        raw = sec.missing_facts(cik, raw)
        return cls(cik, raw, _all_splits().get(ticker) if ticker else None)

    def _rows(self, concept: str, unit: str, as_of: pd.Timestamp | None) -> pd.DataFrame:
        d = self._by.get((concept, unit), self._empty)
        if as_of is not None:
            d = d[d["filed"] < _day(as_of)]
        # First filing of each period: later restatements are not what the market saw first.
        return d.drop_duplicates(["start", "end"], keep="first")

    def quarter(self, name: str, end, as_of=None) -> Fact | None:
        """Value for the fiscal quarter ending on `end` (within 7 days)."""
        end = pd.Timestamp(end)
        unit = UNIT.get(name, "USD")
        concepts = DURATION[name]
        if name == "revenue" and ("NoninterestIncome", "USD") in self._by:
            # A bank: total revenue if tagged, else net interest income + other income, never fees alone.
            concepts = concepts[:2]
            direct = self._quarter(name, concepts, unit, end, as_of)
            if direct is not None:
                return direct
            a, b = self.quarter("net_interest_income", end, as_of), self.quarter("noninterest_income", end, as_of)
            if a is None or b is None:
                return None
            return Fact(name, a.value + b.value, a.end, "NetInterestIncome+NoninterestIncome", a.accession, a.form,
                        max(a.filed, b.filed), derived="net interest income + noninterest income")
        f = self._quarter(name, concepts, unit, end, as_of)
        if name == "revenue" and f is not None and f.concept.startswith("RevenueFromContract"):
            # A landlord's contract revenue is its service fees; the rents are tagged apart.
            rent = self._quarter("lease_income", DURATION["lease_income"], unit, end, as_of)
            if rent is not None and rent.value > f.value:
                return Fact(name, rent.value, rent.end, rent.concept, rent.accession, rent.form, rent.filed, rent.derived)
        return f

    def eps_ties(self, end, as_of=None) -> bool | None:
        """Does the EPS equal the income left to common shares over the diluted share count? None
        when it cannot be told. Preferred dividends or a new share count then explain an EPS that
        moves apart from net income."""
        eps = self.quarter("eps_diluted", end, as_of)
        shares = self.quarter("diluted_shares", end, as_of)
        if eps is None or shares is None or not shares.value or eps.derived or shares.derived:
            return None
        seen = [f.value / shares.value for f in (self._quarter("income_common", [c], "USD", pd.Timestamp(end), as_of)
                                                 for c in DURATION["income_common"]) if f is not None]
        return any(abs(v - eps.value) <= max(0.011, 0.05 * abs(eps.value)) for v in seen) if seen else None

    def _quarter(self, name, concepts, unit, end, as_of) -> Fact | None:
        for concept in concepts:
            d = self._rows(concept, unit, as_of)
            if d.empty:
                continue
            near = d[(d["end"] - end).abs() <= pd.Timedelta(days=7)]
            q = near[near["days"].between(80, 100)]
            if len(q):
                r = q.iloc[0]
                return Fact(name, float(r["val"]), r["end"], concept, r["accn"], r["form"], r["filed"])
            # Year-to-date or full-year: subtract the YTD that ends one quarter earlier.
            for _, long in near[near["days"] > 100].sort_values("days").iterrows():
                prev = d[(d["start"] == long["start"]) &
                         ((long["end"] - d["end"]).dt.days.between(80, 100))]
                if len(prev) and name != "eps_diluted":
                    p = prev.iloc[0]
                    return Fact(name, float(long["val"] - p["val"]), long["end"], concept, long["accn"],
                                long["form"], max(long["filed"], p["filed"]), derived=f"{int(long['days'])}d - {int(p['days'])}d")
            if name == "eps_diluted":
                # EPS does not add up across quarters (share count changes); approximate Q4 only.
                fy = near[near["days"].between(350, 380)]
                if len(fy):
                    f = fy.iloc[0]
                    qs = d[(d["start"] >= f["start"]) & (d["end"] < f["end"]) & d["days"].between(80, 100)]
                    if len(qs) == 3:
                        return Fact(name, float(f["val"] - qs["val"].sum()), f["end"], concept, f["accn"],
                                    f["form"], f["filed"], derived="FY - Q1-Q3 (approx.)")
        return None

    def instant(self, name: str, end, as_of=None) -> Fact | None:
        end = pd.Timestamp(end)
        for concept in INSTANT[name]:
            d = self._rows(concept, "USD", as_of)
            d = d[d["start"].isna() & ((d["end"] - end).abs() <= pd.Timedelta(days=7))]
            if len(d):
                r = d.iloc[0]
                return Fact(name, float(r["val"]), r["end"], concept, r["accn"], r["form"], r["filed"])
        return None

    def quarter_ends(self, as_of=None) -> list[pd.Timestamp]:
        """Fiscal quarter ends that have a revenue or net income figure."""
        d = self._df[self._df["concept"].isin(DURATION["net_income"] + DURATION["revenue"])]
        if as_of is not None:
            d = d[d["filed"] < _day(as_of)]
        ends = d[d["days"].between(80, 100) | d["days"].between(170, 380)]["end"]
        return sorted(pd.Series(ends.unique()).sort_values().tolist())

    def get(self, name: str, end, as_of=None) -> Fact | None:
        return self.quarter(name, end, as_of) if name in DURATION else self.instant(name, end, as_of)

    def ttm(self, name: str, end, as_of=None) -> float | None:
        """Sum of the last four quarters ending at `end`."""
        ends = [e for e in self.quarter_ends(as_of) if e <= pd.Timestamp(end) + pd.Timedelta(days=7)]
        vals = []
        for e in ends[::-1]:
            if len(vals) == 4:
                break
            f = self.quarter(name, e, as_of)
            if f is None:
                return None
            if vals and abs((vals[-1][0] - f.end).days) < 60:
                continue
            vals.append((f.end, f.value))
        if len(vals) < 4 or (vals[0][0] - vals[-1][0]).days > 300:
            return None
        return float(sum(v for _, v in vals))

    def ttm_flexible(self, name: str, end, as_of=None, annual: bool = False) -> float | None:
        """ttm(), or for a line not tagged every quarter: last year + this year to date - the same
        months a year before. `annual`: failing that, the last fiscal year (a slow-moving line)."""
        v = self.ttm(name, end, as_of)
        if v is not None:
            return v
        end, week = pd.Timestamp(end), pd.Timedelta(days=7)
        for concept in DURATION[name]:
            d = self._rows(concept, UNIT.get(name, "USD"), as_of)
            d = d[d["start"].notna() & (d["end"] <= end + week)]
            year = d[d["days"].between(350, 380)].sort_values("end")
            if year.empty:
                continue
            fy = year.iloc[-1]
            if abs(fy["end"] - end) <= week:
                return float(fy["val"])
            now = d[((d["end"] - end).abs() <= week) & ((d["start"] - fy["end"]).abs() <= week)]
            if len(now):
                before = d[((d["start"] - fy["start"]).abs() <= week) & ((d["days"] - now.iloc[0]["days"]).abs() <= 8)]
                if len(before):
                    return float(fy["val"] + now.iloc[0]["val"] - before.iloc[0]["val"])
            if annual and (end - fy["end"]).days <= 300:
                return float(fy["val"])
        return None

    def debt_by_type(self, end, as_of=None) -> dict:
        """Borrowings tagged by kind only (notes, credit line, convertibles), one figure per kind."""
        out = {}
        for kind, concepts in DEBT_TYPES.items():
            for concept in concepts:
                d = self._rows(concept, "USD", as_of)
                d = d[d["start"].isna() & ((d["end"] - pd.Timestamp(end)).abs() <= pd.Timedelta(days=7))]
                if len(d) and d.iloc[0]["val"] > 0:
                    out[kind] = float(d.iloc[0]["val"])
                    break
        return out

    def borrows(self, end, as_of=None) -> bool:
        """Any sign of borrowing over the last year: a debt balance, or cash raised or repaid."""
        end = pd.Timestamp(end)
        d = self._df[(self._df["unit"] == "USD") & (self._df["end"] <= end + pd.Timedelta(days=7)) & (self._df["val"] != 0)]
        if as_of is not None:
            d = d[d["filed"] < _day(as_of)]
        balance = d[d["start"].isna() & (d["end"] >= end - pd.Timedelta(days=7))]["concept"]
        flows = d[d["start"].notna() & (d["end"] >= end - pd.Timedelta(days=370))]["concept"]
        return bool(balance.str.contains(_DEBT_BALANCE).any() or flows.str.contains(_DEBT_FLOW).any())


def eps_series(store: FactStore) -> pd.DataFrame:
    """Diluted EPS by quarter end, as first reported."""
    rows = []
    for e in store.quarter_ends():
        f = store.quarter("eps_diluted", e)
        if f is not None:
            rows.append({"end": f.end, "eps": f.value})
    return pd.DataFrame(rows, columns=["end", "eps"]).drop_duplicates("end").sort_values("end").reset_index(drop=True)


IMPAIRMENTS = ["AssetImpairmentCharges", "GoodwillAndIntangibleAssetImpairment", "GoodwillImpairmentLoss",
               "ImpairmentOfIntangibleAssetsExcludingGoodwill", "ImpairmentOfIntangibleAssetsIndefinitelivedExcludingGoodwill",
               "ImpairmentOfIntangibleAssetsFinitelived", "ImpairmentOfLongLivedAssetsHeldForUse",
               "ImpairmentOfLongLivedAssetsToBeDisposedOf", "ProductionRelatedImpairmentsOrCharges",
               "ImpairmentOfOilAndGasProperties", "ImpairmentOfRealEstate",
               # Totals that hold the write-downs: a project abandoned (Air Products), a loss-making exit.
               "RestructuringSettlementAndImpairmentProvisions", "RestructuringCostsAndAssetImpairmentCharges"]
# Research bought with a company's rights and expensed at once (Gilead, 12 bn in nine months): an
# investment, not a cost of the year.
ACQUIRED_RESEARCH = ["ResearchAndDevelopmentAssetAcquiredOtherThanThroughBusinessCombinationWrittenOff",
                     "ResearchAndDevelopmentInProcess"]
# Buildings, licences or a business sold: a profit of the day, not of the business.
SALE_GAINS = ["GainLossOnSaleOfProperties", "GainLossOnDispositionOfAssets1", "GainLossOnDispositionOfAssets", "GainLossOnSaleOfProperty",
              "GainLossOnSaleOfBusiness", "GainsLossesOnSalesOfInvestmentRealEstate", "GainLossOnDispositionOfIntangibleAssets"]
for _name in IMPAIRMENTS + ACQUIRED_RESEARCH + SALE_GAINS:
    DURATION[_name] = [_name]


def sale_gains_ttm(store: FactStore, end, as_of=None) -> float:
    """Gains on sales over the last twelve months: the largest tag, as they repeat each other."""
    return max([0.0] + [v for v in (store.ttm_flexible(n, end, as_of) for n in SALE_GAINS) if v is not None])


def impairment_ttm(store: FactStore, end, as_of=None, tags=IMPAIRMENTS) -> float:
    """Non-cash write-downs booked over the last four quarters. Tags overlap (a total and its
    parts), so the largest tag counts rather than their sum. A write-down tagged only in the annual
    report (Ford) has no quarterly figure to subtract from: the whole year counts."""
    end = pd.Timestamp(end)
    start = end - pd.Timedelta(days=372)
    best = 0.0
    for name in tags:
        rows = store._rows(name, "USD", as_of)
        rows = rows[rows["start"].notna() & (rows["end"] <= end + pd.Timedelta(days=7))]
        d = rows[rows["start"] >= start]
        # A year ending inside the window with no interim figure at all: booked in its last quarter.
        for _, y in rows[(rows["start"] < start) & (rows["end"] > start + pd.Timedelta(days=22))].iterrows():
            if not ((rows["start"] == y["start"]) & (rows["end"] < y["end"])).any():
                best = max(best, float(y["val"]))
        if d.empty:
            continue
        ends = [e for e in store.quarter_ends(as_of) if start + pd.Timedelta(days=22) < e <= end + pd.Timedelta(days=7)]
        by_quarter = sum(max(f.value, 0.0) for f in (store.quarter(name, e, as_of) for e in ends) if f is not None)
        # Year-to-date and annual figures lying entirely inside the twelve months.
        best = max(best, by_quarter, float(d["val"].max()))
    return float(best)
