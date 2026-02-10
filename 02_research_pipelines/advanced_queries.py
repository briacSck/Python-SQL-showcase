"""
advanced_queries.py
===================
Demonstrates advanced SQL techniques for economics research.

Covers:
- Subqueries vs JOINs performance
- Window functions (LAG, LEAD, RANK, PARTITION BY)
- Complex aggregations with HAVING
- Recursive CTEs
- Query optimization with EXPLAIN QUERY PLAN

Author: Briac Sockalingum
"""

import sqlite3
import time
from typing import Dict, List

class AdvancedQueryExamples:
    """Showcase advanced SQL patterns for empirical research."""

    def __init__(self, db_path: str = 'economic_research.db'):
        self.conn = sqlite3.connect(db_path)
        self.cur = self.conn.cursor()

    def window_functions_growth_rates(self):
        """
        Calculate period-over-period growth rates using LAG().
        Essential for time series analysis in panel data.
        """
        print("\n" + "="*70)
        print("WINDOW FUNCTIONS: Period-over-Period Growth Rates")
        print("="*70)

        query = """
        WITH ordered_outcomes AS (
            SELECT 
                fo.firm_id,
                f.firm_name,
                f.treated,
                fo.quarter,
                fo.year,
                fo.quarter_num,
                fo.employees,
                fo.revenue,
                LAG(fo.employees) OVER (
                    PARTITION BY fo.firm_id 
                    ORDER BY fo.year, fo.quarter_num
                ) as employees_prev,
                LAG(fo.revenue) OVER (
                    PARTITION BY fo.firm_id 
                    ORDER BY fo.year, fo.quarter_num
                ) as revenue_prev
            FROM firm_outcomes fo
            JOIN firms f ON fo.firm_id = f.firm_id
        )
        SELECT 
            firm_id,
            firm_name,
            treated,
            quarter,
            employees,
            employees_prev,
            CASE 
                WHEN employees_prev IS NOT NULL AND employees_prev > 0 
                THEN ROUND(100.0 * (employees - employees_prev) / employees_prev, 2)
                ELSE NULL 
            END as employment_growth_pct,
            revenue,
            revenue_prev,
            CASE 
                WHEN revenue_prev IS NOT NULL AND revenue_prev > 0 
                THEN ROUND(100.0 * (revenue - revenue_prev) / revenue_prev, 2)
                ELSE NULL 
            END as revenue_growth_pct
        FROM ordered_outcomes
        WHERE quarter IN ('2019Q4', '2020Q1', '2020Q2')  -- Around treatment
        ORDER BY firm_id, year, quarter_num
        LIMIT 15
        """

        results = self.cur.execute(query).fetchall()

        print(f"\n{'Firm':<12} {'Quarter':<8} {'Treated':<8} {'Emp':<6} {'Emp_Prev':<9} {'Emp_Grw%':<10} {'Rev_Grw%':<10}")
        print("-"*80)
        for row in results:
            print(f"{str(row[0]):<12} {row[3]:<8} {row[2]:<8} {row[4]:<6} {str(row[5] if row[5] else 'N/A'):<9} {str(row[6] if row[6] else 'N/A'):<10} {str(row[9] if row[9] else 'N/A'):<10}")

        print("\n→ Use LAG/LEAD for: growth rates, differences, changes over time")

    def ranking_and_percentiles(self):
        """
        Rank firms by performance metrics using RANK() and NTILE().
        Useful for identifying top/bottom performers, distributional analysis.
        """
        print("\n" + "="*70)
        print("RANKING & PERCENTILES: Firm Performance Distribution")
        print("="*70)

        query = """
        WITH avg_performance AS (
            SELECT 
                fo.firm_id,
                f.firm_name,
                f.industry,
                f.treated,
                AVG(fo.employees) as avg_employees,
                AVG(fo.revenue) as avg_revenue,
                AVG(fo.profits) as avg_profits
            FROM firm_outcomes fo
            JOIN firms f ON fo.firm_id = f.firm_id
            WHERE fo.year = 2021  -- Post-treatment year
            GROUP BY fo.firm_id, f.firm_name, f.industry, f.treated
        )
        SELECT 
            firm_id,
            firm_name,
            industry,
            treated,
            ROUND(avg_employees, 0) as avg_employees,
            ROUND(avg_revenue, 0) as avg_revenue,
            -- Rank within treatment group
            RANK() OVER (
                PARTITION BY treated 
                ORDER BY avg_revenue DESC
            ) as revenue_rank_in_group,
            -- Percentile bins (quartiles)
            NTILE(4) OVER (
                PARTITION BY treated 
                ORDER BY avg_revenue
            ) as revenue_quartile,
            -- Overall rank
            RANK() OVER (ORDER BY avg_profits DESC) as profit_rank_overall
        FROM avg_performance
        ORDER BY treated, revenue_rank_in_group
        LIMIT 20
        """

        results = self.cur.execute(query).fetchall()

        print(f"\n{'Firm':<10} {'Industry':<15} {'Treat':<6} {'Avg_Emp':<9} {'Rev_Rank':<10} {'Quartile':<10}")
        print("-"*80)
        for row in results:
            print(f"{str(row[0]):<10} {row[2]:<15} {row[3]:<6} {int(row[4]):<9} {row[6]:<10} {row[7]:<10}")

        print("\n→ Use RANK/NTILE for: distribution analysis, top-k queries, percentile assignment")

    def complex_aggregation_with_having(self):
        """
        Aggregate with filtering on aggregated values using HAVING.
        Identify industries with significant treatment effects.
        """
        print("\n" + "="*70)
        print("COMPLEX AGGREGATION: Industry-Level Treatment Effects")
        print("="*70)

        query = """
        WITH firm_level_effects AS (
            SELECT 
                f.firm_id,
                f.industry,
                f.treated,
                AVG(CASE WHEN fo.year < 2020 THEN fo.employees END) as pre_employees,
                AVG(CASE WHEN fo.year >= 2020 THEN fo.employees END) as post_employees
            FROM firms f
            JOIN firm_outcomes fo ON f.firm_id = fo.firm_id
            GROUP BY f.firm_id, f.industry, f.treated
            HAVING pre_employees IS NOT NULL AND post_employees IS NOT NULL
        )
        SELECT 
            industry,
            treated,
            COUNT(*) as num_firms,
            ROUND(AVG(pre_employees), 1) as avg_pre_emp,
            ROUND(AVG(post_employees), 1) as avg_post_emp,
            ROUND(AVG(post_employees - pre_employees), 1) as avg_change,
            ROUND(100.0 * AVG((post_employees - pre_employees) / pre_employees), 2) as avg_pct_change
        FROM firm_level_effects
        GROUP BY industry, treated
        HAVING COUNT(*) >= 10  -- Only industries with sufficient sample
        ORDER BY industry, treated
        """

        results = self.cur.execute(query).fetchall()

        print(f"\n{'Industry':<15} {'Treated':<8} {'N_Firms':<9} {'Pre_Emp':<9} {'Post_Emp':<10} {'Change':<8} {'% Change':<10}")
        print("-"*100)
        for row in results:
            print(f"{row[0]:<15} {row[1]:<8} {row[2]:<9} {row[3]:<9} {row[4]:<10} {row[5]:<8} {row[6]:<10}%")

        print("\n→ Use HAVING for: filtering aggregated data, sample size restrictions")

    def subquery_vs_join_comparison(self):
        """
        Compare subquery vs JOIN performance.
        Important for optimizing queries on large datasets.
        """
        print("\n" + "="*70)
        print("QUERY OPTIMIZATION: Subquery vs JOIN Performance")
        print("="*70)

        # Approach 1: Subquery
        query_subquery = """
        SELECT 
            f.firm_id,
            f.firm_name,
            (SELECT AVG(employees) FROM firm_outcomes 
             WHERE firm_id = f.firm_id AND year >= 2020) as post_avg_emp
        FROM firms f
        WHERE f.treated = 1
        LIMIT 100
        """

        # Approach 2: JOIN with aggregation
        query_join = """
        SELECT 
            f.firm_id,
            f.firm_name,
            AVG(fo.employees) as post_avg_emp
        FROM firms f
        JOIN firm_outcomes fo ON f.firm_id = fo.firm_id
        WHERE f.treated = 1 AND fo.year >= 2020
        GROUP BY f.firm_id, f.firm_name
        LIMIT 100
        """

        # Time subquery approach
        start = time.time()
        self.cur.execute(query_subquery).fetchall()
        subquery_time = time.time() - start

        # Time JOIN approach
        start = time.time()
        self.cur.execute(query_join).fetchall()
        join_time = time.time() - start

        print(f"\nExecution times (100 firms, aggregating quarterly data):")
        print(f"  Subquery approach: {subquery_time*1000:.2f}ms")
        print(f"  JOIN approach:     {join_time*1000:.2f}ms")
        print(f"  Speedup:           {subquery_time/join_time:.2f}x")

        print("\n→ Generally prefer JOINs for aggregation; subqueries for filtering")

    def explain_query_plan(self):
        """
        Use EXPLAIN QUERY PLAN to understand query optimization.
        Critical for large dataset performance tuning.
        """
        print("\n" + "="*70)
        print("QUERY OPTIMIZATION: EXPLAIN QUERY PLAN Analysis")
        print("="*70)

        query = """
        SELECT 
            f.firm_id,
            f.firm_name,
            COUNT(*) as num_quarters,
            AVG(fo.employees) as avg_employees
        FROM firms f
        JOIN firm_outcomes fo ON f.firm_id = fo.firm_id
        WHERE f.industry = 'Technology' AND fo.year >= 2020
        GROUP BY f.firm_id, f.firm_name
        HAVING COUNT(*) > 8
        """

        print("\nQuery:")
        print(query)
        print("\nExecution Plan:")
        print("-"*80)

        plan = self.cur.execute(f"EXPLAIN QUERY PLAN {query}").fetchall()
        for row in plan:
            print(f"  {row[3]}")

        print("\n→ Use EXPLAIN to: identify missing indexes, understand scan patterns, optimize joins")

    def create_performance_indexes(self):
        """
        Demonstrate index creation for query optimization.
        Essential for large-scale research databases.
        """
        print("\n" + "="*70)
        print("INDEX CREATION for Performance Optimization")
        print("="*70)

        # Create indexes if they don't exist
        indexes = [
            ("idx_outcomes_firm_year", 
             "CREATE INDEX IF NOT EXISTS idx_outcomes_firm_year ON firm_outcomes(firm_id, year)"),
            ("idx_outcomes_year_quarter", 
             "CREATE INDEX IF NOT EXISTS idx_outcomes_year_quarter ON firm_outcomes(year, quarter_num)"),
            ("idx_firms_treated", 
             "CREATE INDEX IF NOT EXISTS idx_firms_treated ON firms(treated)"),
            ("idx_firms_industry", 
             "CREATE INDEX IF NOT EXISTS idx_firms_industry ON firms(industry)")
        ]

        for idx_name, idx_query in indexes:
            self.cur.execute(idx_query)
            print(f"  ✓ Created index: {idx_name}")

        self.conn.commit()

        print("\n→ Index on: foreign keys, WHERE clause columns, JOIN columns, GROUP BY columns")

    def close(self):
        self.conn.close()


if __name__ == "__main__":
    aq = AdvancedQueryExamples()

    print("\n" + "="*80)
    print("ADVANCED SQL TECHNIQUES FOR ECONOMICS RESEARCH")
    print("="*80)

    # Run demonstrations
    aq.window_functions_growth_rates()
    aq.ranking_and_percentiles()
    aq.complex_aggregation_with_having()
    aq.subquery_vs_join_comparison()
    aq.explain_query_plan()
    aq.create_performance_indexes()

    aq.close()

    print("\n" + "="*80)
    print("✓ All advanced query demonstrations completed")
    print("="*80)
