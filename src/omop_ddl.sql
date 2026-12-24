-- Simplified subset of the OMOP Common Data Model v5.4 (three clinical tables).
-- Column names follow the official CDM; many optional columns are left out.

CREATE TABLE person (
    person_id             INTEGER PRIMARY KEY,
    gender_concept_id     INTEGER NOT NULL,
    year_of_birth         INTEGER NOT NULL,
    month_of_birth        INTEGER,
    day_of_birth          INTEGER,
    race_concept_id       INTEGER NOT NULL,
    ethnicity_concept_id  INTEGER NOT NULL,
    person_source_value   TEXT,           -- pseudonymised hospital ID
    gender_source_value   TEXT
);

CREATE TABLE visit_occurrence (
    visit_occurrence_id   INTEGER PRIMARY KEY,
    person_id             INTEGER NOT NULL REFERENCES person(person_id),
    visit_concept_id      INTEGER NOT NULL,
    visit_start_date      TEXT NOT NULL,
    visit_end_date        TEXT NOT NULL,
    visit_type_concept_id INTEGER NOT NULL,
    visit_source_value    TEXT
);

CREATE TABLE condition_occurrence (
    condition_occurrence_id   INTEGER PRIMARY KEY,
    person_id                 INTEGER NOT NULL REFERENCES person(person_id),
    condition_concept_id      INTEGER NOT NULL,
    condition_start_date      TEXT NOT NULL,
    condition_type_concept_id INTEGER NOT NULL,
    visit_occurrence_id       INTEGER REFERENCES visit_occurrence(visit_occurrence_id),
    condition_source_value    TEXT
);
