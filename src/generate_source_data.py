"""
Generate SYNTHETIC "hospital source system" extracts as CSV files.

No real patient data is used anywhere in this project. The data is random,
and some quality problems are added on purpose so the ETL pipeline has
something real to catch:
  - duplicate patient rows
  - patients with a missing sex value
  - birth dates in the future (impossible)
  - encounters that end before they start
  - encounters that point to a patient who does not exist (orphans)
  - diagnoses with no diagnosis code

Run:  python src/generate_source_data.py
Output: data/source/patients.csv, encounters.csv, diagnoses.csv
"""

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42                     # fixed seed = same data every run (reproducible)
N_PATIENTS = 500
OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "source"

# Source diagnosis codes (ICD-10 style) as a hospital system might store them.
DIAGNOSES = [
    ("E11.9", "Type 2 diabetes mellitus without complications"),
    ("I10", "Essential (primary) hypertension"),
    ("J45.9", "Asthma, unspecified"),
    ("J18.9", "Pneumonia, unspecified organism"),
    ("N39.0", "Urinary tract infection, site not specified"),
    ("K21.9", "Gastro-oesophageal reflux disease without oesophagitis"),
    ("M54.5", "Low back pain"),
    ("F41.9", "Anxiety disorder, unspecified"),
]
ENCOUNTER_TYPES = ["OUTPATIENT", "INPATIENT", "EMERGENCY"]


def make_patients(rng: np.random.Generator) -> pd.DataFrame:
    ids = [f"MRN{100000 + i}" for i in range(N_PATIENTS)]
    birth = pd.to_datetime("1940-01-01") + pd.to_timedelta(
        rng.integers(0, 365 * 80, N_PATIENTS), unit="D"
    )
    df = pd.DataFrame({
        "patient_id": ids,
        "sex": rng.choice(["M", "F"], N_PATIENTS),
        "birth_date": birth.strftime("%Y-%m-%d"),
    })
    # --- inject quality problems ---
    df.loc[rng.choice(N_PATIENTS, 8, replace=False), "sex"] = None
    bad = rng.choice(N_PATIENTS, 5, replace=False)
    df.loc[bad, "birth_date"] = "2031-06-15"          # future date
    dupes = df.sample(10, random_state=SEED)          # exact duplicate rows
    return pd.concat([df, dupes], ignore_index=True)


def make_encounters(rng: np.random.Generator, patients: pd.DataFrame) -> pd.DataFrame:
    pids = patients["patient_id"].drop_duplicates().to_numpy()
    n = 1500
    start = pd.to_datetime("2023-01-01") + pd.to_timedelta(
        rng.integers(0, 365 * 3, n), unit="D"
    )
    etype = rng.choice(ENCOUNTER_TYPES, n, p=[0.7, 0.2, 0.1])
    length = np.where(etype == "INPATIENT", rng.integers(1, 10, n), 0)
    end = start + pd.to_timedelta(length, unit="D")
    df = pd.DataFrame({
        "encounter_id": [f"ENC{200000 + i}" for i in range(n)],
        "patient_id": rng.choice(pids, n),
        "encounter_type": etype,
        "start_date": start.strftime("%Y-%m-%d"),
        "end_date": end.strftime("%Y-%m-%d"),
    })
    # --- inject quality problems ---
    bad = rng.choice(n, 12, replace=False)            # end before start
    df.loc[bad, "end_date"] = (
        pd.to_datetime(df.loc[bad, "start_date"]) - pd.Timedelta(days=3)
    ).dt.strftime("%Y-%m-%d")
    orphans = rng.choice(n, 6, replace=False)         # unknown patient
    df.loc[orphans, "patient_id"] = "MRN999999"
    return df


def make_diagnoses(rng: np.random.Generator, encounters: pd.DataFrame) -> pd.DataFrame:
    n = 2500
    picks = rng.integers(0, len(DIAGNOSES), n)
    df = pd.DataFrame({
        "diagnosis_id": [f"DX{300000 + i}" for i in range(n)],
        "encounter_id": rng.choice(encounters["encounter_id"].to_numpy(), n),
        "diagnosis_code": [DIAGNOSES[i][0] for i in picks],
        "diagnosis_description": [DIAGNOSES[i][1] for i in picks],
    })
    df.loc[rng.choice(n, 15, replace=False), "diagnosis_code"] = None  # missing code
    return df


def main() -> None:
    rng = np.random.default_rng(SEED)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    patients = make_patients(rng)
    encounters = make_encounters(rng, patients)
    diagnoses = make_diagnoses(rng, encounters)
    patients.to_csv(OUT_DIR / "patients.csv", index=False)
    encounters.to_csv(OUT_DIR / "encounters.csv", index=False)
    diagnoses.to_csv(OUT_DIR / "diagnoses.csv", index=False)
    print(f"Wrote {len(patients)} patients, {len(encounters)} encounters, "
          f"{len(diagnoses)} diagnoses to {OUT_DIR}")


if __name__ == "__main__":
    main()
