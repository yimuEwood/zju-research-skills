#!/usr/bin/env python3
"""Map visible numbered citations or explicit cite keys to a bibliography and optional local library."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata


HEADING = re.compile(r"^\s*(?:#{1,6}\s*)?(?:\d+(?:\.\d+)*[.)]?\s*)?(?:references|bibliography|literature cited|参考文献|引用文献|参考资料)\s*[:：]?\s*$",re.I)
END = re.compile(r"^\s*(?:#{1,6}\s*)?(?:appendi[xc].*|supplementary (?:material|information).*|acknowledg(?:e)?ments?|figure legends|附录.*|致谢|补充材料.*|图注)\s*$",re.I)
LABEL = re.compile(r"^\s*(?:\[\s*(\d{1,5})\s*\]|\((\d{1,5})\)|(\d{1,5})[.)、](?!\d))\s*(.*)$")
MARKER = re.compile(r"\[([0-9,;、\s–—−-]+)\](?!\()")
DOI = re.compile(r"(?<!\d)10\.\d{4,9}/[-A-Z0-9._;()/+:]+", re.I)
PMID = re.compile(r"(?:\bPMID\s*[:：]?\s*|pubmed\.ncbi\.nlm\.nih\.gov/)(\d{1,12})\b",re.I)
YEAR = re.compile(r"(?<!\d)(?:18|19|20)\d{2}(?!\d)")
TEX = re.compile(r"\\(?:[cC]ite(?:p|t|alp|alt|author|year|yearpar)?|(?:auto|paren|text|foot|super|smart)cite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^{}]+)\}")
PANDOC = re.compile(r"\[([^\[\]\n]*?@[^\[\]\n]+)\](?!\()")
KEY = re.compile(r"(?<![\w.])@([\w:.+-]+)")
MAX_EXPANSION = 200


@contextmanager
def readers():
    original = sys.path[:]
    try:
        root = Path(__file__).resolve().parents[2]
        sys.path[:0] = [str(root/("zju-"+s)/"scripts") for s in ("scientific-writing","literature-search")]
        from manuscript_source import read_manuscript
        import normalize_records
        yield read_manuscript, normalize_records
    finally:
        sys.path[:] = original


def plain(text):
    return unicodedata.normalize("NFKC",text).translate(str.maketrans("【】","[]"))


def expand(value):
    ids = []
    for item in re.split(r"[,;、]",value):
        match = re.fullmatch(r"\s*(\d{1,5})\s*(?:[–—−-]\s*(\d{1,5})\s*)?",item)
        if not match:
            raise ValueError("invalid_number_group")
        a, b = int(match[1]), int(match[2] or match[1])
        if a <= 0 or b < a or b-a+len(ids) >= MAX_EXPANSION:
            raise ValueError("range_out_of_bounds")
        ids.extend(range(a,b+1))
    return ids


def load_library(paths, normalizer):
    rows = []
    for position,path in enumerate(paths,1):
        for i,raw in enumerate(normalizer.read_records(path),1):
            if not isinstance(raw,dict):
                raise ValueError(f"invalid library record in {path.name} at {i}")
            record = normalizer.canonicalize(raw)
            rows.append({"location":f"{position}:{path.name}#{i}","record_id":raw.get("record_id"),
                         "doi":record.get("doi"),"pmid":record.get("pmid"),
                         "keys":record.get("citation_keys",[]),"title":record["title"],"year":record["year"],
                         "has_conflict":raw.get("verification_status")=="source_conflict" or
                         any(str(w).startswith("identifier_conflict:") for w in raw.get("warnings",[]))})
    if paths and not rows:
        raise ValueError("no records in supplied library")
    return rows


def visible_lines(text, locations, suffix):
    fence = ""
    for line,where in zip(text.splitlines(),locations,strict=True):
        if suffix in (".md",".markdown"):
            mark = re.match(r"^\s*(" + chr(96) + r"{3,}|~{3,})",line)
            if mark:
                if not fence:
                    fence=mark[1][0]
                elif mark[1][0] == fence:
                    fence=""
                continue
            if fence:
                continue
            line = re.sub(chr(96)+r"[^"+chr(96)+r"]*"+chr(96)," ",line)
        if suffix in (".tex",".latex"):
            line = re.split(r"(?<!\\)%",line,maxsplit=1)[0]
        yield where,plain(line)


def split_sections(lines, issues, labels):
    headings = [i for i,(_,line) in enumerate(lines) if HEADING.fullmatch(line)]
    if not headings:
        return lines,[],False
    if len(headings)>1:
        issues.append({"code":"multiple_bibliographies","location":lines[headings[0]][0],"detail":str(len(headings))})
    start = headings[-1]
    end = next((i for i in range(start+1,len(lines)) if END.fullmatch(lines[i][1])),len(lines))
    before, references = lines[:start]+lines[end:], []
    for where,line in lines[start+1:end]:
        match = LABEL.fullmatch(line)
        inferred = labels.get(where)
        if inferred and inferred["status"]=="decimal_inferred" and not match:
            references.append({"number":inferred["number"],"location":where,"text":line,
                               "end":where,"number_source":"word_list"})
        elif match:
            n = int(next(v for v in match.groups()[:3] if v))
            references.append({"number":n,"location":where,"text":match[4],"end":where,"number_source":"text"})
            if inferred:
                issues.append({"code":"mixed_labels","location":where,"detail":line[:50]})
        elif inferred:
            issues.append({"code":"unsupported_numbering","location":where,"detail":line[:50]})
        elif line.strip() and references:
            references[-1]["text"] += " "+line.strip()
            references[-1]["end"] = where
        elif line.strip():
            issues.append({"code":"unparsed_reference","location":where,"detail":line[:100]})
    return before,references,True


def occurrences(body, mode, issues):
    entries = []
    for where,line in body:
        def add(match,style,labels):
            if not labels:
                return
            entries.append({"location":where,"style":style,"marker":match[0],"labels":labels,
                            "context":line[max(0,match.start()-55):match.end()+45]})
            if len(labels)!=len(set(labels)):
                issues.append({"code":"repeated_in_cluster","location":where,"detail":match[0]})
        spans = []
        for match in TEX.finditer(line):
            spans.append(match.span())
            if mode != "numbers":
                add(match,"key",[label.strip() for label in match[1].split(",") if label.strip()])
        for match in PANDOC.finditer(line):
            spans.append(match.span())
            if mode != "numbers":
                add(match,"key",[m[1].rstrip(".:") for m in KEY.finditer(match[1])])
        if mode=="keys":
            continue
        for match in MARKER.finditer(line):
            if not re.search(r"\d",match[1]) or any(a<=match.start()<b for a,b in spans):
                continue
            context = line[:match.start()].rstrip()
            if (re.search(r"(?:\b(?:ci|interval|range|equations?|eq\.?|table|fig\.?)|区间|范围|下标|公式|方程)\s*[:=]?$",context,re.I)
                    or re.search(r"(?:\barray|\bmatrix|\bindex|数组|矩阵)$",line[:match.start()],re.I)
                    or context.endswith("=")
                    or re.fullmatch(r"\s*(?:19|20)\d{2}\s*",match[1])):
                issues.append({"code":"ambiguous_bracket","location":where,"detail":match[0]})
                continue
            try:
                add(match,"number",expand(match[1]))
            except ValueError as error:
                issues.append({"code":str(error),"location":where,"detail":match[0][:100]})
    return entries


def index_records(records):
    entries = defaultdict(list)
    for record in records:
        for key in record["keys"]:
            entries[("key",key)].append(record)
        for field in ("doi","pmid"):
            if record.get(field):
                entries[(field,record[field])].append(record)
    return entries


def numbered(references, numbers, index, has_library, issues, normalizer):
    ids, seen = defaultdict(list),{}
    for ref in references:
        where,n,text = ref["location"],ref["number"],ref["text"]
        ids[n].append(where)
        ref["cited_at"] = numbers.get(n,[])
        def flag(code,detail):
            issues.append({"code":code,"location":where,"detail":f"[{n}] {detail}"})
        if n<1 or not text.strip():
            flag("empty_or_invalid_entry",text)
        if n not in numbers:
            flag("not_cited","")
        if len(ids[n])>1:
            flag("duplicate_number",ids[n][0])
        dois = [normalizer.normalize_doi(m[0]) for m in DOI.finditer(text)]
        pmids = [m[1] for m in PMID.finditer(text)]
        stable = list(dict.fromkeys([("doi",d) for d in dois]+[("pmid",p) for p in pmids]))
        ref.update(identifiers=[f"{k}:{v}" for k,v in stable],library_matches=[])
        for token in stable:
            if token in seen:
                flag("duplicate_identifier",f"{token[0]}:{token[1]} {seen[token]}")
            else:
                seen[token] = where
        if not has_library:
            continue
        if not stable:
            flag("no_identifier","")
            continue
        hits = []
        for key,value in stable:
            rows = index.get((key,value),[])
            if not rows:
                flag("not_in_library",key+":"+value)
            hits.extend(rows)
        matched = {row["location"]:row for row in hits}
        ref["library_matches"] = list(matched)
        if not matched:
            continue
        if (len(matched)>1 or any(r["has_conflict"] for r in matched.values())
                or any(len({v for k,v in stable if k==key})>1 for key in ("pmid","doi"))):
            flag("ambiguous_identity",", ".join(matched))
            continue
        record = next(iter(matched.values()))
        if any(record.get(k) and record[k]!=v for k,v in stable):
            flag("conflicting_identifier",record["location"])
        without_ids = DOI.sub(" ",PMID.sub(" ",text))
        years = YEAR.findall(without_ids)
        if record["year"] and years and str(record["year"]) not in years:
            flag("year_for_review",f"{'/'.join(years)} → {record['year']}")
        norm = normalizer.normalize_title(record["title"])
        if norm and len(norm)>=8 and norm not in normalizer.normalize_title(without_ids):
            flag("title_for_review",record["title"][:180])
    return ids


MESSAGES = {
    "mixed_labels":"同时有手写编号和自动列表，请查看原稿",
    "unsupported_numbering":"多级、非十进制或定义不全的列表，需在原稿中核对",
    "multiple_bibliographies":"检测到多个文献表，仅处理最后一个。请分章检查",
    "unparsed_reference":"未识别出显式编号，核对文末格式",
    "repeated_in_cluster":"同一组中出现重复引用",
    "ambiguous_bracket":"可能是区间、下标等非引文，未计入编号",
    "invalid_number_group":"编号分隔符异常",
    "range_out_of_bounds":"倒序、编号为零或单组超过 200 条",
    "empty_or_invalid_entry":"文末条目为空或编号无效",
    "not_cited":"当前可见正文中未找到此编号",
    "duplicate_number":"编号重复，先检查前一处",
    "duplicate_identifier":"两个条目共用标识符，核对版本",
    "no_identifier":"没有识别到 DOI 或 PMID，无法与本地库精确对照",
    "not_in_library":"所给文献库中没找到该标识符",
    "ambiguous_identity":"对应多个记录或标识存在冲突，不自动合并",
    "conflicting_identifier":"同条 DOI 和 PMID 与文献库不一致",
    "year_for_review":"年份有差异，核对在线日期和卷期年份",
    "title_for_review":"没找到完整题名，核对题名、缩写和版本",
    "missing_entry":"正文提及的编号在文末不存在",
    "missing_key":"未在文献库中找到此键，键名区分大小写",
    "duplicate_key":"同一个键对应多个条目或记录有冲突",
    "no_numbered_list":"缺少显式编号的文末列表，无法核对编号",
    "no_library":"缺少带键名的本地文献库",
    "no_supported_citations":"未识别支持的正文引用格式",
    "order_for_review":"首次引用顺序与编号不同，按期刊要求判断",
}


def audit(path, libraries=(), mode="auto", *, sequential=False, material=None):
    issues = []
    with readers() as (read_doc,normalizer):
        # A composite review may already have selected one view of a tracked DOCX.
        text, locations, metadata = material if material is not None else read_doc(path)
        records = load_library(libraries,normalizer)
        index = index_records(records)
        raw = list(visible_lines(text,locations,path.suffix.lower()))
        if mode=="keys":
            start = next((i for i,(_,line) in enumerate(raw) if HEADING.fullmatch(line)),len(raw))
            body, refs = raw[:start], []
        else:
            body,refs,_ = split_sections(raw,issues,metadata.get("list_labels",{}))
            if any(ref["number_source"]=="word_list" for ref in refs):
                metadata.setdefault("warnings",[]).append("文末含按 Word 单层十进制列表推算的编号。续接、重启、修订和跨节情况请与显示结果核对。")
        markers = occurrences(body,mode,issues)
        numbers,keys = defaultdict(list),defaultdict(list)
        for occurrence in markers:
            lookup = keys if occurrence["style"]=="key" else numbers
            for key in dict.fromkeys(occurrence["labels"]):
                lookup[key].append(occurrence["location"])
        ids = numbered(refs,numbers,index,bool(libraries),issues,normalizer) if numbers else {}
    if not markers:
        issues.append({"code":"no_supported_citations","location":path.name,"detail":mode})
    if numbers and not refs:
        issues.append({"code":"no_numbered_list","location":path.name,"detail":""})
    if sequential and list(numbers) != sorted(numbers):
        issues.append({"code":"order_for_review","location":path.name,"detail":str(list(numbers))})
    for n,where in numbers.items():
        if refs and n not in ids:
            issues.append({"code":"missing_entry","location":where[0],"detail":f"[{n}]","all_locations":where})
    if keys and not libraries:
        issues.append({"code":"no_library","location":path.name,"detail":""})
    citations = []
    for key,where in keys.items():
        hits = index[("key",key)]
        if libraries and (len(hits)!=1 or hits[0]["has_conflict"]):
            issues.append({"code":"duplicate_key" if hits else "missing_key","location":where[0],
                           "detail":key,"all_locations":where})
        citations.append({"key":key, "cited_at":where,"matches":hits})
    for row in issues:
        row["message"] = MESSAGES[row["code"]]
    return {"schema_version":"1.0","input":{**metadata,"name":path.name},
            "libraries":[{"name":p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in libraries],
            "counts":{"clusters":len(markers),"distinct_numbers":len(numbers),"numbered_entries":len(refs),
                      "distinct_keys":len(keys),"library_records":len(records),"flags":len(issues)},
            "review_required":bool(issues),"flags":issues,"flag_counts":dict(Counter(r["code"] for r in issues)),
            "in_text":markers,"key_map":citations,"numbered_bibliography":refs,
            "scope":"Visible bracket numbers and explicit cite keys only. No online resolution, semantic support, hidden fields or publication status check."}


def report(data):
    counts = data["counts"]
    lines = ["# 正文与文末引用对照", "", data["input"]["name"],"",
             f"找到 {counts['clusters']} 处引用，涉及 {counts['distinct_numbers']} 个编号、"
             f"{counts['distinct_keys']} 个键。文末 {counts['numbered_entries']} 条，待看 {counts['flags']} 项。",
             "", "只检查可读取的编号、键名和本地库；没有核实网上元数据、撤稿状态或论据是否成立。"]
    lines += ["",*data["input"].get("warnings",[]),"","## 优先复查",""]
    if not data["flags"]:
        lines.append("已识别的标记中未发现对应问题。")
    for item in data["flags"]:
        lines.append(f"- {item['location']} · {item['message']}：{item['detail']}")
    lines.extend(["","## 从正文找文献","","| 引用 | 正文位置 | 文末位置或库内记录 |","|---|---|---|"])
    for item in data["key_map"]:
        where = "、".join(item["cited_at"])
        hits = "、".join(r["location"] for r in item["matches"]) or "待查"
        lines.append(f"| @{item['key']} | {where} | {hits} |")
    for item in data["numbered_bibliography"]:
        where = "、".join(item.get("cited_at",[])) or "未定位"
        extra = "、".join(item.get("library_matches",[]))
        lines.append(f"| [{item['number']}] | {where} | {item['location']} {extra} |")
    return "\n".join(lines)+"\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manuscript",type=Path)
    cli.add_argument("--library",type=Path,action="append",default=[],help="RIS, BibTeX or library JSON; repeatable")
    cli.add_argument("--style",choices=("keys","numbers","auto"),default="auto")
    cli.add_argument("--sequential",action="store_true",help="check first-use order if the journal requires this")
    cli.add_argument("--output",required=True,type=Path,help="Markdown or JSON")
    cli.add_argument("--strict",action="store_true",help="exit 1 if any item requires review")
    args = cli.parse_args()
    try:
        suffix = args.output.suffix.lower()
        if suffix not in {".md",".json"} or args.output.resolve() in {p.resolve() for p in (args.manuscript,*args.library)}:
            raise ValueError("use a separate .md or .json output")
        data = audit(args.manuscript,args.library,args.style,sequential=args.sequential)
        body = report(data) if suffix==".md" else json.dumps(data,ensure_ascii=False,indent=2)+"\n"
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(body,encoding="utf-8")
        print(json.dumps(data["counts"]))
        return int(args.strict and data["review_required"])
    except (ValueError,ImportError,OSError,KeyError,TypeError,AttributeError) as error:
        print(json.dumps({"error":str(error)},ensure_ascii=False),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
