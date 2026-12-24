"""
Data quality checks, run after every load.

Two kinds of check:
  1. RECONCILIATION  source rows = loaded rows + rejected rows, per table.
                     If this fails, rows were lost or invented somewhere.
  2. POST-LOAD RULES SQL checks on the loaded OMOP tables: required fields,
                     links between tables, date logic, duplicate people.

Results are written to output/dq_report.md. Returns True only if every check passes.
"""

import sqlite3
from pathlib import Path

# (check name, SQL that counts the rows that BREAK the rule; 0 = pass)
RULES = [
    ("PERSON: missing year_of_birth",
     "SELECT COUNT(*) FROM person WHERE year_of_birth IS NULL"),
    ("PERSON: duplicate pseudonymised IDs",
     "SELECT COUNT(*) - COUNT(DISTINCT person_source_value) FROM person"),
    ("VISIT: person_id not in PERSON",
     "SELECT COUNT(*) FROM visit_occurrence v LEFT JOIN person p "
     "ON v.person_id = p.person_id WHERE p.person_id IS NULL"),
    ("VISIT: end date before start date",
     "SELECT COUNT(*) FROM visit_occurrence WHERE visit_end_date < visit_start_date"),
    ("VISIT: unmapped visit concept",
     "SELECT COUNT(*) FROM visit_occurrence WHERE visit_concept_id = 0"),
    ("CONDITION: person_id not in PERSON",
     "SELECT COUNT(*) FROM condition_occurrence c LEFT JOIN person p "
     "ON c.person_id = p.person_id WHERE p.person_id IS NULL"),
    ("CONDITION: visit not in VISIT_OCCURRENCE",
     "SELECT COUNT(*) FROM condition_occurrence c LEFT JOIN visit_occurrence v "
     "ON c.visit_occurrence_id = v.visit_occurrence_id WHERE v.visit_occurrence_id IS NULL"),
    ("CONDITION: missing source code",
     "SELECT COUNT(*) FROM condition_occurrence WHERE condition_source_value IS NULL "
     "OR condition_source_value = ''"),
]

# Information only (not pass/fail): how much is still unmapped.
INFO = [
    ("PERSON: gender not mapped (concept 0)",
     "SELECT COUNT(*) FROM person WHERE gender_concept_id = 0"),
    ("CONDITION: awaiting vocabulary mapping (concept 0)",
     "SELECT COUNT(*) FROM condition_occurrence WHERE condition_concept_id = 0"),
]


def run_checks(db_path: Path, counts: dict, report_path: Path) -> bool:
    lines = ["# Data quality report", "",
             "## 1. Reconciliation (source = loaded + rejected)", "",
             "| Flow | Source | Rejected | Loaded | Result |",
             "| --- | ---: | ---: | ---: | --- |"]
    all_ok = True
    for flow, (source, rejected, loaded) in counts.items():
        ok = source == loaded + rejected
        all_ok &= ok
        lines.append(f"| {flow} | {source} | {rejected} | {loaded} | {'PASS' if ok else 'FAIL'} |")

    lines += ["", "## 2. Post-load rules (rows breaking the rule)", "",
              "| Check | Failing rows | Result |", "| --- | ---: | --- |"]
    with sqlite3.connect(db_path) as con:
        for name, sql in RULES:
            n = con.execute(sql).fetchone()[0]
            all_ok &= n == 0
            lines.append(f"| {name} | {n} | {'PASS' if n == 0 else 'FAIL'} |")
        lines += ["", "## 3. Information", "", "| Measure | Rows |", "| --- | ---: |"]
        for name, sql in INFO:
            lines.append(f"| {name} | {con.execute(sql).fetchone()[0]} |")

    lines += ["", f"**Overall: {'PASSED' if all_ok else 'FAILED'}**",
              "", "Rejected rows and their reasons: `output/rejected_*.csv`."]
    report_path.write_text("\n".join(lines) + "\n")
    return all_ok
