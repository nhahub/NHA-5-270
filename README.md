# Task 16 — Week 3 Deliverables (Hossam)
Python KPI recalculation, 5-page dashboard and statistical analysis (S0–S17), run on the **cleaned** workbook.

## Contents
- `Task16_Python_Statistical_Analysis.ipynb` — the notebook, saved **with its output** (KPI tables, dashboard pages, statistical results). Same code as `Task16_Python_Statistical_Analysis.py`.
- `Data_Final_project_IR_cleaned_2.xlsx` — cleaned workbook used as the source (Clean_* sheets + cleaning flags). Never modified.
- `outputs/stats_results.csv` — main results table: step, question, n_valid, n_excluded, method, statistic, p_value, p_holm, effect_size, ci_low, ci_high (+ significance flag and the limit-of-interpretation note).
- `outputs/kpi_results.csv` — every KPI of the KPIs Document with valid n, excluded count and 95% CI where it is a share.
- `outputs/Statistical_Results_Tables.xlsx` — results, KPIs, S0 checks, completeness, dashboard check and every supporting table.
- `outputs/dashboard/` — 5 dashboard pages (5 + 7 + 8 + 9 + 9 = 38 visuals). `outputs/charts/` — step charts.
- `outputs/S*.csv`, `duplicate_and_cleaning_log.csv`, `conflicting_po_id_qty_log.csv`, `run_metadata.json`.
- `Task16_Execution_Report.docx` — report with corrections against the previous version.

## Run
1. `pip install -r requirements.txt`
2. Keep the notebook and `Data_Final_project_IR_cleaned_2.xlsx` in the same folder.
3. Jupyter → **Restart Kernel and Run All** (about 1 minute). Everything is printed in the output and written to `outputs/`.
(Script mode: `python Task16_Python_Statistical_Analysis.py`; dashboard pages are also saved as PNG.)

## What the notebook prints, in order
S0 valid-row check vs the plan (16/16 match) → KPI results (shipments, hospital layer, data-quality KPIs) and detail tables → dashboard pages 1–5 → S1–S16 tables and charts → final KPI scoreboard and the full statistical results table.

## Rules respected
Blanks stay NULL · flagged rows are kept and counted · identical duplicates removed only in the clean layer · conflicting `po_id`: first row kept · `Partially Received` counts only with a valid `received_date` · Rejected POs excluded from the on-time denominator · S09 excluded from supplier comparisons · Stockout Rate on 8,926 valid rows (source `stockout_flag` not used) · alpha 0.05 · `MIN_N` = 30 · bootstrap seed 42.

## Limits
46-row shipment sample (subgroups exploratory) · synthetic hospital layer (not clinical evidence) · association is not causation · EGP values are estimates. SQL / Power BI reconciliation stays in Task 29.
