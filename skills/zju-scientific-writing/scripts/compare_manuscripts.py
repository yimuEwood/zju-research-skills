#!/usr/bin/env python3
"""Compare UTF-8 manuscripts, DOCX versions, or revisions within one tracked DOCX."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path


CITATION = re.compile(
    r"\[(?:\s*\d+(?:\s*[-–,，;；]\s*\d+)*\s*|(?:@|REF[-_]|RES[-_])[^\]\n]+)\]"
    r"|(?:10\.\d{4,9}/[-._;()/:A-Z0-9]+(?<![.;,]))"
    r"|(?:PMID\s*:?\s*\d{5,10})|\([A-Z][a-zA-Z-]+(?: et al\.)?,? (?:19|20)\d\d[a-z]?\)", re.I)
NUMBER = re.compile(
    r"(?:(?P<op>[<>≤≥]=?|=|±|≈|~)|(?<![A-Za-z0-9_]))\s*(?P<num>[+\-−]?(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+\-−]?\d+)?)"
    r"\s*(?P<unit>percentage\s+points?|个百分点|百分比|百分点|[%‰]|°\s*[CF]?|"
    r"(?:dB(?:m)?|rpm|eV|ppm|ppb|(?:μ|µ|m|c|k|n|p|G|M)?(?:m|s|g|L|V|A|Pa|mol|M|Hz|J|W|Ω)|hr|h|days?|min|hours?|minutes?|seconds?)"
    r"(?:\^?[23²³])?(?:/(?:[munμµ]?L|[cm]?m[23²³]?|s|kg))?(?![A-Za-z])|小时|分钟|秒|天|片|次|个|组|批)?")
SIGNS = {
    "increase": r"\b(?:higher|greater|increas\w*|rose|rises?|improved|longer)\b|升高|增加|增大|提高|上升|高于|更高|变大",
    "decrease": r"\b(?:lower|smaller|reduc\w+|decreas\w*|fell|shorter|declin\w+)\b|下降|降低|减少|低于|更低|变小|减小",
    "uncertainty": r"\b(?:may|might|possibly|suggest\w*|could|exploratory|preliminary)\b|可能|提示|推测|初步|探索性",
    "null": r"\b(?:no|not|neither|without|cannot|insufficient)\b|没有|不能|未见|未能|未发现|未观察|不支持|尚无|不显著|无显著|(?:不|未)(?=高于|低于|增加|提高|下降|升高|减少|降低|达到|超过|改变|改善)",
    "significance": r"\b(?:statistically\s+)?significant(?:ly)?\b|显著",
    "causal": r"\b(?:cause[sd]?|led to|causal|resulted in|prevented|due to)\b|导致|引起|造成|因果|归因于",
    "association": r"\b(?:associated|correlat\w+|association|linked to)\b|关联|相关",
    "equivalence": r"\b(?:equivalent|equivalence|identical|non[- ]?inferior)\b|等效|非劣|完全相同",
    "parallel": r"\b(?:separate|independent batches|respectively|in parallel)\b|分别|各取|平行",
    "sequence": r"\b(?:then|subsequent(?:ly)?|followed by|sequentially)\b|继而|依次|先后|然后|随后|再进行",
}
ALIASES = {"percentagepoint": "pp", "percentagepoints": "pp", "个百分点": "pp", "百分点": "pp",
           "hours": "h", "hour": "h", "hr": "h", "小时": "h", "minutes": "min", "minute": "min",
           "分钟": "min", "秒": "s", "seconds": "s", "second": "s", "days": "day", "天": "day"}
OPS = {"≤": "<=", "≥": ">=", "−": "-"}


# Conservative, explicit labels only. A binding is an editing cue, not an
# inference about experimental design. User aliases can map translations.
GROUP = re.compile(
    r"(?<!\w)(?:controls?|placebo|treated|treatment|experimental|intervention|(?:reference|standard|pilot)(?!\s+(?:error|deviation|range|list|study|test|curve)))(?:\s+groups?)?\b"
    r"|\b(?:group|arm)\s+[A-Z0-9]\b|(?:对照|实验|试验|处理|空白|标准|试制|干预|参照|安慰剂|基线|[A-Za-z0-9])组"
    r"|(?<![a-zA-Z0-9])(?-i:[A-Z])(?=\s*[:：])", re.I)
MODIFIERS = {
    "approximate": r"约|大约|近似|approximately|\babout\b|roughly",
    "adjusted": r"(?<!未)(?<!未经)(?:校正后|调整后|经校正)|\badjusted\b",
    "unadjusted": r"未经?校正|未经?调整|\bunadjusted\b",
    "exploratory": r"探索性|事后分析|\bexploratory\b|\bpost hoc\b",
    "prespecified": r"预先指定|预设|预注册|\bpre-?specified\b|\bpreregistered\b",
    "error_sd": r"标准差|\bSD\b|standard deviation",
    "error_se": r"标准误|\bSE(?:M)?\b|standard error",
    "median": r"中位数|\bmedians?\b",
    "mean": r"均值|平均|\bmeans?\b",
    "technical": r"技术重复|\btechnical replicates?\b",
    "independent": r"独立样本|独立重复|独立样片|\bindependent (?:samples?|replicates?)\b",
}


def signal_order(text):
    events = []
    for kind, rx in {**SIGNS,**MODIFIERS}.items():
        events.extend((m.start(), kind) for m in re.finditer(rx, text, re.I))
    return [name for _, name in sorted(events)]


def group_labels(text, aliases):
    spans = []
    for name, canonical in aliases.items():
        start = r"(?<![a-zA-Z0-9])" if re.match(r"[A-Za-z0-9]", name[0]) else ""
        end = r"(?![a-zA-Z0-9])" if re.match(r"[A-Za-z0-9]", name[-1]) else ""
        spans.extend((m.start(),m.end(),canonical) for m in re.finditer(start+re.escape(name)+end,text,re.I))
    def standard(label):
        base = re.sub(r"\s+groups?$","",label.casefold())
        return "control" if base == "controls" else base
    # Prefer aliases, then longer labels, and never count one span twice.
    found = []
    for group in (spans,[(m.start(),m.end(),standard(m.group())) for m in GROUP.finditer(text)]):
        for a,b,name in sorted(group, key=lambda v: (v[0]-v[1],v[0])):
            if not any(a < y and b > x for x,y,_ in found):
                found.append((a,b,name))
    return [name for _,_,name in sorted(found)]


def alias_map(data):
    if not isinstance(data, dict):
        raise ValueError("group aliases must be a JSON object mapping literal names to stable labels")
    seen = {}
    for name, label in data.items():
        if not isinstance(name,str) or not isinstance(label,str) or not name.strip() or not label.strip():
            raise ValueError("group aliases must be nonempty strings")
        key = unicodedata.normalize("NFKC", name).strip().casefold()
        if key in seen and seen[key] != label.strip():
            raise ValueError("conflicting group aliases")
        seen[key] = label.strip()
    return seen


def _keys(line, aliases=None):
    normalized = unicodedata.normalize("NFKC", line).replace("−", "-")
    citations = list(CITATION.finditer(normalized))
    clean = CITATION.sub(lambda m: " " * len(m.group()), normalized)
    # Preserve decimal places. Normalizing 1.0 to 1 could hide a change in precision.
    numbers = []
    for match in NUMBER.finditer(clean):
        op, num, unit = match.groups()
        unit = re.sub(r"\s+", "", unit or "")
        op = OPS.get(op, op or "")
        if op == "=":
            op = ""
        numbers.append(op + num + ALIASES.get(unit, unit))
    return {"quantities": numbers, "citations": [re.sub(r"\s+", "", m.group()) for m in citations],
            "signals": signal_order(clean), "groups": group_labels(clean, aliases or {})}


def _region(lines, start, end):
    return {"line_start": start+1 if end > start else None, "line_end": end if end > start else None,
            "insert_after_line": start if end == start else None, "text": "\n".join(lines[start:end])}


def compare(before, after, aliases=None):
    aliases = alias_map(aliases if aliases is not None else {})
    if not before.strip() or not after.strip():
        raise ValueError("supply both source and revised text")
    a, b = before.splitlines(), after.splitlines()
    # Anchor on unchanged lines. Within an edited block compare both content and order.
    changes = []
    for tag, i, j, m, n in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        left, right = _region(a, i, j), _region(b, m, n)
        old, new = _keys(left["text"], aliases), _keys(right["text"], aliases)
        risks = []
        for key in ("quantities", "citations", "signals", "groups"):
            x, y = old[key], new[key]
            if x == y:
                continue
            removed, added = Counter(x)-Counter(y), Counter(y)-Counter(x)
            risks.append({"kind": key if removed or added else key + "_order",
                          "removed": list(removed.elements()), "added": list(added.elements()),
                          "before": x, "after": y})
        if old["quantities"] and new["quantities"]:
            # Same numbers can be attached to other groups. Do not clear a revision on counts alone.
            if (len(old["quantities"]) > 1 or old["groups"] != new["groups"]) and old["quantities"] == new["quantities"]:
                risks.append({"kind": "check_group_binding", "values": old["quantities"]})
        changes.append({"change_id": f"D{len(changes)+1:03d}", "kind": tag,
                        "before": left, "after": right, "review": risks})
    return {"schema_version": "1.0", "changed_blocks": len(changes), "changes": changes,
            "flagged_blocks": sum(bool(row["review"]) for row in changes),
            "source_sha256": hashlib.sha256(before.encode()).hexdigest(),
            "revision_sha256": hashlib.sha256(after.encode()).hexdigest(),
            "scope": "Line-based editorial triage. No proof of semantic equivalence or citation support."}


def review_notes(report):
    labels = {"quantities":"数值或单位", "signals":"语气、方向或统计口径", "citations":"引文",
              "groups":"组名", "check_group_binding":"核对每个数字对应的组别"}
    translations = {
        "increase":"升高", "decrease":"降低", "significance":"显著", "null":"否定或不足",
        "uncertainty":"可能性", "equivalence":"等效", "association":"关联", "causal":"因果",
        "sequence":"先后顺序", "parallel":"平行或分别", "approximate":"近似",
        "adjusted":"已调整", "unadjusted":"未调整", "exploratory":"探索性", "prespecified":"预设",
        "error_sd":"标准差", "error_se":"标准误", "median":"中位数", "mean":"均值",
        "technical":"技术重复", "independent":"独立样本",
    }
    def render(values, order=False):
        items = [translations.get(value,value) for value in values] if name.startswith("signals") else values
        if order:
            return "、".join(items)
        return "、".join(f"{v}（{n} 次）" if n > 1 else v for v,n in Counter(items).items()) or "无"
    lines = ["# 两版稿件中的事实差异", "",
             f"共 {report['changed_blocks']} 处改动，其中 {report['flagged_blocks']} 处需要优先核对。",
             "以下是用词、数值和顺序的检查线索。未标出的改写也可能改变语义。"]
    for name, info in report.get("inputs", {}).items():
        if info["format"] == "docx":
            version = "旧稿" if name == "before" else "新稿"
            lines.extend(["", f"{version}按 Word 正文段落和表格定位，未按版面页码定位。"])
            if info["warnings"]:
                lines += [""]+["- " + item for item in info["warnings"]]
    for row in sorted(report["changes"], key=lambda r:not r["review"]):
        lines += ["", f"## {row['change_id']} " + ("建议复核" if row["review"] else "其他改动"), ""]
        for risk in row["review"]:
            name = risk["kind"]
            label = labels[name.removesuffix("_order")]
            if name == "check_group_binding":
                lines.append(f"- {label}：{render(risk['values'])}")
            elif name.endswith("_order"):
                lines.append(f"- {label}的顺序变化：{render(risk['before'],True)} → {render(risk['after'],True)}")
            else:
                lines.append(f"- {label}：删去 {render(risk['removed'])}；加入 {render(risk['added'])}")
        for version, name in (("旧稿","before"),("新稿","after")):
            part = row[name]
            if part["text"]:
                anchor = "、".join(part.get("locations", [])) or f"第 {part['line_start']} 行起"
                lines.extend(["", version+"："+anchor,"","> "+part["text"].replace("\n","\n> ")])
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--tracked", type=Path, help="compare original and final text of one tracked DOCX")
    parser.add_argument("--group-aliases", type=Path, help="JSON: literal group name to stable label")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.tracked:
        if args.before or args.after or args.tracked.suffix.lower() != ".docx":
            parser.error("use --tracked FILE.docx alone or supply both --before and --after")
        args.before = args.after = args.tracked
    elif not args.before or not args.after:
        parser.error("supply both --before and --after or --tracked FILE.docx")
    if args.output.resolve() in {p.resolve() for p in (args.before,args.after,args.group_aliases) if p}:
        parser.error("use a separate output path")
    try:
        from manuscript_source import read_manuscript, add_locations
        a, a_locations, old = read_manuscript(args.before, "original" if args.tracked else "final")
        b, b_locations, new = read_manuscript(args.after)
        if args.tracked and not old["tracked_elements"]:
            raise ValueError("no tracked text elements found; supply a separate earlier version")
        aliases = json.loads(args.group_aliases.read_text(encoding="utf-8-sig")) if args.group_aliases else {}
        result = compare(a, b, aliases)
        add_locations(result, a_locations, b_locations)
        result["inputs"] = {"before":old, "after":new}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        body = review_notes(result) if args.output.suffix.lower() == ".md" else json.dumps(result, ensure_ascii=False, indent=2)+"\n"
        args.output.write_text(body, encoding="utf-8")
        print(json.dumps({k: result[k] for k in ("changed_blocks", "flagged_blocks")}))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
