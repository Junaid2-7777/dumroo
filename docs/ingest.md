# What happened to each row?

Use this guide to explain an import to a judge. The source files, database, operator report, row ordinals and any exact quality counts stay private. The researcher sees only the response from the count gate. Pseudonymization leaves the operator with sensitive data.

**Operator walkthrough.** After the command completes, open `.secondquery/audit.html` in a local browser. If you specified `--state`, look in that directory instead. Read the reconciliation table for retained, removed and rejected rows. Under each source, inspect rejection reasons and affected rows per rule. Expand the details to see rules with no matches. Reconcile the three outcomes with the source total. A single retained row may trigger multiple normalization rules, so their counts need not sum to the total. The machine-readable companion is `audit.json`. Neither file is served by the API.

## File contract

[The importer](../secondquery/ingest.py) takes a fresh DuckDB connection, a folder and the local study secret. It expects the four UTF-8 CSVs in that folder. A byte-order mark, reordered columns, additional columns, quoted commas and embedded newlines in data fields are supported. Headers occupy one physical line. Header matching ignores case and outer whitespace.

| File | Required columns | Optional references |
| --- | --- | --- |
| patients.csv | Id, BIRTHDATE, DEATHDATE | None |
| conditions.csv | PATIENT, CODE, START, STOP | ENCOUNTER |
| medications.csv | PATIENT, CODE, DESCRIPTION, START, STOP | ENCOUNTER, PAYER |
| observations.csv | PATIENT, CODE, DATE, VALUE, TYPE, UNITS | ENCOUNTER |

A required column can contain a missing value. The policy below determines whether the row is usable. Empty or duplicate column names, missing columns, NUL characters, malformed quoting, blank records, unexpected field counts and disagreements between the strict Python CSV reader and DuckDB on record count abort the transaction. An opening quote must begin a field. Escape quotes inside a quoted field by doubling them.

The streaming validation pass catches malformed final quotes and blank records that a database scan alone can skip. DuckDB reads text with a single ordered CSV reader. For a file mixing line endings such as LF and CRLF, the importer relaxes DuckDB's strict mode after the strict Python checks. It still requires matching record counts and never skips parser errors. The path is literal. Glob characters are escaped and automatic directory partition detection is disabled. No data-derived header, label or identifier is interpolated into SQL. Keep the folder unchanged during import.

## Reconciliation

Each row has one one-based logical record number after the header. Hashing all original parsed fields shortlists possible duplicates. Full field equality determines a match before trimming or normalizing. Differences in encounter, time or discarded fields preserve both records. Differences in equivalent CSV quoting alone do not.

| Outcome | Rule |
| --- | --- |
| Rejected | Any rejection rule applies, even on an otherwise identical repeat. Save all applicable rejection codes in the private audit table. |
| Removed | The row is valid and exactly repeats an earlier row. Save the first ordinal as its representative. |
| Retained | The row is valid and is the first instance. Materialize its fact or facts. |

For each file the importer checks `input = retained + removed + rejected`. It also checks the fact count against retained records, counting distinct source ordinals for medications. A two-ingredient product creates two facts from one retained row. The private `audit` table stores the file role, source ordinal, disposition, representative ordinal and rejection or duplicate reasons. No raw reject values are written.

The JSON report gives source counts, fact counts, stage times and rule hits. Hits can overlap. For example, a malformed observation can have both `invalid_date` and `wrong_unit`. A balanced file can contain rejected rows. A count describes accepted records.

| Counter | What one hit means |
| --- | --- |
| `outer_whitespace_trimmed` | An input row lost padding on at least one field used in analysis. |
| `time_to_day` and its birth, death, start and stop variants | The field contained a valid timestamp reduced to its printed day. A long malformed string does not count. |
| `volume_conversion` | The measured value converted to the target decimal successfully. |
| `exact_duplicate` | A valid repeat was removed. |
| `patient_key_replaced` | A retained source row received a synthetic patient reference, counted once across combination ingredients. |
| `date_shift_applied` | At least one persisted date from a retained source row was shifted. Undated diagnoses with no stop and all rows in an unshifted import contribute zero. |

Other checks for missing fields, parsing, terminology and warnings also cover input rows that are later rejected or removed. To reconcile the file, sum the three dispositions only.

