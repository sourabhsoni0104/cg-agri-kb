# Sample queries

The knowledge base's queries, with expected results.
The query benchmark runs ten queries, at least two spatial, two temporal
and one provenance query traced to a page. Each query below is a versioned SQL
file with named parameters; the query agent (`src/query/`) maps a question in
English or Hindi to one of them, fills the parameters from the question, and
answers with the document and page behind every number.

| # | File | Type | Question it answers |
|---|---|---|---|
| 1 | q01_district_estimate_rank.sql | spatial | Districts ranked by estimated paddy procurement in a season |
| 2 | q02_rainfall_by_district.sql | spatial | Rainfall per district over a period (kharif, procurement window) |
| 3 | q03_storage_vs_procurement.sql | spatial | Warehouses and godowns per district beside the paddy estimate |
| 4 | q04_msp_by_season.sql | temporal | Support price by season, with the change from the previous season |
| 5 | q05_statewide_estimate_by_season.sql | temporal | Statewide estimate per season (sum of districts, stated figure) |
| 6 | q06_district_estimate_change.sql | temporal | Change in each district's estimate between two seasons |
| 7 | q07_weather_before_advisory.sql | temporal | Rain and heat in the week before each advisory |
| 8 | q08_procurement_provenance.sql | provenance | Source, document, page, row, evidence, agent, run and model behind a figure |
| 9 | q09_storage_provenance.sql | provenance | A godown capacity traced to its scanned page and row |
| 10 | q10_rate_provenance.sql | provenance | Where a support price figure comes from |
| 11 | q11_rainfall_change_by_district.sql | spatio-temporal | Kharif rainfall per district in two years and the change |
| 12 | q12_confidence_audit.sql | audit | Rows by confidence, method and source |
| 13 | q13_quarantine_rate.sql | audit | Validation failures by source, agent and reason |
| 14 | q14_modal_price_vs_msp.sql | temporal | Weekly mandi price against the MSP (needs the data.gov.in key) |
| 15 | q15_document_extract.sql | provenance | Everything extracted from one document (default: the latest), with page, row and evidence |
| 16 | q16_district_profile.sql | spatial | Everything the knowledge base holds about one district, with its sources |
| 17 | q17_storage_in_district.sql | spatial | Godowns and warehouse branches in one district |
| 18 | q18_advisories_for_district.sql | temporal | Advisories issued for one district, newest first |
| 19 | q19_weather_in_district.sql | temporal | Daily weather at one district over a date window |

Queries 15–19 support the command line: after `python -m src.demo ingest`,
q15 shows what the new document produced. All 19 also run as forms in the SQL
viewer (`python -m scripts.sql_viewer`).

Ask in plain language:

```
python -m src.query.ask "Which five districts had the largest estimated paddy procurement in KMS 2024-25?"
python -m src.query.ask --list        # every query the agent can answer
python -m src.query.ask --demo        # the ten benchmark questions
```

Or run a file directly with parameters:

```
sqlite3 db/snapshots/agri_v3.db ".param set :kms_year '2024-25'" ".param set :descending 1" \
  ".read db/queries/q01_district_estimate_rank.sql"
```

`expected_results.md` records parameters, row counts and the first rows of
every query on the v3 snapshot (`python -m scripts.run_queries`).
`evaluation/queries.yaml` holds the ten benchmark questions with references taken
from the source documents, and `python -m evaluation.query_eval` scores them
(`evaluation/results/query_eval_v3.md`).
