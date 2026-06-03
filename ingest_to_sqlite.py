import os
import sqlite3
import pandas as pd

CSV_NAME = "AKI_RESEARCH_MASTER_DATA_ENHANCED.csv"
DB_NAME = "aki_database.db"
CHUNK_SIZE = 50000


def create_database(db_path: str):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS clinical_events (
            source_table    TEXT,
            subject_id      INT,
            hadm_id         INT,
            icustay_id      INT,
            itemid          INT,
            charttime       TEXT,
            value           TEXT,
            valuenum        REAL,
            additional_info TEXT,
            has_esrd        INTEGER,
            had_dialysis    INTEGER,
            had_surgery     INTEGER
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_subject_icustay_charttime
        ON clinical_events(subject_id, icustay_id, charttime)
    """)
    conn.commit()
    conn.close()
    print(f"[OK] Database created at {db_path}")


def ingest_csv(csv_path: str, db_path: str):
    dtype_map = {
        "SUBJECT_ID": "Int64",
        "HADM_ID": "Int64",
        "ICUSTAY_ID": "Int64",
    }
    total = 0
    conn = sqlite3.connect(db_path)

    for chunk in pd.read_csv(
        csv_path,
        chunksize=CHUNK_SIZE,
        dtype=dtype_map,
        low_memory=False,
    ):
        chunk.columns = [c.lower() for c in chunk.columns]
        chunk.to_sql(
            "clinical_events",
            conn,
            if_exists="append",
            index=False,
        )
        total += len(chunk)
        print(f"  Inserted {len(chunk):>6} rows  (total: {total:>8})")

    conn.close()
    print(f"[OK] Ingestion complete — {total} total rows")


def test_first_esrd_patients(db_path: str):
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT subject_id, icustay_id, charttime, valuenum, has_esrd
        FROM clinical_events
        WHERE has_esrd = 1
        ORDER BY icustay_id, charttime
        LIMIT 5
    """)
    rows = cursor.fetchall()

    print("\n[TEST] First 5 events for an ESRD patient (has_esrd = 1)")
    print("  subject_id | icustay_id | charttime           | valuenum | has_esrd")
    print("  " + "-" * 72)
    for r in rows:
        print(f"  {r[0]:<10} | {str(r[1]):<10} | {r[2]:<18} | {str(r[3]):<8} | {r[4]}")

    conn.close()


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(base, CSV_NAME)
    db_path = os.path.join(base, DB_NAME)

    create_database(db_path)
    ingest_csv(csv_path, db_path)
    test_first_esrd_patients(db_path)
