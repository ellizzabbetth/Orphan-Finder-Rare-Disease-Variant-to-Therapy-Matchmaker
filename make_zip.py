# make_zip.py  (usage: python make_zip.py)
import os
import zipfile

FILES = [
    "main.py", "orchestrator.py", "agents.py", "llm.py", "report.py",
    "logging_utils.py", "verify_traceability.py", "compare_runs.py",
    "variants.csv", "phenotype_keywords.txt",
    "README.md", "reflection.md", "workflow.png",
    "submission/report.md", "submission/ranked_variants.csv", "submission/run.jsonl",
]

missing = [f for f in FILES if not os.path.exists(f)]
if missing:
    print("MISSING (not added):", ", ".join(missing))

with zipfile.ZipFile("submission.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        if os.path.exists(f):
            z.write(f)

print("\nContents of submission.zip:")
with zipfile.ZipFile("submission.zip") as z:
    for name in z.namelist():
        print("  ", name)