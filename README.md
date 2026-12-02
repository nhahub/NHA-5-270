# README and Execution Guide

## Supply Chain Performance Analysis

**Shipment Delays, Cost Efficiency, Inventory Availability, and the
Impact of Shortages on Patient Cases**

------------------------------------------------------------------------

# Part A. README

## 1. What this project is

The project analyses supply-chain performance in four areas: shipment
delays, cost efficiency, inventory availability and the association
between shortages and patient cases.

It combines a shipments table with a synthetic hospital layer
(inventory, purchase orders, patient cases) and delivers a five-page
Power BI dashboard of **20 charts and 20 KPI cards** (four of each per
page) that answers **21 analytical questions (Q01–Q21)**.

## 2. Team

| Member | Role                                |
|:-------|:------------------------------------|
| Hossam | Technical Analytics Lead            |
| Yahia  | Data Preparation & Testing Lead     |
| Ola    | Data Quality & Review Lead          |
| Aya    | Data Dictionary & Requirements Lead |

## 3. Data

- **Source:** `Data_Final_project_IR.xlsx`.From Kaggle original source contain One shipments sheet (`in`),
  six hospital-layer sheets and four reference sheets.
- **Clean layer:** `Data_Final_project_IR_cleaned_3.xlsx` with four
  analytical tables (`Clean_Shipments`, `Clean_Inventory`, `Clean_PO`,
  `Clean_Patients`), the reference tables `items`, `suppliers` and
  `hospitals`, and the logs `Cleaning_Log`, `Duplicate_Log`,
  `PO_Conflict_Log` and `Exceptions`.
- The shipments table and the hospital tables are two separate families.
  **They are never joined.**
- The hospital layer is synthetic. Results on it are descriptive and
  make no causal or medical claim.

## 4. Rules that apply to every result

- Blank values stay `NULL`; they are never replaced by zero.
- Outliers and quality problems are flagged, not deleted.
- Every visual shows its valid sample size.
- Stockout is recomputed from `unmet_demand_qty > 0`; the source
  `stockout_flag` is not used.
- Countries with fewer than 5 shipments and vendors with fewer than 3
  are grouped as **Other**; the regional distribution centre (`S09`) is
  excluded from vendor rankings.
- Unmet Demand EGP and Wastage Value EGP are estimates, not confirmed
  losses.
- Dates are written `dd/mm/yyyy`.

## 5. Repository structure

**Repository:** <https://github.com/nhahub/NHA-5-270>  
**Main branch:** `main`

| Folder / file                                                | Content                                                                                                                                                                                                             |
|:-------------------------------------------------------------|:--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `scripts`                                                    | SQL scripts: staging import and the integrity checks (`Task11_Integrity_Checks_FINAL.sql`).                                                                                                                         |
| `data`                                                       | The seven Staging CSV files loaded by the staging script.                                                                                                                                                           |
| `Row Data & Cleaning Data`                                   | `Row_Data.xlsx` (source workbook) and `Data_Final_project_IR_cleaned_3.xlsx` (clean layer).                                                                                                                         |
| `docs`                                                       | Planning, design, testing and final documents.                                                                                                                                                                      |
| `Weeks_Deliverables_2-7`                                     | `Week_2` to `Week_7` folders (`Week_3` holds the Python notebook; `Week_5` the Power BI file and dashboard screenshots; `Week_6` the master reconciliation; `Week_7` the technical sign-off).                       |
| `Project Infographic & Presentation`                         | Infographic and presentation.                                                                                                                                                                                       |
| `.github/workflows/run-sql.yml`                              | **Healthcare Supply Chain SQL Automation (GitHub Actions):** on every push or pull request it starts SQL Server 2022, creates `SupplyChainProject_DB`, imports the Staging CSV files and runs the integrity checks. |
| `.github/workflows/task16-run.yml` (`task-16-hossam` branch) | **Task16 - Run analysis:** installs `requirements.txt`, runs `Task16_Python_Statistical_Analysis.py` and fails if the S0 valid-row check shows a difference or the results files are empty.                         |

### Version control

One repository, a `main` branch plus one branch per member, and a pull
request before every merge.

## 6. Tools

| Use                                    | Tool                                                            |
|:---------------------------------------|:----------------------------------------------------------------|
| Inspection, documentation and cleaning | Microsoft Excel                                                 |
| Database, staging and integrity checks | SQL Server Express with SSMS (database `SupplyChainProject_DB`) |
| Analytics                              | Python 3 with pandas, NumPy, SciPy, statsmodels, matplotlib     |
| Modelling and dashboard                | Power BI Desktop (Power Query, Model view, DAX, Report view)    |
| Version control                        | GitHub (`git`)                                                  |
| Documentation                          | Microsoft Word, PowerPoint or PDF                               |

