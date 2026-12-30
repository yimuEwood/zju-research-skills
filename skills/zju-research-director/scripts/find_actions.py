#!/usr/bin/env python3
"""Find local research actions by Chinese or English keywords and check their input contracts."""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import unicodedata
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
REFS = Path(__file__).resolve().parents[1] / "references"


def catalog():
    actions = json.loads((REFS / "local-actions.json").read_text(encoding="utf-8"))["actions"]
    skills = json.loads((REFS / "capability-registry.yaml").read_text(encoding="utf-8"))["skills"]
    keys = set()
    for action in actions:
        name, filename = action["skill"], action["script"]
        if (not re.fullmatch(r"zju-[a-z0-9-]+", name) or not re.fullmatch(r"[a-z0-9_]+\.py", filename)
                or action["key"] in keys):
            raise ValueError("invalid entry or duplicate key in local-actions.json")
        keys.add(action["key"])
        path = (ROOT / name / "scripts" / filename).resolve()
        record = skills.get(name, {})
        if name != "zju-research-director" and action["output"] not in record.get("produces", []):
            raise ValueError(f"unregistered output: {action['output']}")
        action["path"] = str(path)
        action["available"] = path.is_relative_to(ROOT) and path.is_file()
        action["example_network"] = "--live" in action["example"].split()
        action["example_live_opt_in"] = action["example_network"] and action["key"] != "pubchem"
        action["required_input_groups"] = record.get("fast_required_input_groups_by_output", {}).get(action["output"], [])
        action["human_gates"] = record.get("required_human_gates", [])
    return actions


def _fold(query):
    text = unicodedata.normalize("NFKC", query).casefold()
    return re.sub(r"(?<=[\u3400-\u9fff])\s+|\s+(?=[\u3400-\u9fff])", "", text)


_term = lru_cache(maxsize=4096)(_fold)


@lru_cache(maxsize=4096)
def _pattern(word):
    left = r"(?<![a-z0-9])" if word[0].isascii() and word[0].isalnum() else ""
    right = r"(?![a-z0-9])" if word[-1].isascii() and word[-1].isalnum() else ""
    return re.compile(left + re.escape(word) + right)


def _find(text, word):
    if not word or word not in text:
        return []
    return [m.span() for m in _pattern(word).finditer(text)]


def _edges(matches):
    # The first and last occurrences suffice to test for a non-overlapping pair.
    return (matches[0], matches[-1]) if len(matches) > 1 else matches


def _rank(q, item, counts):
    """Prefer distinct object + action clues. Common file types are weak evidence alone."""
    identities = {_term(item[f]) for f in ("key", "label", "output", "script", "skill") if f in item}
    if q and q in identities:
        return 10000, [q]
    if not q:
        return 0, []
    words = {_term(t) for t in item["tags"].split()} | identities
    matches = []
    for word in sorted(words,key=lambda s:(-len(s),s)):
        for a,b in _find(q,word):
            if not any(a<y and b>x for x,y,_ in matches):
                matches.append((a,b,word))
                break
    score = sum(min(8,len(word)) / (1+.35*max(0,counts[word]-1)) for _,_,word in matches)
    why = [w for _,_,w in matches]
    # Require separate text spans: the one word "编号" is not its own verb.
    groups = item.get("intent",[])
    if len(groups)==2:
        sides = [[(a,b,t) for t in group for a,b in _edges(_find(q, _term(t)))] for group in groups]
        pairs = [(len(x)+len(y), x,y) for a,b,x in sides[0] for c,d,y in sides[1] if b<=c or d<=a]
        if pairs:
            length, obj, action = max(pairs)
            # One-character fragments like 写 in 大小写 carry little intent on their own.
            base = 2 if min(len(obj), len(action)) == 1 else 8
            score += base + .8 * min(length, 9)
            why.extend([obj,action])
    if not score and not q.isascii() and len(q) > 1 and any(q in w for w in words):
        score = .25
        why.append(q)
    return min(score, 9000),list(dict.fromkeys(why))


def _counts(items):
    return Counter(word for item in items for word in {_term(t) for t in item["tags"].split()})


def _specialists(q, rows):
    items = json.loads((REFS / "specialist-index.json").read_text(encoding="utf-8"))["specialists"]
    counts = _counts(items)
    best = {}
    for score, entry in rows:
        best.setdefault(entry["skill"], (score, entry["matched_terms"]))
    exact = bool(rows and rows[0][0] == 10000)
    ranked = []
    for item in items:
        name = item["skill"]
        if not re.fullmatch(r"zju-[a-z0-9-]+", name):
            raise ValueError("invalid skill name in specialist-index.json")
        score, why = _rank(q, item, counts)
        hint, clues = best.get(name, (0, []))
        if exact and not hint:
            continue
        if not why:
            why = clues
        # A script may help with a subtask. It is weaker evidence than matching the task itself.
        score += .35 * hint
        if q and not score:
            continue
        path = (ROOT / name / "SKILL.md").resolve()
        ranked.append((score, {"skill": name, "label": item["label"], "matched_terms": why,
                               "available": path.is_relative_to(ROOT) and path.is_file()}))
    ranked.sort(key=lambda pair: -pair[0])
    return [item for _, item in ranked]


def fits_script(q, row):
    """Distinguish the task someone asked about from the narrower scope of an executor."""
    if not q or q in {_term(row[k]) for k in ("key", "skill", "output", "label", "script")}:
        return True
    if row["key"] == "access":
        # A campus database login question is not a request to resolve article metadata.
        return bool(re.search(r"题录|元数据|论文|文献|文章|全文|版本|副本|doi|oa\b|metadata|article",q))
    if row["key"] == "review":
        # Written comments can be prioritized. Assessing a manuscript needs the reviewer itself.
        return bool(re.search(r"意见|评语|评阅报告|审稿报告|评审报告|请求|优先|整理|归类|排序|汇总|reports?|triage|comments?",q))
    if row["key"] == "open-text" and re.search(r"途径|入口|路径|导航|哪里|校内|校外|登录",q):
        return bool(re.search(r"拉取|取回|下载|保存|抓取|导入|fetch|download",q))
    return True


def find(query, available_inputs=None):
    """A ranked hint, never permission to execute or to invent missing data."""
    q = _fold(query.strip()).removeprefix("$")
    rows = []
    actions = catalog()
    counts = _counts(actions)
    for item in actions:
        score, matches = _rank(q,item,counts)
        if q and not score:
            continue
        item.pop("intent",None)
        item["matched_terms"] = matches
        if available_inputs is not None:
            item["missing_input_groups"] = [g for g in item["required_input_groups"]
                                            if not set(g).intersection(available_inputs)]
            if q and item["required_input_groups"] and not item["missing_input_groups"] and score<10000:
                score += 2
        rows.append((score, item))
    rows.sort(key=lambda pair: -pair[0])
    if rows and rows[0][0] == 10000:
        rows = [r for r in rows if r[0] == 10000]
    skills = _specialists(q, rows)
    for score, row in rows:
        row["suggested"] = fits_script(q,row) and (not q or score >= 8 or
                            bool(skills and row["skill"] == skills[0]["skill"] and score >= 1))
    return {"query": query, "skills": skills, "actions": [x for _, x in rows],
            "execution_claim": "not_executed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--have", action="append", help="available input type; repeat for multiple types")
    args = parser.parse_args()
    print(json.dumps(find(args.query, args.have), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
