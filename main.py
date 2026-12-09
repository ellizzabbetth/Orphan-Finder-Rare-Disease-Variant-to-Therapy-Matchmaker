# main.py

import argparse
import os
import random
import sys
import json
from datetime import datetime

sys.path.append("/workspace/code")  # must come BEFORE importing orchestrator/agents

from dotenv import load_dotenv

from logging_utils import JSONLLogger
from orchestrator import Orchestrator

load_dotenv(".env")

from ls_action_space.action_space import query_clinvar, query_pubmed, query_clinicaltrials


def demonstrate_tool_usage():
    print("\n" + "=" * 50)
    print("DEMONSTRATING TOOL USAGE")
    print("=" * 50)

    print("\n1. query_clinvar('rs113993960')")
    print(json.dumps(query_clinvar("rs113993960"), indent=2)[:1500])

    print("\n2. query_pubmed('CFTR cystic fibrosis')")
    print(json.dumps(query_pubmed("CFTR cystic fibrosis"), indent=2)[:1500])

    print("\n3. query_clinicaltrials('CFTR cystic fibrosis')")
    print(json.dumps(query_clinicaltrials("CFTR cystic fibrosis"), indent=2)[:1500])


def main():
    """Main CLI entrypoint for Orphan Finder."""
    parser = argparse.ArgumentParser(description="Orphan Finder - variant-to-therapy pipeline.")
    parser.add_argument("--variants", default="variants.csv", help="Path to variants CSV file")
    parser.add_argument("--phenotypes", default="phenotype_keywords.txt", help="Path to phenotype keywords text file")
    parser.add_argument("--outdir", default="runs", help="Output directory for run results")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    args = parser.parse_args()

    random.seed(args.seed)

    # 1. Set up run environment
    run_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_id = f"{run_timestamp}_{random.randint(1000, 9999)}"
    run_dir = os.path.join(args.outdir, run_id)
    os.makedirs(run_dir, exist_ok=True)

    print(f"Starting run {run_id}")
    print(f"Output will be saved to: {run_dir}")

    # 2. Initialize logger
    log_filepath = os.path.join(run_dir, "run.jsonl")
    logger = JSONLLogger(log_filepath, seed=args.seed)

    # 3. Initialize and run the orchestrator
    orchestrator = Orchestrator(logger=logger, seed=args.seed)
    orchestrator.run_workflow(
        variants_path=args.variants,
        phenotypes_path=args.phenotypes,
        run_dir=run_dir,
    )


if __name__ == "__main__":
    main()