## 7. Dashboard

Each of the five report pages contains four KPI cards and four charts.

| Page                                  | KPI cards (4)                                                                   | Charts (4)                                                                                                                                                |
|:--------------------------------------|:--------------------------------------------------------------------------------|:----------------------------------------------------------------------------------------------------------------------------------------------------------|
| **1. Executive Overview**             | Shipment Value USD; Shipment Rows; Case Count; PO Rows                          | Shipment Value trend; Shipment Value by Product Group; Top countries by Shipment Value; Schedule Status Distribution                                      |
| **2. Delivery & Cycle Time**          | Late Shipment Count; On-Schedule Rate; Median Delay Days; Median Lead Time Days | Delivery Delay Distribution; Average Delay by Shipment mode; Lead Time by Country; Customs Clearance vs Lead Time                                         |
| **3. Suppliers & Cost**               | Total Supplier; Shipment Value USD; Freight to Value Ratio; Freight cost        | Top Suppliers by Shipment Value; Freight Cost by Shipment mode; Freight by Product Group; Freight Cost vs Shipment Weight                                 |
| **4. Purchase Orders & Inventory**    | PO On-Time Rate; PO Fill Rate; Stockout Rate; Unmet Demand Quantity             | PO Status Composition; Supplier Lead Time & Reliability; Unmet Demand; Inventory Risk Matrix                                                              |
| **5. Case Impact & Decision Quality** | Case Count; Mean Treatment Delay Hours; Mortality Share; Deaths                 | Treatment Delay by Diagnosis; Outcome Distribution Across Treatment Status; Stockout vs Stock-Related Delay Share; Shortage-Type Composition by Diagnosis |

Each visual is linked to a question, a source column and a KPI in the
**Analytical Question Map**.

## 8. Where to find what

| Document                                        | What it holds                                                                                |
|:------------------------------------------------|:---------------------------------------------------------------------------------------------|
| KPIs Document                                   | Definition and denominator of every KPI.                                                     |
| Analytical Question Map                         | Question, KPI, source columns, visual, fields, valid n and limit for each of the 38 visuals. |
| Data Quality Rules (approved)                   | Cleaning and validation rules and categorical mappings.                                      |
| Data Dictionary                                 | Meaning of each column.                                                                      |
| Before/After Reconciliation                     | Raw-to-clean comparison and open items.                                                      |
| Dashboard UX Specification                      | Wireframes and UI/UX guidelines.                                                             |
| ER Diagram and Logical & Physical Schema        | Tables, keys and relationships.                                                              |
| Software Architecture, DFD and Technology Stack | Layers, data flow, repository and reproducibility.                                           |
| Master Reconciliation and Technical Sign-off    | Cross-check of SQL, Python and Power BI results.                                             |

------------------------------------------------------------------------

# Part B. Execution Guide

The guide follows the data flow of the architecture: each step reads
only from the step before it. Every step ends with a check; **do not
continue if a check fails**. Script and file names are those stored in
the repository folder named in each step.

## 1. Before you start

