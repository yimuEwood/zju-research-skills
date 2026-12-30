#!/usr/bin/env python3
"""Locate potential factual drift in a revision of a plain-text or Markdown manuscript."""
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
    r"(?<![A-Za-z0-9_])(?P<op>[<>≤≥]=?|=|±|≈|~)?\s*(?P<num>[+\-−]?(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+\-−]?\d+)?)"
    r"\s*(?P<unit>percentage\s+points?|个百分点|百分比|百分点|[%‰]|°\s*[CF]?|"
    r"(?:(?:μ|µ|m|c|k|n|p)?(?:m|s|g|L|V|A|Pa|mol|M|Hz|J|W)|hr|h|days?|min|hours?|minutes?|seconds?)"
    r"(?:\^?[23²³])?(?:/(?:[munμµ]?L|[cm]?m[23²³]?|s|kg))?(?![A-Za-z])|小时|分钟|秒|天|片|次|个|组|批)?")
SIGNS = {
    "increase": r"\b(?:higher|greater|increas\w*|rose|rises?|improved|longer)\b|升高|增加|增大|提高|上升|高于|更高|变大",
    "decrease": r"\b(?:lower|smaller|reduc\w+|decreas\w*|fell|shorter|declin\w+)\b|下降|降低|减少|低于|更低|变小|减小",
    "uncertainty": r"\b(?:may|might|possibly|suggest\w*|could|exploratory|preliminary)\b|可能|提示|推测|初步|探索性",
    "null": r"\b(?:no|not|neither|without|cannot|insufficient)\b|没有|不能|未见|未能|未发现|未观察|不支持|尚无|不显著|无显著",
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


def _keys(line):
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
            "signals": [k for k, regex in SIGNS.items() if re.search(regex, clean, re.I)]}


def _region(lines, start, end):
    return {"line_start": start+1 if end > start else None, "line_end": end if end > start else None,
            "insert_after_line": start if end == start else None, "text": "\n".join(lines[start:end])}


def compare(before, after):
    if not before.strip() or not after.strip():
        raise ValueError("supply both source and revised text")
    a, b = before.splitlines(), after.splitlines()
    # Anchor on unchanged lines. Within an edited block compare both content and order.
    changes = []
    for tag, i, j, m, n in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        left, right = _region(a, i, j), _region(b, m, n)
        old, new = _keys(left["text"]), _keys(right["text"])
        risks = []
        for key in ("quantities", "citations", "signals"):
            x, y = old[key], new[key]
            if x == y:
                continue
            removed, added = Counter(x)-Counter(y), Counter(y)-Counter(x)
            risks.append({"kind": key if removed or added else key + "_order",
                          "removed": list(removed.elements()), "added": list(added.elements()),
                          "before": x, "after": y})
        if old["quantities"] and new["quantities"]:
            # Same numbers can be attached to other groups. Do not clear a revision on counts alone.
            if len(old["quantities"]) > 1 and old["quantities"] == new["quantities"]:
                risks.append({"kind": "check_group_binding", "values": old["quantities"]})
        changes.append({"change_id": f"D{len(changes)+1:03d}", "kind": tag,
                        "before": left, "after": right, "review": risks})
    return {"schema_version": "1.0", "changed_blocks": len(changes), "changes": changes,
            "flagged_blocks": sum(bool(row["review"]) for row in changes),
            "source_sha256": hashlib.sha256(before.encode()).hexdigest(),
            "revision_sha256": hashlib.sha256(after.encode()).hexdigest(),
            "scope": "Line-based editorial triage. No proof of semantic equivalence or citation support."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() in {args.before.resolve(), args.after.resolve()}:
        parser.error("use a separate output path")
    try:
        a, b = [p.read_bytes().decode("utf-8-sig") for p in (args.before, args.after)]
        result = compare(a, b)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(json.dumps({k: result[k] for k in ("changed_blocks", "flagged_blocks")}))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
