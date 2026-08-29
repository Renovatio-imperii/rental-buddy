#!/usr/bin/env python3
"""
Fetch a fresh copy of URA residential rental data into a separate SQLite DB.

This script does not read from or write to the existing ura-data database.
It stores every rental row returned by the URA API for each refPeriod queried.
"""

import argparse
import json
import sqlite3
import time
import urllib.error
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from period_utils import sqlite_mmyy_extreme

from data_layer_metadata import write_metadata
from ura_api_client import UraApiClient

RENTAL_SERVICE = "PMI_Resi_Rental"


def fetch_rental_period(client, ref_period):
    query = urllib.parse.urlencode(
        {
            "service": RENTAL_SERVICE,
            "refPeriod": ref_period,
        }
    )
    return client.fetch_service(query)


def make_ref_periods(start_year, end_year):
    periods = []
    for year in range(start_year, end_year + 1):
        for quarter in range(1, 5):
            periods.append(f"{year:02d}q{quarter}")
    return periods


def init_db(db_path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS fresh_raw_rentals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            refPeriod TEXT NOT NULL,
            project TEXT,
            street TEXT,
            x REAL,
            y REAL,
            areaSqm TEXT,
            rent REAL,
            leaseDate TEXT,
            propertyType TEXT,
            district TEXT,
            noOfBedRoom TEXT,
            fetched_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS fetch_log (
            refPeriod TEXT PRIMARY KEY,
            status TEXT,
            api_status TEXT,
            message TEXT,
            project_blocks INTEGER DEFAULT 0,
            rental_rows INTEGER DEFAULT 0,
            fetched_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fresh_project_date ON fresh_raw_rentals(project, leaseDate)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fresh_lease_date ON fresh_raw_rentals(leaseDate)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fresh_refperiod ON fresh_raw_rentals(refPeriod)")
    write_metadata(conn, schema_version="fresh_rentals_v1", source="URA_API:PMI_Resi_Rental")
    conn.commit()
    return conn


def insert_period(conn, ref_period, response, fetched_at):
    api_status = response.get("Status")
    message = response.get("Message") or response.get("Result") if isinstance(response.get("Result"), str) else response.get("Message")

    if api_status != "Success" or not isinstance(response.get("Result"), list):
        conn.execute(
            """
            INSERT OR REPLACE INTO fetch_log
            (refPeriod, status, api_status, message, project_blocks, rental_rows, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (ref_period, "skipped", api_status, str(message), 0, 0, fetched_at),
        )
        conn.commit()
        return 0, 0

    project_blocks = response["Result"]
    rental_rows = 0

    for block in project_blocks:
        project = block.get("project")
        street = block.get("street")
        x_coord = block.get("x")
        y_coord = block.get("y")
        for rental in block.get("rental", []):
            bedroom = rental.get("noOfBedRoom") or rental.get("noOfBedrooms")
            rent = rental.get("rent")
            try:
                rent = float(rent) if rent not in (None, "") else None
            except ValueError:
                rent = None
            conn.execute(
                """
                INSERT INTO fresh_raw_rentals
                (refPeriod, project, street, x, y, areaSqm, rent, leaseDate,
                 propertyType, district, noOfBedRoom, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ref_period,
                    project,
                    street,
                    x_coord,
                    y_coord,
                    rental.get("areaSqm"),
                    rent,
                    rental.get("leaseDate"),
                    rental.get("propertyType"),
                    rental.get("district"),
                    bedroom,
                    fetched_at,
                ),
            )
            rental_rows += 1

    conn.execute(
        """
        INSERT OR REPLACE INTO fetch_log
        (refPeriod, status, api_status, message, project_blocks, rental_rows, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (ref_period, "inserted", api_status, None, len(project_blocks), rental_rows, fetched_at),
    )
    conn.commit()
    return len(project_blocks), rental_rows


def write_summary(conn, output_path):
    first_lease = sqlite_mmyy_extreme("leaseDate", "MIN")
    latest_lease = sqlite_mmyy_extreme("leaseDate", "MAX")
    summary = {
        "created_at": datetime.now().isoformat(),
        "total_rows": conn.execute("SELECT COUNT(*) FROM fresh_raw_rentals").fetchone()[0],
        "rows_by_refPeriod": conn.execute(
            """
            SELECT refPeriod, COUNT(*), {first_lease}, {latest_lease}
            FROM fresh_raw_rentals
            GROUP BY refPeriod
            ORDER BY refPeriod
            """.format(first_lease=first_lease, latest_lease=latest_lease)
        ).fetchall(),
        "rows_by_leaseDate": conn.execute(
            """
            SELECT leaseDate, COUNT(*)
            FROM fresh_raw_rentals
            GROUP BY leaseDate
            ORDER BY CAST(SUBSTR(leaseDate, 3, 2) AS INTEGER), CAST(SUBSTR(leaseDate, 1, 2) AS INTEGER)
            """
        ).fetchall(),
        "fetch_log": conn.execute(
            """
            SELECT refPeriod, status, api_status, message, project_blocks, rental_rows
            FROM fetch_log
            ORDER BY refPeriod
            """
        ).fetchall(),
    }
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="Output SQLite database path")
    parser.add_argument("--summary", required=True, help="Output summary JSON path")
    parser.add_argument("--start-year", type=int, default=21, help="Two-digit start year, default 21")
    parser.add_argument("--end-year", type=int, default=26, help="Two-digit end year, default 26")
    parser.add_argument("--sleep", type=float, default=0.2, help="Pause between API requests")
    args = parser.parse_args()

    db_path = Path(args.db)
    summary_path = Path(args.summary)

    if db_path.exists():
        db_path.unlink()
    if summary_path.exists():
        summary_path.unlink()

    conn = init_db(db_path)
    periods = make_ref_periods(args.start_year, args.end_year)

    print(f"Writing fresh URA rental DB: {db_path}")
    print(f"Fetching refPeriods: {periods[0]} through {periods[-1]}")

    client = UraApiClient(timeout=60, retries=2)

    for ref_period in periods:
        fetched_at = datetime.now(timezone.utc).isoformat()
        try:
            response = fetch_rental_period(client, ref_period)
            project_blocks, rental_rows = insert_period(conn, ref_period, response, fetched_at)
            if rental_rows:
                print(f"{ref_period}: {rental_rows:,} rows from {project_blocks:,} projects")
            else:
                print(f"{ref_period}: no rows ({response.get('Status')}: {response.get('Message') or response.get('Result')})")
        except urllib.error.HTTPError as exc:
            print(f"{ref_period}: HTTP error {exc.code}")
            conn.execute(
                """
                INSERT OR REPLACE INTO fetch_log
                (refPeriod, status, api_status, message, fetched_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ref_period, "error", "HTTPError", str(exc), fetched_at),
            )
            conn.commit()
        except Exception as exc:
            print(f"{ref_period}: error {exc}")
            conn.execute(
                """
                INSERT OR REPLACE INTO fetch_log
                (refPeriod, status, api_status, message, fetched_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ref_period, "error", "Exception", str(exc), fetched_at),
            )
            conn.commit()
        time.sleep(args.sleep)

    write_summary(conn, summary_path)
    total = conn.execute("SELECT COUNT(*) FROM fresh_raw_rentals").fetchone()[0]
    conn.close()
    print(f"Done. Total rows: {total:,}")
    print(f"Summary: {summary_path}")


if __name__ == "__main__":
    main()
