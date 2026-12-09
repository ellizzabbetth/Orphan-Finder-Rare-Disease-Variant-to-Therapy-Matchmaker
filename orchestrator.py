import os
import report
from agents import VariantPrioritizer, EvidenceSynthesizer, TrialMatcher


class Orchestrator:
    def __init__(self, logger, seed):
        self.logger = logger
        self.seed = seed
        self.prioritizer = VariantPrioritizer(logger)
        self.synthesizer = EvidenceSynthesizer(logger)
        self.matcher = TrialMatcher(logger)

    def _step(self, agent, fn, default):
        """Run one agent; on any error log it, add a note, and return `default`."""
        try:
            return fn()
        except Exception as e:
            self.logger.log_action(
                agent=agent.name, tool="agent_run", target="global",
                inputs={}, outputs={"error": str(e)}, latency_ms=0,
            )
            agent.add_note(f"{agent.name} failed ({e}); its results are missing from this report.")
            return default

    def run_workflow(self, variants_path, phenotypes_path, run_dir):
        run_id = os.path.basename(run_dir)
        with open(phenotypes_path) as f:
            phenotypes = [l.strip() for l in f if l.strip()]

        self.logger.log_orchestrator_start(run_id, {"phenotypes": len(phenotypes)})
        state = {}

        try:
            state["top_variants"] = self._step(
                self.prioritizer, lambda: self.prioritizer.run(variants_path, phenotypes), [])
            state["pmids"], state["syntheses"] = self._step(
                self.synthesizer, lambda: self.synthesizer.run(state["top_variants"]), ([], {}))
            state["trial"], state["all_trials"] = self._step(
                self.matcher, lambda: self.matcher.run(state["top_variants"], phenotypes), (None, []))

            state["notes"] = self.prioritizer.notes + self.synthesizer.notes + self.matcher.notes

            report.write_artifacts(
                run_dir=run_dir, run_id=run_id, seed=self.seed,
                top_variants=state["top_variants"],
                selected_pmids=state["pmids"],
                pmid_syntheses=state["syntheses"],
                trial_match=state["trial"],
                notes=state["notes"],
            )
            self.logger.log_orchestrator_finish(run_id, "completed")
        except Exception as e:
            self.logger.log_orchestrator_finish(run_id, f"failed: {e}")
            raise