#!/usr/bin/env python3
"""Build a location-aware revision checklist for a manuscript, two drafts or one tracked DOCX."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys


@contextmanager
def modules():
    original = sys.path[:]
    try:
        root = Path(__file__).resolve().parents[2]
        sys.path[:0] = [str(root / ("zju-" + s) / "scripts") for s in
                        ("scientific-writing", "statistics-audit", "reference-audit", "research-director", "review-response")]
        import manuscript_source, compare_manuscripts, diagnose_prose, map_citations, scan_reporting
        yield manuscript_source, compare_manuscripts, diagnose_prose, map_citations, scan_reporting
    finally:
        sys.path[:] = original


FIRST = {
    "test_p_mismatch", "test_parameters", "p_out_of_range", "p_zero", "ci_order", "ci_level",
    "count_denominator", "count_percent", "missing_entry", "missing_key", "duplicate_key",
    "duplicate_number", "conflicting_identifier", "empty_or_invalid_entry", "target_changed",
}
LIMITS = {"no_numbered_list", "no_library", "no_supported_citations", "ambiguous_bracket"}
STATE = {"tracker":"答审复核", "study":"结果对照", "new": "新检出", "repeated": "原稿也有", "current": "本稿", "change": "两版差异"}
RISK = {"quantities": "数值或单位", "signals": "方向、语气或统计口径", "citations": "引文",
        "groups": "组名", "check_group_binding": "数值与组别的对应关系"}


def item(source, code, location, observed, action, **extra):
    return {"source":source, "code":code, "location":location, "observed":observed,
            "priority": 3 if source == "prose" else (1 if code in FIRST else 2),
            "action":action, **extra}


def assess(path, material, libraries, tails, cite, stats, prose):
    text, loc, meta = material
    if not text.strip():
        raise ValueError("empty manuscript")
    citations = cite.audit(path, libraries, material=material)
    raw = list(cite.visible_lines(text, loc, path.suffix.lower()))
    body, _, _ = cite.split_sections(raw, [], meta.get("list_labels", {}))
    body = [(where, line) for where, line in body if line.strip()]
    visible = "\n".join(line for _, line in body)
    anchors = [where for where, _ in body]
    statistical = stats.scan(visible, locations=anchors, tails=tails)
    statistical["source"] = meta
    style = prose.diagnose(visible)
    findings, limits = [], list(meta.get("warnings", []))
    ranges = {(p["location"], p["observed"]):stats.range_note(p) for p in statistical["test_pairs"]
              if p["status"] == "review_mismatch"}
    if not body:
        limits.append("没有识别到正文，不能据此判断稿件质量。")
    for flag in statistical["warnings"]:
        if flag["kind"] == "review":
            hint = ranges.get((flag["location"], flag["observed"]), "") if flag["check"] == "test_p_mismatch" else ""
            findings.append(item("statistics", flag["check"], flag["location"],
                                 flag["observed"], hint + flag["message"]))
    for flag in citations["flags"]:
        if flag["code"] in LIMITS:
            if flag["code"] != "ambiguous_bracket":
                limits.append(flag["message"])
        else:
            findings.append(item("citations", flag["code"], flag["location"], flag["detail"],
                                 flag["message"], locations=flag.get("all_locations", [flag["location"]])))
    original_lines = dict(zip(loc, text.splitlines(), strict=True))
    for hit in style["findings"]:
        hit["location"] = anchors[hit["line"]-1]
        findings.append(item("prose", hit["rule_id"], hit["location"], hit["text"],
                             hit["revision_hint"], context=original_lines[hit["location"]][:250]))
    pending = [p for p in statistical["test_pairs"] if p["status"] == "not_assessed"]
    if pending:
        limits.append(f"{len(pending)} 处统计量与 P 值缺少可比条件，见统计明细。")
    return {"citations":citations, "statistics":statistical, "style":style,
            "limits":limits, "findings":findings, "body_lines":len(anchors)}


def compact(s):
    return re.sub(r"\s+", " ", s.strip())


def targets(report):
    refs = report["numbered_bibliography"]
    counts = Counter(r["number"] for r in refs)
    single = {r["number"]:r for r in refs if counts[r["number"]] == 1}
    pairs = defaultdict(list)
    for mark in report["in_text"]:
        if mark["style"] != "number":
            continue
        for number in dict.fromkeys(mark["labels"]):
            row = single.get(number)
            if row and row.get("identifiers"):
                key = number, compact(mark["context"])
                pairs[key].append((mark["location"], row))
    return pairs


def rebound(before, after):
    """Only compare unchanged citation contexts with unambiguous numbering and like IDs."""
    previous = targets(before["citations"])
    for key, matches in targets(after["citations"]).items():
        if len(previous.get(key, [])) != 1 or len(matches) != 1:
            continue
        (where, new), (then, old) = matches[0], previous[key][0]
        def by_kind(row, family):
            return [v for v in row["identifiers"] if v.startswith(family + ":")]
        for family in ("doi", "pmid"):
            a, b = by_kind(old, family), by_kind(new, family)
            if len(a) == len(b) == 1 and a[0].casefold() != b[0].casefold():
                yield item("citations", "target_changed", where, f"[{key[0]}] {a[0]} → {b[0]}",
                           f"正文局部未变，文末标识变了（{old['location']} → {new['location']}）。回看两篇原文，看哪篇支持这句话。",
                           state="change", previous_location=then, context=key[1],
                           locations=[where, new["location"]])
                break


def signature(row):
    return row["source"], row["code"], compact(row["observed"])


def assemble(current, earlier=None, changes=None):
    pending = defaultdict(deque)
    queue, linked = [], {}
    if earlier is not None:
        for row in earlier["findings"]:
            pending[signature(row)].append(row)
    for row in current["findings"]:
        matches = pending[signature(row)]
        state = "current" if earlier is None else ("repeated" if matches else "new")
        entry = {**row, "state":state}
        if matches:
            entry["previous_location"] = matches.popleft()["location"]
        queue.append(entry)
    if changes:
        queue.extend(rebound(earlier, current))
        for change in changes["changes"]:
            a, b = change["before"], change["after"]
            anchor = b.get("locations", [])
            for where in anchor:
                linked[where] = change["change_id"]
            if not change["review"]:
                continue
            labels = []
            for risk in change["review"]:
                k = risk["kind"]
                labels.append(RISK[k.removesuffix("_order")] + ("顺序" if k.endswith("_order") else ""))
            position = anchor[0] if anchor else "原稿 " + a["locations"][0]
            advice = []
            kinds = {r["kind"].removesuffix("_order") for r in change["review"]}
            if kinds & {"quantities", "groups", "check_group_binding"}:
                if re.search(r"(?<![A-Za-z])[nN]\s*=", a["text"]+b["text"]):
                    advice.append("核对 n 数的是独立样本、配对数，还是同一样本的测量次数。")
                else:
                    advice.append("回到原表核对分组、数值和单位。")
            if "signals" in kinds:
                advice.append("检查方向和结论强度是否仍与数据一致。")
            if "citations" in kinds:
                advice.append("核实引用对应的原文和版本。")
            queue.append(item("diff", "meaning_check", position, "、".join(labels),
                              "".join(advice), state="change",
                              change_id=change["change_id"], before=a["text"][:200], after=b["text"][:200]))
    for entry in queue:
        for where in entry.get("locations", [entry["location"]]):
            if where in linked:
                entry.setdefault("change_id", linked[where])
                break
    queue.sort(key=lambda r: (r["priority"], r["state"] == "repeated"))
    return {"queue":queue, "not_redetected":[r for group in pending.values() for r in group],
            "counts":dict(Counter(r["state"] for r in queue))}


def clip(text, n=180):
    s = compact(text)
    return s[:n] + ("…" if len(s) > n else "")


def trace_value(issue, replay):
    """Translate a bound result to the appropriate measurements, never an unrelated arm."""
    field = issue["field"]
    result = replay.get("recomputed", {})
    if replay.get("status") != "matched" or result.get("result_id") != issue["result_id"]:
        return ""
    detail = replay["reading_map"]
    parts = field.split(".")
    groups = set()
    subject = {"estimate":"均值差", "test_statistic":"检验统计量", "degrees_of_freedom":"自由度",
               "p_value":"P 值", "ci.lower":"区间下限", "ci.upper":"区间上限",
               "n.experimental_units":"独立实验单位数"}.get(field)
    if len(parts) == 3 and parts[0] == "group_summaries":
        groups.add(parts[1])
        metric = {"mean":"均值","sd":"标准差","n":"样本数"}.get(parts[2])
        name = next((r["group"] for r in detail["rows"] if r["group_code"] in groups), None)
        subject = (name + " 的" + metric) if name and metric else None
    if not subject:
        return ""
    record = result
    for key in parts:
        if not isinstance(record,dict) or key not in record:
            return ""
        record = record[key]
    if type(record) not in (int,float):
        return ""
    rows = [r for r in detail["rows"] if not groups or r["group_code"] in groups]
    external = bool(rows and rows[0]["source_rows"])
    origin = detail["source"] + ((" / " + detail["sheet"]) if detail["sheet"] else "")
    prop = "source_rows" if external else "reading_records"
    ids = sorted(i for row in rows for i in row[prop])
    position = "行" if external else "记录"
    if len(ids) > 16:
        labels = "、".join(map(str,ids[:6])) + f" 等 {len(ids)} 条，分组明细见 study.md"
    else:
        labels = "、".join(map(str,ids))
    return f"按随附读数复算，{subject}为 {record:.8g}。来源：{origin}，{position} {labels}。"


def bind_study(data, study, path, source):
    """Trace this revised Word copy against the original study without touching the bundle."""
    import audit_study

    trace = audit_study.audit(study, document=path, source=source, reanalyze=True)
    if trace["reviewed_document"]["sha256"] != data["current"]["citations"]["input"]["file_sha256"]:
        raise ValueError("the revised DOCX changed during review")
    data["study"] = trace
    findings = []
    anchors = {loc:row["change_id"] for row in (data.get("changes") or {}).get("changes", [])
               for loc in row["after"].get("locations", [])}
    for issue in trace["display_issues"]:
        key = issue.get("field", "")
        anchor = issue["anchor"]
        if anchor.startswith("report.docx#"):
            where = issue.get("current_location", anchor)
        else:
            where = anchor
        if key:
            shown = issue.get("observed")
            if shown == issue["expected"]:
                how = f"数字相同，检查周围的比较符、正负号和单位。附近：{issue.get('nearby','')}"
            elif shown in (None,""):
                how = "未定位。若段落移位或删除，请先核实是否为原来那项结果。"
            else:
                how = f"当前显示 {shown}。核对位置、单位与结果，不要直接覆盖。"
            how += trace_value(issue, trace["reanalysis"])
            finding = item("study", "display_changed", where,
                           f"{issue['result_id']} · {key}，生成时为 {issue['expected']}", how,
                           state="study", actual=shown, expected=issue["expected"], original_position=anchor)
        else:
            finding = item("study", "artifact_issue", where, issue["issue"],
                           issue.get("reason", "回查生成文件。"), state="study")
        if where in anchors:
            finding["change_id"] = anchors[where]
        findings.append(finding)
    messages = []
    normalized = trace["reanalysis"].get("external_reimport", "not_supplied")
    if normalized in ("different","unreadable","mapping_changed"):
        messages.append("外部源表无法按原列和行号还原相同读数，请核对源文件；当前复算仍以随附读数为准。")
    elif trace["external_source"] == "changed":
        messages.append("外部文件有变，但所选读数与行号一致。请确认文件版本。" if normalized == "matched" else
                        "外部源表与导入时不同，请确认版本后重新分析。")
    if trace["reanalysis"]["status"] != "matched":
        messages.append(trace["reanalysis"].get("reason", "复算结果与登记不一致。请查明差异。"))
    if not trace["registry_check"]["valid"]:
        messages.append("登记表内结果与原定显示值不一致，请先回查原始分析。")
    if messages:
        findings.insert(0, item("study", "study_source", "study.md", "先核实数据版本",
                                " ".join(messages), state="study"))
    for finding in findings:
        finding["priority"] = 1
    data["queue"] = findings + data["queue"]
    data["counts"]["study"] = len(findings)
    return audit_study.render_review(trace)


def bind_tracker(data, tracker, old, new):
    """Cross-reference pending and matched actions against the current revision, never send a letter."""
    import reconcile_responses

    packet = json.loads(tracker.read_text(encoding="utf-8-sig"))
    texts = (text.replace("\r\n", "\n").replace("\r", "\n") for text in (old[0], new[0]))
    outcome = reconcile_responses.reconcile(packet, *texts)
    records = {row["comment_id"]:row for row in packet["items"]}
    by_place = {loc:row["change_id"] for row in data["changes"]["changes"]
                for loc in row["after"].get("locations", [])}
    evidence = defaultdict(list)
    for row in data["queue"]:
        if row["priority"] == 1:
            for loc in row.get("locations", [row["location"]]):
                evidence[loc].append(row["code"])
    issues = {row["comment_id"]:row["issues"] for row in outcome["issues"]}
    rows, pending = [], []
    for role, groups in outcome["by_role"].items():
        for group in groups:
            for action in group["actions"]:
                uid = action["comment_id"]
                source = records[uid]
                diff = source.get("manuscript_diff")
                diff = diff if isinstance(diff, dict) else {}
                entry = {"role":role, "source_comment_id":group["source_comment_id"], "comment_id":uid,
                         "requested_action":action["requested_action"], "status":action["status"],
                         "reported_location":source.get("location"),
                         "dependent_artifacts":diff.get("dependent_artifacts", []),
                         "issues":list(issues.get(uid, [])), "checks_at_location":[], "locations":[]}
                check = action.get("change", {})
                if check.get("matched"):
                    match, = check["revision"]["matches"]
                    entry["locations"] = new[1][match["start_line"]-1:match["end_line"]]
                    for loc in entry["locations"]:
                        if loc in by_place:
                            entry.setdefault("change_id", by_place[loc])
                        entry["checks_at_location"].extend(evidence[loc])
                    if entry["checks_at_location"]:
                        entry["issues"].append("same_location_flagged")
                    # A precise structure or text-line locator can be checked. Do not infer printed page numbers.
                    locator = str(entry["reported_location"]).strip()
                    if re.fullmatch(r"(?:(?:table|row|cell)\[\d+\]\.)*(?:paragraph|line)\[\d+\]", locator):
                        if locator not in entry["locations"]:
                            entry["issues"].append("location_changed")
                if source.get("action_type") == "new_analysis" and action["status"] == "verified_complete" and data.get("study"):
                    if source["result_reconciliation"]["registry_version"] != data["study"]["registry_version"]:
                        entry["issues"].append("registry_version_changed")
                    if not set(source["result_ids"]) <= set(data["study"]["registered_results"]):
                        entry["issues"].append("result_not_in_study")
                rows.append(entry)
                if entry["issues"]:
                    where = (entry["locations"] or [role+" / "+uid])[0]
                    label = (f"{role} · {uid}：" if entry["locations"] else "") + entry["requested_action"]
                    finding = item("reply", "check_response", where, label,
                                   "；".join(ACTION_REASON.get(s, s) for s in entry["issues"])+"。",
                                   state="tracker", comment_id=uid)
                    finding["priority"] = 1 if entry["status"] == "verified_complete" else 2
                    if entry.get("change_id"):
                        finding["change_id"] = entry["change_id"]
                    pending.append(finding)
    data["tracker"] = {"items":rows, "review_required":len(pending), "filename":tracker.name,
                       "matched_changes":sum(r["status"]=="verified_complete" and not r["issues"] for r in rows)}
    data["queue"] = sorted(data["queue"] + pending, key=lambda r:r["priority"])
    data["counts"]["tracker"] = len(pending)
    return response_notes(rows)


ACTION_REASON = {
    "unresolved_action":"还没有完成或给出有依据的不同意见",
    "original_not_found":"原稿中找不到摘录",
    "revision_not_found":"修改稿中找不到答复所引的文字",
    "original_ambiguous":"原稿多次出现这段话，请补原文行号",
    "revision_ambiguous":"修改稿有多处匹配，请补行号",
    "unchanged":"新旧文字相同",
    "original_occurrence_not_reduced":"旧表述仍在，确认实际改动位置",
    "revision_occurrence_not_added":"新表述可能本来就有",
    "no_shared_edit_region":"两段文字不在同一处改动中",
    "location_changed":"登记位置与实际段落不同",
    "same_location_flagged":"已定位改文，但同一位置另有数字或引用提示，需核实是否涉及本条",
    "registry_version_changed":"新分析使用的结果版本与本次报告不符",
    "result_not_in_study":"引用的结果不在本次报告中",
}


def response_notes(rows):
    lines = ["# 答审复查（作者内部）", "",
             "这里只核对改动、登记位置和同一处的其他提示。不等于已回答审稿人，也不核实打印页码或不同意见的依据。"]
    for row in rows:
        lines += ["", f"## {row['role']} · {row['source_comment_id']} / {row['comment_id']}", "",
                  "请求：" + row["requested_action"], ""]
        if row["issues"]:
            lines.extend("- "+ACTION_REASON.get(reason, reason) for reason in row["issues"])
        elif row["status"] == "disagreed_with":
            lines.append("已记录不同意见，依据由作者确认。")
        else:
            lines.append("改前改后的文字均已定位。")
        if row["reported_location"] or row["locations"]:
            lines += ["", "登记位置：" + str(row["reported_location"] or "未提供") +
                      "；当前匹配：" + ("、".join(row["locations"]) or "未确定") +
                      (" " + row["change_id"] if row.get("change_id") else "")]
        if row["dependent_artifacts"]:
            lines += ["", "还应同步核对：" + "、".join(map(str,row["dependent_artifacts"]))]
    return "\n".join(lines).rstrip()+"\n"


def overview(data):
    current, earlier = data["current"], data["earlier"]
    stats, citations = current["statistics"], current["citations"]
    queue = data["queue"]
    first = sum(r["priority"] == 1 for r in queue)
    lines = ["# 改稿复查", "", citations["input"]["name"], "",
             f"优先核对 {first} 项。全文共列 {len(queue)} 条提示，同一处改动可能涉及几项，不是错误计数。",
             "", f"读取 {current['body_lines']} 行非空正文，识别到 {citations['counts']['clusters']} 处引文、"
             f"{len(stats['p_value_mentions'])} 处 P 值；其中 {len(stats['test_pairs'])} 处有相邻统计量。", ""]
    links = ["[统计明细](statistics.md)", "[引用对照](citations.md)", "[完整记录](review.json)"]
    if earlier is not None:
        links.insert(0, "[两稿逐处对照](changes.md)")
        counts = data["counts"]
        old = earlier['citations']['input']
        baseline = "同一份 Word 中的原始视图" if old['view'] == "original" else " " + old["name"] + " "
        lines += [f"与{baseline}比较：新检出 {counts.get('new',0)} 条，"
                  f"原稿也有 {counts.get('repeated',0)} 条，另列 {counts.get('change',0)} 条两版差异。", ""]
    else:
        lines += ["只有当前稿，无法判断哪些问题是改稿引入的。", ""]
    if data.get("study"):
        study = data["study"]
        links.insert(0, "[结果复算与成品核对](study.md)")
        replay_state = {"matched":"与登记一致", "blocked":"未能进行", "different":"与登记不一致"}
        lines += [f"随附读数复算：{replay_state[study['reanalysis']['status']]}。"
                  f"核对 Word、PPT 和讲稿的 {study['checked_uses']} 个登记位置，{study['matched_positions']} 处显示相符。"
                  f"另列 {data['counts']['study']} 条结果对照提示。", ""]
        if study["changed_files"]:
            lines += ["与生成时字节不同或缺失的成品及输入：" + "、".join(study["changed_files"]) +
                      "。文件重新保存后也会变化，见核对明细。", ""]
    if data.get("tracker"):
        links.insert(0,"[答审复查](responses.md)")
        tracking = data["tracker"]
        lines += [f"答审共 {len(tracking['items'])} 项请求，{tracking['review_required']} 项需要再看。"
                  f"有 {tracking['matched_changes']} 项改动已定位，同一处没有发现优先问题。", ""]
    lines += [" · ".join(links)]
    for rank, title in enumerate(["先查数字、引文和已承诺的改动", "再看结论、口径和待办", "最后斟酌措辞"], 1):
        group = [row for row in queue if row["priority"] == rank]
        if not group:
            continue
        lines += ["", "## "+title]
        for row in group:
            loc = row["location"]
            if row.get("change_id"):
                loc += " · " + row["change_id"]
            lines += ["", f"- **{loc}** · {STATE[row['state']]}：{clip(row['observed'])}",
                      "  " + row["action"]]
            if row["source"] == "diff":
                lines += ["  " + (clip(row["before"], 85) or "（新增）") + " → "
                          + (clip(row["after"], 85) or "（删除）")]
            elif row.get("context"):
                lines.append("  原句片段：" + clip(row["context"], 120))
    if data["not_redetected"]:
        lines += ["", "## 原稿有，本次未再检出", "", "删除段落、改写和漏识别也会使提示消失。请确认原因。", ""]
        for row in data["not_redetected"]:
            lines.append(f"- 原稿 {row['location']}：{clip(row['observed'])}。{row['action']}")
    lines += ["", "## 还需人工确认", ""]
    lines.extend("- "+s for s in current["limits"])
    if earlier:
        lines += ["- 相同规则和命中文本按出现次数配对，不按行号。相同短语移到另一处也可能被归为原稿已有。"
                  "只有编号、附近文字相同且能唯一对照的 DOI 或 PMID 才比对指向。"]
    lines += ["- 引文是否支持这句话仍要读原文；统计复核以报告的统计量和精度为准，不等于重分析原始数据。",
              "- 统计与语言检查只看可提取的正文，跳过显式文末列表和已识别的代码。两稿差异保留全文。"]
    return "\n".join(lines)+"\n"


def build(path, *, before=None, tracked=False, libraries=(), tails="auto", aliases=None, study=None, source_table=None, tracker=None):
    if source_table and not study:
        raise ValueError("use --source only together with --study")
    if study and path.suffix.lower() != ".docx":
        raise ValueError("use --study with a DOCX derived from the generated report")
    if study and not before and not tracked:
        base = Path(study)/"report.docx"
        before = base if base.resolve() != path.resolve() else None
    if tracked and (before or path.suffix.lower() != ".docx"):
        raise ValueError("use --tracked with a single DOCX")
    if aliases is not None and not (before or tracked):
        raise ValueError("group aliases require two versions")
    if tracker and not (before or tracked):
        raise ValueError("use --tracker with both versions or tracked revisions")
    with modules() as (source, diff, prose, cite, stats):
        material = source.read_manuscript(path)
        if tracked and not material[2].get("tracked_elements"):
            raise ValueError("no tracked text elements found; supply an earlier version")
        current = assess(path, material, libraries, tails, cite, stats, prose)
        earlier = changes = None
        if before or tracked:
            old = source.read_manuscript(before or path, "original" if tracked else "final")
            earlier = assess(before or path, old, libraries, tails, cite, stats, prose)
            changes = diff.compare(old[0], material[0], aliases)
            source.add_locations(changes, old[1], material[1])
            changes["inputs"] = {"before":old[2], "after":material[2]}
        data = {"schema_version":"1.0", "current":current, "earlier":earlier,
                "changes":changes, **assemble(current, earlier, changes)}
        note = bind_study(data, study, path, source_table) if study else None
        tracking = bind_tracker(data, tracker, old, material) if tracker else None
        files = {"index.md":overview(data), "citations.md":cite.report(current["citations"]),
                 "statistics.md":stats.markdown(current["statistics"]),
                 "review.json":json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n"}
        if changes:
            files["changes.md"] = diff.review_notes(changes)
        if note:
            files["study.md"] = note
        if tracking:
            files["responses.md"] = tracking
        return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--before", type=Path, help="earlier version of the manuscript")
    mode.add_argument("--tracked", action="store_true", help="use both views of one tracked DOCX")
    parser.add_argument("--library", action="append", default=[], type=Path, help="BibTeX, RIS, JSON; repeatable")
    parser.add_argument("--tail", "--tails", choices=("auto", "two-sided", "less", "greater"), default="auto")
    parser.add_argument("--group-aliases", type=Path)
    parser.add_argument("--tracker", type=Path, help="version 2.0 reviewer response tracker for these versions")
    parser.add_argument("--study", type=Path, help="bundle from the study command (DOCX revisions only); rerun the comparison")
    parser.add_argument("--source", type=Path, help="optionally check the source Excel/CSV fingerprint and re-import the selected data for --study")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for reports")
    args = parser.parse_args()
    try:
        if args.output_dir.exists():
            raise ValueError("choose a new output directory")
        aliases = json.loads(args.group_aliases.read_text(encoding="utf-8-sig")) if args.group_aliases else None
        files = build(args.input, before=args.before, tracked=args.tracked, libraries=args.library,
                      tails=args.tail, aliases=aliases, study=args.study, source_table=args.source, tracker=args.tracker)
        args.output_dir.mkdir(parents=True)
        for name, value in files.items():
            (args.output_dir / name).write_text(value, encoding="utf-8")
        print(args.output_dir / "index.md")
    except (ValueError, OSError, ImportError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
