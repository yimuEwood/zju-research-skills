#!/usr/bin/env python3
"""Run a predeclared two-group study from raw readings to a figure, Word report and slides."""
from __future__ import annotations

import argparse
from contextlib import chdir, contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import sys

SKILLS = Path(__file__).resolve().parents[2]
DEMO = Path(__file__).resolve().parents[1] / "assets" / "haze"
EXAMPLES = {"haze": DEMO, "paired": DEMO.with_name("paired")}
INPUTS = ("raw.csv", "intake.json", "analysis-contract.json", "figure-spec.json", "report.json", "deck.json")
IMPORT_MAP = ("study-spec.json", "import.json")
MODULES = ("experiment-log", "statistics-audit", "scientific-figure", "scientific-writing", "paper2ppt")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(name, value):
    Path(name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def specialists():
    folders = [Path(__file__).resolve().parent, *(SKILLS / ("zju-"+s) / "scripts" for s in MODULES)]
    if not all(p.is_dir() for p in folders):
        raise ValueError("Install the five sibling skills: " + ", ".join(MODULES))
    old = sys.path.copy()
    sys.path[:0] = list(map(str, folders))
    try:
        yield
    finally:
        sys.path[:] = old


def prepare(source, target):
    source, target = source.resolve(), target.resolve()
    files = INPUTS + (IMPORT_MAP if any((source/p).exists() for p in IMPORT_MAP) else ())
    for name in files:
        if not (source/name).is_file():
            raise ValueError(f"missing input: {name}")
    if "import.json" in files:
        trace = load(source/"import.json")
        if trace["raw_sha256"] != digest(source/"raw.csv") or trace["spec_sha256"] != digest(source/"study-spec.json"):
            raise ValueError("source or recipe changed: rebuild the table import with --data and --spec")
    if target.exists():
        raise ValueError("choose a new output folder; each run preserves its original inputs")
    target.mkdir(parents=True)
    for name in files:
        shutil.copyfile(source/name, target/name)
    return target


def analyze(*, inspect_only=False):
    import build_log
    import aggregate_readings
    import execute_analysis
    import validate_analysis_contract
    import render_from_registry
    import validate_figure_manifest

    plan, intake = load("analysis-contract.json"), load("intake.json")
    review = validate_analysis_contract.validate(plan)
    if not review["plan_ready"]:
        raise ValueError("analysis contract is incomplete: "+str(review["issues"]))
    if len(plan["analyses"]) != 1 or len(plan["outcomes"]) != 1:
        raise ValueError("this workflow is for a single prespecified outcome and analysis")
    analysis = plan["analyses"][0]
    fields = analysis["execution"]
    if fields["method"] not in {"welch_ttest", "paired_ttest"}:
        raise ValueError("choose the standalone executor for other designs")
    endpoint = plan["outcomes"][0]
    design = plan["design"]
    measured = intake["technical_readings"]
    if design.get("clusters") or design.get("nesting") or endpoint.get("scale") != "continuous":
        raise ValueError("choose a design-specific analysis for clusters, nesting or non-continuous data")
    expected_plot = "paired_comparison" if design["repeated_measures"] else "group_comparison"
    if load("figure-spec.json")["plot_type"] != expected_plot:
        raise ValueError(f"this study design requires {expected_plot}")
    for actual, required, item in (
        (endpoint["variable"], fields["value_column"], "outcome variable"),
        (endpoint["unit"], fields["unit"], "outcome unit"),
        (design["technical_replicate_aggregation"], intake["repeats"]["technical_replicate_aggregation"], "aggregation"),
        (design["technical_replicates"], measured["expected_readings"], "number of readings"),
        (design["repeated_measures"], intake["repeated_measures"], "repeated measures"),
        (intake["design_stage"], plan["design_stage"], "design stage"),
        (intake["study_id"], plan["study_id"], "study ID"),
    ):
        if actual != required:
            raise ValueError(f"mismatched {item}: {actual!r} vs {required!r}")
    link = intake["analysis_contract"]
    if link["status"] != plan["design_stage"] or link.get("path") != "analysis-contract.json":
        raise ValueError("the intake must refer to this analysis contract and stage")
    fingerprint = digest("analysis-contract.json")
    if link.get("sha256", fingerprint) != fingerprint:
        raise ValueError("analysis contract changed since the intake was recorded")
    # Record the exact bytes used now. This does not assert an earlier registration.
    link["sha256"] = fingerprint
    if intake["source_files"] != ["raw.csv"] or any(item.get("path") != "raw.csv" for item in intake["data_lineage"]):
        raise ValueError("the single-file workflow requires raw.csv as the only input source")
    packet = build_log.handoff(intake, Path("."))
    for item in packet["source_files"]:
        item["path"] = Path(item["path"]).name
    save("design.json", packet)
    Path("experiment.md").write_text(build_log.render(intake), encoding="utf-8")
    units = aggregate_readings.aggregate(execute_analysis.load_rows(Path("raw.csv")), packet, digest("raw.csv"))
    units["handoff_sha256"] = digest("design.json")
    save("units.json", units)
    if inspect_only:
        from collections import Counter
        group = measured["group_column"]
        return {"status": "prepared_not_fitted", "counts": units["counts"],
                "unit_counts_by_group": dict(Counter(r[group] for r in units["rows"])),
                "method": fields["method"], "aggregation": units["aggregation"],
                "estimand": analysis["estimand"], "unit": endpoint["unit"],
                "effect_unit": fields.get("effect_unit", endpoint["unit"])}
    data, contract = Path("units.json"), Path("analysis-contract.json")
    registry, run = execute_analysis.execute(data, contract)
    files = execute_analysis.write_outputs(registry, run, Path("."))
    figure, path = render_from_registry.render(data, files["registry"], Path("figure-spec.json"), Path("."))
    for item in figure["source_files"]:
        item["path"] = Path(item["path"]).name
    save(path, figure)
    qa = validate_figure_manifest.validate(figure, Path("."))
    if not qa["valid"]:
        raise ValueError(str(qa["findings"]))
    return units["counts"], registry["results"][0], qa["verified_exports"]


def publish_local(result):
    import audit_study
    import build_presentation
    import build_research_docx
    import rehearse_talk

    registry = Path("result-registry.json")
    spec = load("figure-spec.json")
    report, deck = load("report.json"), load("deck.json")
    for owner, sections in (("report", report["sections"]), ("deck", deck["slides"])):
        figures = [item for row in sections for item in row.get("figures", [])]
        if not figures or any(f.get("manifest") != "figure-manifest.json" or f.get("figure_id") != spec["figure_id"]
                              or Path(f["path"]).name != f["path"] for f in figures):
            raise ValueError(f"{owner} must use the local plot with its figure-manifest.json")
    doc = build_research_docx.build_docx(Path("report.json"), Path("report.docx"),
                                        registry_path=registry, document_kind="report", provenance="compact")
    save("report.manifest.json", doc)
    ppt = build_presentation.build_presentation(Path("deck.json"), Path("meeting.pptx"), registry_path=registry)
    save("meeting.manifest.json", ppt)
    required = {"estimate", "ci.lower", "ci.upper", "p_value"}
    for record in (doc, ppt):
        used = {u["field"] for u in record["result_uses"] if u["result_id"] == result["result_id"]}
        if not required <= used:
            raise ValueError(f"bind the effect, interval and P value in both outputs: missing {sorted(required-used)}")
    talk = rehearse_talk.timing(deck, registry_path=registry)
    Path("rehearsal.md").write_text(rehearse_talk.as_text(talk), encoding="utf-8")
    save("result-uses.json", audit_study.make_ledger(doc, ppt, talk, root=Path(".")))
    check = audit_study.audit(Path("."), building=True)
    save("display-check.json", check)
    if not check["valid"]:
        raise ValueError("inconsistent values in delivered files; review display-check.json")
    return {"slide_count": ppt["slide_count"], "overlong_slides": talk["overlong_slides"],
            "matched_positions":check["matched_positions"],
            "linked_fields": {"report":len(doc["result_uses"]), "meeting":len(ppt["result_uses"]),
                              "rehearsal":len(talk["result_uses"])}}


def finish(root, *, inspect_only=False):
    """A CLI-owned working directory keeps the example and its evidence portable."""
    with specialists(), chdir(root):
        if inspect_only:
            return analyze(inspect_only=True)
        counts, result, exports = analyze()
        details = publish_local(result)
        report = {"schema_version":"1.0", "study_id":load("analysis-contract.json")["study_id"],
                  "counts":counts, "result":{key:result[key] for key in (
                      "result_id","method","measurement_unit","estimate","unit","ci","p_value")},
                  "verified_figure_exports":exports, **details,
                  "review_required":["visual layout", "scientific interpretation", "plain-text claims"],
                  "inputs":list(INPUTS), "files":{p.name:digest(p) for p in sorted(root.iterdir()) if p.is_file()}}
        if Path("import.json").is_file():
            report["inputs"].extend(IMPORT_MAP)
            trace = load("import.json")
            report["table_import"] = {k: trace[k] for k in ("source", "source_sha256", "sheet", "group_codes", "multiplier")}
        save("study-manifest.json", report)
    return report


def run(source, target):
    return finish(prepare(source, target))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--input-dir", type=Path, help="directory with the six study files; otherwise run simulated data")
    choice.add_argument("--example", choices=EXAMPLES, help="teaching data: haze (independent) or paired glass")
    choice.add_argument("--data", type=Path, help="one XLSX, UTF-8 CSV or TSV of technical readings")
    parser.add_argument("--spec", type=Path, help="measurement recipe JSON; required with --data")
    parser.add_argument("--inspect", action="store_true", help="prepare and count measurement units only; do not fit or publish")
    parser.add_argument("--init", action="store_true", help="only copy the six editable teaching inputs")
    parser.add_argument("--output-dir", required=True, type=Path, help="a new directory")
    args = parser.parse_args()
    if bool(args.data) != bool(args.spec):
        parser.error("use --data and --spec together")
    if args.init and (args.input_dir or args.data or args.inspect):
        parser.error("--init only copies a built-in example")
    source = args.input_dir or EXAMPLES[args.example or "haze"]
    try:
        if args.init:
            prepare(source, args.output_dir)
            print(json.dumps({"inputs":INPUTS}, ensure_ascii=False))
        else:
            if args.data:
                from study_recipe import prepare_table
                root = prepare_table(args.data, args.spec, args.output_dir)
            else:
                root = prepare(source, args.output_dir)
            report = finish(root, inspect_only=args.inspect)
            print(json.dumps({k:v for k,v in report.items() if k != "files"}, ensure_ascii=False, indent=2))
        return 0
    except (KeyError, TypeError, ValueError, ImportError, OSError, ArithmeticError, AttributeError) as exc:
        print(json.dumps({"valid":False, "error":str(exc), "note":"No completed study without study-manifest.json"},
                         ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
