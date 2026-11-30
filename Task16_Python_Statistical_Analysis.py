# %% [markdown]
# # Task 16 — Python KPI Recalculation, Dashboard & Statistical Analysis
# **Healthcare Supply Chain Analytics Engine** · Owner: Hossam — Technical Analytics Lead · Week 3 (25–29 October 2026)
#
# **What this notebook does (in order, S0 → S17, one run, no manual step):**
# 1. **S0** – loads the cleaned workbook, applies the approved guard rules and checks every valid-row count against the Project Plan.
# 2. **KPI engine** – recalculates *every* KPI of the KPIs Document (shipments layer + hospital layer + project data-quality KPIs) and prints the results.
# 3. **Dashboard** – prints the 5-page dashboard (5 + 7 + 8 + 9 + 9 = 38 visuals) directly in the output.
# 4. **S1–S16** – descriptive statistics, hypothesis tests (with n, effect size and 95% CI), Holm correction and the stability check.
# 5. **S17** – exports `stats_results.csv`, supporting tables, charts, dashboard pages, metadata and `requirements.txt`.
#
# **How to run:** keep `Data_Final_project_IR_cleaned_2.xlsx` next to this notebook → *Restart Kernel and Run All*. Outputs go to `outputs/`.
#
# **Guardrails (approved Data Quality Rules):** blanks stay NULL · nothing is deleted because it is large · flagged rows are kept and counted ·
# significance level 0.05 · `MIN_N = 30` for hospital-layer groups · bootstrap seed 42.

# %% Setup
from pathlib import Path
import json, math, re, warnings
from importlib import metadata as _md

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from scipy import stats

warnings.filterwarnings("ignore")
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_colwidth", 60)

# ---- statsmodels (plan: confidence intervals, multiple-comparison correction, stratified tables) ----
try:
    from statsmodels.stats.proportion import proportion_confint
    from statsmodels.stats.multitest import multipletests
    from statsmodels.stats.contingency_tables import StratifiedTable
    STATSMODELS = True
except ImportError:                     # keeps the notebook runnable if statsmodels is missing; same formulas
    STATSMODELS = False

    def proportion_confint(count, nobs, alpha=0.05, method="wilson"):
        z = stats.norm.ppf(1 - alpha / 2); p = count / nobs
        den = 1 + z**2 / nobs
        centre = (p + z**2 / (2 * nobs)) / den
        half = z * math.sqrt(p * (1 - p) / nobs + z**2 / (4 * nobs**2)) / den
        return centre - half, centre + half

    def multipletests(pvals, alpha=0.05, method="holm"):
        p = np.asarray(pvals, float); m = len(p); adj = np.empty(m); run = 0.0
        for rank, i in enumerate(np.argsort(p)):
            run = max(run, (m - rank) * p[i]); adj[i] = min(1.0, run)
        return adj <= alpha, adj, None, None

    class _Res:
        def __init__(self, statistic, pvalue): self.statistic, self.pvalue = statistic, pvalue

    class StratifiedTable:              # Mantel-Haenszel pooled odds ratio (+ Robins-Breslow-Greenland CI, Breslow-Day)
        def __init__(self, tables):
            t = np.asarray(tables, float)
            self.a, self.b, self.c, self.d = t[0, 0], t[0, 1], t[1, 0], t[1, 1]
            self.n = self.a + self.b + self.c + self.d
            self.oddsratio_pooled = float(np.sum(self.a * self.d / self.n) / np.sum(self.b * self.c / self.n))

        def oddsratio_pooled_confint(self, alpha=0.05):
            a, b, c, d, n = self.a, self.b, self.c, self.d, self.n
            P, Q, R, S = (a + d) / n, (b + c) / n, a * d / n, b * c / n
            sR, sS = R.sum(), S.sum()
            var = (P * R).sum() / (2 * sR**2) + (P * S + Q * R).sum() / (2 * sR * sS) + (Q * S).sum() / (2 * sS**2)
            z = stats.norm.ppf(1 - alpha / 2); lor = math.log(self.oddsratio_pooled)
            return math.exp(lor - z * math.sqrt(var)), math.exp(lor + z * math.sqrt(var))

        def test_null_odds(self, correction=False):
            a, b, c, d, n = self.a, self.b, self.c, self.d, self.n
            e = (a + b) * (a + c) / n
            v = (a + b) * (c + d) * (a + c) * (b + d) / (n**2 * (n - 1))
            st = (abs((a - e).sum()) - (0.5 if correction else 0)) ** 2 / v.sum()
            return _Res(st, float(stats.chi2.sf(st, 1)))

        def test_equal_odds(self, adjust=False):
            a, b, c, d, n = self.a, self.b, self.c, self.d, self.n
            r1, c1, orr = a + b, a + c, self.oddsratio_pooled
            A = np.empty_like(a); V = np.empty_like(a)
            for k in range(len(a)):
                lo, hi = max(0, r1[k] + c1[k] - n[k]), min(r1[k], c1[k])
                qa, qb, qc = 1 - orr, n[k] - r1[k] - c1[k] + orr * (r1[k] + c1[k]), -orr * r1[k] * c1[k]
                roots = np.roots([qa, qb, qc]) if abs(qa) > 1e-12 else np.array([-qc / qb])
                A[k] = [r.real for r in roots if lo - 1e-9 <= r.real <= hi + 1e-9][0]
                V[k] = 1 / (1 / A[k] + 1 / (r1[k] - A[k]) + 1 / (c1[k] - A[k]) + 1 / (n[k] - r1[k] - c1[k] + A[k]))
            st = float(((a - A) ** 2 / V).sum()); df = len(a) - 1
            return _Res(st, float(stats.chi2.sf(st, df)))

BASE = Path(".")
OUT = BASE / "outputs"; CHARTS = OUT / "charts"; DASH = OUT / "dashboard"
for _p in (OUT, CHARTS, DASH): _p.mkdir(parents=True, exist_ok=True)

ALPHA, MIN_N, MIN_COUNTRY, MIN_VENDOR = 0.05, 30, 5, 3
WIN_START, WIN_END = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-31")
SEED, N_BOOT, N_BOOT_EFFECT = 42, 10_000, 2_000
RNG = np.random.default_rng(SEED)
VALID_ITEM = r"^I(00[1-9]|0[12][0-9]|030)$"
HOSPITALS = ["H-A", "H-B", "H-C", "H-D"]
SHORTAGE_STATUSES = ["Delayed - stock unavailable", "Substitute used", "Not given"]
REFERENCE_STATUS = "Given on time"

NAVY, TEAL, ORANGE, GREY, RED, GREEN = "#1F3A5F", "#2A9D8F", "#E9A23B", "#8D99AE", "#D1495B", "#5B8E7D"
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10,
                     "axes.titleweight": "bold", "axes.labelsize": 8.5, "xtick.labelsize": 8, "ytick.labelsize": 8,
                     "figure.dpi": 110, "axes.titlecolor": NAVY})


def show(df, title=None, digits=3, index=False):
    """Print a table in the output (works in Jupyter and in a plain script)."""
    if title: print(f"\n--- {title} ---")
    print(df.round(digits).to_string(index=index))


def wilson(k, n):
    if not n: return (np.nan, np.nan)
    lo, hi = proportion_confint(int(k), int(n), alpha=ALPHA, method="wilson")
    return float(lo), float(hi)


def holm(pvals):
    p = np.asarray(pvals, float)
    return multipletests(p, alpha=ALPHA, method="holm")[1] if len(p) else p


def boot_ci(fn, *arrays, n_resamples=N_BOOT_EFFECT, paired=None):
    """95% percentile bootstrap CI (scipy.stats.bootstrap, seed 42). paired=None -> paired resampling when >1 array."""
    try:
        data = tuple(np.asarray(a) for a in arrays)
        res = stats.bootstrap(data, fn, paired=(len(data) > 1) if paired is None else paired, vectorized=False,
                              n_resamples=n_resamples, confidence_level=0.95, method="percentile",
                              random_state=np.random.default_rng(SEED))
        return float(res.confidence_interval.low), float(res.confidence_interval.high)
    except Exception:
        return (np.nan, np.nan)


def norm_code(s):
    return s.astype("string").str.strip().str.upper().str.replace("_", "-", regex=False)


def parse_mixed_date(series):
    """Explicit formats only: ISO, Excel serial, dd/mm/yyyy, dd-Mon-yy. Anything else (e.g. '01/2010') stays NULL."""
    def one(x):
        if x is None or (not isinstance(x, str) and pd.isna(x)) or str(x).strip() in ("", "nan", "NaT"):
            return pd.NaT
        if isinstance(x, (pd.Timestamp, np.datetime64)) or (hasattr(x, "year") and hasattr(x, "month") and hasattr(x, "day")):
            return pd.to_datetime(x, errors="coerce")
        if isinstance(x, (int, float, np.integer, np.floating)) and 20000 <= float(x) <= 80000:
            return pd.Timestamp("1899-12-30") + pd.to_timedelta(float(x), unit="D")
        z = str(x).strip()
        if re.fullmatch(r"\d{5}", z) and 20000 <= int(z) <= 80000:
            return pd.Timestamp("1899-12-30") + pd.to_timedelta(int(z), unit="D")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%b-%y", "%d-%b-%Y"):
            try: return pd.to_datetime(z, format=fmt, errors="raise")
            except (ValueError, TypeError): pass
        return pd.NaT
    return pd.to_datetime(series.map(one), errors="coerce")


# %% [markdown]
# ## S0 — Load the cleaned workbook and prepare the analysis tables
# The cleaned workbook already contains the *Clean_* sheets with the cleaning flags (`Out_of_Period`, `Orphan_Hospital`, `Invalid_Item`, …),
# so this notebook **reads the flags — it does not re-clean**. It only adds the derived columns the KPIs need and the few flags that are not in the file
# (`Status_Date_Conflict` for POs, delay outlier flags for patient cases).

# %% S0 load
candidates = [BASE / "Data_Final_project_IR_cleaned_2.xlsx", *sorted(BASE.glob("Data_Final_project_IR_cleaned*.xlsx"))]
SOURCE = next((p for p in candidates if p.exists()), None)
if SOURCE is None:
    raise FileNotFoundError("Put Data_Final_project_IR_cleaned_2.xlsx in the same folder as this notebook.")

SHEETS = ["Clean_Shipments", "Clean_Inventory", "Clean_PO", "Clean_Patients", "items", "suppliers", "hospitals",
          "Duplicate_Log", "PO_Conflict_Log"]
T = {s: pd.read_excel(SOURCE, sheet_name=s) for s in SHEETS}
ship, inv, po, cases = (T[s].copy() for s in ["Clean_Shipments", "Clean_Inventory", "Clean_PO", "Clean_Patients"])
items, suppliers, hospitals = T["items"].copy(), T["suppliers"].copy(), T["hospitals"].copy()
items["item_norm"] = items["item_id"].astype("string").str.strip().str.upper()
items["baseline_lead_time_days"] = pd.to_numeric(items["baseline_lead_time_days"], errors="coerce")
items["unit_cost_egp"] = pd.to_numeric(items["unit_cost_egp"], errors="coerce")
print(f"Source workbook: {SOURCE.name}  |  statsmodels available: {STATSMODELS}")
print({k: len(v) for k, v in T.items()})

# %% S0 prepare shipments
for col, new in [("scheduled delivery date", "scheduled"), ("delivered to client date", "delivered"),
                 ("po sent to vendor date", "po_sent"), ("delivery recorded date", "recorded"), ("expiry_date", "expiry")]:
    ship[new] = parse_mixed_date(ship[col])
ship["country_c"] = ship["country_clean"].astype("string").str.strip()
raw_customs = ship["customs_clearance_days"].astype("string").str.strip()
ship["customs_approx_flag"] = raw_customs.str.startswith("~", na=False)
ship["customs_days"] = pd.to_numeric(raw_customs.str.replace(" days", "", regex=False).str.replace("~", "", regex=False), errors="coerce")
ship["value"] = pd.to_numeric(ship["line item value"], errors="coerce")
ship["freight"] = pd.to_numeric(ship["Freight_Cost_Num"], errors="coerce")
ship["weight"] = pd.to_numeric(ship["Weight_Kg_Num"], errors="coerce")
ship["insurance"] = pd.to_numeric(ship["line item insurance (usd)"], errors="coerce")
ship["unit_price_n"] = pd.to_numeric(ship["unit price"], errors="coerce")
ship["delay_days"] = (ship["delivered"] - ship["scheduled"]).dt.days
ship["lead_days"] = (ship["recorded"] - ship["po_sent"]).dt.days
ship["shelf_days"] = (ship["expiry"] - ship["delivered"]).dt.days
ship["freight_per_kg"] = np.where((ship["weight"] > 0) & ship["freight"].notna(), ship["freight"] / ship["weight"], np.nan)
ship["schedule_status"] = np.select([ship["delay_days"] > 0, ship["delay_days"] == 0, ship["delay_days"] < 0],
                                    ["Late", "On Schedule", "Early"], default=None)
ship["customs_share"] = ship["customs_days"] / ship["lead_days"].where(ship["lead_days"] > 0)

def map_inspection(x):
    """Raw inspection variants -> Accepted / Other; blank stays NULL (counted, not mapped)."""
    if pd.isna(x) or str(x).strip() == "": return pd.NA
    z = str(x).strip().lower()
    return "Accepted" if (z.startswith("accept") or z in ("pass", "passed", "ok")) else "Other"
ship["inspection"] = ship["receiving_inspection_result"].map(map_inspection)
ship["accepted_with_remarks"] = ship["receiving_inspection_result"].astype("string").str.lower().str.contains("remark", na=False)

# %% S0 prepare hospital tables
# ---- inventory: flags come from the cleaned file ----
inv["hospital_norm"] = norm_code(inv["hospital_id_clean"])
inv["item_norm"] = inv["item_id_clean"].astype("string").str.strip().str.upper()
for f in ["Out_of_Period", "Orphan_Hospital", "Invalid_Item", "Negative_Received"]: inv[f] = inv[f].astype(bool)
inv["unmet"] = pd.to_numeric(inv["unmet_demand_qty"], errors="coerce")
inv["stockout"] = np.where(inv["unmet"].notna(), (inv["unmet"] > 0).astype(float), np.nan)   # Stockout Day Flag (source flag not used)
inv["source_flag"] = inv["stockout_flag"].astype("string").str.strip().str.upper().map(
    {"Y": 1, "TRUE": 1, "1": 1, "N": 0, "FALSE": 0, "0": 0})
inv = inv.merge(items[["item_norm", "criticality", "unit_cost_egp", "category", "cold_chain"]], on="item_norm", how="left")
inv["unmet_value_egp"] = inv["unmet"] * inv["unit_cost_egp"]
inv["wastage_qty"] = inv["expired_writeoff_qty"] + inv["damaged_lost_qty"]
inv["wastage_value_egp"] = inv["wastage_qty"] * inv["unit_cost_egp"]
inv_scope = inv[~inv["Orphan_Hospital"] & ~inv["Invalid_Item"]].copy()          # hospital H-A..H-D and items I001-I030
inv_valid = inv_scope[inv_scope["unmet"].notna()].copy()                        # Stockout Rate denominator (8,926)
inv_window = inv_valid[~inv_valid["Out_of_Period"]].copy()                       # 1 Jan - 31 Mar 2026 only (weekly trend, stability)

# ---- purchase orders ----
for col, new in [("order_date", "order"), ("expected_delivery_date", "expected"), ("received_date", "received")]:
    po[new] = parse_mixed_date(po[col])
po["hospital_norm"] = norm_code(po["hospital_id"])
po["item_norm"] = po["item_id"].astype("string").str.strip().str.upper()
po["supplier_norm"] = po["supplier_id"].astype("string").str.strip().str.upper()
po["status"] = po["po_status_clean"].astype("string").str.strip()
po["Out_of_Period"] = ~po["order"].between(WIN_START, WIN_END)
po["Orphan_Hospital"] = ~po["hospital_norm"].isin(HOSPITALS)
po["Invalid_Item"] = ~po["item_norm"].str.match(VALID_ITEM, na=False)
po["Conflicting_PO_ID"] = po["PO_Qty_Conflict"].astype(bool)
# Status_Date_Conflict: status and dates disagree (received without a date, in-transit/rejected with a date, or received before ordered)
is_recv = po["status"].isin(["Received", "Partially Received"])
po["Status_Date_Conflict"] = ((is_recv & po["received"].isna()) | (~is_recv & po["received"].notna())
                              | (po["received"] < po["order"]))
