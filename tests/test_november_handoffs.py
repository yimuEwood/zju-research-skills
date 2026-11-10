"""Check that new specialist outputs can be selected with their actual inputs."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTOR = ROOT / "skills/zju-research-director"


def load(name):
    spec = importlib.util.spec_from_file_location(name, DIRECTOR / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NovemberHandoffTests(unittest.TestCase):
    def test_fast_routes_require_the_input_for_the_requested_new_output(self):
        router = load("route_fast_request")
        registry = json.loads((DIRECTOR / "references/capability-registry.yaml").read_text(encoding="utf-8"))
        for output, supplied, unrelated, specialist in [
            ("citation_neighborhood", "seed_identifiers", "research_question", "zju-literature-search"),
            ("prose_diagnostics", "manuscript_text", "author_data", "zju-scientific-writing"),
        ]:
            with self.subTest(output=output):
                request = {"request_id": "REQ", "objective": "One bounded task", "requested_output": output,
                           "available_inputs": [supplied]}
                result = router.route(request, registry)
                self.assertEqual(result["status"], "ready")
                self.assertEqual(result["selected_specialist"], specialist)
                self.assertEqual(result["execution_claim"], "not_executed")
                request["available_inputs"] = [unrelated]
                self.assertEqual(router.route(request, registry)["status"], "needs_input")

    def test_new_executor_requirements_resolve_to_the_shipped_scripts(self):
        resolver = load("resolve_executor")
        registry = json.loads((DIRECTOR / "references/executor-registry.yaml").read_text(encoding="utf-8"))
        bindings = [
            ("citation_neighborhood", "seed_identifiers", "citation_neighborhood", "literature_search.citation_neighborhood"),
            ("prose_diagnostics", "manuscript_text", "prose_diagnostics", "scientific_writing.diagnose_prose"),
            ("research_resumption", "research_mission", "research_brief", "research_director.build_research_brief"),
            ("paper_figure_extraction", "local_pdf", "figure_assets", "paper2ppt.extract_figure_assets"),
            ("presentation_audit", "pptx", "presentation_geometry_report", "paper2ppt.audit_presentation"),
        ]
        for capability, supplied, output, suffix in bindings:
            with self.subTest(capability=capability):
                provider = "script.zju." + suffix
                inventory = {"platform": "codex", "available": [provider]}
                requirements = [{"capability": capability, "accepts": [supplied], "produces": [output]}]
                result = resolver.resolve_executors(registry, inventory, requirements)
                self.assertEqual(result["selected"][0]["provider_id"], provider)
                self.assertFalse(result["unresolved"])
                inventory["available"] = []
                self.assertTrue(resolver.resolve_executors(registry, inventory, requirements)["unresolved"])


if __name__ == "__main__":
    unittest.main()
