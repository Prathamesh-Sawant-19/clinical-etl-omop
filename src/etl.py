"""
ETL pipeline: synthetic hospital extracts -> simplified OMOP CDM tables (SQLite).

Steps
  1. EXTRACT   read the three source CSVs
  2. TRANSFORM clean, validate and map each table to its OMOP shape.
               Every rejected row is kept, with the reason, in output/rejected_*.csv
               so nothing disappears silently (traceability).
  3. LOAD      write PERSON, VISIT_OCCURRENCE and CONDITION_OCCURRENCE into
               output/omop.db
  4. CHECK     run data quality checks (src/dq_checks.py) and write
               output/dq_report.md

Run:  python src/etl.py
"""

import hashlib
import logging
import os
import sqlite3
from pathlib import Path

import pandas as pd

from dq_checks import run_checks

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "data" / "source"
OUT_DIR = ROOT / "output"
DB_PATH = OUT_DIR / "omop.db"
DDL_PATH = ROOT / "src" / "omop_ddl.sql"

# --- OMOP standard concept IDs used for mapping -------------------------------
# These are real OMOP standard concepts (Gender, Visit and Type Concept domains).
GENDER_MAP = {"M": 8507, "F": 8532}          # MALE, FEMALE; unknown -> 0
VISIT_MAP = {"INPATIENT": 9201, "OUTPATIENT": 9202, "EMERGENCY": 9203}
EHR_TYPE_CONCEPT = 32817                      # record came from an EHR
NO_MATCH = 0                                  # OMOP convention for "not mapped"

# Salt for pseudonymisation. In a real deployment this would be a secret held
# outside the code (environment variable / key vault), never committed to Git.
SALT = os.environ.get("PSEUDO_SALT", "demo-salt-change-me")

log = logging.getLogger("etl")


# ------------------------------------------------------------------ helpers ---
def pseudonymise(patient_id: str) -> str:
    """One-way salted SHA-256 hash, so the hospital ID never reaches the
    research database. The same input + salt always gives the same output,
    which keeps records linkable without exposing the real ID."""
    return hashlib.sha256(f"{SALT}{patient_id}".encode()).hexdigest()[:16]


def split_valid(df: pd.DataFrame, bad_mask: pd.Series, reason: str,
                rejected: list) -> pd.DataFrame:
    """Move rows matching bad_mask into the rejected list with a reason,
    and return only the good rows."""
    if bad_mask.any():
        bad = df[bad_mask].copy()
        bad["reject_reason"] = reason
        rejected.append(bad)
        log.info("  rejected %d row(s): %s", bad_mask.sum(), reason)
    return df[~bad_mask].copy()


# ---------------------------------------------------------------- extract ----
def extract() -> dict:
    tables = {name: pd.read_csv(SOURCE_DIR / f"{name}.csv", dtype=str)
              for name in ("patients", "encounters", "diagnoses")}
    for name, df in tables.items():
        log.info("Extracted %s: %d rows", name, len(df))
    return tables


# -------------------------------------------------------------- transform ----
def transform_person(patients: pd.DataFrame, run_date: pd.Timestamp):
    log.info("Transforming PERSON")
    rejected: list = []
    df = patients.copy()

    df = split_valid(df, df.duplicated(keep="first"), "exact duplicate row", rejected)
    df = split_valid(df, df["patient_id"].duplicated(keep="first"),
                     "duplicate patient_id with conflicting values", rejected)

    birth = pd.to_datetime(df["birth_date"], errors="coerce")
    df = split_valid(df, birth.isna(), "birth_date missing or unreadable", rejected)
    birth = pd.to_datetime(df["birth_date"])
    df = split_valid(df, birth > run_date, "birth_date in the future", rejected)
    birth = pd.to_datetime(df["birth_date"])

    df = df.reset_index(drop=True)
    person = pd.DataFrame({
        "person_id": range(1, len(df) + 1),
        "gender_concept_id": df["sex"].map(GENDER_MAP).fillna(NO_MATCH).astype(int),
        "year_of_birth": birth.dt.year.to_numpy(),
        "month_of_birth": birth.dt.month.to_numpy(),
        "day_of_birth": birth.dt.day.to_numpy(),
        "race_concept_id": NO_MATCH,
        "ethnicity_concept_id": NO_MATCH,
        "person_source_value": df["patient_id"].map(pseudonymise),
        "gender_source_value": df["sex"].fillna(""),
    })
    # In-memory lookup only: source patient_id -> person_id. Never written to disk.
    id_map = dict(zip(df["patient_id"], person["person_id"]))
    return person, id_map, rejected


