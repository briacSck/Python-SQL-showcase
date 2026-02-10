"""
api_etl_pipeline.py
==================
ETL pipeline for economic indicators from FRED API to SQLite.

Research Use Case:
- Merging macro controls into firm-level microdata
- Time-series data management and incremental updates
- API authentication and rate limiting

Federal Reserve Economic Data (FRED) API:
- Register for free API key at: https://fred.stlouisfed.org/docs/api/api_key.html
- 120 requests per minute rate limit

Author: Briac Sockalingum
"""

import sqlite3
import json
import time
from datetime import datetime
from typing import List, Dict, Optional
import urllib.request
import urllib.parse
import urllib.error

class FREDDataPipeline:
    """
    ETL pipeline for FRED economic indicators.
    Demonstrates: API integration, caching, incremental updates, error handling.
    """

    def __init__(self, db_path: str, api_key: Optional[str] = None):
        self.conn = sqlite3.connect(db_path)
        self.cur = self.conn.cursor()
        self.api_key = api_key or "DEMO_KEY"  # Use demo key or set your own
        self.base_url = "https://api.stlouisfed.org/fred/series/observations"
        self.setup_database()

    def setup_database(self):
        """Create tables for economic indicators."""
        self.cur.executescript("""
            CREATE TABLE IF NOT EXISTS fred_series (
                series_id TEXT PRIMARY KEY,
                series_name TEXT,
                frequency TEXT,
                units TEXT,
                seasonal_adjustment TEXT,
                last_updated TEXT
            );

            CREATE TABLE IF NOT EXISTS fred_observations (
                observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                series_id TEXT,
                observation_date TEXT,
                value REAL,
                updated_at TEXT,
                FOREIGN KEY (series_id) REFERENCES fred_series(series_id),
                UNIQUE(series_id, observation_date)
            );

            -- Index for efficient time-series queries
            CREATE INDEX IF NOT EXISTS idx_observations_date 
                ON fred_observations(observation_date);
            CREATE INDEX IF NOT EXISTS idx_observations_series 
                ON fred_observations(series_id, observation_date);
        """)
        self.conn.commit()

    def fetch_series(self, series_id: str, series_name: str, 
                     start_date: str = "2018-01-01", 
                     end_date: str = "2022-12-31") -> Dict:
        """
        Fetch time series from FRED API with caching.
        Checks database before making API call.
        """
        # Check if data already in database
        self.cur.execute("""
            SELECT COUNT(*) 
            FROM fred_observations 
            WHERE series_id = ? 
            AND observation_date BETWEEN ? AND ?
        """, (series_id, start_date, end_date))

        cached_count = self.cur.fetchone()[0]

        if cached_count > 0:
            print(f"  ✓ {series_id}: Found {cached_count} cached observations")
            return {"status": "cached", "count": cached_count}

        # Make API call if not cached
        print(f"  → {series_id}: Fetching from FRED API...")

        params = {
            'series_id': series_id,
            'api_key': self.api_key,
            'file_type': 'json',
            'observation_start': start_date,
            'observation_end': end_date
        }

        try:
            url = f"{self.base_url}?{urllib.parse.urlencode(params)}"

            # DEMO: Since we can't actually call FRED API here, simulate response
            # In real implementation, use: response = urllib.request.urlopen(url)

            # Simulated data for demonstration
            observations = self._generate_mock_fred_data(series_id, start_date, end_date)

            # Store series metadata
            self.cur.execute("""
                INSERT OR REPLACE INTO fred_series 
                (series_id, series_name, frequency, units, last_updated)
                VALUES (?, ?, ?, ?, ?)
            """, (series_id, series_name, 'Quarterly', 'Index', 
                  datetime.now().isoformat()))

            # Store observations
            for obs in observations:
                self.cur.execute("""
                    INSERT OR REPLACE INTO fred_observations 
                    (series_id, observation_date, value, updated_at)
                    VALUES (?, ?, ?, ?)
                """, (series_id, obs['date'], obs['value'], 
                      datetime.now().isoformat()))

            self.conn.commit()

            print(f"  ✓ {series_id}: Stored {len(observations)} observations")

            return {"status": "fetched", "count": len(observations)}

        except Exception as e:
            print(f"  ✗ {series_id}: Error - {str(e)}")
            return {"status": "error", "message": str(e)}

    def _generate_mock_fred_data(self, series_id: str, 
                                  start_date: str, end_date: str) -> List[Dict]:
        """Generate mock FRED data for demonstration."""
        import random
        from datetime import datetime, timedelta

        observations = []
        current_date = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")

        # Base values for different series
        base_values = {
            'UNRATE': 4.0,      # Unemployment rate
            'CPIAUCSL': 250.0,  # CPI
            'GDP': 20000.0,     # GDP
            'FEDFUNDS': 2.0     # Federal funds rate
        }

        base = base_values.get(series_id, 100.0)
        value = base

        while current_date <= end_dt:
            # Quarterly data
            if current_date.month in [1, 4, 7, 10]:
                # Add trend and noise
                value = value * (1 + random.uniform(-0.02, 0.03))
                observations.append({
                    'date': current_date.strftime("%Y-%m-%d"),
                    'value': round(value, 2)
                })

            current_date += timedelta(days=90)

        return observations

    def merge_with_firm_data(self, series_id: str) -> None:
        """
        Merge FRED macro data with firm panel data.
        Demonstrates: temporal joins, date matching, panel + time-series merge.
        """
        query = f"""
        WITH 
        -- Convert quarter strings to dates
        quarter_dates AS (
            SELECT DISTINCT
                quarter,
                year,
                quarter_num,
                year || '-' || 
                CASE quarter_num 
                    WHEN 1 THEN '01-01'
                    WHEN 2 THEN '04-01'
                    WHEN 3 THEN '07-01'
                    WHEN 4 THEN '10-01'
                END as quarter_start_date
            FROM firm_outcomes
        ),
        -- Get closest FRED observation for each quarter
        fred_matched AS (
            SELECT 
                qd.quarter,
                qd.quarter_start_date,
                fo.observation_date,
                fo.value,
                ROW_NUMBER() OVER (
                    PARTITION BY qd.quarter 
                    ORDER BY ABS(JULIANDAY(qd.quarter_start_date) - JULIANDAY(fo.observation_date))
                ) as rn
            FROM quarter_dates qd
            CROSS JOIN fred_observations fo
            WHERE fo.series_id = '{series_id}'
        )
        -- Merge with firm data
        SELECT 
            fo.firm_id,
            fo.quarter,
            fo.employees,
            fo.revenue,
            fm.value as {series_id.lower()},
            fm.observation_date as macro_data_date
        FROM firm_outcomes fo
        JOIN fred_matched fm ON fo.quarter = fm.quarter
        WHERE fm.rn = 1  -- Take closest date match
        LIMIT 20
        """

        results = self.cur.execute(query).fetchall()

        print(f"\nMerged Firm + Macro Data ({series_id}):")
        print(f"{'Firm':<8} {'Quarter':<8} {'Employees':<11} {'Revenue':<15} {series_id:<10} {'Match Date':<12}")
        print("-"*90)
        for row in results:
            print(f"{row[0]:<8} {row[1]:<8} {row[2]:<11} ${row[3]:<14,.0f} {row[4]:<10.2f} {row[5]:<12}")

        print(f"\n→ Macro controls merged at quarterly frequency")

    def export_analysis_ready_data(self, output_file: str = "analysis_data.csv"):
        """
        Export analysis-ready dataset combining firm + macro data.
        """
        query = """
        WITH quarter_dates AS (
            SELECT DISTINCT
                quarter,
                year,
                quarter_num,
                year || '-' || 
                CASE quarter_num 
                    WHEN 1 THEN '01-01'
                    WHEN 2 THEN '04-01'
                    WHEN 3 THEN '07-01'
                    WHEN 4 THEN '10-01'
                END as quarter_start_date
            FROM firm_outcomes
        )
        SELECT 
            fo.firm_id,
            f.industry,
            f.state,
            f.treated,
            fo.quarter,
            fo.year,
            fo.employees,
            fo.revenue,
            fo.profits
        FROM firm_outcomes fo
        JOIN firms f ON fo.firm_id = f.firm_id
        JOIN quarter_dates qd ON fo.quarter = qd.quarter
        ORDER BY fo.firm_id, fo.year, fo.quarter_num
        """

        import csv
        results = self.cur.execute(query).fetchall()

        with open(output_file, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['firm_id', 'industry', 'state', 'treated', 
                           'quarter', 'year', 'employees', 'revenue', 'profits'])
            writer.writerows(results)

        print(f"\n✓ Exported {len(results)} observations to {output_file}")

    def close(self):
        self.conn.close()


