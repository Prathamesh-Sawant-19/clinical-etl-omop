# Data dictionary

## Source extracts (synthetic)

| File | Field | Type | Description |
| --- | --- | --- | --- |
| patients.csv | patient_id | text | Hospital medical record number (MRN) |
| patients.csv | sex | text | M, F, or blank |
| patients.csv | birth_date | date (YYYY-MM-DD) | Date of birth |
| encounters.csv | encounter_id | text | Unique encounter reference |
| encounters.csv | patient_id | text | MRN of the patient seen |
| encounters.csv | encounter_type | text | OUTPATIENT, INPATIENT or EMERGENCY |
| encounters.csv | start_date | date | Admission or appointment date |
| encounters.csv | end_date | date | Discharge date (same day for outpatient) |
| diagnoses.csv | diagnosis_id | text | Unique diagnosis reference |
| diagnoses.csv | encounter_id | text | Encounter the diagnosis was recorded in |
| diagnoses.csv | diagnosis_code | text | ICD-10 style code |
| diagnoses.csv | diagnosis_description | text | Code description |

## Target tables (OMOP CDM v5.4 subset)

### PERSON

| Field | Source | Rule |
| --- | --- | --- |
| person_id | generated | Sequential integer |
| gender_concept_id | sex | M → 8507 (MALE), F → 8532 (FEMALE), blank → 0 |
| year_of_birth / month_of_birth / day_of_birth | birth_date | Split from the date |
| race_concept_id, ethnicity_concept_id | none | 0 (not collected) |
| person_source_value | patient_id | Salted SHA-256 hash, first 16 characters |
| gender_source_value | sex | Copied as received |

Rejected: exact duplicates, a second row for the same patient_id, missing or unreadable birth date, birth date after the run date.

### VISIT_OCCURRENCE

| Field | Source | Rule |
| --- | --- | --- |
| visit_occurrence_id | generated | Sequential integer |
| person_id | patient_id | Looked up from valid PERSON records |
| visit_concept_id | encounter_type | INPATIENT → 9201, OUTPATIENT → 9202, EMERGENCY → 9203 |
| visit_start_date / visit_end_date | start_date / end_date | Copied |
| visit_type_concept_id | none | 32817 (EHR) |
| visit_source_value | encounter_type | Copied |

Rejected: duplicate encounter_id, patient not in valid PERSON, missing dates, end before start, unknown encounter type.

### CONDITION_OCCURRENCE

| Field | Source | Rule |
| --- | --- | --- |
| condition_occurrence_id | generated | Sequential integer |
| person_id | via visit | Taken from the linked visit |
| condition_concept_id | none | 0, pending Athena vocabulary mapping |
| condition_start_date | via visit | Visit start date |
| condition_type_concept_id | none | 32817 (EHR) |
| visit_occurrence_id | encounter_id | Looked up from valid VISIT_OCCURRENCE records |
| condition_source_value | diagnosis_code | Copied |

Rejected: missing diagnosis code, encounter not in valid VISIT_OCCURRENCE.
