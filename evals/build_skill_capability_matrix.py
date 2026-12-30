#!/usr/bin/env python3
"""Build an evidence inventory for every skill without turning coverage into a capability score."""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
TESTS = ROOT / "tests"
FIXTURE_REGISTRY = ROOT / "evals/fixtures/portfolio-capability-fixtures.json"
CASE_SUITES = (
    ROOT / "evals/cases.json",
    ROOT / "evals/expansion-cases.json",
)
DIRECTOR_SUITE = ROOT / "evals/director-cases.json"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _case_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in CASE_SUITES:
        for case in _json(path)["cases"]:
            skill = str(case["skill"])
            counts[skill] = counts.get(skill, 0) + 1
    counts["zju-research-director"] = len(_json(DIRECTOR_SUITE)["cases"])
    return counts


def script_references(content: str) -> set[str]:
    """Resolve literal paths, pathlib joins and known local loaders without running tests."""
    paths = set()
    bindings = {"ROOT": ""}
    tree = ast.parse(content)

    def literal(node):
        if isinstance(node, ast.Name):
            return bindings.get(node.id)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value.replace("\\", "/")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            left, right = literal(node.left), literal(node.right)
            if left is not None and right is not None:
                return f"{left}/{right}".strip("/")
        return None

    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            value = literal(node.value)
            if value is not None:
                bindings[node.targets[0].id] = value
    for node in ast.walk(tree):
        value = literal(node)
        if value and re.fullmatch(r"skills/zju-[a-z0-9-]+/scripts/[a-zA-Z0-9_]+\.py", value):
            paths.add(value)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "script"
                and len(node.args) == 2 and all(isinstance(x, ast.Constant) and isinstance(x.value, str)
                                                for x in node.args)):
            skill, filename = (x.value for x in node.args)
            paths.add(f"skills/zju-{skill}/scripts/{filename}.py")
    return paths


def build() -> dict[str, Any]:
    fixture_rows = {row["skill"]: row for row in _json(FIXTURE_REGISTRY)["fixtures"]}
    case_counts = _case_counts()
    references: set[str] = set()
    for path in TESTS.glob("test_*.py"):
        references.update(script_references(path.read_text(encoding="utf-8-sig")))
    rows: list[dict[str, Any]] = []
    for skill_dir in sorted(path for path in SKILLS.iterdir() if path.is_dir()):
        scripts = sorted(path.name for path in (skill_dir / "scripts").glob("*.py"))
        referenced_scripts = [name for name in scripts if f"skills/{skill_dir.name}/scripts/{name}" in references]
        directly_referenced = bool(referenced_scripts)
        fixture = fixture_rows.get(skill_dir.name)
        rows.append({
            "skill": skill_dir.name,
            "script_count": len(scripts),
            "scripts_referenced_by_tests": referenced_scripts,
            "no_direct_test_reference": sorted(set(scripts) - set(referenced_scripts)),
            "skill_has_deterministic_test_reference": directly_referenced,
            "designed_eval_cases": case_counts.get(skill_dir.name, 0),
            "capability_fixture_kind": fixture.get("fixture_kind") if fixture else None,
            "fixture_expected_behavior": fixture.get("expected") if fixture else None,
            "coverage_gate": bool(scripts and directly_referenced and fixture and case_counts.get(skill_dir.name, 0) >= 10),
            "scientific_quality_status": "requires_blind_execution_and_independent_rating",
        })
    missing_skills = sorted(set(fixture_rows) - {row["skill"] for row in rows})
    return {
        "schema_version": "1.0",
        "scope": "Static script references in test code, fixtures and designed cases are not scientific-quality scores. This inventory measures neither execution nor statement coverage.",
        "skill_count": len(rows),
        "coverage_ready_count": sum(row["coverage_gate"] for row in rows),
        "missing_fixture_skill_names": missing_skills,
        "skills": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = build()
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if result["skill_count"] == 20 and result["coverage_ready_count"] == 20 else 1


if __name__ == "__main__":
    raise SystemExit(main())