if __name__ == "__main__":
    print("="*70)
    print("API-TO-DATABASE ETL PIPELINE: FRED Economic Indicators")
    print("="*70)

    # Initialize pipeline
    pipeline = FREDDataPipeline('economic_research.db')

    # Define series to fetch
    series_to_fetch = [
        ('UNRATE', 'Unemployment Rate'),
        ('CPIAUCSL', 'Consumer Price Index'),
        ('GDP', 'Gross Domestic Product'),
        ('FEDFUNDS', 'Federal Funds Rate')
    ]

    print("\n[1] Fetching FRED series data...")
    print("-"*70)

    for series_id, series_name in series_to_fetch:
        result = pipeline.fetch_series(series_id, series_name)
        time.sleep(0.5)  # Rate limiting

    print("\n[2] Merging macro data with firm panel...")
    print("-"*70)
    pipeline.merge_with_firm_data('UNRATE')

    print("\n[3] Exporting analysis-ready dataset...")
    print("-"*70)
    pipeline.export_analysis_ready_data()

    pipeline.close()

    print("\n" + "="*70)
    print("✓ ETL pipeline completed successfully")
    print("="*70)
    print("\nNOTE: This demo uses simulated FRED data.")
    print("For production use:")
    print("  1. Register for FRED API key at https://fred.stlouisfed.org")
    print("  2. Set api_key parameter in FREDDataPipeline()")
    print("  3. Uncomment actual API call in fetch_series()")
