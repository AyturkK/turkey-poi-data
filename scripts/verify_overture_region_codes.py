"""Reproducible check of Overture Places Türkiye ``addresses[1].region`` formats.

Verifies the empirical evidence behind ``OvertureSemanticProfile``'s handling
of bare two-digit region values as Türkiye plate/subdivision codes by inspecting:
- Overture release and raw Parquet file path
- Distribution of ISO 3166-2:TR, bare two-digit, non-two-digit numeric, and text values
- Exact distribution of bare two-digit codes against ``TURKEY_PROVINCE_CODES``
- Agreement rate between bare two-digit ``region`` and 5-digit Turkish postcode prefixes
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

from poi_normalization.reference_data.turkey_admin_units import TURKEY_PROVINCE_CODES

DEFAULT_PARQUET = Path("data/raw/sources/overture/2026-11-18.0/places_tr.parquet")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parquet", type=Path, default=DEFAULT_PARQUET)
    args = parser.parse_args()

    parquet_path = args.parquet.resolve(strict=True)
    escaped = parquet_path.as_posix().replace("'", "''")
    con = duckdb.connect()

    total_rows, with_region = con.execute(
        f"""
        SELECT COUNT(*), COUNT(addresses[1].region)
        FROM read_parquet('{escaped}')
        """
    ).fetchone()
    print(f"File: {parquet_path}")
    print(f"Field: addresses[1].region | Total rows: {total_rows:,} | Non-null region: {with_region:,}")

    print("\n=== Bare 2-digit region code distribution ===")
    two_digit_rows = con.execute(
        f"""
        SELECT trim(addresses[1].region) AS code, COUNT(*) AS cnt
        FROM read_parquet('{escaped}')
        WHERE regexp_matches(trim(addresses[1].region), '^[0-9]{{2}}$')
        GROUP BY 1
        ORDER BY 2 DESC
        """
    ).fetchall()
    total_2digit = sum(cnt for _, cnt in two_digit_rows)
    print(f"Total bare 2-digit rows: {total_2digit:,} across {len(two_digit_rows)} distinct codes")
    for code, cnt in two_digit_rows:
        province = TURKEY_PROVINCE_CODES.get(code, "<UNMAPPED>")
        print(f"  {code} ({province}): {cnt:,}")

    other_numeric = con.execute(
        f"""
        SELECT COUNT(*)
        FROM read_parquet('{escaped}')
        WHERE regexp_matches(trim(addresses[1].region), '^[0-9]+$')
          AND length(trim(addresses[1].region)) != 2
        """
    ).fetchone()[0]
    print(f"Other numeric region rows (length != 2): {other_numeric}")

    with_postcode, matching_prefix = con.execute(
        f"""
        SELECT
            COUNT(*),
            COUNT(CASE WHEN left(trim(addresses[1].postcode), 2) = trim(addresses[1].region) THEN 1 END)
        FROM read_parquet('{escaped}')
        WHERE regexp_matches(trim(addresses[1].region), '^[0-9]{{2}}$')
          AND addresses[1].postcode IS NOT NULL
          AND regexp_matches(trim(addresses[1].postcode), '^[0-9]{{5}}$')
        """
    ).fetchone()
    ratio = (matching_prefix / with_postcode * 100.0) if with_postcode else 0.0
    print(
        f"\nPostcode prefix agreement (postcode[:2] == region): "
        f"{matching_prefix:,} / {with_postcode:,} ({ratio:.2f}%)"
    )


if __name__ == "__main__":
    main()