- Clone the [repository](https://github.com/nhahub/NHA-5-270) and work
  on your own branch; open a pull request before merging to `main`.
- Install:
  - SQL Server Express with SSMS
  - Python 3
  - Power BI Desktop
- The source workbook (`Row_Data.xlsx`) and the clean workbook
  (`Data_Final_project_IR_cleaned_3.xlsx`) are in
  `Row Data & Cleaning Data`. The source copy is read only and is never
  edited.
- The seven Staging CSV files are in the `data` folder and are loaded
  from `/var/opt/mssql/data_files/` on the SQL Server machine, the path
  used by script 01.
- Steps 1 and 2 also run automatically in GitHub Actions
  (`.github/workflows/run-sql.yml`) on every push and pull request. The
  pipeline starts SQL Server 2022, imports the CSV files and runs the
  integrity checks, so a failed run means a failed check.

## 2. Steps

|  \# | Step                                                                                                                                                                                                                                                                                                                                                                                            | Folder                                       | Input                                                                                                                                                                        | Output                                                                               | Check                                                                                                                                                                                                                                                                                                          |
|----:|:------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|:---------------------------------------------|:-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------|:-------------------------------------------------------------------------------------|:---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
|   1 | In SSMS, open `01_Create_Staging_Tables_and_Import.sql` and run it on `SupplyChainProject_DB`. It creates the 7 Staging tables (all columns `NVARCHAR`, no cleaning) and loads the 7 CSV files from `/var/opt/mssql/data_files/`.                                                                                                                                                               | `scripts`, `data`                            | 7 Staging CSV files (`Staging_in`, `Staging_inventory_daily`, `Staging_purchase_orders`, `Staging_patient_cases`, `Staging_hospitals`, `Staging_items`, `Staging_suppliers`) | 7 Staging tables                                                                     | The script prints **OK** for every table and stops with an error on any mismatch: `Staging_in` 46, `Staging_inventory_daily` 10,793, `Staging_purchase_orders` 2,187, `Staging_patient_cases` 5,665, `Staging_hospitals` 4, `Staging_items` 30, `Staging_suppliers` 9.                                         |
|   2 | Run `Task11_Integrity_Checks_FINAL.sql` (read only; no row is changed). Run it only after step 1.                                                                                                                                                                                                                                                                                               | `scripts`                                    | Staging tables                                                                                                                                                               | Integrity report (sections 1 to 9)                                                   | Shipments 46 rows, 46 distinct IDs, 0 duplicates; inventory 162 full duplicates; purchase orders 19 full duplicates and 5 conflicting `po_id` groups (2,187 to 2,163); patient cases 67 duplicates; orphan hospital codes 23 / 4 / 10; invalid item codes 35 / 8 / 22; section 9 status is Match on every row. |
|   3 | Cleaning is done in Excel; SQL (steps 1 and 2) only detects the problems. Use the clean layer `Data_Final_project_IR_cleaned_3.xlsx` (folder `Row Data & Cleaning Data`), produced with the approved rules in `Task08_Data_Quality_Rules_Approved.xlsx` (`Weeks_Deliverables_2-7/Week_2_Deliverables`). **Do not clean again.**                                                                 | `Row Data & Cleaning Data`                   | Source workbook, approved rules                                                                                                                                              | `Clean_Shipments`, `Clean_Inventory`, `Clean_PO`, `Clean_Patients` and the four logs | Clean rows: 46, 10,576, 2,163, 5,598; raw rows minus removed duplicates and conflicts equal clean rows (variance 0).                                                                                                                                                                                           |
|   4 | Check business keys in each clean table.                                                                                                                                                                                                                                                                                                                                                        | `scripts`                                    | Clean tables                                                                                                                                                                 | Key check                                                                            | `id`, `record_id`, `po_id` and `case_id` are unique and never `NULL` in all four tables.                                                                                                                                                                                                                       |
|   5 | Run the KPI queries (Appendix A; source: SQL Benchmarks sheet of `Hossam_Task29_Master_Reconciliation_UPDATED.xlsx` in `Weeks_Deliverables_2-7/Week_6_Deliverables`) and keep the results.                                                                                                                                                                                                      | `Appendix A`                                 | Clean tables                                                                                                                                                                 | KPI result tables                                                                    | Results equal the expected values in section 3.                                                                                                                                                                                                                                                                |
|   6 | Unzip `Task16_Week3_Hossam_Deliverables.zip`, run `pip install -r requirements.txt`, keep the notebook and `Data_Final_project_IR_cleaned_2.xlsx` in the same folder, then open `Task16_Python_Statistical_Analysis.ipynb` and run **Restart Kernel and Run All** (about 1 minute). To run without Jupyter, use Python 3.12 and run `python Task16_Python_Statistical_Analysis.py`. Seed: `42`. | `Week_3_Deliverables`                        | Clean workbook                                                                                                                                                               | `outputs/stats_results.csv`, `outputs/kpi_results.csv`, charts and dashboard images  | The S0 valid-row check prints 16 of 16 matches; the results files are written to the `outputs` folder; no manual step needed.                                                                                                                                                                                  |
|   7 | Open `Modeling_Dashboard_Supply_chain_final.pbix` in Power BI Desktop, click **Refresh** to reload the import from the clean tables and open Model view to confirm the relationships.                                                                                                                                                                                                           | `Weeks_Deliverables_2-7/Week_5_Deliverables` | Clean tables                                                                                                                                                                 | Refreshed model                                                                      | 8 relationships (7 active, 1 inactive); no relationship between shipments and any hospital table.                                                                                                                                                                                                              |
|   8 | Check the five report pages and their measures (Appendix B): 1 Executive Overview, 2 Delivery & Cycle Time, 3 Suppliers & Cost, 4 Purchase Orders & Inventory, 5 Case Impact & Decision Quality.                                                                                                                                                                                                | `Weeks_Deliverables_2-7/Week_5_Deliverables` | Model                                                                                                                                                                        | Five pages, each with 4 KPI cards and 4 charts                                       | KPI cards equal step 5 and step 6 (PO on-time 88.33%, stockout 16.06%, fill rate 101.08%, late shipments 0).                                                                                                                                                                                                   |
|   9 | Compare SQL, Python and Power BI values and explain every difference (`Hossam_Task29_Master_Reconciliation_UPDATED.xlsx` in `Week_6_Deliverables`; `Hossam_Task33_Technical_Signoff_Final_QA_UPDATED-1.xlsx` in `Week_7_Deliverables`).                                                                                                                                                         | `Week_6_Deliverables`, `Week_7_Deliverables` | Results of steps 5 to 8                                                                                                                                                      | Reconciliation report                                                                | No critical difference left open.                                                                                                                                                                                                                                                                              |
|  10 | Commit to your branch, open a pull request and merge to `main`.                                                                                                                                                                                                                                                                                                                                 | All                                          | Deliverables                                                                                                                                                                 | Versioned submission                                                                 | Pull request approved.                                                                                                                                                                                                                                                                                         |

## 3. Expected results (Master Reconciliation, Task 29)

These values come from the clean layer and are the reference for steps 3
to 8.

| Metric                     | Table             | Expected value | Definition                                                                  |
|:---------------------------|:------------------|---------------:|:----------------------------------------------------------------------------|
| Shipment rows              | `Clean_Shipments` |             46 | All 46 records retained; no removals in row reconciliation.                 |
| Late shipments             | `Clean_Shipments` |              0 | `Delay_Days > 0`; zero late rows.                                           |
| PO on-time rate            | `Clean_PO`        |         88.33% | 1,733 / 1,962 date-valid PO rows; 201 excluded from denominator.            |
| Valid PO date denominator  | `Clean_PO`        |          1,962 | `PO_On_Time` not null.                                                      |
| Inventory stockout rate    | `Clean_Inventory` |         16.06% | 1,425 / 8,875 `Valid_Stockout_Row`; overall rate, not Critical-only.        |
| Valid stockout denominator | `Clean_Inventory` |          8,875 | `Valid_Stockout_Row = 1`.                                                   |
| Fill rate                  | `Clean_Inventory` |        101.08% | Total dispensed / total requested; flagged \>100% records remain in source. |

> **Important:** Fill rate above 100% is not a performance pass; flagged
> rows stay in the data.

## 4. Reproducibility

- The Python notebook runs from top to bottom with no manual step and
  uses NumPy `default_rng(42)` for every resampling.
- Library versions are saved in `requirements.txt` (`pip freeze`).
- Results are written to `stats_results.csv` with the columns: `step`,
  `question`, `n_valid`, `n_excluded`, `method`, `statistic`, `p_value`,
  `p_holm`, `effect_size`, `ci_low`, `ci_high`.
- Hospital-layer group size minimum is 30; countries 5; vendors 3 (one
  shared constant for Python and DAX).

## 5. Troubleshooting

| Symptom                                                      | Check                                                                                                                          |
|:-------------------------------------------------------------|:-------------------------------------------------------------------------------------------------------------------------------|
| A row count differs from the expected value                  | Compare with the Row Reconciliation of the Master Reconciliation; check the exact-duplicate and conflict removals in the logs. |
| A KPI differs between tools                                  | Check the denominator (valid rows only) and that `NULL`s were not turned into zero.                                            |
| Stockout rate differs                                        | Confirm it is computed from `unmet_demand_qty > 0`, not from the source `stockout_flag`.                                       |
| A date looks wrong                                           | Dates must be parsed explicitly as `dd/mm/yyyy`.                                                                               |
| Power BI shows a number for shipments and hospitals together | The two families must not be related; remove any relationship between them.                                                    |

------------------------------------------------------------------------

# Appendix A. SQL reference queries

Run on the clean tables and compare with the expected values.

## Count and row reconcile

``` sql
SELECT COUNT(*) AS row_count FROM Clean_Shipments;
SELECT COUNT(*) AS row_count FROM Clean_Inventory;
SELECT COUNT(*) AS row_count FROM Clean_PO;
SELECT COUNT(*) AS row_count FROM Clean_Patients;
```

## Shipment delay

``` sql
SELECT
    Schedule_Status,
    COUNT(*) AS shipments,
    MIN(Delay_Days) AS min_delay,
    MAX(Delay_Days) AS max_delay,
    AVG(Delay_Days) AS avg_delay
FROM Clean_Shipments
GROUP BY Schedule_Status;
```

## PO on-time benchmark

``` sql
SELECT
    SUM(CASE WHEN PO_On_Time = 1 THEN 1 ELSE 0 END) AS on_time,
    SUM(CASE WHEN PO_On_Time = 0 THEN 1 ELSE 0 END) AS late,
    COUNT(PO_On_Time) AS valid_denominator,
    1.0 * SUM(CASE WHEN PO_On_Time = 1 THEN 1 ELSE 0 END)
        / NULLIF(COUNT(PO_On_Time), 0) AS on_time_rate
FROM Clean_PO;
```

## Inventory stockout

``` sql
SELECT
    SUM(CASE WHEN Stockout_Day_Flag = 1 THEN 1 ELSE 0 END) AS stockout_days,
    COUNT(Stockout_Day_Flag) AS valid_denominator,
    1.0 * SUM(CASE WHEN Stockout_Day_Flag = 1 THEN 1 ELSE 0 END)
        / NULLIF(COUNT(Stockout_Day_Flag), 0) AS stockout_rate
FROM Clean_Inventory
WHERE Valid_Stockout_Row = 1;
```

## Inventory fill rate

``` sql
SELECT
    SUM(dispensed_qty) AS total_dispensed,
    SUM(requested_qty) AS total_requested,
    1.0 * SUM(dispensed_qty) / NULLIF(SUM(requested_qty), 0) AS fill_rate
FROM Clean_Inventory;
```

## Crude mortality by shortage group

``` sql
SELECT
    Shortage_Type_Group,
    SUM(CASE WHEN outcome = 'Died' THEN 1 ELSE 0 END) AS deaths,
    SUM(CASE WHEN outcome IN ('Died', 'Recovered') THEN 1 ELSE 0 END) AS denominator,
    1.0 * SUM(CASE WHEN outcome = 'Died' THEN 1 ELSE 0 END)
        / NULLIF(
            SUM(CASE WHEN outcome IN ('Died', 'Recovered') THEN 1 ELSE 0 END),
            0
        ) AS crude_mortality
FROM Clean_Patients
WHERE Shortage_Type_Group IN ('Shortage', 'No shortage')
GROUP BY Shortage_Type_Group;
```

------------------------------------------------------------------------

# Appendix B. Core DAX measures

## Shipment Count (All shipment rows)

``` dax
Shipment Count = COUNTROWS(Clean_Shipments)
```

## Late Shipment Count (Delay_Days \> 0)

``` dax
Late Shipments =
    CALCULATE(
        COUNTROWS(Clean_Shipments),
        Clean_Shipments[Delay_Days] > 0
    )
```

## Median Upstream Delay (Median delay)

``` dax
Median Delay Days = MEDIAN(Clean_Shipments[Delay_Days])
```

## PO On-time Rate (PO_On_Time nulls excluded)

``` dax
PO On-Time Rate =
    DIVIDE(
        SUM(Clean_PO[PO_On_Time]),
        COUNT(Clean_PO[PO_On_Time])
    )
```

## Valid PO Count (Date-valid denominator)

``` dax
Valid PO Count = COUNT(Clean_PO[PO_On_Time])
```

## Stockout Rate (Valid stockout rows)

``` dax
Stockout Rate =
    DIVIDE(
        CALCULATE(
            COUNTROWS(Clean_Inventory),
            Clean_Inventory[Valid_Stockout_Row] = 1,
            Clean_Inventory[Stockout_Day_Flag] = 1
        ),
        CALCULATE(
            COUNTROWS(Clean_Inventory),
            Clean_Inventory[Valid_Stockout_Row] = 1
        )
    )
```

## Fill Rate (Interpret alongside flagged anomalies)

``` dax
Fill Rate =
    DIVIDE(
        SUM(Clean_Inventory[dispensed_qty]),
        SUM(Clean_Inventory[requested_qty])
    )
```

## Crude Mortality by Shortage Group

Shortage/no-shortage only; synthetic descriptive comparison. Not causal
or severity-adjusted.

``` dax
Crude Mortality by Shortage Group =
    DIVIDE(
        CALCULATE(
            COUNTROWS(Clean_Patients),
            Clean_Patients[outcome] = "Died",
            KEEPFILTERS(
                Clean_Patients[Shortage_Type_Group]
                    IN {"Shortage", "No shortage"}
            )
        ),
        CALCULATE(
            COUNTROWS(Clean_Patients),
            Clean_Patients[outcome] IN {"Died", "Recovered"},
            KEEPFILTERS(
                Clean_Patients[Shortage_Type_Group]
                    IN {"Shortage", "No shortage"}
            )
        )
    )
```

------------------------------------------------------------------------

## License and contribution

No license or contribution policy is specified in the source guide.
Follow the repository owner’s instructions for reuse and contributions.
