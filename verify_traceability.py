# verify_traceability.py
# Usage: python verify_traceability.py runs/<run_id>
#        python verify_traceability.py            (checks the newest run in runs/)

import json
import os
import re
import sys


def newest_run(base="runs"):
    runs = sorted(d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d)))
    if not runs:
        sys.exit("No run folders found in runs/")
    return os.path.join(base, runs[-1])


def load_log(run_dir):
    with open(os.path.join(run_dir, "run.jsonl")) as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    run_dir = sys.argv[1] if len(sys.argv) > 1 else newest_run()
    report = open(os.path.join(run_dir, "report.md")).read()
    log = load_log(run_dir)

    results = []   # (passed, message)

    def check(ok, msg):
        results.append((ok, msg))

    # ---- Collect what the run actually retrieved ----
    pubmed_pmids = set()
    trial_studies = {}      # NCTId -> {"title":..., "status":...}
    selection = None
    pmid_selection = None

    for e in log:
        out = e.get("outputs_digest", {}) or {}
        if e["tool"] == "query_pubmed":
            for k, v in out.items():
                if k.startswith("pmids_") and isinstance(v, str):
                    pubmed_pmids.update(x for x in v.split(",") if x)
        elif e["tool"] == "query_clinicaltrials":
            for k, v in out.items():
                if k.startswith("nct_ids_") and isinstance(v, str):
                    for n in v.split(","):
                        if n:
                            trial_studies.setdefault(n, {"BriefTitle": "", "OverallStatus": ""})
            for n in out.get("nct_ids", []):                 # ids alone still count as retrieved
                trial_studies.setdefault(n, {"BriefTitle": "", "OverallStatus": ""})
        elif e["tool"] == "trial_selection":
            selection = out
        elif e["tool"] == "pmid_selection":
            pmid_selection = out

    # ---- PMIDs ----
    report_pmids = re.findall(r"\*\*PMID (\d+)\*\*", report)
    logged_selected = set((pmid_selection or {}).get("selected_pmids", []))

    if report_pmids:
        for p in report_pmids:
            check(p in pubmed_pmids, f"PMID {p} appears in a query_pubmed result")
            check(p in logged_selected, f"PMID {p} appears in pmid_selection")
    else:
        check(True, "No PMIDs in report (evidence section empty)")

    # ---- Trial ----
    m = re.search(r"\*\*(NCT\d+)\*\* — (.*?) \((.*?)\)\. \*\*Why:\*\*", report)
    none_found = "**None found**" in report

    if m:
        nct, title, status = m.groups()
        check(nct in trial_studies, f"{nct} appears in a query_clinicaltrials result")
        if nct in trial_studies:
            logged = trial_studies[nct]
            if logged["BriefTitle"]:
                check(title.startswith(logged["BriefTitle"][:80]) or logged["BriefTitle"].startswith(title[:80]),
                      "Reported title matches the logged BriefTitle")
            if logged["OverallStatus"]:
                check(status == logged["OverallStatus"],
                      f"Reported status '{status}' matches logged '{logged['OverallStatus']}'")
        chosen = (selection or {}).get("chosen") or {}
        check(chosen.get("NCTId") == nct, "trial_selection entry names the same NCT id")
        check(chosen.get("OverallStatus") == status, "trial_selection status matches report")
    elif none_found:
        check((selection or {}).get("chosen") is None,
              "Report says 'None found' and trial_selection chose nothing")
        check(not re.search(r"NCT\d{6,}", report.split("## Trial Match")[1].split("##")[0]),
              "No NCT id invented in the Trial Match section")
    else:
        check(False, "Trial Match section has neither a trial nor 'None found'")

    # ---- Data limitations section ----
    check("## Data Limitations" in report, "Report has a Data Limitations section")

    # ---- Log completed ----
    check(log[-1]["tool"] == "finish", "run.jsonl ends with an orchestrator finish entry")

    # ---- Print ----
    print(f"Traceability check for {run_dir}\n")
    for ok, msg in results:
        print(("PASS  " if ok else "FAIL  ") + msg)
    failed = [m for ok, m in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()