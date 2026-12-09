# Reflection: Orphan Finder

## Design
Orphan Finder is a three-agent pipeline coordinated by an Orchestrator that
passes shared state, including data-limitation notes, from one agent to the
next. The VariantPrioritizer queries ClinVar for each of the 10 input variants
and computes an explainable score (significance + phenotype match + rarity).
The EvidenceSynthesizer retrieves PubMed abstracts for the top variants and
uses an LLM (gpt-4o-mini, temperature 0) to write one-sentence summaries. The
TrialMatcher searches ClinicalTrials.gov for the top three variants and picks
the best match, or reports that none was found. I kept scoring and selection
in plain Python so the ranking is transparent and reproducible, and used the
LLM only for summaries. The workflow diagram marks the three decision points
(scoring and ranking, evidence selection, trial choice) and what each tool
returns.

## How the requirements were met
- **Multi-agent workflow:** three single-purpose agents on a shared base class,
  with one orchestrator that isolates each agent so a failure in one does not
  stop the others.
- **Tool use:** all three starter tools (ClinVar, PubMed, ClinicalTrials.gov)
  are used, each by one agent.
- **Logging:** every tool call and LLM call is written to `run.jsonl` with
  agent, tool, target, inputs, outputs, latency, and seed.
- **Reproducibility:** fixed seed, temperature 0, deterministic tie-breaking
  (score, then variant ID), and sorted trial ranking. I ran the pipeline twice
  and compared the logs; the ranked variants were identical. In the final run,
  CFTR (rs113993960), LRRK2 (rs34637584), and TTR (rs76992529) tied at the
  top score of 5.
- **Failure handling:** tool calls are retried, and LLM calls fall back to a
  placeholder. I tested a made-up gene and rsID: the run completed, the report
  said "None found" with no invented trial ID, and a Data Limitations section
  listed the missing ClinVar, PubMed, and trial data.
- **Traceability:** I wrote `verify_traceability.py`, which checks that every
  PMID and NCT ID in `report.md` appears in that run's `run.jsonl`. On the
  final run all 15 checks passed (5 PMIDs, and trial NCT05248230 with its
  logged status). On the failure-path run, all 5 checks passed.

## Limitations observed
1. **Logger truncation.** The starter logger cuts every logged value to
   50 characters and every list to 5 items. My first traceability check failed
   (11 of 15 passed) because PMIDs and NCT IDs beyond the fifth were missing
   from `run.jsonl`, so the report cited items the log could not confirm. I
   worked around it by splitting IDs across short chunked keys (`pmids_1`,
   `nct_ids_1`, and so on) instead of changing the starter logger. This works
   but makes the log less natural to read.
2. **ClinVar lookup quality.** Some rsIDs returned a different or compound
   record (rs334 returned "Hemoglobin Jamaica Plain", rs1801133 returned CPS1,
   rs6025 returned a synonymous F5 variant). A gene-mismatch check ignores
   ClinVar significance in those cases, but real orphan-disease variants such
   as HBB and GBA still rank low.
3. **Unstable tool output.** ClinVar returns the `conditions` list in varying
   order between runs. Scores were unaffected, but raw log comparison was
   noisy until I normalized list order.
4. **Simple phenotype matching.** Case-insensitive substring matching with no
   synonyms.
5. **Binary rarity score** based on the highest reported allele frequency;
   missing frequency data counts as not rare.
6. **LLM variability.** Summary wording changed between runs even at
   temperature 0, so only the ranking is strictly reproducible.
7. **Trial matching is keyword-based** and does not assess patient eligibility.
   The report shows one trial; the others are saved separately.
8. **Live data.** PubMed and trial results can change over time.

An earlier version of the pipeline crashed when no trial was found and did
not say when data was missing. Fixing both, and then building a checker to
prove the report matched the log, taught me that a pipeline that finishes is
not the same as one whose output can be trusted.

This is a research prototype and not intended for clinical decisions.