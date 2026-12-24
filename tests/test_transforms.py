"""Unit tests for the transform rules. Run:  python -m pytest -q"""

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from etl import pseudonymise, transform_condition, transform_person, transform_visit  # noqa: E402

RUN_DATE = pd.Timestamp("2026-12-24")


def patients():
    return pd.DataFrame({
        "patient_id": ["A", "A", "B", "C", "D"],
        "sex": ["M", "M", "F", None, "F"],
        "birth_date": ["1980-01-01", "1980-01-01", "1990-05-05", "1970-02-02", "2031-01-01"],
    })


def test_person_rejects_duplicates_and_future_births():
    person, id_map, rejected = transform_person(patients(), RUN_DATE)
    assert len(person) == 3                                   # A, B, C kept
    reasons = pd.concat(rejected)["reject_reason"].tolist()
    assert "exact duplicate row" in reasons
    assert "birth_date in the future" in reasons
    assert set(id_map) == {"A", "B", "C"}


def test_person_gender_mapping_and_pseudonymisation():
    person, _, _ = transform_person(patients(), RUN_DATE)
    assert person["gender_concept_id"].tolist() == [8507, 8532, 0]
    assert "A" not in person["person_source_value"].tolist()  # real ID never stored
    assert pseudonymise("A") == pseudonymise("A")             # stable for linkage


def test_visit_rejects_orphans_and_bad_dates():
    _, id_map, _ = transform_person(patients(), RUN_DATE)
    enc = pd.DataFrame({
        "encounter_id": ["E1", "E2", "E3"],
        "patient_id": ["A", "ZZZ", "B"],
        "encounter_type": ["INPATIENT", "OUTPATIENT", "EMERGENCY"],
        "start_date": ["2024-01-10", "2024-02-01", "2024-03-05"],
        "end_date": ["2024-01-12", "2024-02-01", "2024-03-01"],
    })
    visit, visit_map, rejected = transform_visit(enc, id_map)
    assert visit_map.keys() == {"E1"}
    assert visit["visit_concept_id"].tolist() == [9201]
    assert len(pd.concat(rejected)) == 2


def test_condition_keeps_source_code_and_links_visit():
    _, id_map, _ = transform_person(patients(), RUN_DATE)
    enc = pd.DataFrame({"encounter_id": ["E1"], "patient_id": ["A"],
                        "encounter_type": ["OUTPATIENT"],
                        "start_date": ["2024-01-10"], "end_date": ["2024-01-10"]})
    visit, visit_map, _ = transform_visit(enc, id_map)
    dx = pd.DataFrame({"diagnosis_id": ["D1", "D2"], "encounter_id": ["E1", "E1"],
                       "diagnosis_code": ["I10", None],
                       "diagnosis_description": ["Hypertension", ""]})
    cond, rejected = transform_condition(dx, visit, visit_map)
    assert cond["condition_source_value"].tolist() == ["I10"]
    assert cond["condition_start_date"].tolist() == ["2024-01-10"]
    assert len(pd.concat(rejected)) == 1
