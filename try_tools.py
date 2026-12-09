import sys
import json

sys.path.append("/workspace/code")

from dotenv import load_dotenv
load_dotenv(".env")

from ls_action_space.action_space import query_clinvar, query_pubmed, query_clinicaltrials

clinvar = query_clinvar("rs113993960")
print("CLINVAR type:", type(clinvar))
print(json.dumps(clinvar, indent=2, default=str)[:2000])

pubmed = query_pubmed("CFTR cystic fibrosis")
print("\nPUBMED type:", type(pubmed))
print(json.dumps(pubmed, indent=2, default=str)[:2000])

trials = query_clinicaltrials("CFTR cystic fibrosis")
print("\nTRIALS type:", type(trials))
print(json.dumps(trials, indent=2, default=str)[:2000])