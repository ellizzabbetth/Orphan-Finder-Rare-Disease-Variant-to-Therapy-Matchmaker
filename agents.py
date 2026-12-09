import csv
import json
import time
from llm import ask
from ls_action_space.action_space import query_clinvar, query_pubmed, query_clinicaltrials


def _chunk_ids(prefix, ids, per):
    """Split ids across short keys (pmids_1, pmids_2, ...) so the logger's
    50-character string limit never cuts an id."""
    ids = [str(i) for i in ids]
    return {f"{prefix}_{i // per + 1}": ",".join(ids[i:i + per])
            for i in range(0, len(ids), per)}


def _trim(obj, n=500):
    """Keep log entries small but traceable: log ALL ids in short chunks."""
    if isinstance(obj, dict):
        if isinstance(obj.get("studies"), list):          # ClinicalTrials.gov result
            out = {k: v for k, v in obj.items() if k != "studies"}
            out.update(_chunk_ids("nct_ids", [s.get("NCTId") for s in obj["studies"]], 4))
            return out
        return {k: (v[:5] if isinstance(v, list) else v) for k, v in obj.items()}
    if isinstance(obj, list):                              # PubMed result
        out = {"count": len(obj)}
        out.update(_chunk_ids("pmids", [x.get("pmid") for x in obj if isinstance(x, dict)], 5))
        return out
    return {"result": str(obj)[:n]}

def _same_gene(a, b):
    norm = lambda g: (g or "").upper().replace("GBA1", "GBA")
    return norm(a) == norm(b)

class BaseAgent:
    name = "BaseAgent"

    def __init__(self, logger):
        self.logger = logger
        self.notes = []          # data-limitation notes shown in the report
        self.last_error = None   # reason for the most recent tool failure

    def add_note(self, msg):
        if msg not in self.notes:
            self.notes.append(msg)

    def call_tool(self, tool_fn, tool_name, target, retries=2, **kwargs):
        start = time.time()
        result, outputs = None, {}
        self.last_error = None
        for attempt in range(retries + 1):
            try:
                result = tool_fn(target, **kwargs)
                outputs = _trim(result)
                if (isinstance(result, dict) and "clinical_significance" in result
                        and result["clinical_significance"] is None and attempt < retries):
                    time.sleep(1)
                    continue
                if isinstance(result, dict) and result.get("error"):
                    self.last_error = str(result["error"])
                break
            except Exception as e:
                result, outputs = None, {"error": str(e), "attempt": attempt}
                self.last_error = str(e)
                time.sleep(1)
        self.logger.log_action(
            agent=self.name, tool=tool_name, target=target,
            inputs={"target": target, **kwargs}, outputs=outputs,
            latency_ms=int((time.time() - start) * 1000),
        )
        return result



class VariantPrioritizer(BaseAgent):
    name = "VariantPrioritizer"

    def _sig_points(self, text):
        t = (text or "").lower()
        if "conflicting" in t or "uncertain" in t:
            return 1
        if t.startswith("pathogenic"):          # "Pathogenic", "Pathogenic/Likely pathogenic"
            return 3
        if t.startswith("likely pathogenic"):
            return 2
        if "pathogenic" in t:
            return 2
        return 0                                # "other", "not provided", benign, etc.

    def run(self, variants_path, phenotypes):
        with open(variants_path) as f:
            variants = list(csv.DictReader(f))

        scored = []
        for v in variants:
            rsid, csv_gene = v["variant"], v["gene"]
            cv = self.call_tool(query_clinvar, "query_clinvar", rsid) or {}
            if (not cv or cv.get("error")
                    or (cv.get("clinical_significance") is None and not cv.get("title"))):
                reason = self.last_error or "empty response"
                self.add_note(
                    f"ClinVar data unavailable for {rsid} ({csv_gene}): {reason}; "
                    "ranking based on phenotype and notes only."
                )
                cv = {}
            sig_text = cv.get("clinical_significance") or ""
            mismatch = bool(cv.get("gene")) and not _same_gene(cv["gene"], csv_gene)

            haystack = " ".join(
                [cv.get("title") or "", v.get("notes", "")] + (cv.get("conditions") or [])
            ).lower()
            matched = [p for p in phenotypes if p.lower() in haystack]

            freqs = list((cv.get("allele_frequencies") or {}).values())
            rare = bool(freqs) and max(freqs) < 0.01      # rare allele (<1%)

            sig = 0 if mismatch else self._sig_points(sig_text)
            pheno = len(matched)
            rarity = 1 if rare else 0

            notes = []
            if mismatch:
                notes.append(f"ClinVar gene mismatch ({cv['gene']} vs {csv_gene}); significance ignored")
            scored.append({
                "gene": csv_gene,   # CSV gene is the authoritative one
                "variant": rsid,
                "score": sig + pheno + rarity,
                "components": {"sig": sig, "pheno": pheno, "rarity": rarity},
                "rationale": "; ".join([
                    f"ClinVar: {sig_text or 'no data'}",
                    f"matches {matched or 'none'}",
                    "rare allele (<1%)" if rare else "not rare or no frequency data",
                    *notes,
                ]),
            })

        scored.sort(key=lambda x: (-x["score"], str(x["variant"])))   # deterministic ties
        return scored[:5]

