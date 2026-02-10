"""
panel_constructor.py
====================
Constructs balanced panel datasets for difference-in-differences analysis.

Research Use Case: 
- Preparing firm-level panel for minimum wage impact studies
- Demonstrates: JOINs, window functions, CTEs, panel balancing
- Economics Application: Event study estimation, parallel trends testing

Author: Briac Sockalingum
"""

import sqlite3
import pandas as pd
from typing import List, Tuple

class PanelConstructor:
    """Construct and validate balanced panel datasets for causal inference."""

    def __init__(self, db_path: str):
        self.conn = sqlite3.connect(db_path)
        self.cursor = self.conn.cursor()

    def create_balanced_panel(self, outcome_var: str = 'employees') -> pd.DataFrame:
        """
        Create balanced panel ensuring all firms observed in all periods.
        Uses CROSS JOIN to generate complete panel structure.
        """
        query = """
        WITH 
        -- Get all unique time periods
        time_periods AS (
            SELECT DISTINCT quarter, year, quarter_num
            FROM firm_outcomes
            ORDER BY year, quarter_num
        ),
        -- Get all firms that should be in panel
        panel_firms AS (
            SELECT DISTINCT firm_id
            FROM firms
        ),
        -- Create balanced panel skeleton
        balanced_skeleton AS (
            SELECT 
                pf.firm_id,
                tp.quarter,
                tp.year,
                tp.quarter_num
            FROM panel_firms pf
            CROSS JOIN time_periods tp
        )
        -- Join actual outcomes, flag missing observations
        SELECT 
            bs.firm_id,
            bs.quarter,
            bs.year,
            bs.quarter_num,
            f.firm_name,
            f.industry,
            f.state,
            f.treated,
            fo.revenue,
            fo.employees,
            fo.wage_bill,
            fo.profits,
            CASE WHEN fo.outcome_id IS NULL THEN 1 ELSE 0 END as missing
        FROM balanced_skeleton bs
        LEFT JOIN firm_outcomes fo 
            ON bs.firm_id = fo.firm_id AND bs.quarter = fo.quarter
        LEFT JOIN firms f ON bs.firm_id = f.firm_id
        ORDER BY bs.firm_id, bs.year, bs.quarter_num
        """

        df = pd.read_sql_query(query, self.conn)

        # Report missing observations
        missing_count = df['missing'].sum()
        total_obs = len(df)
        print(f"Panel Balance Report:")
        print(f"  Total observations: {total_obs:,}")
        print(f"  Missing observations: {missing_count:,} ({100*missing_count/total_obs:.2f}%)")
        print(f"  Firms: {df['firm_id'].nunique()}")
        print(f"  Time periods: {df['quarter'].nunique()}")

        return df

    def generate_leads_lags(self, event_date: str = '2020Q1', 
                           window: int = 8) -> pd.DataFrame:
        """
        Generate lead/lag indicators around treatment event.
        Critical for event study estimation and parallel trends testing.

        Uses window functions to compute relative time periods.
        """
        query = f"""
        WITH 
        -- Assign period numbers
        period_numbering AS (
            SELECT DISTINCT
                quarter,
                year,
                quarter_num,
                ROW_NUMBER() OVER (ORDER BY year, quarter_num) as period_id
            FROM firm_outcomes
        ),
        -- Identify treatment period
        treatment_period AS (
            SELECT period_id as treatment_period_id
            FROM period_numbering
            WHERE quarter = '{event_date}'
        )
        -- Calculate relative time
        SELECT 
            fo.outcome_id,
            fo.firm_id,
            fo.quarter,
            f.treated,
            f.industry,
            pn.period_id - tp.treatment_period_id as relative_period,
            CASE 
                WHEN pn.period_id - tp.treatment_period_id < -{window} THEN '<-{window}'
                WHEN pn.period_id - tp.treatment_period_id > {window} THEN '>{window}'
                ELSE CAST(pn.period_id - tp.treatment_period_id AS TEXT)
            END as event_time_binned,
            fo.employees,
            fo.revenue,
            fo.profits
        FROM firm_outcomes fo
        JOIN firms f ON fo.firm_id = f.firm_id
        JOIN period_numbering pn ON fo.quarter = pn.quarter
        CROSS JOIN treatment_period tp
        ORDER BY fo.firm_id, pn.period_id
        """

        df = pd.read_sql_query(query, self.conn)

        print(f"\nEvent Study Data Generated:")
        print(f"  Event date: {event_date}")
        print(f"  Relative time range: [{df['relative_period'].min()}, {df['relative_period'].max()}]")
        print(f"  Treated firms: {df[df['treated']==1]['firm_id'].nunique()}")
        print(f"  Control firms: {df[df['treated']==0]['firm_id'].nunique()}")

        return df

    def construct_did_sample(self) -> Tuple[pd.DataFrame, dict]:
        """
        Construct treatment/control groups with pre-treatment covariate balance.
        Implements basic covariate balance checks.
        """
        query = """
        WITH 
        -- Pre-treatment averages (2018-2019)
        pre_treatment_means AS (
            SELECT 
                fo.firm_id,
                AVG(fo.employees) as pre_employees,
                AVG(fo.revenue) as pre_revenue,
                AVG(fo.profits) as pre_profits,
                COUNT(*) as pre_periods
            FROM firm_outcomes fo
            WHERE fo.year < 2020
            GROUP BY fo.firm_id
        ),
        -- Post-treatment averages (2020-2022)
        post_treatment_means AS (
            SELECT 
                fo.firm_id,
                AVG(fo.employees) as post_employees,
                AVG(fo.revenue) as post_revenue,
                AVG(fo.profits) as post_profits,
                COUNT(*) as post_periods
            FROM firm_outcomes fo
            WHERE fo.year >= 2020
            GROUP BY fo.firm_id
        )
        -- Combine with firm characteristics
        SELECT 
            f.firm_id,
            f.firm_name,
            f.industry,
            f.state,
            f.treated,
            f.employees_2018,
            f.founded_year,
            2018 - f.founded_year as firm_age_2018,
            pre.pre_employees,
            pre.pre_revenue,
            pre.pre_profits,
            post.post_employees,
            post.post_revenue,
            post.post_profits,
            post.post_employees - pre.pre_employees as employees_change,
            (post.post_employees - pre.pre_employees) / NULLIF(pre.pre_employees, 0) as employees_growth_rate
        FROM firms f
        JOIN pre_treatment_means pre ON f.firm_id = pre.firm_id
        JOIN post_treatment_means post ON f.firm_id = post.firm_id
        WHERE pre.pre_periods >= 6 AND post.post_periods >= 8  -- Require sufficient observations
        """

        df = pd.read_sql_query(query, self.conn)

        # Calculate balance statistics
        balance_stats = {}
        covariates = ['pre_employees', 'pre_revenue', 'firm_age_2018']

        for var in covariates:
            treated_mean = df[df['treated']==1][var].mean()
            control_mean = df[df['treated']==0][var].mean()
            diff = treated_mean - control_mean
            normalized_diff = diff / df[var].std()

            balance_stats[var] = {
                'treated_mean': treated_mean,
                'control_mean': control_mean,
                'difference': diff,
                'normalized_diff': normalized_diff
            }

        print(f"\nDiD Sample Construction:")
        print(f"  Sample size: {len(df)} firms ({df['treated'].sum()} treated, {(~df['treated'].astype(bool)).sum()} control)")
        print(f"\n  Pre-treatment Covariate Balance:")
        print(f"  {'Variable':<20} {'Treated':<12} {'Control':<12} {'Norm.Diff':<12}")
        print(f"  {'-'*60}")
        for var, stats in balance_stats.items():
            print(f"  {var:<20} {stats['treated_mean']:>11.1f} {stats['control_mean']:>11.1f} {stats['normalized_diff']:>11.3f}")

        return df, balance_stats

    def close(self):
        self.conn.close()


if __name__ == "__main__":
    # Example usage
    pc = PanelConstructor('economic_research.db')

    print("="*70)
    print("PANEL DATA CONSTRUCTION FOR ECONOMICS RESEARCH")
    print("="*70)

    # 1. Create balanced panel
    print("\n[1] Creating Balanced Panel...")
    panel_df = pc.create_balanced_panel()

    # 2. Generate event study data
    print("\n" + "="*70)
    print("[2] Generating Event Study Data (Leads/Lags)...")
    event_df = pc.generate_leads_lags(event_date='2020Q1', window=8)

    # 3. Construct DiD sample with balance checks
    print("\n" + "="*70)
    print("[3] Constructing DiD Sample with Balance Checks...")
    did_df, balance = pc.construct_did_sample()

    pc.close()

    print("\n" + "="*70)
    print("✓ All datasets constructed successfully")
    print("="*70)