po["qty_received_n"] = pd.to_numeric(po["qty_received_clean"], errors="coerce")
po["po_delay_days"] = (po["received"] - po["expected"]).dt.days
po["on_time"] = np.where(po["po_delay_days"].notna(), (po["po_delay_days"] <= 0).astype(float), np.nan)
po["actual_lead_days"] = (po["received"] - po["order"]).dt.days
po = po.merge(items[["item_norm", "category", "baseline_lead_time_days"]], on="item_norm", how="left")
po["lead_vs_baseline"] = po["actual_lead_days"] - po["baseline_lead_time_days"]
# Received POs with two valid dates (Partially Received counts only with a valid received_date; Rejected excluded)
po_valid = po[is_recv.reindex(po.index) & po["received"].notna() & po["expected"].notna()].copy()
po_supplier = po_valid[po_valid["supplier_norm"] != "S09"].copy()               # S09 = regional DC, not compared

# ---- patient cases ----
cases["hospital_norm"] = norm_code(cases["hospital_id"])
cases["item_norm"] = cases["key_drug_item_id"].astype("string").str.strip().str.upper()
cases["admission"] = parse_mixed_date(cases["admission_date"])
cases["Out_of_Period"] = ~cases["admission"].between(WIN_START, WIN_END)
cases["Orphan_Hospital"] = ~cases["hospital_norm"].isin(HOSPITALS)
cases["Invalid_Item"] = ~cases["item_norm"].str.match(VALID_ITEM, na=False)
cases["severity_n"] = cases["severity_clean"].astype("string")
cases["status"] = cases["treatment_status"].astype("string").str.strip()
cases["shortage_type"] = cases["status"].isin(SHORTAGE_STATUSES)
cases["outcome_n"] = cases["outcome"].astype("string").str.strip().str.title()
cases["icu"] = cases["icu_admission_clean"].map({"Y": 1, "N": 0})
cases["complication_n"] = cases["complication_clean"].map({"Y": 1, "N": 0})
cases["los"] = pd.to_numeric(cases["length_of_stay_days_clean"], errors="coerce")
# treatment delay: raw value (unit suffix 'h' removed) so that 999 and negative values stay visible and are FLAGGED, not deleted
cases["delay_h"] = pd.to_numeric(cases["treatment_delay_hours"].astype("string").str.replace("h", "", regex=False), errors="coerce")
cases["delay_999"] = cases["delay_h"] == 999
cases["delay_negative"] = cases["delay_h"] < 0
_q1, _q3 = cases["delay_h"].quantile([.25, .75]); _iqr = _q3 - _q1
cases["delay_iqr_flag"] = (cases["delay_h"] < _q1 - 1.5 * _iqr) | (cases["delay_h"] > _q3 + 1.5 * _iqr)
cases["delay_outlier"] = cases["delay_999"] | cases["delay_negative"]
cases["is_Died"] = (cases["outcome_n"] == "Died")

# %% [markdown]
# ### S0 guard check — every valid-row count against the Project Plan
# Expected values are the ones written in the Python Statistical Analysis sheet of the Project Plan (approved Data Quality Rules, Scope Rules D).

# %% S0 validity table
_dup = T["Duplicate_Log"]["Table"].value_counts()
c_lead = int(ship["lead_days"].notna().sum()); c_fpk = int(ship["freight_per_kg"].notna().sum())
c_sl = int(ship["shelf_days"].notna().sum())
country_n = ship.loc[ship["lead_days"].notna(), "country_c"].value_counts()
validity = pd.DataFrame([
    ["Late Rate (Delay Days rows)", 46, int(ship["delay_days"].notna().sum())],
    ["Lead Time rows", 45, c_lead],
    ["Freight per Kg rows", 38, c_fpk],
    ["Shelf Life rows (valid expiry date)", 43, c_sl],
    ["Customs x Lead Time rows (S3)", 44, int((ship["customs_days"].notna() & ship["lead_days"].notna()).sum())],
    ["Countries with >=5 lead times (S2 rows)", 41, int(country_n[country_n >= MIN_COUNTRY].sum())],
    ["PO Delay / PO On-Time rows", 1962, len(po_valid)],
    ["PO supplier comparison rows (S09 excluded)", 1961, len(po_supplier)],
    ["Stockout Rate rows (hospital-item-days)", 8926, len(inv_valid)],
    ["Identical copies removed - inventory_daily", 162, int(_dup.get("inventory_daily", 0))],
    ["Identical copies removed - purchase_orders", 19, int(_dup.get("purchase_orders", 0))],
    ["Identical copies removed - patient_cases", 67, int(_dup.get("patient_cases", 0))],
    ["Conflicting po_id groups (first row kept)", 5, int(T["PO_Conflict_Log"]["PO_ID"].astype(str).str.startswith("PO-").sum())],
    ["Treatment delay = 999", 14, int(cases["delay_999"].sum())],
    ["Treatment delay < 0", 14, int(cases["delay_negative"].sum())],
    ["Key drug items I001-I030 with >= MIN_N cases", 19,
     int((cases.loc[~cases["Invalid_Item"], "item_norm"].value_counts() >= MIN_N).sum())],
], columns=["check", "plan_expected", "computed"])
validity["status"] = np.where(validity["plan_expected"] == validity["computed"], "MATCH", "DIFFERENCE")
show(validity, "S0 | Valid-row counts: Project Plan vs this run")
n_diff = int((validity["status"] == "DIFFERENCE").sum())
print(f"\n{len(validity) - n_diff} of {len(validity)} counts match the plan exactly" + ("." if n_diff == 0 else f"; {n_diff} differ and must be explained in the report."))
# %% [markdown]
# ## KPI engine — every KPI of the KPIs Document, recalculated from the cleaned data
# Each KPI follows its *Calculation* and *Rules* column exactly. Every row carries its **valid sample size** and the **excluded count**;
# blanks are never converted to zero and ratios are always `SUM / SUM`, never an average of row ratios.

# %% KPI helpers
KPI = []        # master KPI table
KT = {}         # detail tables reused by the dashboard and the statistics

def add_kpi(layer, kpi, value, unit, n_valid, n_excl, question, note="", ci=(np.nan, np.nan)):
    KPI.append(dict(layer=layer, kpi=kpi, value=value, unit=unit, n_valid=int(n_valid), n_excluded=int(n_excl),
                    ci_low=ci[0], ci_high=ci[1], question=question, note=note))

def share_kpi(layer, kpi, k, n, n_total, question, note=""):
    add_kpi(layer, kpi, k / n * 100 if n else np.nan, "%", n, n_total - n, question, note, tuple(np.multiply(wilson(k, n), 100)))