class EvidenceSynthesizer(BaseAgent):
    name = "EvidenceSynthesizer"

    def run(self, top_variants):
        candidates = {}
        selected = []
        for v in top_variants:
            arts = self.call_tool(query_pubmed, "query_pubmed", f"{v['gene']} {v['variant']}")
            if not isinstance(arts, list) or not arts:
                reason = self.last_error or "no results returned"
                self.add_note(
                    f"PubMed search for {v['gene']} {v['variant']} failed or found nothing "
                    f"({reason}); no literature evidence for this variant."
                )
                arts = []
            for art in [a for a in arts if a.get("abstract")][:2]:
                if art["pmid"] not in candidates:
                    candidates[art["pmid"]] = art
                    selected.append(art["pmid"])
        selected = selected[:5]
        if not selected:
            self.add_note("No PubMed abstracts were available; the evidence section is empty.")

        syntheses = {}
        for pmid in selected:
            a = candidates[pmid]
            prompt = (
                "Summarize this paper's relevance to the variant in one sentence.\n"
                f"Title: {a['title']}\nAbstract: {a['abstract'][:1500]}"
            )
            t0 = time.time()
            syntheses[pmid] = ask(prompt)
            self.logger.log_action(
                agent=self.name, tool="llm_summarize", target=pmid,
                inputs={"pmid": pmid, "model": "gpt-4o-mini"},
                #outputs={"summary": syntheses[pmid][:200]},
                outputs={"summary": syntheses[pmid][:200],
                "llm_failed": syntheses[pmid].startswith("[LLM unavailable")},
                latency_ms=int((time.time() - t0) * 1000),

            )

        self.logger.log_action(
            agent=self.name, tool="pmid_selection", target="global",
            inputs={"top_variants_count": len(top_variants)},
            outputs={"selected_pmids": selected}, latency_ms=0,
        )
        return selected, syntheses


class TrialMatcher(BaseAgent):
    name = "TrialMatcher"
    MAX_VARIANTS = 3          # how many top variants to search trials for

    @staticmethod
    def _phenotype_for(variant, phenotypes):
        """Find which phenotype keyword the prioritizer matched (it's in the rationale)."""
        r = variant["rationale"].lower()
        return next((p for p in phenotypes if p.lower() in r), "")

    @staticmethod
    def _rank_key(study, pheno):
        text = (study.get("BriefTitle", "") + " " + " ".join(study.get("Condition") or [])).lower()
        relevant = bool(pheno) and pheno.lower() in text
        return (
            not relevant,                                        # mentions the phenotype
            study.get("OverallStatus") != "RECRUITING",          # then recruiting
            study.get("StudyType") != "INTERVENTIONAL",          # then interventional
            study.get("NCTId", ""),                              # deterministic tie-break
        )

    def run(self, top_variants, phenotypes):
        matches = []
        for v in top_variants[:self.MAX_VARIANTS]:
            pheno = self._phenotype_for(v, phenotypes)
            expr = f"{v['gene']} {pheno}".strip()
            res = self.call_tool(query_clinicaltrials, "query_clinicaltrials", expr) or {}
            studies = res.get("studies") or []
            if not studies:
                reason = self.last_error or "no studies returned"
                self.add_note(f"ClinicalTrials.gov search for '{expr}' found no trials ({reason}).")
                continue

            t = sorted(studies, key=lambda s: self._rank_key(s, pheno))[0]
            matches.append({
                "gene": v["gene"],
                "variant": v["variant"],
                "nct_id": t["NCTId"],
                "title": t["BriefTitle"],
                "status": t["OverallStatus"],
                "reason": f"Matches '{expr}' ({t['OverallStatus']}, {t.get('Phase') or 'phase n/a'})",
            })

        # overall best: first (highest-ranked) variant whose trial is recruiting, else first match
        best = next((m for m in matches if m["status"] == "RECRUITING"),
                    matches[0] if matches else None)

        self.logger.log_action(
            agent=self.name, tool="trial_selection", target="global",
            inputs={"variants_searched": len(top_variants[:self.MAX_VARIANTS])},
            outputs={
                "matched_nct_ids": [m["nct_id"] for m in matches],
                "chosen": (
                    {"NCTId": best["nct_id"], "BriefTitle": best["title"],
                     "OverallStatus": best["status"]}
                    if best else None
                ),
                "result": "best trial selected" if best else "none found",
            },
            latency_ms=0,
        )

        if not matches:
            self.add_note("No matching clinical trial was found; the trial section is empty.")
        trial_match = (
            {k: best[k] for k in ("nct_id", "title", "status", "reason")} if best else None
        )
        return trial_match, matches