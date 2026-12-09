# Orphan Finder: Rare-Disease Variant-to-Therapy Matcher

A multi-agent pipeline that takes genetic variants and phenotype keywords,
prioritizes the variants, finds supporting literature, and matches a clinical
trial. Every result in the report can be traced back to this run's log.

## Design

An `Orchestrator` runs three agents in sequence and passes shared state
(including data-limitation notes) between them.

| Agent | Input | Tools | Output |
|---|---|---|---|
| `VariantPrioritizer` | `variants.csv`, phenotype keywords | `query_clinvar` | Top 5 scored variants |
| `EvidenceSynthesizer` | Top variants | `query_pubmed`, LLM (`gpt-4o-mini`) | Up to 5 PMIDs with one-sentence summaries |
| `TrialMatcher` | Top variants, phenotypes | `query_clinicaltrials` | Best trial (or "none found") plus one match per top-3 variant |

Files: `main.py` (CLI), `orchestrator.py`, `agents.py`, `llm.py`, `report.py`,
`logging_utils.py` (starter), `verify_traceability.py`, `compare_runs.py`.

## Scoring rules

`score = sig + pheno + rarity`

- **sig** (ClinVar clinical significance): 3 if it starts with "Pathogenic";
  2 if "Likely pathogenic"; 1 if "Conflicting" or "Uncertain"; 0 otherwise
  (benign, "other", "not provided", missing).
- **pheno**: number of phenotype keywords found in the ClinVar title, ClinVar
  conditions, or the CSV `notes` column (case-insensitive substring match).
- **rarity**: 1 if ClinVar reports allele frequencies and the maximum is
  below 1%, else 0.
- **Gene check**: if ClinVar returns a different gene than the CSV, ClinVar
  significance is ignored (sig = 0) and the mismatch is noted in the rationale.
  The CSV gene is treated as authoritative.
- **Ranking**: score descending, then variant ID ascending (deterministic
  ties). The top 5 are kept.

## Evidence and trial selection

- **Literature**: up to 2 PubMed articles with abstracts per top variant,
  capped at 5 in total. The LLM writes a one-sentence summary of each.
- **Trials**: for each of the top 3 variants, search ClinicalTrials.gov with
  `<gene> <matched phenotype>`. Studies are ranked by: mentions the phenotype,
  then recruiting, then interventional, then NCT ID. The report shows the best
  match, preferring a recruiting trial. If nothing matches, the report says
  "None found" and no trial ID is invented.

## How to run

```bash
cd starter
pip install -r requirements.txt   # if provided
cp .env.example .env              # set the API key and ENTREZ_EMAIL
python main.py                    # defaults: variants.csv, phenotype_keywords.txt
python main.py --variants fake_variants.csv   # failure-path test
python verify_traceability.py     # checks the newest run in runs/
```

Each run writes to `runs/<run_id>/`: `report.md`, `ranked_variants.csv`, and
`run.jsonl` (one JSON line per agent action with inputs, outputs, latency,
and seed).

## Logging and traceability

- `run.jsonl` records every tool call and LLM call with agent, tool, target,
  inputs, outputs, latency, and seed. Failures are logged with the tool name
  and a brief reason.
- **Chunked ID keys.** The starter logger truncates every logged value to
  50 characters and every list to 5 items. To keep every retrieved ID in
  the log, `agents.py` splits PMIDs and NCT IDs across several short keys
  (`pmids_1`, `pmids_2`, ... and `nct_ids_1`, ...). So `run.jsonl` logs all
  returned PMIDs and NCT IDs.
- `trial_selection` logs the chosen trial's NCT ID, title, and status, or
  `none found`. `pmid_selection` logs the chosen PMIDs.
- **`verify_traceability.py`** checks that every PMID and NCT ID in
  `report.md` appears in that run's `run.jsonl`, that the reported trial
  status matches the log, that "None found" is not paired with an invented
  NCT ID, and that the log ends with a completed run. It exits with code 1
  if any check fails.

## Error handling and data limitations

- Tool calls are retried; failures are caught, logged, and do not stop the run.
- LLM calls (`llm.ask`) retry with backoff and return a placeholder summary
  instead of raising. The `llm_failed` flag in `run.jsonl` marks them.
- Each agent runs inside a guarded step in the orchestrator, so one failing
  agent does not prevent the report from being written.
- If no trial is found, the report states "None found".
- **The report includes a Data Limitations section** that lists missing or
  empty data, for example "ClinVar data unavailable for rs...; ranking based
  on phenotype and notes only", failed or empty PubMed searches, unavailable
  LLM summaries, and absent trial matches. If nothing is missing, it says so.

## Reproducibility

The seed is set for Python's RNG and passed to the LLM with `temperature=0`.
Ranking is deterministic given the same tool responses, and I verified this by
running the pipeline twice and comparing logs with `compare_runs.py`
(ranked variants were identical). LLM summary wording can vary slightly, and
live data (ClinVar, PubMed, ClinicalTrials.gov) can change between runs.
ClinVar also returns the `conditions` list in varying order, which does not
affect scores.

## Limitations

- ClinVar lookups by rsID sometimes return a different or compound record
  (rs334 returned "Hemoglobin Jamaica Plain", rs1801133 returned CPS1,
  rs6025 returned a synonymous F5 variant), so some real orphan-disease
  variants score low or lose their ClinVar significance.
- Phenotype matching is substring matching with no synonyms.
- Rarity uses the highest reported allele frequency and is binary; missing
  frequency data counts as not rare.
- Trial matching is keyword-based and does not check patient eligibility.
- LLM summaries are generated from abstracts and need human verification.
- The starter logger's truncation (50 characters, 5 list items) required the
  chunked-key workaround above.
- Research prototype, not a medical device. Not for clinical decisions.