def transform_visit(encounters: pd.DataFrame, id_map: dict):
    log.info("Transforming VISIT_OCCURRENCE")
    rejected: list = []
    df = encounters.copy()

    df = split_valid(df, df["encounter_id"].duplicated(keep="first"),
                     "duplicate encounter_id", rejected)
    df = split_valid(df, ~df["patient_id"].isin(id_map.keys()),
                     "patient_id not found in valid PERSON records", rejected)
    start = pd.to_datetime(df["start_date"], errors="coerce")
    end = pd.to_datetime(df["end_date"], errors="coerce")
    df = split_valid(df, start.isna() | end.isna(), "start/end date missing or unreadable", rejected)
    start = pd.to_datetime(df["start_date"])
    end = pd.to_datetime(df["end_date"])
    df = split_valid(df, end < start, "end_date before start_date", rejected)
    df = split_valid(df, ~df["encounter_type"].isin(VISIT_MAP.keys()),
                     "unknown encounter_type", rejected)

    df = df.reset_index(drop=True)
    visit = pd.DataFrame({
        "visit_occurrence_id": range(1, len(df) + 1),
        "person_id": df["patient_id"].map(id_map).astype(int),
        "visit_concept_id": df["encounter_type"].map(VISIT_MAP).astype(int),
        "visit_start_date": df["start_date"],
        "visit_end_date": df["end_date"],
        "visit_type_concept_id": EHR_TYPE_CONCEPT,
        "visit_source_value": df["encounter_type"],
    })
    visit_map = dict(zip(df["encounter_id"], visit["visit_occurrence_id"]))
    return visit, visit_map, rejected


def transform_condition(diagnoses: pd.DataFrame, visit: pd.DataFrame, visit_map: dict):
    log.info("Transforming CONDITION_OCCURRENCE")
    rejected: list = []
    df = diagnoses.copy()

    df = split_valid(df, df["diagnosis_code"].isna(), "diagnosis_code missing", rejected)
    df = split_valid(df, ~df["encounter_id"].isin(visit_map.keys()),
                     "encounter_id not found in valid VISIT records", rejected)

    df = df.reset_index(drop=True)
    vid = df["encounter_id"].map(visit_map).astype(int)
    v = visit.set_index("visit_occurrence_id")
    condition = pd.DataFrame({
        "condition_occurrence_id": range(1, len(df) + 1),
        "person_id": vid.map(v["person_id"]).astype(int),
        # Mapping ICD-10 source codes to OMOP standard concepts needs the OHDSI
        # Athena vocabularies, which are not bundled here. Rows are kept with
        # concept_id 0 and the source code preserved (standard OMOP practice).
        "condition_concept_id": NO_MATCH,
        "condition_start_date": vid.map(v["visit_start_date"]),
        "condition_type_concept_id": EHR_TYPE_CONCEPT,
        "visit_occurrence_id": vid,
        "condition_source_value": df["diagnosis_code"],
    })
    return condition, rejected


# ------------------------------------------------------------------- load ----
def load(tables: dict) -> None:
    OUT_DIR.mkdir(exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()                      # full refresh: rebuild each run
    with sqlite3.connect(DB_PATH) as con:
        con.executescript(DDL_PATH.read_text())
        for name, df in tables.items():
            df.to_sql(name, con, if_exists="append", index=False)
            log.info("Loaded %s: %d rows", name, len(df))


def save_rejected(name: str, rejected: list) -> int:
    if not rejected:
        return 0
    out = pd.concat(rejected, ignore_index=True)
    out.to_csv(OUT_DIR / f"rejected_{name}.csv", index=False)
    return len(out)


# -------------------------------------------------------------------- main ---
def main(run_date: str = "2026-12-24") -> None:
    OUT_DIR.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(OUT_DIR / "etl.log", mode="w"),
                  logging.StreamHandler()],
    )
    log.info("=== ETL run started ===")
    src = extract()

    person, id_map, rej_p = transform_person(src["patients"], pd.Timestamp(run_date))
    visit, visit_map, rej_v = transform_visit(src["encounters"], id_map)
    condition, rej_c = transform_condition(src["diagnoses"], visit, visit_map)

    load({"person": person, "visit_occurrence": visit, "condition_occurrence": condition})

    counts = {
        "patients -> person": (len(src["patients"]), save_rejected("person", rej_p), len(person)),
        "encounters -> visit_occurrence": (len(src["encounters"]), save_rejected("visit", rej_v), len(visit)),
        "diagnoses -> condition_occurrence": (len(src["diagnoses"]), save_rejected("condition", rej_c), len(condition)),
    }
    passed = run_checks(DB_PATH, counts, OUT_DIR / "dq_report.md")
    log.info("=== ETL run finished: data quality %s ===", "PASSED" if passed else "FAILED")


if __name__ == "__main__":
    main()