def rate_table(df, by, flag, label="rate"):
    rows = []
    for key, g in df.groupby(by, dropna=False):
        k, n = int(g[flag].sum()), int(g[flag].notna().sum()); lo, hi = wilson(k, n)
        rows.append({by: key, "n": n, "events": k, label: k / n if n else np.nan, "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows)

# %% KPI shipments layer
L1 = "Shipments"
n_ship = len(ship)
add_kpi(L1, "Total Shipments", n_ship, "lines", n_ship, 0, "Q01", "COUNTROWS; one row = one shipment line (id)")
add_kpi(L1, "Shipment Value USD", ship["value"].sum(), "USD", ship["value"].notna().sum(), ship["value"].isna().sum(),
        "Q01, Q08, Q09", "SUM(line item value); no missing value replaced by zero")

d = ship["delay_days"].dropna()
add_kpi(L1, "Delay Days (median)", d.median(), "days", len(d), n_ship - len(d), "Q04", "delivered - scheduled; <=0 means on time or early")
add_kpi(L1, "Delay Days (mean)", d.mean(), "days", len(d), n_ship - len(d), "Q04")
for lab in ["Late", "On Schedule", "Early"]:
    share_kpi(L1, f"Schedule Status: {lab}", int((ship["schedule_status"] == lab).sum()), len(d), n_ship, "Q04",
              "counts shown with the number of valid date pairs")
lt = ship["lead_days"].dropna()
add_kpi(L1, "Lead Time Days (median)", lt.median(), "days", len(lt), n_ship - len(lt), "Q05, Q06", "recorded - PO sent; both dates must be valid")
add_kpi(L1, "Lead Time Days (mean)", lt.mean(), "days", len(lt), n_ship - len(lt), "Q05, Q06")
cu = ship["customs_days"].dropna()
add_kpi(L1, "Customs Clearance Days (median)", cu.median(), "days", len(cu), n_ship - len(cu), "Q06",
        f"'3 days' and '~6' converted; {int(ship['customs_approx_flag'].sum())} approximate value(s) keep a flag")
add_kpi(L1, "Customs Share of Lead Time (median)", ship["customs_share"].median() * 100, "%", ship["customs_share"].notna().sum(),
        n_ship - ship["customs_share"].notna().sum(), "Q06", "customs days / lead time days")
sl = ship["shelf_days"].dropna()
add_kpi(L1, "Shelf Life at Delivery Days (median)", sl.median(), "days", len(sl), n_ship - len(sl), "Q07",
        "expiry - delivered; month-only expiry text stays NULL")
share_kpi(L1, "Expired on Arrival (shelf life < 0)", int((sl < 0).sum()), len(sl), n_ship, "Q07", "listed for review, not deleted")
insp_valid = ship["inspection"].notna()
share_kpi(L1, "Inspection Acceptance Rate", int((ship["inspection"] == "Accepted").sum()), int(insp_valid.sum()), n_ship, "Q07",
          f"raw variants mapped first; {int((~insp_valid).sum())} blank results excluded; {int(ship['accepted_with_remarks'].sum())} 'accepted with remarks'")

vend = ship[["vendor", "value"]].dropna().copy(); vend["vendor"] = vend["vendor"].astype(str).str.strip()
vend["vendor_group"] = np.where(vend["vendor"].map(vend["vendor"].value_counts()) >= MIN_VENDOR, vend["vendor"], "Other")
vendor_share = (vend.groupby("vendor_group")["value"].agg(shipments="count", value_usd="sum").sort_values("value_usd", ascending=False).reset_index())
vendor_share["vendor_value_share_%"] = vendor_share["value_usd"] / vendor_share["value_usd"].sum() * 100
vendor_share["cumulative_%"] = vendor_share["vendor_value_share_%"].cumsum()
KT["vendor_share"] = vendor_share
top = vendor_share.iloc[0]
add_kpi(L1, "Vendor Value Share (top vendor)", top["vendor_value_share_%"], "%", len(vend), n_ship - len(vend), "Q08",
        f"{top['vendor_group']}; vendors with < {MIN_VENDOR} shipments grouped as Other")
add_kpi(L1, "Vendor Concentration HHI", float(((vendor_share["vendor_value_share_%"] / 100) ** 2).sum()), "index", len(vend), n_ship - len(vend), "Q08")

up = (ship.groupby("molecule/test type")["unit_price_n"].agg(shipments="count", min="min", median="median", max="max").reset_index()
      .rename(columns={"molecule/test type": "molecule_or_test"}).sort_values("shipments", ascending=False))
KT["unit_price"] = up
add_kpi(L1, "Unit Price (median, most frequent molecule)", up.iloc[0]["median"], "USD/unit", int(ship["unit_price_n"].notna().sum()),
        int(ship["unit_price_n"].isna().sum()), "Q09", f"{up.iloc[0]['molecule_or_test']}; compared within the same molecule only")

fv = ship[ship["freight"].notna()]
add_kpi(L1, "Freight/Value", fv["freight"].sum() / fv["value"].sum() * 100, "%", len(fv), n_ship - len(fv), "Q10",
        "SUM(freight)/SUM(value) on rows where freight is numeric")
iv = ship[ship["insurance"].notna()]
add_kpi(L1, "Insurance/Value", iv["insurance"].sum() / iv["value"].sum() * 100, "%", len(iv), n_ship - len(iv), "Q10",
        "SUM(insurance)/SUM(value) on rows where insurance is numeric")
fk = ship[ship["freight_per_kg"].notna()]
add_kpi(L1, "Freight per Kg (SUM freight / SUM kg)", fk["freight"].sum() / fk["weight"].sum(), "USD/kg", len(fk), n_ship - len(fk), "Q11",
        "no division by zero or missing weight; excluded count recorded")
add_kpi(L1, "Freight per Kg (median of rows)", fk["freight_per_kg"].median(), "USD/kg", len(fk), n_ship - len(fk), "Q11")

KT["by_country"] = (ship.groupby("country_c").agg(shipments=("id", "count"), value_usd=("value", "sum"),
                    lead_median=("lead_days", "median"), lead_n=("lead_days", "count")).reset_index())
_fc = ship[ship["freight"].notna()].groupby("country_c").agg(freight=("freight", "sum"), val=("value", "sum")).reset_index()
_fc["freight_value_%"] = _fc["freight"] / _fc["val"] * 100
_ic = ship.groupby("country_c").agg(ins=("insurance", "sum"), val_all=("value", "sum")).reset_index()
_ic["insurance_value_%"] = _ic["ins"] / _ic["val_all"] * 100
KT["cost_by_country"] = _fc[["country_c", "freight_value_%"]].merge(_ic[["country_c", "insurance_value_%"]], on="country_c", how="outer")
KT["freight_by_mode"] = ship[ship["freight_per_kg"].notna()].groupby("shipment mode")["freight_per_kg"].agg(["count", "median", "min", "max"]).reset_index()

# %% KPI hospital layer - purchase orders
L2 = "Hospital layer"
n_po = len(po)
n_ok = int(po_valid["on_time"].sum())
add_kpi(L2, "PO On-Time Rate", n_ok / len(po_valid) * 100, "%", len(po_valid), n_po - len(po_valid), "Q12",
        "received <= expected / valid received POs; unreceived orders are not counted as late", tuple(np.multiply(wilson(n_ok, len(po_valid)), 100)))
hist_w = po_supplier.merge(suppliers[["supplier_id", "historical_on_time_rate"]], left_on="supplier_norm", right_on="supplier_id", how="left")
add_kpi(L2, "Historical On-Time Rate (weighted benchmark)", hist_w["historical_on_time_rate"].mean() * 100, "%", len(hist_w), 0, "Q12",
        "suppliers.historical_on_time_rate weighted by valid POs (S09 excluded)")
fill_rows = po[po["qty_received_n"].notna()]
add_kpi(L2, "PO Fill Ratio", fill_rows["qty_received_n"].sum() / fill_rows["qty_ordered"].sum() * 100, "%", len(fill_rows), n_po - len(fill_rows), "Q12",
        "SUM(qty_received)/SUM(qty_ordered); blank qty_received excluded and counted")
dl = po_valid["po_delay_days"]
add_kpi(L2, "PO Delay Days (median)", dl.median(), "days", len(dl), n_po - len(dl), "Q13", "received - expected; positive = late")
add_kpi(L2, "PO Delay Days (mean)", dl.mean(), "days", len(dl), n_po - len(dl), "Q13")
add_kpi(L2, "PO Delay Days (P90)", dl.quantile(.9), "days", len(dl), n_po - len(dl), "Q13")
lead_ok = po_valid[po_valid["order"].notna() & ~po_valid["Status_Date_Conflict"] & po_valid["baseline_lead_time_days"].notna()].copy()
add_kpi(L2, "Actual PO Lead Time (median)", lead_ok["actual_lead_days"].median(), "days", len(lead_ok), n_po - len(lead_ok), "Q14",
        "received - order; rows with received before ordered are Status_Date_Conflict and excluded")
add_kpi(L2, "Lead Time vs Baseline (median)", lead_ok["lead_vs_baseline"].median(), "days", len(lead_ok), n_po - len(lead_ok), "Q14",
        "actual lead time - items.baseline_lead_time_days")
KT["po_status"] = po["status"].value_counts().rename_axis("status").reset_index(name="rows")
_sup = po_supplier.merge(suppliers[["supplier_id", "supplier_name", "historical_on_time_rate"]], left_on="supplier_norm", right_on="supplier_id", how="left")
rows = []
for sid, g in _sup.groupby("supplier_norm"):
    k, n = int(g["on_time"].sum()), len(g); lo, hi = wilson(k, n); qf = g[g["qty_received_n"].notna()]
    rows.append({"supplier_id": sid, "n": n, "on_time": k, "actual_rate": k / n, "ci_low": lo, "ci_high": hi,
                 "historical_rate": g["historical_on_time_rate"].iloc[0], "delay_median": g["po_delay_days"].median(),
                 "fill_ratio": qf["qty_received_n"].sum() / qf["qty_ordered"].sum() if len(qf) else np.nan})
KT["supplier"] = pd.DataFrame(rows)
KT["lead_vs_baseline_cat"] = (lead_ok.groupby("category")["lead_vs_baseline"].agg(n="count", median="median").reset_index()
                              .query("n >= 5").sort_values("median"))

# %% KPI hospital layer - inventory
fs = int(inv_valid["stockout"].sum())
share_kpi(L2, "Stockout Rate (all valid rows)", fs, len(inv_valid), len(inv), "Q15",
          "unmet_demand_qty > 0 over hospital-item-days with a valid record; the source stockout_flag is not used")
share_kpi(L2, "Stockout Rate (1 Jan - 31 Mar 2026 only)", int(inv_window["stockout"].sum()), len(inv_window), len(inv), "Q15",
          "same rule after excluding Out_of_Period rows")
add_kpi(L2, "Unmet Demand EGP (estimate)", inv_valid["unmet_value_egp"].sum(), "EGP", int(inv_valid["unmet_value_egp"].notna().sum()),
        len(inv) - int(inv_valid["unmet_value_egp"].notna().sum()), "Q16", "unmet qty x items.unit_cost_egp; an estimate, not a confirmed loss")
add_kpi(L2, "Wastage Value EGP (estimate)", inv_scope["wastage_value_egp"].sum(), "EGP", int(inv_scope["wastage_value_egp"].notna().sum()),
        len(inv) - int(inv_scope["wastage_value_egp"].notna().sum()), "Q16", "(expired + damaged/lost) x unit cost; an estimate")
KT["stock_hospital"] = rate_table(inv_valid, "hospital_norm", "stockout", "stockout_rate")
KT["stock_crit"] = rate_table(inv_valid, "criticality", "stockout", "stockout_rate")
_w = inv_window.copy(); _w["week_start"] = _w["date_clean"].dt.to_period("W-SUN").dt.start_time
KT["weekly"] = _w.groupby("week_start")["stockout"].agg(stockouts="sum", n="count", rate="mean").reset_index()
KT["unmet_top10"] = (inv_valid.groupby("item_norm").agg(unmet_qty=("unmet", "sum"), unmet_value_egp=("unmet_value_egp", "sum"))
                     .sort_values("unmet_value_egp", ascending=False).reset_index())
KT["unmet_top10"]["cum_share_%"] = KT["unmet_top10"]["unmet_value_egp"].cumsum() / KT["unmet_top10"]["unmet_value_egp"].sum() * 100
KT["unmet_top10"] = KT["unmet_top10"].head(10)
KT["wastage_cat"] = (inv_scope.groupby(["category", "cold_chain"]).agg(wastage_value_egp=("wastage_value_egp", "sum")).reset_index())
_u = inv_valid.groupby(["category", "cold_chain"]).agg(unmet_value_egp=("unmet_value_egp", "sum")).reset_index()
KT["wastage_cat"] = KT["wastage_cat"].merge(_u, on=["category", "cold_chain"], how="outer").fillna(0).sort_values("wastage_value_egp", ascending=False)
_cmp = inv[inv["unmet"].notna() & inv["source_flag"].notna()]
KT["flag_compare"] = pd.crosstab(_cmp["stockout"].astype(int).rename("recomputed (unmet>0)"), _cmp["source_flag"].astype(int).rename("source flag"))

# %% KPI hospital layer - patient cases
nc = len(cases)
dv = cases[cases["delay_h"].notna()]
add_kpi(L2, "Treatment Delay Hours (median, all statuses)", dv["delay_h"].median(), "hours", len(dv), nc - len(dv), "Q17",
        "descriptive only; 999 and negative values are flagged and kept (median is robust)")
add_kpi(L2, "Treatment Delay Hours (mean, all statuses)", dv["delay_h"].mean(), "hours", len(dv), nc - len(dv), "Q17",
        "the mean is pulled up by the flagged 999 values - read the median")
KT["delay_status"] = (dv.groupby("status")["delay_h"].agg(n="count", median="median", mean="mean",
                      q1=lambda x: x.quantile(.25), q3=lambda x: x.quantile(.75)).reset_index())
dr = cases[cases["outcome_n"].isin(["Died", "Recovered"])]
share_kpi(L2, "Death Share (Died / (Died + Recovered))", int(dr["is_Died"].sum()), len(dr), nc, "Q18", "descriptive; hospital layer is synthetic")
icu = cases[cases["icu"].notna()]
share_kpi(L2, "ICU Admission Share", int(icu["icu"].sum()), len(icu), nc, "Q18")
cmp_ = cases[cases["complication_n"].notna()]
share_kpi(L2, "Complication Share", int(cmp_["complication_n"].sum()), len(cmp_), nc, "Q18")
add_kpi(L2, "Length of Stay Days (median)", cases["los"].median(), "days", int(cases["los"].notna().sum()), int(cases["los"].isna().sum()), "Q18")

def outcome_table(g):
    d_ = g[g["outcome_n"].isin(["Died", "Recovered"])]; k = int(d_["is_Died"].sum()); lo, hi = wilson(k, len(d_))
    return pd.Series({"cases": len(g), "died_recovered_n": len(d_), "deaths": k, "death_share": k / len(d_) if len(d_) else np.nan,
                      "death_ci_low": lo, "death_ci_high": hi, "icu_share": g["icu"].mean(), "complication_share": g["complication_n"].mean(),
                      "los_median": g["los"].median()})
KT["outcome_status"] = cases.groupby("status").apply(outcome_table).reset_index()
_ds = dr[dr["severity_n"].notna()]
KT["death_sev_status"] = (_ds.groupby(["severity_n", "status"]).apply(lambda g: pd.Series({
    "n": len(g), "deaths": int(g["is_Died"].sum()), "death_share": g["is_Died"].mean(),
    "ci_low": wilson(int(g["is_Died"].sum()), len(g))[0], "ci_high": wilson(int(g["is_Died"].sum()), len(g))[1]})).reset_index())
_pool = _ds.assign(group=np.where(_ds["shortage_type"], "Shortage-type", np.where(_ds["status"] == REFERENCE_STATUS, "Given on time", "Other statuses")))
KT["death_sev_group"] = _pool.groupby(["severity_n", "group"])["is_Died"].agg(n="count", deaths="sum", death_share="mean").reset_index()

n_sd = int((cases["status"] == "Delayed - stock unavailable").sum())
share_kpi(L2, "Stock-Related Delay Share (all cases)", n_sd, int(cases["status"].notna().sum()), nc, "Q19", "share of 'Delayed - stock unavailable'")
n_sh = int(cases["shortage_type"].sum())
share_kpi(L2, "Shortage-Type Case Share (all cases)", n_sh, int(cases["status"].notna().sum()), nc, "Q20",
          "Delayed - stock unavailable + Substitute used + Not given ('Not given - transferred' is never shortage-type)")

item_stock = inv_valid.groupby("item_norm")["stockout"].agg(stockout_rate="mean", inv_days="count")
_c = cases[~cases["Invalid_Item"]].copy(); _c["delayed_stock"] = (_c["status"] == "Delayed - stock unavailable")
item_cases = _c.groupby("item_norm")["delayed_stock"].agg(delayed_stock_cases="sum", case_n="count")
item_cases["delayed_stock_share"] = item_cases["delayed_stock_cases"] / item_cases["case_n"]
item_cases[["share_ci_low", "share_ci_high"]] = [wilson(k, n) for k, n in zip(item_cases["delayed_stock_cases"], item_cases["case_n"])]
KT["item_all"] = item_cases.join(item_stock, how="left").reset_index()
KT["item"] = KT["item_all"][KT["item_all"]["case_n"] >= MIN_N].dropna(subset=["stockout_rate"]).sort_values("stockout_rate", ascending=False)

def share_by(df, col):
    rows = []
    for key, g in df.groupby(col):
        k, n = int(g["shortage_type"].sum()), len(g); lo, hi = wilson(k, n)
        rows.append({col: key, "cases": n, "shortage_type_cases": k, "shortage_share": k / n, "ci_low": lo, "ci_high": hi})
    t = pd.DataFrame(rows); t["meets_MIN_N"] = t["cases"] >= MIN_N
    return t.sort_values("shortage_share", ascending=False)
_cs = cases[cases["status"].notna() & ~cases["Orphan_Hospital"]]
KT["share_diag"] = share_by(_cs, "diagnosis_clean")
KT["share_hosp"] = share_by(_cs, "hospital_norm")

# %% KPI project data-quality KPIs
L3 = "Project data-quality KPIs"
raw_n = {}
for tab, df_, key in [("inventory_daily", inv, "inventory"), ("purchase_orders", po, "po"), ("patient_cases", cases, "cases")]:
    removed = int((T["Duplicate_Log"]["Table"] == tab).sum())
    conflicts = int(T["PO_Conflict_Log"]["PO_ID"].astype(str).str.startswith("PO-").sum()) if tab == "purchase_orders" else 0
    raw_n[tab] = dict(raw_rows=len(df_) + removed + conflicts, exact_duplicates_removed=removed, po_id_conflicts_removed=conflicts, clean_rows=len(df_))
raw_n["shipments"] = dict(raw_rows=len(ship), exact_duplicates_removed=0, po_id_conflicts_removed=0, clean_rows=len(ship))
recon = pd.DataFrame(raw_n).T.reset_index().rename(columns={"index": "table"})
recon["difference"] = recon["raw_rows"] - recon["clean_rows"] - recon["exact_duplicates_removed"] - recon["po_id_conflicts_removed"]
recon["explained"] = np.where(recon["difference"] == 0, "100% explained", "UNEXPLAINED")
KT["recon"] = recon
add_kpi(L3, "PK04 Before/after reconciliation explained", (recon["explained"] == "100% explained").mean() * 100, "%", len(recon), 0, "-",
        "raw rows = clean rows + identical copies removed + conflicting po_id rows removed (target 100%)")
MANDATORY = {
    "Shipments": (ship, ["id", "country_c", "vendor", "value", "scheduled", "delivered", "recorded"]),
    "Inventory": (inv, ["date_clean", "hospital_norm", "item_norm", "requested_qty", "dispensed_qty", "unmet", "expired_writeoff_qty", "damaged_lost_qty"]),
    "Purchase orders": (po, ["po_id", "order", "expected", "hospital_norm", "item_norm", "supplier_norm", "qty_ordered", "status"]),
    "Patient cases": (cases, ["case_id", "hospital_norm", "admission", "diagnosis_clean", "severity_n", "key_drug_item_id", "treatment_status", "outcome"]),
}
comp_rows, cells_ok, cells_all = [], 0, 0
for tab, (df_, cols) in MANDATORY.items():
    ok = int(df_[cols].notna().sum().sum()); tot = df_[cols].size; cells_ok += ok; cells_all += tot
    comp_rows.append({"table": tab, "mandatory_columns": len(cols), "non_null_cells": ok, "total_cells": tot, "completeness_%": ok / tot * 100,
                      "weakest_column": df_[cols].notna().mean().idxmin(), "weakest_%": df_[cols].notna().mean().min() * 100})
KT["completeness"] = pd.DataFrame(comp_rows)
add_kpi(L3, "PK08 Data completeness after cleaning", cells_ok / cells_all * 100, "%", cells_all, cells_all - cells_ok, "-",
        "non-null / total cells over the mandatory columns listed in the table below (target >= 98%, assumption)")
dups_after = (int(ship.drop(columns=["source_row"]).astype(str).duplicated().sum()) + int(inv.drop(columns=["source_row"]).astype(str).duplicated().sum())
              + int(po["po_id"].duplicated().sum()) + int(cases["case_id"].duplicated().sum()))
tot_clean = len(ship) + len(inv) + len(po) + len(cases)
add_kpi(L3, "PK09 Duplicate rate after cleaning", dups_after / tot_clean * 100, "%", tot_clean, dups_after, "-",
        "identical rows (shipments, inventory) and repeated keys (po_id, case_id) left in the clean layer (target 0%)")
_rem = recon["exact_duplicates_removed"].sum() + recon["po_id_conflicts_removed"].sum()
add_kpi(L3, "PK09 Duplicate rate before cleaning (info)", _rem / recon["raw_rows"].sum() * 100, "%", int(recon["raw_rows"].sum()), int(_rem), "-",
        "rows removed / raw rows")

kpi_table = pd.DataFrame(KPI)

# %% KPI print results
def fmt(v):
    return "" if pd.isna(v) else (f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}")

for layer in [L1, L2, L3]:
    t = kpi_table[kpi_table["layer"] == layer].copy()
    t["value"] = t["value"].map(fmt)
    t["95% CI"] = [f"[{a:.1f} ; {b:.1f}]" if pd.notna(a) else "" for a, b in zip(kpi_table.loc[t.index, "ci_low"], kpi_table.loc[t.index, "ci_high"])]
    show(t[["kpi", "value", "unit", "n_valid", "n_excluded", "95% CI", "question", "note"]], f"KPI RESULTS | {layer}")

# %% KPI detail tables
show(KT["vendor_share"], "Q08 Vendor Value Share (Pareto)")
show(KT["unit_price"].head(8), "Q09 Unit Price by molecule / test type (compare within the same molecule only)", 3)
show(KT["by_country"], "Q05 Shipments and lead time by country", 1)
show(KT["supplier"], "Q12 / Q13 Supplier on-time rate vs historical benchmark, delay and fill ratio (S09 excluded)", 3)
show(KT["po_status"], "Q13 PO status counts")
show(KT["stock_hospital"], "Q15 Stockout Rate by hospital", 4)
show(KT["stock_crit"], "Q15 Stockout Rate by criticality", 4)
show(KT["unmet_top10"], "Q16 Top-10 items by estimated unmet-demand value (EGP)", 1)
show(KT["wastage_cat"].head(10), "Q16 Wastage and unmet value by category and cold-chain flag (EGP, estimate)", 0)
show(KT["delay_status"], "Q17 Treatment delay hours by treatment status", 2)
show(KT["outcome_status"], "Q18 Outcomes by treatment status (shares are descriptive, no causal claim)", 3)
show(KT["death_sev_status"], "Q18 Shortage Mortality: death share by severity and treatment status", 3)
show(KT["item"].head(12), "Q19 Stock-Related Delay Share per key drug item next to the item's Stockout Rate (items with >= MIN_N cases)", 3)
show(KT["share_diag"], "Q20 Shortage-Type Case Share by diagnosis", 3)
show(KT["share_hosp"], "Q20 Shortage-Type Case Share by hospital", 3)
show(KT["recon"], "PK04 Before/after row reconciliation")
show(KT["completeness"], "PK08 Data completeness (mandatory columns)", 1)
# %% [markdown]
# ## Dashboard — 5 pages, 38 visuals (printed here and saved to `outputs/dashboard/`)
# Page 1 Executive Overview (5) · Page 2 Delivery & Cycle Time (7) · Page 3 Suppliers & Cost (8) · Page 4 Purchase Orders & Inventory (9) · Page 5 Case Impact & Decision Quality (9).
# Every visual title starts with the question it answers (Q01–Q21). Charts show the valid sample size; flagged rows are kept and named.

# %% Dashboard helpers
VISUALS = {}                        # page -> number of visuals actually drawn

_PAGE = {"fig": None, "n": 0}

def add(spec):
    """Add one dashboard visual and count it (the counter is checked against the plan on every page)."""
    _PAGE["n"] += 1
    return _PAGE["fig"].add_subplot(spec)

def new_page(title, subtitle, counts, figsize, height_ratios=None):
    """counts = visuals per row, e.g. [3, 4]; every row gets its own grid so labels never collide."""
    fig = plt.figure(figsize=figsize); _PAGE["fig"], _PAGE["n"] = fig, 0
    fig.suptitle(title, x=0.01, ha="left", fontsize=15, fontweight="bold", color=NAVY, y=0.995)
    fig.text(0.01, 0.945, subtitle, fontsize=8.5, color=GREY, ha="left")
    hr = height_ratios or [1] * len(counts); top, bottom, gap = 0.88, 0.07, 0.10
    total = top - bottom - gap * (len(counts) - 1); y = top; rows = []
    for r, k in enumerate(counts):
        h = total * hr[r] / sum(hr)
        g = fig.add_gridspec(1, k, left=0.055, right=0.985, top=y, bottom=y - h, wspace=0.62 if k > 1 else 0)
        rows.append([g[0, c] for c in range(k)]); y -= h + gap
    return fig, rows

def finish(fig, page, name, count):
    assert _PAGE["n"] == count, f"{page}: drew {_PAGE['n']} visuals, plan says {count}"
    VISUALS[page] = _PAGE["n"]
    fig.savefig(DASH / f"{name}.png", dpi=130, bbox_inches="tight")
    plt.show()

def boxplot(ax, data, labels, **kw):
    """Box plot that works with old and new matplotlib (the `labels` keyword was renamed)."""
    bp = ax.boxplot(data, **kw)
    ax.set_xticks(range(1, len(labels) + 1)); ax.set_xticklabels(labels)
    return bp

def label_bars(ax, bars, fmt="{:.1f}", pad=0.01, horizontal=False):
    for b in bars:
        v = b.get_width() if horizontal else b.get_height()
        if pd.isna(v): continue
        if horizontal: ax.text(v + pad, b.get_y() + b.get_height() / 2, fmt.format(v), va="center", fontsize=7)
        else: ax.text(b.get_x() + b.get_width() / 2, v + pad, fmt.format(v), ha="center", va="bottom", fontsize=7)

def kpi_value(name):
    return kpi_table.loc[kpi_table["kpi"] == name, "value"].iloc[0]

# %% Dashboard page 1 - Executive Overview
fig, gs = new_page("Page 1 · Executive Overview", "Headline KPIs of the shipment layer and the hospital layer (valid rows only; synthetic hospital layer)", [1, 4], (15, 7.6), height_ratios=[1, 2.4])
ax = add(gs[0][0]); ax.axis("off"); ax.set_title("Q01 · Headline KPIs", loc="left")
cards = [("Total Shipments", f"{kpi_value('Total Shipments'):,.0f}", "lines (46 valid)"),
         ("Shipment Value", f"${kpi_value('Shipment Value USD') / 1e6:,.2f}M", "SUM(line item value)"),
         ("PO On-Time Rate", f"{kpi_value('PO On-Time Rate'):.1f}%", f"vs {kpi_value('Historical On-Time Rate (weighted benchmark)'):.1f}% historical"),
         ("Stockout Rate", f"{kpi_value('Stockout Rate (all valid rows)'):.1f}%", "8,926 hospital-item-days"),
         ("Death Share", f"{kpi_value('Death Share (Died / (Died + Recovered))'):.1f}%", "Died / (Died+Recovered)"),
         ("Shortage-Type Cases", f"{kpi_value('Shortage-Type Case Share (all cases)'):.1f}%", "of all cases")]
for i, (t, v, s) in enumerate(cards):
    x0 = i / len(cards) + 0.005
    ax.add_patch(plt.Rectangle((x0, 0.05), 1 / len(cards) - 0.015, 0.9, transform=ax.transAxes, fc="#EEF3F8", ec="#D3DEE9", lw=1))
    ax.text(x0 + 0.5 / len(cards) - 0.0075, 0.66, v, transform=ax.transAxes, ha="center", fontsize=19, fontweight="bold", color=NAVY)
    ax.text(x0 + 0.5 / len(cards) - 0.0075, 0.38, t, transform=ax.transAxes, ha="center", fontsize=9, fontweight="bold")
    ax.text(x0 + 0.5 / len(cards) - 0.0075, 0.18, s, transform=ax.transAxes, ha="center", fontsize=7.5, color=GREY)

ax = add(gs[1][0]); s = KT["supplier"]; x = np.arange(len(s))
ax.bar(x - 0.2, s["actual_rate"] * 100, 0.4, color=TEAL, label="Actual"); ax.bar(x + 0.2, s["historical_rate"] * 100, 0.4, color=GREY, label="Historical")
ax.set_xticks(x); ax.set_xticklabels(s["supplier_id"]); ax.set_ylim(50, 100); ax.set_ylabel("On-time rate %"); ax.legend(fontsize=7, frameon=False)
ax.set_title("Q12 · PO On-Time Rate vs historical (S01-S08)", loc="left")
ax = add(gs[1][1]); h = KT["stock_hospital"]
ax.bar(h["hospital_norm"], h["stockout_rate"] * 100, color=NAVY, yerr=[(h["stockout_rate"] - h["ci_low"]) * 100, (h["ci_high"] - h["stockout_rate"]) * 100], capsize=3)
ax.set_ylabel("Stockout rate %"); ax.set_title("Q15 · Stockout Rate by hospital (95% CI)", loc="left")
for i, (r, n) in enumerate(zip(h["stockout_rate"], h["n"])): ax.text(i, 1, f"n={n:,}", ha="center", color="white", fontsize=7)
ax = add(gs[1][2]); dd = KT["share_diag"].sort_values("shortage_share").tail(8)
bars = ax.barh(dd["diagnosis_clean"].str[:16], dd["shortage_share"] * 100, color=ORANGE); label_bars(ax, bars, "{:.1f}%", 0.4, True)
ax.set_xlabel("% of cases"); ax.set_title("Q20 · Shortage-type case share by diagnosis (top 8)", loc="left")
ax = add(gs[1][3]); wc = KT["wastage_cat"].head(6).iloc[::-1]; y = np.arange(len(wc))
ax.barh(y + 0.2, wc["unmet_value_egp"] / 1e3, 0.4, color=RED, label="Unmet demand"); ax.barh(y - 0.2, wc["wastage_value_egp"] / 1e3, 0.4, color=GREEN, label="Wastage")
ax.set_yticks(y); ax.set_yticklabels(wc["category"]); ax.set_xlabel("EGP thousand (estimate)"); ax.legend(fontsize=7, frameon=False, loc="lower right")
ax.set_title("Q16 · Estimated unmet demand vs wastage", loc="left")
finish(fig, "Page 1 Executive Overview", "page1_executive_overview", 5)

# %% Dashboard page 2 - Delivery & Cycle Time
fig, gs = new_page("Page 2 · Delivery & Cycle Time", "Shipment layer, 46 lines. Delay Days, Lead Time, Customs and Shelf Life (valid sample size in every title).", [3, 4], (15, 8.6))
ax = add(gs[0][0]); cnt = ship["schedule_status"].value_counts().reindex(["Late", "On Schedule", "Early"]).fillna(0)
bars = ax.bar(cnt.index, cnt.values, color=[RED, TEAL, ORANGE]); label_bars(ax, bars, "{:.0f}", 0.5)
ax.set_title("Q04 · Schedule Status (46 valid date pairs)", loc="left"); ax.set_ylabel("Shipments")
ax = add(gs[0][1]); ax.hist(ship["delay_days"].dropna(), bins=range(-12, 4), color=NAVY, edgecolor="white")
ax.axvline(0, color=RED, ls="--", lw=1); ax.set_title("Q04 · Delay Days distribution (0 = on schedule)", loc="left"); ax.set_xlabel("days"); ax.set_ylabel("Shipments")
ax = add(gs[0][2]); ax.hist(lt, bins=12, color=TEAL, edgecolor="white"); ax.axvline(lt.median(), color=NAVY, ls="--", lw=1.2)
ax.text(lt.median() + 3, ax.get_ylim()[1] * .9, f"median {lt.median():.0f} d", fontsize=8, color=NAVY)
ax.set_title(f"Q05 · Lead Time Days (n={len(lt)})", loc="left"); ax.set_xlabel("days")
ax = add(gs[1][0]); lc = ship.dropna(subset=["lead_days"]).copy()
lc["grp"] = np.where(lc["country_c"].map(lc["country_c"].value_counts()) >= MIN_COUNTRY, lc["country_c"], "Other")
order = lc.groupby("grp")["lead_days"].median().sort_values().index.tolist()
boxplot(ax, [lc.loc[lc["grp"] == g, "lead_days"] for g in order], labels=[f"{g}\n(n={int((lc['grp'] == g).sum())})" for g in order], patch_artist=True,
           boxprops=dict(facecolor="#CFE8E4"), medianprops=dict(color=NAVY))
ax.tick_params(axis="x", labelsize=6.5); ax.set_title("Q05 · Lead Time by country (n>=5)", loc="left"); ax.set_ylabel("days")
ax = add(gs[1][1]); sc = ship.dropna(subset=["customs_days", "lead_days"])
ax.scatter(sc.loc[~sc["customs_approx_flag"], "customs_days"], sc.loc[~sc["customs_approx_flag"], "lead_days"], color=NAVY, s=22, label="exact")
ax.scatter(sc.loc[sc["customs_approx_flag"], "customs_days"], sc.loc[sc["customs_approx_flag"], "lead_days"], color=ORANGE, s=40, marker="D", label="approximate (~)")
ax.set_xlabel("Customs clearance days"); ax.set_ylabel("Lead time days"); ax.legend(fontsize=7, frameon=False)
ax.set_title(f"Q06 · Customs vs Lead Time (n={len(sc)})", loc="left")
ax = add(gs[1][2]); ax.hist(sl, bins=14, color=GREEN, edgecolor="white"); ax.axvline(0, color=RED, ls="--", lw=1.2)
ax.set_title(f"Q07 · Shelf Life at Delivery (n={len(sl)}, {int((sl < 0).sum())} expired)", loc="left"); ax.set_xlabel("days")
ax = add(gs[1][3]); ins = ship["receiving_inspection_result"].map(map_inspection).fillna("Blank (excluded)").value_counts()
ax.pie(ins.values, labels=[f"{k}\n{v}" for k, v in ins.items()], colors=[TEAL, GREY, ORANGE][:len(ins)], wedgeprops=dict(width=0.42, edgecolor="white"), textprops=dict(fontsize=8), startangle=90)
ax.set_title("Q07 · Receiving inspection", loc="left")
finish(fig, "Page 2 Delivery & Cycle Time", "page2_delivery_cycle_time", 7)

# %% Dashboard page 3 - Suppliers & Cost
fig, gs = new_page("Page 3 · Suppliers & Cost", "Vendor concentration, price, freight and insurance (shipments) and supplier performance (purchase orders, S09 excluded)", [4, 4], (15, 8.6))
ax = add(gs[0][0]); vs = KT["vendor_share"]
ax.bar(range(len(vs)), vs["vendor_value_share_%"], color=NAVY); ax.set_xticks(range(len(vs))); ax.set_xticklabels([v.title()[:12] for v in vs["vendor_group"]], rotation=45, ha="right", fontsize=6.5)
ax2 = ax.twinx(); ax2.plot(range(len(vs)), vs["cumulative_%"], color=ORANGE, marker="o", ms=3); ax2.set_ylim(0, 105); ax2.spines["right"].set_visible(True)
ax.set_ylabel("Value share %"); ax.set_title(f"Q08 · Vendor Pareto (HHI {((vs['vendor_value_share_%'] / 100) ** 2).sum():.2f})", loc="left")
ax = add(gs[0][1]); upm = KT["unit_price"].query("shipments >= 2").sort_values("median")
bars = ax.barh([m[:24] for m in upm["molecule_or_test"]], upm["median"], color=TEAL); label_bars(ax, bars, "{:.2f}", 0.01, True)
ax.set_xscale("log"); ax.set_xlabel("Median unit price USD (log)"); ax.tick_params(axis="y", labelsize=6.5); ax.set_title("Q09 · Unit Price within molecule (n>=2)", loc="left")
ax = add(gs[0][2]); ax.scatter(fk["weight"], fk["freight"], color=NAVY, s=22)
sl_ = stats.linregress(np.log(fk["weight"]), np.log(fk["freight"])); xs = np.linspace(fk["weight"].min(), fk["weight"].max(), 100)
ax.plot(xs, np.exp(sl_.intercept) * xs ** sl_.slope, color=ORANGE); ax.set_xscale("log"); ax.set_yscale("log")
ax.set_xlabel("Weight kg (log)"); ax.set_ylabel("Freight USD (log)"); ax.set_title(f"Q10 · Freight vs Weight (n={len(fk)}, R²={sl_.rvalue ** 2:.2f})", loc="left")
ax = add(gs[0][3]); fpk = fk["freight_per_kg"]; q1_, q3_ = fpk.quantile([.25, .75]); hi_ = q3_ + 1.5 * (q3_ - q1_)
ax.hist(np.log10(fpk), bins=14, color="#F6E3BF", edgecolor="white"); ax.axvline(np.log10(fpk.median()), color=NAVY, ls="--", lw=1.2)
ax.axvline(np.log10(hi_), color=RED, ls=":", lw=1.2); ax.set_xlabel("log10 USD per kg"); ax.set_ylabel("Shipments")
ax.set_title(f"Q11 · Freight per Kg (n={len(fpk)}, {int((fpk > hi_).sum())} above IQR fence)", loc="left")
ax = add(gs[1][0]); cc = KT["cost_by_country"].fillna(0); x = np.arange(len(cc))
ax.bar(x - 0.2, cc["freight_value_%"], 0.4, color=ORANGE, label="Freight/Value"); ax.bar(x + 0.2, cc["insurance_value_%"], 0.4, color=GREY, label="Insurance/Value")
ax.set_xticks(x); ax.set_xticklabels(cc["country_c"], rotation=40, ha="right", fontsize=6.5); ax.set_ylabel("% of value"); ax.legend(fontsize=7, frameon=False)
ax.set_title("Q10 · Freight/Value, Insurance/Value", loc="left")
ax = add(gs[1][1]); s = KT["supplier"].sort_values("actual_rate"); y = np.arange(len(s))
ax.errorbar(s["actual_rate"] * 100, y, xerr=[(s["actual_rate"] - s["ci_low"]) * 100, (s["ci_high"] - s["actual_rate"]) * 100], fmt="o", color=TEAL, capsize=3, label="Actual (95% CI)")
ax.scatter(s["historical_rate"] * 100, y, marker="|", s=180, color=RED, label="Historical"); ax.set_yticks(y); ax.set_yticklabels(s["supplier_id"])
ax.set_xlabel("On-time rate %"); ax.legend(fontsize=7, frameon=False, loc="upper left"); ax.set_title("Q12 · Supplier on-time vs historical", loc="left")
ax = add(gs[1][2]); s = KT["supplier"]
bars = ax.bar(s["supplier_id"], s["fill_ratio"] * 100, color=GREEN); label_bars(ax, bars, "{:.1f}", 0.3); ax.set_ylim(80, 102); ax.set_ylabel("Fill ratio %")
ax.tick_params(axis="x", labelsize=7); ax.set_title("Q12 · PO Fill Ratio by supplier", loc="left")
ax = add(gs[1][3]); sup_ids = sorted(po_supplier["supplier_norm"].unique())
boxplot(ax, [po_supplier.loc[po_supplier["supplier_norm"] == i, "po_delay_days"] for i in sup_ids], labels=sup_ids, showfliers=False, patch_artist=True,
           boxprops=dict(facecolor="#CFE8E4"), medianprops=dict(color=NAVY)); ax.axhline(0, color=RED, ls="--", lw=1)
ax.tick_params(axis="x", labelsize=7); ax.set_ylabel("PO delay days"); ax.set_title("Q13 · PO Delay Days by supplier", loc="left")
finish(fig, "Page 3 Suppliers & Cost", "page3_suppliers_cost", 8)

# %% Dashboard page 4 - Purchase Orders & Inventory
fig, gs = new_page("Page 4 · Purchase Orders & Inventory", "Fact_PO (1,962 valid received POs) and Fact_Inventory (8,926 valid hospital-item-days); values in EGP are estimates", [3, 3, 3], (15, 10.5))
ax = add(gs[0][0]); sc_ = KT["po_status"]
bars = ax.bar(sc_["status"], sc_["rows"], color=[TEAL, ORANGE, GREY, RED]); label_bars(ax, bars, "{:,.0f}", 15); ax.tick_params(axis="x", labelsize=7)
ax.set_title("Q13 · PO status counts (Rejected reported separately)", loc="left")
ax = add(gs[0][1]); ax.hist(po_valid["po_delay_days"], bins=range(-12, 16), color=NAVY, edgecolor="white"); ax.axvline(0, color=RED, ls="--", lw=1)
ax.set_title(f"Q13 · PO Delay Days (n={len(po_valid):,}; on-time {kpi_value('PO On-Time Rate'):.1f}%)", loc="left"); ax.set_xlabel("days (positive = late)")
ax = add(gs[0][2]); lb = KT["lead_vs_baseline_cat"]; bars = ax.barh(lb["category"], lb["median"], color=[RED if v > 0 else TEAL for v in lb["median"]])
ax.axvline(0, color="black", lw=.8); ax.tick_params(axis="y", labelsize=7); ax.set_xlabel("median days vs baseline"); ax.set_title("Q14 · Actual lead time minus item baseline", loc="left")
ax = add(gs[1][0]); h = KT["stock_hospital"]
ax.bar(h["hospital_norm"], h["stockout_rate"] * 100, color=NAVY, yerr=[(h["stockout_rate"] - h["ci_low"]) * 100, (h["ci_high"] - h["stockout_rate"]) * 100], capsize=3)
ax.set_ylabel("%"); ax.set_title("Q15 · Stockout Rate by hospital (95% CI)", loc="left")
ax = add(gs[1][1]); c_ = KT["stock_crit"]
ax.bar(c_["criticality"], c_["stockout_rate"] * 100, color=[RED, TEAL], yerr=[(c_["stockout_rate"] - c_["ci_low"]) * 100, (c_["ci_high"] - c_["stockout_rate"]) * 100], capsize=3)
ax.set_ylabel("%"); ax.set_title("Q15 · Stockout Rate by item criticality (95% CI)", loc="left")
ax = add(gs[1][2]); wk = KT["weekly"]; ax.plot(wk["week_start"], wk["rate"] * 100, marker="o", ms=3.5, color=NAVY)
ax.set_ylabel("Stockout rate %"); ax.tick_params(axis="x", rotation=40, labelsize=7); ax.set_title(f"Q15 · Weekly Stockout Rate ({len(wk)} weeks, exploratory)", loc="left")
ax = add(gs[2][0]); t10 = KT["unmet_top10"].iloc[::-1]
bars = ax.barh(t10["item_norm"], t10["unmet_value_egp"] / 1e3, color=RED); label_bars(ax, bars, "{:,.0f}", 3, True); ax.set_xlabel("EGP thousand (estimate)")
ax.set_title("Q16 · Top-10 items by unmet-demand value", loc="left")
ax = add(gs[2][1]); wc = KT["wastage_cat"].head(8).iloc[::-1]
ax.barh(wc["category"], wc["wastage_value_egp"] / 1e3, color=[ORANGE if c == "Y" else GREEN for c in wc["cold_chain"]]); ax.tick_params(axis="y", labelsize=7)
ax.set_xlabel("EGP thousand (estimate)"); ax.set_title("Q16 · Wastage value by category (orange = cold chain)", loc="left")
ax = add(gs[2][2]); fc = KT["flag_compare"]; im = ax.imshow(fc.values, cmap="Blues")
ax.set_xticks(range(fc.shape[1])); ax.set_xticklabels(fc.columns); ax.set_yticks(range(fc.shape[0])); ax.set_yticklabels(fc.index); ax.tick_params(labelsize=7)
for i in range(fc.shape[0]):
    for j in range(fc.shape[1]): ax.text(j, i, f"{fc.values[i, j]:,}", ha="center", va="center", fontsize=9, color="black")
ax.set_xlabel("source stockout_flag"); ax.set_ylabel("recomputed"); ax.set_title("Q15 · Recomputed flag vs source flag", loc="left")
finish(fig, "Page 4 Purchase Orders & Inventory", "page4_po_inventory", 9)

# %% Dashboard page 5 - Case Impact & Decision Quality
fig, gs = new_page("Page 5 · Case Impact & Decision Quality", "Fact_Cases (5,598 cases after removing 67 identical copies). Descriptive only: the hospital layer is synthetic and no causal claim is made.", [3, 3, 3], (15, 10.5))
order_st = ["Given on time", "Substitute used", "Delayed - stock unavailable", "Delayed - other cause", "Not given", "Not given - transferred"]
short = {"Given on time": "On time", "Substitute used": "Substitute", "Delayed - stock unavailable": "Delayed\nstock", "Delayed - other cause": "Delayed\nother",
         "Not given": "Not given", "Not given - transferred": "Transferred"}
ax = add(gs[0][0]); okd = cases[cases["delay_h"].notna() & ~cases["delay_outlier"]]; sts = [s_ for s_ in order_st if (okd["status"] == s_).any()]
boxplot(ax, [okd.loc[okd["status"] == s_, "delay_h"] for s_ in sts], labels=[short[s_] for s_ in sts], showfliers=False, patch_artist=True, boxprops=dict(facecolor="#CFE8E4"), medianprops=dict(color=NAVY))
ax.set_ylabel("hours"); ax.tick_params(axis="x", labelsize=7); ax.set_title(f"Q17 · Treatment delay by status ({int(cases['delay_outlier'].sum())} flagged 999/negative kept)", loc="left")
ax = add(gs[0][1]); ds = KT["delay_status"].set_index("status").reindex([s_ for s_ in order_st if s_ in KT["delay_status"]["status"].values])
bars = ax.bar([short[s_] for s_ in ds.index], ds["median"], color=NAVY); label_bars(ax, bars, "{:.1f}", 0.4); ax.tick_params(axis="x", labelsize=7); ax.set_ylabel("median hours")
ax.set_title("Q17 · Median Treatment Delay Hours (n per status in table)", loc="left")
ax = add(gs[0][2]); dg = KT["death_sev_group"]; sev = ["Low", "Moderate", "High"]; grp = ["Given on time", "Other statuses", "Shortage-type"]; w = 0.27
for i, (g_, col) in enumerate(zip(grp, [TEAL, GREY, RED])):
    vals = [dg[(dg["severity_n"] == s_) & (dg["group"] == g_)]["death_share"].mean() * 100 for s_ in sev]
    ax.bar(np.arange(3) + (i - 1) * w, vals, w, color=col, label=g_)
ax.set_xticks(range(3)); ax.set_xticklabels(sev); ax.set_ylabel("death share %"); ax.legend(fontsize=7, frameon=False)
ax.set_title("Q18 · Shortage Mortality within severity", loc="left")
ax = add(gs[1][0]); os_ = KT["outcome_status"].set_index("status").reindex(order_st)
bars = ax.bar([short[s_] for s_ in os_.index], os_["icu_share"] * 100, color=ORANGE); label_bars(ax, bars, "{:.1f}", 0.3); ax.tick_params(axis="x", labelsize=7); ax.set_ylabel("%")
ax.set_title("Q18 · ICU admission share by status", loc="left")
ax = add(gs[1][1]); bars = ax.bar([short[s_] for s_ in os_.index], os_["complication_share"] * 100, color=RED); label_bars(ax, bars, "{:.1f}", 0.3)
ax.tick_params(axis="x", labelsize=7); ax.set_ylabel("%"); ax.set_title("Q18 · Complication share by status", loc="left")
ax = add(gs[1][2]); bars = ax.bar([short[s_] for s_ in os_.index], os_["los_median"], color=GREEN); label_bars(ax, bars, "{:.0f}", 0.1)
ax.tick_params(axis="x", labelsize=7); ax.set_ylabel("median days"); ax.set_title("Q18 · Length of stay by status", loc="left")
ax = add(gs[2][0]); it = KT["item"]
ax.scatter(it["stockout_rate"] * 100, it["delayed_stock_share"] * 100, s=np.clip(it["case_n"] / 6, 18, 150), color=NAVY, alpha=.75)
for _, r in it.iterrows():
    if r["stockout_rate"] > 0.3 or r["delayed_stock_share"] > 0.11: ax.annotate(r["item_norm"], (r["stockout_rate"] * 100, r["delayed_stock_share"] * 100), fontsize=7, xytext=(3, 3), textcoords="offset points")
rho_ = stats.spearmanr(it["stockout_rate"], it["delayed_stock_share"]).statistic
ax.set_xlabel("Item Stockout Rate %"); ax.set_ylabel("Delayed-stock case share %"); ax.set_title(f"Q19 · Item stockout vs delayed-stock cases (n={len(it)}, rho={rho_:.2f})", loc="left")
ax = add(gs[2][1]); dd = KT["share_diag"].sort_values("shortage_share")
bars = ax.barh(dd["diagnosis_clean"].str[:22], dd["shortage_share"] * 100, color=ORANGE); label_bars(ax, bars, "{:.1f}", 0.4, True); ax.tick_params(axis="y", labelsize=7)
ax.set_xlabel("% of cases"); ax.set_title("Q20 · Shortage-type share by diagnosis", loc="left")
ax = add(gs[2][2]); hh = KT["share_hosp"].sort_values("hospital_norm")
ax.bar(hh["hospital_norm"], hh["shortage_share"] * 100, color=NAVY, yerr=[(hh["shortage_share"] - hh["ci_low"]) * 100, (hh["ci_high"] - hh["shortage_share"]) * 100], capsize=3)
ax.set_ylabel("%"); ax.set_title("Q20 · Shortage-type share by hospital (95% CI)", loc="left")
finish(fig, "Page 5 Case Impact & Decision Quality", "page5_case_impact", 9)

# %% Dashboard visual count check
plan_counts = {"Page 1 Executive Overview": 5, "Page 2 Delivery & Cycle Time": 7, "Page 3 Suppliers & Cost": 8,
               "Page 4 Purchase Orders & Inventory": 9, "Page 5 Case Impact & Decision Quality": 9}
dash_check = pd.DataFrame([[p, plan_counts[p], VISUALS.get(p, 0)] for p in plan_counts], columns=["page", "plan_visuals", "drawn"])
dash_check["status"] = np.where(dash_check["plan_visuals"] == dash_check["drawn"], "MATCH", "DIFFERENCE")
show(dash_check, "PK02 | Dashboard delivered as designed")
print(f"Total visuals drawn: {int(dash_check['drawn'].sum())} of {sum(plan_counts.values())} planned (5 pages).")
# %% [markdown]
# ## S1–S17 — Statistical analysis (Project Plan, sheet "Python Statistical Analysis")
# Every inferential result is stored in `stats_results` with **n, excluded rows, method, statistic, p-value, Holm-adjusted p, effect size and 95% CI**.
# Holm correction is applied inside each family of comparisons. Rank-based tests are used for skewed data. A p-value is an association, never a cause.

# %% Statistics helpers
stats_rows = []

def add_result(step, question, n, excluded, method, statistic=np.nan, p=np.nan, effect=np.nan, lo=np.nan, hi=np.nan, note="", family=None):
    stats_rows.append(dict(step=step, question=question, n_valid=int(n), n_excluded=int(excluded), method=method, statistic=statistic,
                           p_value=p, p_holm=np.nan, effect_size=effect, ci_low=lo, ci_high=hi, note=note, _family=family or step))

def save_csv(df, name):
    df.to_csv(OUT / name, index=False)

def save_chart(fig, name):
    fig.tight_layout(); fig.savefig(CHARTS / name, dpi=150); plt.show()

def rank_biserial(x, y):
    """Positive = first group tends to be larger. r = 2U/(n1*n2) - 1."""
    u = stats.mannwhitneyu(x, y, alternative="two-sided").statistic
    return 2 * u / (len(x) * len(y)) - 1

def eps_squared(values, groups):
    values, groups = np.asarray(values, float), np.asarray(groups)
    arrs = [values[groups == g] for g in np.unique(groups)]; arrs = [a for a in arrs if len(a)]
    if len(arrs) < 2: return np.nan
    try: h = stats.kruskal(*arrs).statistic
    except ValueError: return np.nan
    n, k = len(values), len(arrs)
    return max(0.0, (h - k + 1) / (n - k))

def t_kw(values, groups):
    values, groups = np.asarray(values, float), np.asarray(groups)
    arrs = [values[groups == g] for g in np.unique(groups)]
    h, p = stats.kruskal(*arrs); k, n = len(arrs), len(values)
    return dict(n=n, k=k, H=h, p=p, eps=max(0.0, (h - k + 1) / (n - k)))

def cramers_v_codes(r, c):
    tab = np.zeros((r.max() + 1, c.max() + 1)); np.add.at(tab, (r, c), 1)
    tab = tab[tab.sum(1) > 0][:, tab.sum(0) > 0]
    if tab.shape[0] < 2 or tab.shape[1] < 2: return np.nan
    chi = stats.chi2_contingency(tab, correction=False)[0]
    return math.sqrt(chi / (tab.sum() * (min(tab.shape) - 1)))

def t_chi(a, b):
    """Chi-square test of independence (no continuity correction) + Cramer's V + bootstrap CI for V."""
    a, b = pd.Series(np.asarray(a)).astype(str), pd.Series(np.asarray(b)).astype(str)
    tab = pd.crosstab(a, b)
    chi, p, dof, exp = stats.chi2_contingency(tab.to_numpy(), correction=False)
    n = tab.to_numpy().sum(); v = math.sqrt(chi / (n * (min(tab.shape) - 1)))
    return dict(n=int(n), chi=chi, p=p, V=v, table=tab, expected=exp, dof=dof, a=pd.factorize(a)[0], b=pd.factorize(b)[0])

def t_spearman(x, y):
    r = stats.spearmanr(x, y); return dict(n=len(x), rho=float(r.statistic), p=float(r.pvalue))

def spearman_stat(x, y):
    return stats.spearmanr(x, y).statistic

def desc_row(step, name, s_, total):
    x = pd.to_numeric(s_, errors="coerce").dropna(); q1, q3 = x.quantile(.25), x.quantile(.75); iqr = q3 - q1
    fence_lo, fence_hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return dict(step=step, metric=name, n=len(x), excluded=total - len(x), mean=x.mean(), median=x.median(), q1=q1, q3=q3, iqr=iqr, p90=x.quantile(.9),
                skew=stats.skew(x, bias=False) if len(x) > 2 else np.nan, shapiro_p=stats.shapiro(x).pvalue if 3 <= len(x) <= 5000 else np.nan,
                iqr_outliers=int(((x < fence_lo) | (x > fence_hi)).sum()))

# %% S1 shipment descriptive statistics
descriptive = [desc_row("S1", "Delay Days", ship["delay_days"], n_ship), desc_row("S1", "Lead Time Days", ship["lead_days"], n_ship),
               desc_row("S1", "Shelf Life at Delivery Days", ship["shelf_days"], n_ship), desc_row("S1", "Freight per Kg", ship["freight_per_kg"], n_ship)]
desc_df = pd.DataFrame(descriptive); show(desc_df, "S1 | Descriptive statistics of the shipment KPIs (median, IQR, P90, skew, Shapiro-Wilk, IQR-rule outliers)")
fig, axs = plt.subplots(2, 2, figsize=(11, 7))
for ax, (nm, s_, col) in zip(axs.ravel(), [("Delay Days", ship["delay_days"], NAVY), ("Lead Time Days", ship["lead_days"], TEAL),
                                           ("Shelf Life at Delivery Days", ship["shelf_days"], GREEN), ("Freight per Kg (USD)", ship["freight_per_kg"], ORANGE)]):
    x = s_.dropna(); q1, q3 = x.quantile([.25, .75]); lo_f, hi_f = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    ax.hist(x, bins="auto", color=col, edgecolor="white"); ax.axvline(x.median(), color="black", ls="--", lw=1)
    if (x < lo_f).any() or (x > hi_f).any(): ax.axvline(hi_f, color=RED, ls=":", lw=1.2); ax.axvline(lo_f, color=RED, ls=":", lw=1.2)
    ax.set_title(f"{nm} (n={len(x)}; {int(((x < lo_f) | (x > hi_f)).sum())} outside IQR fences)", loc="left"); ax.set_ylabel("Shipments")
save_chart(fig, "S1_histograms.png")
n_late = int((ship["schedule_status"] == "Late").sum()); lo, hi = wilson(n_late, len(ship["delay_days"].dropna()))
add_result("S1", "Q04 Shipment delay: Late share (0 late, 44 on schedule, 2 early)", ship["delay_days"].notna().sum(), ship["delay_days"].isna().sum(),
           "Descriptive; Wilson CI for the Late share (no inferential test: no late shipments)", float(ship["delay_days"].median()), np.nan, n_late / len(ship), lo, hi,
           "Median 0 means no late shipment exists in the sample, not 'no delay'.")
for nm, s_ in [("Q05 Lead Time Days", ship["lead_days"]), ("Q07 Shelf Life at Delivery Days", ship["shelf_days"]), ("Q11 Freight per Kg", ship["freight_per_kg"])]:
    r = desc_df[desc_df["metric"].str.startswith(nm.split(" ", 1)[1].split(" (")[0])].iloc[0]
    add_result("S1", f"{nm}: median [IQR]", r["n"], r["excluded"], "Descriptive (median, IQR, P90, skew, Shapiro-Wilk)", r["median"], r["shapiro_p"], r["skew"],
               r["q1"], r["q3"], "statistic = median; effect_size = skewness; ci_low/ci_high = Q1/Q3; p_value = Shapiro-Wilk normality p.", family="S1-normality")

# %% S2 lead time by country
d2 = ship.dropna(subset=["lead_days"])[["country_c", "lead_days"]].copy()
d2["group"] = np.where(d2["country_c"].map(d2["country_c"].value_counts()) >= MIN_COUNTRY, d2["country_c"], "Other")
main2 = d2[d2["group"] != "Other"]
r2 = t_kw(main2["lead_days"], main2["group"])
lo, hi = boot_ci(eps_squared, main2["lead_days"].to_numpy(), main2["group"].to_numpy())
add_result("S2", "Q05 Lead time by country (groups n>=5)", r2["n"], n_ship - r2["n"], "Kruskal-Wallis; epsilon-squared (bootstrap CI)", r2["H"], r2["p"], r2["eps"], lo, hi,
           "Exploratory: groups of 5 to 17; differences are not explained by this test. Afghanistan and Ethiopia are grouped as Other.")
names = sorted(main2["group"].unique()); pair = []
for i in range(len(names)):
    for j in range(i + 1, len(names)):
        a_ = main2.loc[main2["group"] == names[i], "lead_days"]; b_ = main2.loc[main2["group"] == names[j], "lead_days"]
        u, pp = stats.mannwhitneyu(a_, b_, alternative="two-sided")
        pair.append({"group_a": names[i], "group_b": names[j], "n_a": len(a_), "n_b": len(b_), "median_a": a_.median(), "median_b": b_.median(),
                     "U": u, "p_value": pp, "rank_biserial": rank_biserial(a_, b_)})
s2_pairs = pd.DataFrame(pair); s2_pairs["p_holm"] = holm(s2_pairs["p_value"]); save_csv(s2_pairs, "S2_country_pairwise_holm.csv")
s2_tab = d2.groupby("group")["lead_days"].agg(n="count", median="median", q1=lambda x: x.quantile(.25), q3=lambda x: x.quantile(.75)).reset_index()
save_csv(s2_tab, "S2_lead_time_by_country.csv")
show(s2_tab, "S2 | Lead time by country: median [IQR] and n"); show(s2_pairs, "S2 | Pairwise Mann-Whitney with Holm correction")
fig, ax = plt.subplots(figsize=(7, 4.2)); ordr = s2_tab.sort_values("median")["group"].tolist()
boxplot(ax, [d2.loc[d2["group"] == g, "lead_days"] for g in ordr], [f"{g}\n(n={int((d2['group'] == g).sum())})" for g in ordr], patch_artist=True, boxprops=dict(facecolor="#CFE8E4"))
ax.set_ylabel("Lead time days"); ax.set_title(f"S2 Lead time by country (Kruskal-Wallis p={r2['p']:.3f}, eps²={r2['eps']:.2f})", loc="left"); save_chart(fig, "S2_lead_time_by_country.png")

# %% S3 customs vs lead time
d3 = ship.dropna(subset=["customs_days", "lead_days"])[["customs_days", "lead_days", "customs_approx_flag", "customs_share"]]
r3 = t_spearman(d3["customs_days"], d3["lead_days"]); lo, hi = boot_ci(spearman_stat, d3["customs_days"], d3["lead_days"], n_resamples=N_BOOT)
add_result("S3", "Q06 Customs clearance days vs lead time", r3["n"], n_ship - r3["n"], "Spearman + paired bootstrap 95% CI (10,000 resamples, seed 42)", r3["rho"], r3["p"], r3["rho"], lo, hi,
           "Association only, stated with its sample size.")
sens = d3[~d3["customs_approx_flag"]]; rs = t_spearman(sens["customs_days"], sens["lead_days"]); slo, shi = boot_ci(spearman_stat, sens["customs_days"], sens["lead_days"], n_resamples=N_BOOT)
add_result("S3", "Q06 Sensitivity: without the approximate-flag row", rs["n"], n_ship - rs["n"], "Spearman + bootstrap CI", rs["rho"], rs["p"], rs["rho"], slo, shi,
           "Run without rows whose customs value is approximate (~).", family="S3-sensitivity")
s3_tab = pd.DataFrame([{"analysis": "all valid rows", "n": r3["n"], "rho": r3["rho"], "p_value": r3["p"], "ci_low": lo, "ci_high": hi},
                       {"analysis": "excluding approximate customs value", "n": rs["n"], "rho": rs["rho"], "p_value": rs["p"], "ci_low": slo, "ci_high": shi},
                       {"analysis": "median customs share of cycle time (%)", "n": int(d3["customs_share"].notna().sum()), "rho": d3["customs_share"].median() * 100,
                        "p_value": np.nan, "ci_low": np.nan, "ci_high": np.nan}])
save_csv(s3_tab, "S3_sensitivity.csv"); show(s3_tab, "S3 | Customs vs lead time (Spearman), sensitivity and customs share")
fig, ax = plt.subplots(figsize=(6, 4)); ax.scatter(d3["customs_days"], d3["lead_days"], color=NAVY, s=24); ax.set_xlabel("Customs clearance days"); ax.set_ylabel("Lead time days")
ax.set_title(f"S3 Customs vs lead time (rho={r3['rho']:.2f}, n={r3['n']})", loc="left"); save_chart(fig, "S3_customs_vs_lead.png")

# %% S4 shelf life and inspection
iv_ = ship["inspection"].notna(); k_acc = int((ship["inspection"] == "Accepted").sum()); lo, hi = wilson(k_acc, int(iv_.sum()))
add_result("S4", "Q07 Inspection Acceptance Rate (blank results excluded)", iv_.sum(), (~iv_).sum(), "Wilson proportion CI", k_acc / iv_.sum(), np.nan, k_acc / iv_.sum(), lo, hi,
           "All raw variants (Accepted, accepted, ACCEPTED, Pass, OK, Accepted - OK, Accepted with remarks) map to Accepted; blanks excluded and counted.")
shelf_ok = ship["shelf_days"].notna(); k_exp = int((ship["shelf_days"] < 0).sum()); lo, hi = wilson(k_exp, int(shelf_ok.sum()))
add_result("S4", "Q07 Share expired on arrival (negative shelf life)", shelf_ok.sum(), (~shelf_ok).sum(), "Wilson proportion CI", ship["shelf_days"].median(), np.nan, k_exp / shelf_ok.sum(), lo, hi,
           "statistic = median shelf life (days). Negative values are listed for review, not deleted.")
exp_tab = ship.loc[ship["shelf_days"] < 0, ["id", "country_c", "vendor", "delivered", "expiry", "shelf_days"]]
save_csv(exp_tab, "S4_expired_on_arrival_review.csv"); save_csv(ship["inspection"].fillna("Blank (excluded)").value_counts().rename_axis("inspection").reset_index(name="shipments"), "S4_inspection_donut_data.csv")
show(exp_tab, "S4 | Shipments expired on arrival (listed for review)")

# %% S5 vendor concentration
save_csv(KT["vendor_share"], "S5_vendor_pareto.csv"); hhi = float(((KT["vendor_share"]["vendor_value_share_%"] / 100) ** 2).sum())
add_result("S5", "Q08 Vendor value concentration (HHI)", len(vend), n_ship - len(vend), "Pareto and Herfindahl-Hirschman Index", hhi, np.nan, hhi, np.nan, np.nan,
           "Descriptive concentration only; vendors with fewer than 3 shipments grouped as Other.")
show(KT["vendor_share"], f"S5 | Vendor Pareto (HHI = {hhi:.3f})")

# %% S6 freight vs weight
fw = ship.dropna(subset=["freight", "weight"]); fw = fw[(fw["freight"] > 0) & (fw["weight"] > 0)].copy()
r6 = t_spearman(fw["freight"], fw["weight"]); lo, hi = boot_ci(spearman_stat, fw["freight"], fw["weight"], n_resamples=N_BOOT)
add_result("S6", "Q10/Q11 Freight vs weight (Spearman)", r6["n"], n_ship - r6["n"], "Spearman + bootstrap 95% CI", r6["rho"], r6["p"], r6["rho"], lo, hi, "Association, not causation.")
lm = stats.linregress(np.log(fw["weight"]), np.log(fw["freight"])); tcrit = stats.t.ppf(0.975, len(fw) - 2)
add_result("S6", "Q10/Q11 Freight vs weight (log-log slope)", len(fw), n_ship - len(fw), "scipy.stats.linregress on log(freight) ~ log(weight)", lm.slope, lm.pvalue, lm.rvalue ** 2,
           lm.slope - tcrit * lm.stderr, lm.slope + tcrit * lm.stderr, f"effect_size = R-squared; slope SE = {lm.stderr:.3f}. The log transform is used only for the model; KPI figures stay on raw values.",
           family="S6-model")
q1, q3 = fw["freight_per_kg"].quantile([.25, .75]); fence = q3 + 1.5 * (q3 - q1); lofence = q1 - 1.5 * (q3 - q1)
fw["outlier_flag"] = (fw["freight_per_kg"] > fence) | (fw["freight_per_kg"] < lofence)
s6_out = fw.loc[fw["outlier_flag"], ["id", "country_c", "freight", "weight", "freight_per_kg"]].assign(reason="IQR rule (1.5 x IQR) on Freight per Kg; kept, not deleted")
save_csv(s6_out, "S6_freight_outliers.csv"); show(s6_out, f"S6 | Freight per Kg outliers (fence {fence:.1f} USD/kg) - flagged and kept")
fig, ax = plt.subplots(figsize=(6, 4)); ax.scatter(fw["weight"], fw["freight"], color=NAVY, s=24); ax.scatter(fw.loc[fw["outlier_flag"], "weight"], fw.loc[fw["outlier_flag"], "freight"], color=RED, s=40, label="IQR outlier")
ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlabel("Weight kg (log)"); ax.set_ylabel("Freight USD (log)"); ax.legend(frameon=False, fontsize=8)
ax.set_title(f"S6 Freight vs weight (rho={r6['rho']:.2f}, slope={lm.slope:.2f}, R²={lm.rvalue ** 2:.2f})", loc="left"); save_chart(fig, "S6_freight_vs_weight.png")

# %% S7 supplier on-time vs historical
sup_hist = po_supplier.merge(suppliers[["supplier_id", "historical_on_time_rate"]], left_on="supplier_norm", right_on="supplier_id", how="left")
s7 = []
for sid, g in sup_hist.groupby("supplier_norm"):
    k, n = int(g["on_time"].sum()), len(g); hist_ = float(g["historical_on_time_rate"].iloc[0]); bt = stats.binomtest(k, n, p=hist_, alternative="two-sided"); lo, hi = wilson(k, n)
    qf = g[g["qty_received_n"].notna()]; fill = qf["qty_received_n"].sum() / qf["qty_ordered"].sum()
    s7.append({"supplier_id": sid, "n": n, "on_time_n": k, "actual_on_time_rate": k / n, "historical_rate": hist_, "difference": k / n - hist_, "ci_low": lo, "ci_high": hi,
               "p_value": bt.pvalue, "fill_ratio": fill, "fill_rows": len(qf), "fill_excluded_blank": n - len(qf)})
s7_df = pd.DataFrame(s7); s7_df["p_holm"] = holm(s7_df["p_value"]); save_csv(s7_df, "S7_supplier_on_time_vs_history.csv")
for _, r in s7_df.iterrows():
    add_result("S7", f"Q12 Supplier {r['supplier_id']} on-time rate vs historical {r['historical_rate']:.2f}", r["n"], len(po) - len(po_supplier), "Binomial exact test (two-sided) + Wilson CI; Holm across 8 suppliers",
               r["actual_on_time_rate"], r["p_value"], r["difference"], r["ci_low"], r["ci_high"], "S09 excluded; the benchmark may cover another period or definition. A gap is a difference, not a cause.")
show(s7_df, "S7 | Supplier on-time rate vs historical benchmark (binomial test, Wilson CI, Holm) and PO Fill Ratio", 4)

# %% S8 PO delay distribution
pd8 = po_supplier.copy(); desc8 = desc_row("S8", "PO Delay Days", pd8["po_delay_days"], len(po)); show(pd.DataFrame([desc8]), "S8 | PO Delay Days descriptive (valid received POs, S09 excluded)")
grp8 = pd8.groupby("supplier_norm")["po_delay_days"].agg(n="count", median="median", q1=lambda x: x.quantile(.25), q3=lambda x: x.quantile(.75), p90=lambda x: x.quantile(.9)).reset_index()
r8 = t_kw(pd8["po_delay_days"], pd8["supplier_norm"]); lo, hi = boot_ci(eps_squared, pd8["po_delay_days"].to_numpy(), pd8["supplier_norm"].to_numpy())
add_result("S8", "Q13 PO delay differences across suppliers S01-S08", r8["n"], len(po) - r8["n"], "Kruskal-Wallis; epsilon-squared (bootstrap CI)", r8["H"], r8["p"], r8["eps"], lo, hi,
           "Delay is skewed, so a rank-based test is used; S09 excluded; a difference, not a cause.")
pairs8 = []
for a_, b_ in [(x, y) for i, x in enumerate(sorted(pd8["supplier_norm"].unique())) for y in sorted(pd8["supplier_norm"].unique())[i + 1:]]:
    xa, xb = pd8.loc[pd8["supplier_norm"] == a_, "po_delay_days"], pd8.loc[pd8["supplier_norm"] == b_, "po_delay_days"]
    u, pp = stats.mannwhitneyu(xa, xb, alternative="two-sided"); pairs8.append({"group_a": a_, "group_b": b_, "n_a": len(xa), "n_b": len(xb), "U": u, "p_value": pp, "rank_biserial": 2 * u / (len(xa) * len(xb)) - 1})
s8_pairs = pd.DataFrame(pairs8); s8_pairs["p_holm"] = holm(s8_pairs["p_value"]); save_csv(s8_pairs, "S8_supplier_pairwise_holm.csv")
save_csv(grp8, "S8_delay_by_supplier.csv"); save_csv(KT["po_status"], "S8_po_status_counts.csv"); show(grp8, "S8 | PO delay median [IQR] and P90 per supplier")
print(f"S8 | {int((s8_pairs['p_holm'] < ALPHA).sum())} of {len(s8_pairs)} supplier pairs differ after Holm correction (full table: S8_supplier_pairwise_holm.csv)")
show(KT["po_status"], "S8 | PO status counts (Rejected are excluded from the on-time denominator and reported here)")
fig, ax = plt.subplots(figsize=(7, 4)); ax.hist(pd8["po_delay_days"], bins=range(-12, 16), color=NAVY, edgecolor="white"); ax.axvline(0, color=RED, ls="--")
ax.set_title(f"S8 PO Delay Days (n={len(pd8):,}; skew={desc8['skew']:.2f})", loc="left"); ax.set_xlabel("days (positive = late)"); save_chart(fig, "S8_po_delay_hist.png")

# %% S9 actual lead time vs item baseline
p9 = po_valid[po_valid["order"].notna() & ~po_valid["Out_of_Period"] & ~po_valid["Invalid_Item"] & ~po_valid["Status_Date_Conflict"] & po_valid["baseline_lead_time_days"].notna()].copy()
s9 = []
for cat, g in p9.groupby("category"):
    x = g["lead_vs_baseline"].dropna()
    if len(x) < MIN_N: continue
    nz = x[x != 0]; w, p = stats.wilcoxon(x, zero_method="wilcox", alternative="two-sided")
    rk = stats.rankdata(np.abs(nz)); rbc = (rk[nz > 0].sum() - rk[nz < 0].sum()) / rk.sum() if len(nz) else 0.0
    lo, hi = boot_ci(np.median, x.to_numpy())
    s9.append({"category": cat, "n": len(x), "median_difference_days": x.median(), "ci_low_median": lo, "ci_high_median": hi, "wilcoxon_statistic": w, "p_value": p, "rank_biserial": rbc})
s9_df = pd.DataFrame(s9); s9_df["p_holm"] = holm(s9_df["p_value"]) if len(s9_df) else []
if len(s9_df): save_csv(s9_df, "S9_actual_vs_baseline.csv")
for _, r in s9_df.iterrows():
    add_result("S9", f"Q14 Actual lead time minus baseline: {r['category']}", r["n"], len(po) - r["n"], "Wilcoxon signed-rank; rank-biserial; bootstrap CI of the median; Holm across categories",
               r["wilcoxon_statistic"], r["p_value"], r["rank_biserial"], r["ci_low_median"], r["ci_high_median"],
               f"median difference = {r['median_difference_days']:.1f} d; the baseline is a reference value: the result shows the deviation, not its reason.")
show(s9_df, "S9 | Actual lead time minus item baseline by category (categories with n >= MIN_N)")
if len(s9_df):
    fig, ax = plt.subplots(figsize=(7, 4)); ax.barh(s9_df["category"], s9_df["median_difference_days"], color=[RED if v > 0 else TEAL for v in s9_df["median_difference_days"]])
    ax.axvline(0, color="black", lw=.8); ax.set_xlabel("median days (actual - baseline)"); ax.set_title("S9 Lead time vs baseline by category", loc="left"); save_chart(fig, "S9_lead_vs_baseline.png")
# %% S10 stockout concentration and weekly movement
for dim, lab in [("hospital_norm", "hospital"), ("criticality", "item criticality")]:
    r = t_chi(inv_valid[dim], inv_valid["stockout"]); lo, hi = boot_ci(cramers_v_codes, r["a"], r["b"])
    add_result("S10", f"Q15 Stockout x {lab} (8,926 valid hospital-item-days)", r["n"], len(inv) - r["n"], "Chi-square (no continuity correction); Cramer's V (bootstrap CI)", r["chi"], r["p"], r["V"], lo, hi,
               "Association only; blank unmet_demand_qty excluded and counted (the blank share is concentrated in hospital H-C). The source stockout_flag is not used.")
save_csv(KT["stock_hospital"], "S10_stockout_by_hospital.csv"); save_csv(KT["stock_crit"], "S10_stockout_by_criticality.csv")
wk = KT["weekly"]; tau = stats.kendalltau(np.arange(len(wk)), wk["rate"]); lo, hi = boot_ci(lambda a, b: stats.kendalltau(a, b).statistic, np.arange(len(wk)), wk["rate"].to_numpy(), n_resamples=N_BOOT)
add_result("S10", "Q15 Weekly Stockout Rate trend (1 Jan - 31 Mar 2026)", len(wk), 0, "Kendall tau (week number vs weekly rate) + bootstrap CI", tau.statistic, tau.pvalue, tau.statistic, lo, hi,
           f"About {len(wk)} weekly points: exploratory trend, no causal claim.")
save_csv(wk, "S10_weekly_stockout.csv"); save_csv(KT["flag_compare"].reset_index(), "S10_source_flag_comparison.csv")
fc_ = KT["flag_compare"]; agree = (np.trace(fc_.values) / fc_.values.sum()) if fc_.values.shape[0] == fc_.values.shape[1] else np.nan
show(KT["stock_hospital"], "S10 | Stockout Rate by hospital (Wilson CI)", 4); show(KT["stock_crit"], "S10 | Stockout Rate by criticality (Wilson CI)", 4)
print(f"S10 | recomputed flag vs source stockout_flag: agreement {agree:.1%} on {int(fc_.values.sum()):,} rows")
fig, axs = plt.subplots(1, 2, figsize=(11, 3.8)); h = KT["stock_hospital"]
axs[0].bar(h["hospital_norm"], h["stockout_rate"] * 100, color=NAVY, yerr=[(h["stockout_rate"] - h["ci_low"]) * 100, (h["ci_high"] - h["stockout_rate"]) * 100], capsize=3)
axs[0].set_ylabel("Stockout rate %"); axs[0].set_title("S10 Stockout Rate by hospital (95% CI)", loc="left")
axs[1].plot(wk["week_start"], wk["rate"] * 100, marker="o", color=TEAL); axs[1].tick_params(axis="x", rotation=40); axs[1].set_title(f"S10 Weekly Stockout Rate (tau={tau.statistic:.2f}, p={tau.pvalue:.2f})", loc="left")
save_chart(fig, "S10_stockout.png")

# %% S11 estimated unmet demand and wastage value
save_csv(KT["unmet_top10"], "S11_top10_unmet_demand_value.csv"); save_csv(KT["wastage_cat"], "S11_wastage_by_category_coldchain.csv")
add_result("S11", "Q16 Estimated unmet-demand value (EGP)", inv_valid["unmet_value_egp"].notna().sum(), len(inv) - inv_valid["unmet_value_egp"].notna().sum(), "Descriptive valuation: unmet qty x items.unit_cost_egp",
           float(inv_valid["unmet_value_egp"].sum()), np.nan, np.nan, np.nan, np.nan, "Estimate, not a confirmed financial loss; no inferential test (only 3 of 30 items are cold-chain).", family="S11-values")
add_result("S11", "Q16 Estimated wastage value (EGP)", len(inv_scope), len(inv) - len(inv_scope), "Descriptive valuation: (expired + damaged/lost) x items.unit_cost_egp",
           float(inv_scope["wastage_value_egp"].sum()), np.nan, np.nan, np.nan, np.nan, "Estimate, not a confirmed financial loss.", family="S11-values")
print(f"S11 | top-3 items carry {KT['unmet_top10']['cum_share_%'].iloc[2]:.1f}% of estimated unmet-demand value; total {inv_valid['unmet_value_egp'].sum():,.0f} EGP (estimate)")

# %% S12 treatment delay by treatment status
d12 = cases[cases["delay_h"].notna()].copy()
flags12 = d12.loc[d12["delay_outlier"] | d12["delay_iqr_flag"], ["case_id", "status", "delay_h", "delay_999", "delay_negative", "delay_iqr_flag"]]
save_csv(flags12, "S12_treatment_delay_flags.csv")
t12 = (d12.groupby("status")["delay_h"].agg(n="count", median="median", q1=lambda x: x.quantile(.25), q3=lambda x: x.quantile(.75)).reset_index()); save_csv(t12, "S12_delay_by_status.csv")
ok12 = t12.loc[t12["n"] >= MIN_N, "status"].tolist(); m12 = d12[d12["status"].isin(ok12)]
r12 = t_kw(m12["delay_h"], m12["status"]); lo, hi = boot_ci(eps_squared, m12["delay_h"].to_numpy(), m12["status"].to_numpy())
add_result("S12", "Q17 Treatment delay hours by treatment status", r12["n"], len(cases) - r12["n"], "Kruskal-Wallis; epsilon-squared (bootstrap CI)", r12["H"], r12["p"], r12["eps"], lo, hi,
           f"{int(d12['delay_999'].sum())} values equal 999 and {int(d12['delay_negative'].sum())} are negative: flagged and kept; rank-based tests stop them driving the result. Delay hours describe timing, they do not prove a shortage caused the delay. 'Not given' has no numeric delay.")
ref = d12.loc[d12["status"] == REFERENCE_STATUS, "delay_h"]; pw = []
for st_ in [s_ for s_ in ok12 if s_ != REFERENCE_STATUS]:
    x = d12.loc[d12["status"] == st_, "delay_h"]; u, pp = stats.mannwhitneyu(x, ref, alternative="two-sided"); lo, hi = boot_ci(rank_biserial, x.to_numpy(), ref.to_numpy(), paired=False)
    pw.append({"status": st_, "n": len(x), "n_reference": len(ref), "median": x.median(), "median_reference": ref.median(), "U": u, "p_value": pp, "rank_biserial": rank_biserial(x, ref), "ci_low": lo, "ci_high": hi})
s12_pw = pd.DataFrame(pw); s12_pw["p_holm"] = holm(s12_pw["p_value"]); save_csv(s12_pw, "S12_pairwise_vs_given_on_time.csv")
for _, r in s12_pw.iterrows():
    add_result("S12", f"Q17 Delay hours: '{r['status']}' vs 'Given on time'", r["n"] + r["n_reference"], len(cases) - r["n"] - r["n_reference"], "Mann-Whitney U; rank-biserial (bootstrap CI); Holm across the 4 comparisons",
               r["U"], r["p_value"], r["rank_biserial"], r["ci_low"], r["ci_high"], "Positive effect = longer delay than 'Given on time'. Descriptive; no causal claim.", family="S12-pairwise")
show(t12, "S12 | Treatment delay hours: n, median, Q1, Q3 per status"); show(s12_pw, "S12 | Each status vs 'Given on time' (Mann-Whitney, Holm)")
fig, ax = plt.subplots(figsize=(8, 4)); okd = d12[~d12["delay_outlier"]]; sts = [s_ for s_ in order_st if (okd["status"] == s_).any()]
boxplot(ax, [okd.loc[okd["status"] == s_, "delay_h"] for s_ in sts], [short[s_] for s_ in sts], showfliers=False, patch_artist=True, boxprops=dict(facecolor="#CFE8E4"))
ax.set_ylabel("hours"); ax.set_title(f"S12 Treatment delay by status (KW p={r12['p']:.1e}, eps²={r12['eps']:.2f})", loc="left"); save_chart(fig, "S12_delay_by_status.png")

# %% S13 outcomes by treatment status within severity
v13 = cases[cases["outcome_n"].isin(["Died", "Recovered"]) & cases["severity_n"].notna() & (cases["shortage_type"] | (cases["status"] == REFERENCE_STATUS))].copy()

def woolf_or(tab):
    a, b, c, d = (tab + 0.5).ravel() if (tab == 0).any() else tab.ravel().astype(float)
    orr = a * d / (b * c); se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    return orr, orr * math.exp(-1.96 * se), orr * math.exp(1.96 * se)

def t_mh(d):
    strata, sevs = [], []
    for sev, g in d.groupby("severity_n"):
        tab = pd.crosstab(g["shortage_type"], g["is_Died"]).reindex(index=[True, False], columns=[True, False], fill_value=0).to_numpy()
        if (tab.sum(0) > 0).all() and (tab.sum(1) > 0).all(): strata.append(tab.astype(float)); sevs.append(sev)
    st = StratifiedTable(np.stack(strata, axis=2)); ci = st.oddsratio_pooled_confint()
    return dict(n=int(sum(t.sum() for t in strata)), OR=float(st.oddsratio_pooled), lo=float(ci[0]), hi=float(ci[1]), p=float(st.test_null_odds().pvalue),
                chi=float(st.test_null_odds().statistic), bd_p=float(st.test_equal_odds().pvalue), bd=float(st.test_equal_odds().statistic), strata=sevs)

fish = []
for sev in ["Low", "Moderate", "High"]:
    g = v13[v13["severity_n"] == sev]; tab = pd.crosstab(g["shortage_type"], g["is_Died"]).reindex(index=[True, False], columns=[True, False], fill_value=0).to_numpy()
    odds, p = stats.fisher_exact(tab, alternative="two-sided"); _, lo, hi = woolf_or(tab)
    fish.append({"severity": sev, "n": int(tab.sum()), "shortage_cases": int(tab[0].sum()), "shortage_deaths": int(tab[0, 0]), "reference_cases": int(tab[1].sum()), "reference_deaths": int(tab[1, 0]),
                 "shortage_death_share": tab[0, 0] / tab[0].sum(), "reference_death_share": tab[1, 0] / tab[1].sum(), "odds_ratio": odds, "ci_low": lo, "ci_high": hi, "p_value": p})
s13_f = pd.DataFrame(fish); s13_f["p_holm"] = holm(s13_f["p_value"]); save_csv(s13_f, "S13_fisher_by_severity.csv"); save_csv(KT["death_sev_status"], "S13_death_share_by_severity_status.csv")
for _, r in s13_f.iterrows():
    add_result("S13", f"Q18 Shortage-type vs 'Given on time': death, severity {r['severity']}", r["n"], len(cases) - r["n"], "Fisher exact (two-sided); odds ratio with Woolf 95% CI; Holm across 3 strata",
               r["odds_ratio"], r["p_value"], r["odds_ratio"], r["ci_low"], r["ci_high"], "Read within severity (severity is a confounder). Synthetic hospital layer; descriptive association only.", family="S13-fisher")
mh = t_mh(v13)
add_result("S13", "Q18 Shortage-type vs death, adjusted for severity (pooled)", mh["n"], len(cases) - mh["n"], "Mantel-Haenszel pooled odds ratio (statsmodels StratifiedTable)", mh["chi"], mh["p"], mh["OR"], mh["lo"], mh["hi"],
           "Pooled across Low/Moderate/High severity; no causal or medical effect is claimed.", family="S13-adjusted")
add_result("S13", "Q18 Equal odds across severity strata (Breslow-Day)", mh["n"], len(cases) - mh["n"], "Breslow-Day test of equal odds ratios", mh["bd"], mh["bd_p"], np.nan, np.nan, np.nan,
           "A small p-value means the shortage-death odds ratio differs between severity levels.", family="S13-adjusted")
for metric, col in [("ICU admission", "icu"), ("Complication", "complication_n")]:
    for grp_, mask in [("shortage-type", v13["shortage_type"]), ("Given on time", ~v13["shortage_type"])]:
        x = v13.loc[mask, col].dropna(); k, n = int(x.sum()), len(x); lo, hi = wilson(k, n)
        add_result("S13", f"Q18 {metric} share: {grp_}", n, len(v13) - n, "Wilson proportion CI", k / n, np.nan, k / n, lo, hi, "Descriptive share; no causal claim.", family="S13-shares")
los_s = v13.loc[v13["shortage_type"], "los"].dropna(); los_r = v13.loc[~v13["shortage_type"], "los"].dropna()
u, p = stats.mannwhitneyu(los_s, los_r, alternative="two-sided"); lo, hi = boot_ci(rank_biserial, los_s.to_numpy(), los_r.to_numpy(), paired=False)
add_result("S13", "Q18 Length of stay: shortage-type vs 'Given on time'", len(los_s) + len(los_r), len(cases) - len(los_s) - len(los_r), "Mann-Whitney U; rank-biserial (bootstrap CI)", u, p, rank_biserial(los_s, los_r), lo, hi,
           f"Median {los_s.median():.0f} vs {los_r.median():.0f} days; positive effect = longer stay in the shortage-type group. Descriptive only.", family="S13-los")
show(s13_f, "S13 | Death share, shortage-type vs 'Given on time' within each severity (Fisher, Holm)")
print(f"S13 | Mantel-Haenszel pooled OR = {mh['OR']:.2f} (95% CI {mh['lo']:.2f} to {mh['hi']:.2f}), p = {mh['p']:.2g}; Breslow-Day p = {mh['bd_p']:.2f}")
fig, ax = plt.subplots(figsize=(7, 4)); x = np.arange(3)
ax.bar(x - 0.2, s13_f["reference_death_share"] * 100, 0.4, color=TEAL, label="Given on time"); ax.bar(x + 0.2, s13_f["shortage_death_share"] * 100, 0.4, color=RED, label="Shortage-type")
ax.set_xticks(x); ax.set_xticklabels(s13_f["severity"]); ax.set_ylabel("death share %"); ax.legend(frameon=False); ax.set_title(f"S13 Death share within severity (pooled OR {mh['OR']:.2f})", loc="left"); save_chart(fig, "S13_death_by_severity.png")

# %% S14 item stockout rate vs delayed-stock case share
s14 = KT["item"].copy(); save_csv(s14, "S14_item_stockout_vs_delayed_cases.csv")
r14 = t_spearman(s14["stockout_rate"], s14["delayed_stock_share"]); lo, hi = boot_ci(spearman_stat, s14["stockout_rate"], s14["delayed_stock_share"], n_resamples=N_BOOT)
add_result("S14", "Q19 Item Stockout Rate vs 'Delayed - stock unavailable' case share", r14["n"], 30 - r14["n"], "Spearman + bootstrap 95% CI (10,000, seed 42); Wilson CI per item in the CSV", r14["rho"], r14["p"], r14["rho"], lo, hi,
           "Item-level association, at most 19 points; the hospital-item-day join is not used because repeated inventory keys remain; no causal claim.")
fig, ax = plt.subplots(figsize=(6, 4.2)); ax.scatter(s14["stockout_rate"] * 100, s14["delayed_stock_share"] * 100, s=np.clip(s14["case_n"] / 5, 20, 160), color=NAVY, alpha=.75)
for _, r in s14.iterrows():
    if r["stockout_rate"] > .3 or r["delayed_stock_share"] > .11: ax.annotate(r["item_norm"], (r["stockout_rate"] * 100, r["delayed_stock_share"] * 100), fontsize=7, xytext=(3, 3), textcoords="offset points")
ax.set_xlabel("Item Stockout Rate %"); ax.set_ylabel("Delayed-stock case share %"); ax.set_title(f"S14 rho={r14['rho']:.2f} (n={r14['n']} items)", loc="left"); save_chart(fig, "S14_item_stockout_vs_delay.png")

# %% S15 shortage-type share by diagnosis and hospital
cs15 = cases[cases["status"].notna() & ~cases["Orphan_Hospital"]].copy()
print(f"S15 | {int(cases['Orphan_Hospital'].sum())} cases from the orphan hospital H-E are excluded and counted")
for dim, lab in [("diagnosis_clean", "diagnosis"), ("hospital_norm", "hospital")]:
    sizes = cs15[dim].value_counts(); sub = cs15[cs15[dim].map(sizes) >= MIN_N]
    r = t_chi(sub[dim], sub["shortage_type"]); lo, hi = boot_ci(cramers_v_codes, r["a"], r["b"])
    add_result("S15", f"Q20 Shortage-type share by {lab}", r["n"], len(cases) - r["n"], "Chi-square (no continuity correction); Cramer's V (bootstrap CI)", r["chi"], r["p"], r["V"], lo, hi,
               "Descriptive association; diagnoses are never merged by visual similarity; groups below MIN_N excluded.")
    tab, exp = r["table"], r["expected"]; n_ = tab.to_numpy().sum()
    z = (tab.to_numpy() - exp) / np.sqrt(exp * (1 - tab.sum(1).to_numpy()[:, None] / n_) * (1 - tab.sum(0).to_numpy()[None, :] / n_))
    col_true = list(tab.columns).index("True"); res = pd.DataFrame({lab: tab.index, "cases": tab.sum(1).to_numpy(), "shortage_observed": tab.to_numpy()[:, col_true],
                                                                       "shortage_expected": exp[:, col_true], "adj_std_residual": z[:, col_true]})
    res["p_value"] = 2 * stats.norm.sf(np.abs(res["adj_std_residual"])); res["p_holm"] = holm(res["p_value"])
    res["vs_expectation"] = np.where(res["p_holm"] < ALPHA, np.where(res["adj_std_residual"] > 0, "ABOVE expected", "BELOW expected"), "as expected")
    lo_ci = [wilson(k, n)[0] for k, n in zip(res["shortage_observed"], res["cases"])]; hi_ci = [wilson(k, n)[1] for k, n in zip(res["shortage_observed"], res["cases"])]
    res["share"] = res["shortage_observed"] / res["cases"]; res["ci_low"], res["ci_high"] = lo_ci, hi_ci
    save_csv(res, f"S15_residuals_{dim}.csv"); show(res.sort_values("adj_std_residual", ascending=False), f"S15 | Shortage-type share by {lab}: adjusted standardized residuals (Holm)")

# %% [markdown]
# ### S16 — Stability of the key results after cleaning
# Each key test is run **twice**: on all valid rows, and again after excluding the flagged rows (`Out_of_Period`, `Invalid_Item`, `Orphan_Hospital`, `Status_Date_Conflict`,
# outlier-flagged values: customs approximate flag, Freight-per-Kg IQR outliers, treatment delay 999 / negative). Holm correction is applied across the key tests of each run.

# %% S16 stability
def item_table(inv_df, cs_df):
    ist = inv_df.groupby("item_norm")["stockout"].mean().rename("stockout_rate")
    c_ = cs_df[~cs_df["Invalid_Item"]].assign(delayed=lambda x: x["status"] == "Delayed - stock unavailable").groupby("item_norm")["delayed"].agg(["sum", "count"])
    t = c_.join(ist, how="inner"); t["share"] = t["sum"] / t["count"]; return t[t["count"] >= MIN_N]

def key_tests(excl):
    out = []
    d = ship.dropna(subset=["lead_days"]).copy(); d["g"] = np.where(d["country_c"].map(d["country_c"].value_counts()) >= MIN_COUNTRY, d["country_c"], "Other"); d = d[d["g"] != "Other"]
    r = t_kw(d["lead_days"], d["g"]); out.append(("S2 Lead time by country (epsilon-squared)", r["eps"], r["p"], r["n"], 0))
    d = ship.dropna(subset=["customs_days", "lead_days"]); d = d[~d["customs_approx_flag"]] if excl else d
    r = t_spearman(d["customs_days"], d["lead_days"]); out.append(("S3 Customs vs lead time (Spearman rho)", r["rho"], r["p"], r["n"], 0))
    f = fw[~fw["outlier_flag"]] if excl else fw
    r = t_spearman(f["freight"], f["weight"]); out.append(("S6 Freight vs weight (Spearman rho)", r["rho"], r["p"], r["n"], 0))
    ps = po_supplier[~po_supplier["Out_of_Period"] & ~po_supplier["Invalid_Item"] & ~po_supplier["Orphan_Hospital"] & ~po_supplier["Status_Date_Conflict"]] if excl else po_supplier
    hist_ = ps.merge(suppliers[["supplier_id", "historical_on_time_rate"]], left_on="supplier_norm", right_on="supplier_id")["historical_on_time_rate"].mean()
    k, n = int(ps["on_time"].sum()), len(ps); out.append(("S7 PO on-time rate minus weighted historical", k / n - hist_, stats.binomtest(k, n, p=hist_).pvalue, n, 0))
    r = t_kw(ps["po_delay_days"], ps["supplier_norm"]); out.append(("S8 PO delay across suppliers (epsilon-squared)", r["eps"], r["p"], r["n"], 0))
    q = po_valid[po_valid["order"].notna() & po_valid["baseline_lead_time_days"].notna()]
    q = q[~q["Out_of_Period"] & ~q["Status_Date_Conflict"] & ~q["Invalid_Item"]] if excl else q
    x = q["lead_vs_baseline"].dropna(); out.append(("S9 Lead time minus baseline (median days, pooled)", float(x.median()), float(stats.wilcoxon(x, zero_method="wilcox").pvalue), len(x), 0))
    iv_ = inv_window if excl else inv_valid
    for dim, lab in [("hospital_norm", "hospital"), ("criticality", "criticality")]:
        r = t_chi(iv_[dim], iv_["stockout"]); out.append((f"S10 Stockout x {lab} (Cramer's V)", r["V"], r["p"], r["n"], 0))
    dd = d12[~d12["delay_outlier"] & ~d12["Orphan_Hospital"] & ~d12["Invalid_Item"] & ~d12["Out_of_Period"]] if excl else d12
    dd = dd[dd["status"].isin(ok12)]; r = t_kw(dd["delay_h"], dd["status"]); out.append(("S12 Treatment delay by status (epsilon-squared)", r["eps"], r["p"], r["n"], 0))
    vv = v13[~v13["Out_of_Period"] & ~v13["Orphan_Hospital"] & ~v13["Invalid_Item"]] if excl else v13
    m = t_mh(vv); out.append(("S13 Shortage-type vs death, severity-adjusted (pooled OR)", m["OR"], m["p"], m["n"], 1))
    cc = cases[~cases["Out_of_Period"] & ~cases["Orphan_Hospital"] & ~cases["Invalid_Item"]] if excl else cases
    t = item_table(iv_, cc); r = t_spearman(t["stockout_rate"], t["share"]); out.append(("S14 Item stockout vs delayed-stock share (rho)", r["rho"], r["p"], r["n"], 0))
    c15 = cs15[~cs15["Out_of_Period"] & ~cs15["Invalid_Item"]] if excl else cs15
    for dim, lab in [("diagnosis_clean", "diagnosis"), ("hospital_norm", "hospital")]:
        sub = c15[c15[dim].map(c15[dim].value_counts()) >= MIN_N]; r = t_chi(sub[dim], sub["shortage_type"]); out.append((f"S15 Shortage-type x {lab} (Cramer's V)", r["V"], r["p"], r["n"], 0))
    return out

ka, ke = key_tests(False), key_tests(True)
stab = pd.DataFrame({"metric": [a[0] for a in ka], "estimate_all_valid": [a[1] for a in ka], "estimate_flags_excluded": [e[1] for e in ke],
                     "n_all": [a[3] for a in ka], "n_flags_excluded": [e[3] for e in ke], "p_all": [a[2] for a in ka], "p_flags_excluded": [e[2] for e in ke], "_center": [a[4] for a in ka]})
stab["absolute_change"] = stab["estimate_flags_excluded"] - stab["estimate_all_valid"]
stab["percent_change"] = stab["absolute_change"] / stab["estimate_all_valid"].abs() * 100
stab["p_holm_all"] = holm(stab["p_all"]); stab["p_holm_flags_excluded"] = holm(stab["p_flags_excluded"])
stab["direction_changed"] = np.sign(stab["estimate_all_valid"] - stab["_center"]) != np.sign(stab["estimate_flags_excluded"] - stab["_center"])
stab["significance_changed"] = (stab["p_holm_all"] < ALPHA) != (stab["p_holm_flags_excluded"] < ALPHA)
stab = stab.drop(columns="_center"); save_csv(stab, "S16_stability_summary.csv")
show(stab[["metric", "estimate_all_valid", "estimate_flags_excluded", "percent_change", "n_all", "n_flags_excluded", "p_holm_all", "p_holm_flags_excluded", "direction_changed", "significance_changed"]],
     "S16 | Stability: all valid rows vs flagged rows excluded", 3)
n_dir, n_sig = int(stab["direction_changed"].sum()), int(stab["significance_changed"].sum())
print(f"S16 | {len(stab)} key estimates re-run: {n_dir} change of direction, {n_sig} change of significance (p_holm vs {ALPHA}).")
for _, r in stab[stab["direction_changed"] | stab["significance_changed"]].iterrows():
    print(f"     -> {r['metric']}: direction changed={r['direction_changed']}, significance changed={r['significance_changed']} (to be explained in Findings, Task 31)")
add_result("S16", "Q21/Q03 Stability of key results after excluding flagged rows", len(stab), 0, "Same functions run twice (all valid vs flags excluded); Holm per run", float(n_dir), float(n_sig), np.nan, np.nan, np.nan,
           f"statistic = estimates changing direction, p_value column holds the number of estimates changing significance ({n_sig}) - see S16_stability_summary.csv. Any change is explained in Findings (Task 31), not hidden.", family="S16")

# %% S17 reporting and reproducibility
add_result("S17", "All: reporting and reproducibility", 0, 0, "CSV/Excel exports, charts, dashboard pages, metadata, requirements", np.nan, np.nan, np.nan, np.nan, np.nan,
           "Notebook runs top to bottom (Restart and Run All) with no manual step; seed 42 for every resampling. SQL / Power BI reconciliation is Task 29.", family="S17")
results = pd.DataFrame(stats_rows)
for fam, ix in results.groupby("_family").groups.items():
    ix = [i for i in ix if pd.notna(results.loc[i, "p_value"])]
    if ix and fam not in ("S16", "S1-normality"): results.loc[ix, "p_holm"] = holm(results.loc[ix, "p_value"].astype(float))
results["significant_after_holm"] = np.where(results["p_holm"].notna(), np.where(results["p_holm"] < ALPHA, "yes", "no"), "")
PLAN_COLS = ["step", "question", "n_valid", "n_excluded", "method", "statistic", "p_value", "p_holm", "effect_size", "ci_low", "ci_high"]
export = results[PLAN_COLS + ["significant_after_holm", "note"]]
export.to_csv(OUT / "stats_results.csv", index=False)
kpi_table.to_csv(OUT / "kpi_results.csv", index=False)
dq_log = KT["recon"]; dq_log.to_csv(OUT / "duplicate_and_cleaning_log.csv", index=False)
T["PO_Conflict_Log"].to_csv(OUT / "conflicting_po_id_qty_log.csv", index=False)
validity.to_csv(OUT / "S0_valid_row_checks.csv", index=False)
with pd.ExcelWriter(OUT / "Statistical_Results_Tables.xlsx", engine="openpyxl") as xw:
    export.to_excel(xw, sheet_name="stats_results", index=False); kpi_table.to_excel(xw, sheet_name="kpi_results", index=False)
    validity.to_excel(xw, sheet_name="S0_valid_row_checks", index=False); desc_df.to_excel(xw, sheet_name="S1_descriptive", index=False)
    dq_log.to_excel(xw, sheet_name="duplicate_log", index=False); KT["completeness"].to_excel(xw, sheet_name="PK08_completeness", index=False); dash_check.to_excel(xw, sheet_name="PK02_dashboard", index=False)
    for f in sorted(OUT.glob("S[0-9]*.csv")):
        nm = f.stem[:31]
        if nm not in ("S0_valid_row_checks",): pd.read_csv(f).to_excel(xw, sheet_name=nm, index=False)
(OUT / "requirements.txt").write_text("pandas>=2.2\nnumpy>=1.26\nscipy>=1.11\nstatsmodels>=0.14\nmatplotlib>=3.8\nopenpyxl>=3.1\nnbformat\n", encoding="utf-8")
def _ver(p):
    try: return _md.version(p)
    except Exception: return "not installed (built-in fallback formulas used)"
metadata = {"source_workbook": SOURCE.name, "clean_rows": {k: int(len(v)) for k, v in [("shipments", ship), ("inventory_daily", inv), ("purchase_orders", po), ("patient_cases", cases)]},
            "raw_rows": {r["table"]: int(r["raw_rows"]) for _, r in KT["recon"].iterrows()}, "valid_rows": {"po_on_time": len(po_valid), "stockout": len(inv_valid), "lead_time": c_lead, "freight_per_kg": c_fpk},
            "approved_decisions": ["Partially Received counts as received only with a valid received_date", "Rejected orders excluded from the on-time denominator and reported separately",
                                   "Out_of_Period rows are flagged and kept; Stockout Rate uses all 8,926 valid rows, weekly trend and stability use the 1 Jan-31 Mar 2026 window",
                                   "Conflicting po_id groups keep the first row; quantity discrepancy logged", "S09 excluded from supplier comparisons", "Blank values remain NULL; extreme values flagged, not deleted"],
            "results_rows": int(len(export)), "kpi_rows": int(len(kpi_table)), "dashboard_visuals": int(dash_check["drawn"].sum()), "significance_alpha": ALPHA, "min_group_n": MIN_N,
            "bootstrap_resamples_spearman": N_BOOT, "bootstrap_resamples_effect_size": N_BOOT_EFFECT, "random_seed": SEED,
            "library_versions": {p: _ver(p) for p in ["pandas", "numpy", "scipy", "statsmodels", "matplotlib", "openpyxl"]}}
(OUT / "run_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

# %% [markdown]
# ## Final results — everything calculated in this run

# %% Final printout
show(validity, "S0 | Valid-row checks against the Project Plan")
print("\n" + "=" * 100 + "\nKPI SCOREBOARD (all KPIs of the KPIs Document)\n" + "=" * 100)
sb = kpi_table.copy(); sb["value"] = sb["value"].map(fmt); show(sb[["layer", "kpi", "value", "unit", "n_valid", "n_excluded", "question"]], digits=2)
print("\n" + "=" * 100 + "\nSTATISTICAL RESULTS TABLE (stats_results.csv)\n" + "=" * 100)
disp = export.copy(); disp["question"] = disp["question"].str.slice(0, 62); disp["method"] = disp["method"].str.slice(0, 34)
for c in ["statistic", "p_value", "p_holm", "effect_size", "ci_low", "ci_high"]: disp[c] = disp[c].map(lambda v: "" if pd.isna(v) else (f"{v:.3g}"))
print(disp.drop(columns="note").to_string(index=False))
sig = export[(export["significant_after_holm"] == "yes")]
print(f"\n{len(export)} result rows | {len(sig)} significant after Holm at alpha={ALPHA} | files written to: {OUT.resolve()}")
print("Interpretation limits: 46-row shipment sample (exploratory subgroups); synthetic hospital layer (not clinical evidence); association is not causation; EGP values are estimates.")