## Identity and time

- After exact duplicate comparison, trim leading and trailing whitespace from the fields used for analysis. Both readers recognize the same whitespace as Python's `str.strip()`, including tabs, quoted line breaks and nonbreaking spaces. Preserve key case and internal spacing. Reject a missing key, missing or invalid birth date, or different patient records with one key. Reject children without exactly one retained parent. A unique index enforces distinct patient references.
- Replace person, encounter and payer IDs using the full HMAC-SHA-256 digest under separate domains. Derive independent synthetic name and address references from the person key. Drop direct identifiers, free text and unused demographics. Replace text categories with keyed references in a separate domain.
- Raw strings exist in process memory, including temporary tables. Disable DuckDB temporary disk spill and fail the import under memory pressure. Clear the per-run reference cache and remove the two functions that hold the secret. The database and OS still need local access controls. This process cannot protect a compromised host or prevent OS paging.
- Accept a valid `YYYY-MM-DD` date, or append a space or `T` followed by `HH:MM:SS`, optional fractional seconds and an optional `Z` or signed `HH:MM` offset. Hours run from 00 to 23. Reject `24:00:00` even when a library would advance it to the next day. Ignore the clock and offset after validation. An observation at 23:30 followed by one at 00:30 the next day belongs to two distinct calendar days even when their UTC day matches.
- Quarantine invalid required dates and drug starts before birth. Preserve a blank diagnosis start as unknown for an any-date diagnosis. Reject an impossible nonblank diagnosis start. Accept blank stops, death, payer and encounter fields as unknown. Record malformed stops, stops earlier than the known start and invalid death dates separately and null those fields. Reason columns are outside the query model.
- Flag diagnoses and observations before birth, event dates after recorded death and HbA1c percentages outside 0–100 for operator review. These warnings do not impose extra eligibility criteria. The synthetic task asks about recorded events, specifies a strict lower threshold and gives no death cutoff. The private totals expose inconsistencies that a researcher should consider before interpretation.
- Calculate completed years at each drug start using the original dates. A leap-day birth advances a year on March 1 in non-leap years. By default a separate keyed digest selects one nonzero displacement of up to 182 days in either direction for each patient. Shift birth, death, every start and stop and every observation by that displacement. Abort on calendar overflow. Within-person order and intervals survive. Calendar comparisons between people and ages recomputed from shifted dates would be misleading.

## Clinical vocabulary

[The terminology policy](../secondquery/normalize.py) covers the supplied product and observation concepts. It contains no people or expected cohort totals. It is a small vocabulary for the challenge. It does not provide clinical guidance.

**Conditions.** Require the same 6–18 digit syntax as the query language, with a nonzero first digit. Syntax validation does not certify that a terminology service recognizes a concept. The study uses exact code equality.

**Medications.** Require a 1–18 digit product code. Emit one lower-case term per recognized ingredient. Normalize case and whitespace. Match whole terms, allow recognized brands and ignore dosage forms, strengths and salt suffixes. Keep dose denominators such as `MG/ML` together when separating components. Pack names map to their active treatment ingredients. A known code with a blank description is counted as `code_only`. A recognized ingredient set matching the product counts as `reviewed_product`. For an unseen numeric product, an explicit recognized name in each delimited component allows an audited `generic_fallback`. Conflicts, incomplete combinations and recognized negation, allergy or discontinuation phrases are rejected. A rejected drug record linked to a known patient puts all identifiable ingredients in `uncertain_drugs` so the release gate can withhold affected questions. A later refill cannot establish an uncertain first start.

A slash inside a strength such as `500mg/5mL` or `5 mg / 2.5 mL` stays within one component. The same slash between two named drugs separates ingredients. The importer does no dose calculation or volume conversion for these product labels.

The importer quarantines a completely unrecognized product and counts it as `unidentified_product`. If it has no valid start or predates a known first exposure for the same patient, the gate also withholds questions using that ingredient. One such unknown row counts once under `unidentified_before_known_start`, even when several ingredients are affected. An unknown product on the same day or later cannot displace that first day. Other patients' records do not trigger this comparison.

An unfamiliar product can still conceal an exposure when that person has no other recognized record for the ingredient. Questions describe accepted vocabulary only. Review unknown product counts and new descriptions before interpreting a study. The parser cannot disambiguate arbitrary narrative text. A prescription record does not prove administration.

Examples of brand cross-checks include the DailyMed labels for [Estrostep Fe](https://dailymed.nlm.nih.gov/dailymed/downloadpdffile.cfm?setid=9d22f708-09bb-41e1-97d3-ddf591cb3f94#page=1), [Natazia](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=02c91fba-9c47-43ef-ac78-e82369798834), [Seasonique](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=76f677b5-48f0-4fda-90c5-34756d7ea87b), [Yaz](https://www.dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=065f33e4-b587-4e66-b896-ca9ab7b7c876), [NuvaRing](https://www.dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid=7e6f14df-1ce5-43fa-ad21-90bc4d74bc6c&type=display), [Kyleena](https://dailymed.nlm.nih.gov/dailymed/getFile.cfm?name=KYLEENA&setid=2e07c155-21e1-4781-9633-ce8bddd47080#page=5) and [Verzenio](https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=be4bc0de-0fdc-4d46-8d25-be43c79e6a06), together with the [Norinyl 1+50 RxNorm concept](https://ndclist.com/rxnorm/rxcui/749882). The importer performs no network lookups.

**Observations.** Require a reviewed code, matching type and nonempty value. Each accepted numeric code has one canonical unit. Numeric input accepts a signed plain decimal with up to ten fractional places fitting `DECIMAL(24,10)`. Reject nonfinite values, scientific notation, comparators, excess precision and overflow. No unit is inferred from prevalence.

Text remains categorical even when its value looks numeric. All reviewed text codes allow a blank unit. A nonblank label must match the code's recorded marker in `TEXT_UNITS`. These markers include `{nominal}`, `ratio` and the literal string `null` on their respective codes. Reject any mismatch as `wrong_unit`. Store accepted text as a keyed category with no numeric value.

| Code | Decision |
| --- | --- |
| 4548-4 | Accept percent only. A missing numeric unit or a mass concentration is rejected. |
| 10834-0 | Accept g/L directly and convert g/dL to g/L by multiplying by ten. |
| 3024-7 | Normalize the specific spelling ng/dl to ng/dL. |
| 33914-3 | Require the reviewed body-area-indexed unit. Quarantine plain mL/min. |
| 1742-6, 1920-8, 6768-6 | Accept U/L. Quarantine the unreviewed `[iU]/L` variant. |
| Other numeric codes | Require exact agreement with the per-code table after trimming. |

## Verification

Before publication, [the independent reference](../secondquery/reference.py) reads the CSVs again using Python, compares the exact qualifying set and compares first metformin dates for every accepted exposure, including starts before age 18. It recognizes the same header variations, limits UTC offsets to 14 hours in either direction, and checks decimal magnitude after removing leading zeroes. It independently excludes starts before birth, malformed codes and conflicting products. A separately maintained list of non-metformin study codes and recognized partner terms prevents a conflicting product name from overriding a known code. When extending the clinical vocabulary, review this list independently and rerun [the reference checks](../tests/test_reference.py).

Agreement on accepted rows cannot authorize a release. An unresolved earlier prescription can leave a valid refill as the first *accepted* date while the release guard still withholds metformin results. Unrelated questions remain available. Any unexplained difference in members or first dates aborts publication, even with equal counts. The demonstration inherits source column names, order and a usable calendar year. Its medication description is fixed clinical vocabulary so an ambiguous source label cannot enter the demonstration data.

[The ingestion tests](../tests/test_ingest.py) exercise changed paths, reordered records, pseudonyms across domains, malformed input and rollback, duplicate lineage, conflicting people, shifted dates and overflow, precision, unit handling and combinations. Tests use only private variants derived from the supplied CSVs. Set `SQ_DATA` to the source folder when it is outside the expected private location. The tests skip data-dependent cases if the folder is unavailable. The complete study comparison is separate in [the semantics tests](../tests/test_semantics.py).

[Additional regression tests](../tests/test_judge_ingest.py) challenge the folder reader with two same-size populations that agree on the study and differ on a second question. They also check ambiguous products, chronology warnings, counters, mixed line endings and an earlier unidentified prescription.
