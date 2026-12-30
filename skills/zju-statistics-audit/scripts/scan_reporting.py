#!/usr/bin/env python3
"""Screen statistical reporting and check adjacent test/P pairs against displayed precision."""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import importlib.util
import json
import math
import re
import unicodedata
from pathlib import Path


CHECKS = {
    "sample_size_definition": (r"(?<![A-Za-z])n\s*=|sample size|样本量|例数|(?:共|在|每组|包含|纳入|分析了)\s*\d+\s*(?:对|个|片|位|名|枚|只|组)", "样本量及其计数方式"),
    "effect_size": (r"effect size|odds ratio|hazard ratio|risk ratio|mean difference|cohen.?s d|效应量|优势比|风险比|均值差|平均差|比值比|(?<![A-Za-z])(?:RR|OR|HR|MD|SMD)\s*[:=]", "效应大小及单位"),
    "confidence_interval": (r"confidence interval|(?<![A-Za-z])CI(?![A-Za-z])|置信区间", "区间估计"),
    "assumption_check": (r"assumptions?|residual|normality|homoscedastic|sphericity|残差|正态性|方差齐性|球形性|模型假设", "模型假设或诊断"),
    "multiplicity": (r"multiple comparison|multiplicity|false discovery|FDR|Bonferroni|Holm|多重比较|多重检验|错误发现率", "多重比较或预先指定的主要对比"),
    "missing_data": (r"missing (?:data|values)|imputation|complete.case|缺失数据|缺失值|插补|失访", "缺失情况与处理"),
    "replicate_definition": (r"(?:biological|technical) replicate|experimental unit|生物学重复|技术重复|实验单位|独立样本|独立制样|独立制备|每条线代表一|每片测", "独立单位和重复类型"),
}

NUM = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?"
POWER = r"\s*(?:[×x·]|\\times|\\cdot)\s*10\s*(?:\^\s*(?:\{[+-]?\d+\}|[+-]?\d+)|[+-]\d+)"
VALUE = NUM + "(?:" + POWER + ")?"
P_TAG = r"(?<![a-z0-9_])p(?:[- ]?value|值)?\s*"
P = re.compile(P_TAG + rf"(?P<op><=|>=|[<=>])\s*(?P<p>{VALUE})(?![a-z0-9_^]|\.\d|\s*(?:%|[×x·]|\\times|\\cdot))", re.I)
STAT = re.compile(
    rf"(?<![a-z0-9_])(?P<stat>χ\^?2|chi[- ]?squared?|chi\^?2|卡方|[trfz])\s*"
    rf"(?:[\[(]\s*(?:df\s*=\s*)?(?P<df1>{NUM})(?:\s*,\s*(?P<df2>{NUM}|n\s*=\s*\d+))?\s*[\])])?"
    rf"\s*=\s*(?P<value>{VALUE})\s*[,;]?\s*(?:(?:adjusted|corrected|校正后|调整后)\s*)?$", re.I)
ADJUSTED = re.compile(
    r"(?<!un)adjusted|(?<!un)corrected|bonferroni|holm|tukey|dunnett|fdr|fwe|permutation|bootstrap|"
    r"(?<!未)(?<!无)校正|调整后|经调整|置换|重采样|自助法|随机化检验|蒙特卡洛|精确检验|exact test|spearman|kendall|偏相关", re.I)
ONE_SIDED = re.compile(r"one[- ]?(?:tailed|sided)|单侧|单尾|单边", re.I)
TWO_SIDED = re.compile(r"two[- ]?(?:tailed|sided)|双侧|双尾|双边", re.I)
CI = re.compile(
    rf"(?:(?P<level>{NUM})\s*%\s*)?(?:置信区间|(?<![a-z])CI(?![a-z])|confidence interval)"
    rf"\s*[:=为]?\s*[\[(]?\s*(?P<lo>{NUM})\s*(?:,|到|至|~|–|—|\bto\b)\s*(?P<hi>{NUM})(?![\d.]?\d|\s*(?:[×·]|\\times))[\])]?", re.I)
ESTIMATE = re.compile(rf"(?<![a-z])(?P<kind>odds ratio|risk ratio|hazard ratio|mean difference|风险比|优势比|"
                      rf"比值比|均值差|平均差|效应量|RR|OR|HR|MD|SMD)\s*(?:为|=|:)?\s*(?P<x>{NUM})\s*[,([]?\s*$", re.I)
COUNT = re.compile(r"(?<![a-zA-Z0-9./])(\d+)\s*/\s*(\d+)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)")


def _clean(text):
    return unicodedata.normalize("NFKC", text).translate(str.maketrans({"−":"-", "≤":"<=", "≥":">=", "﹣":"-"}))


def _number(token):
    token = re.sub(r"\s*(?:[×x·]|\\times|\\cdot)\s*10\s*\^?\s*\{?([+-]?\d+)\}?", r"e\1", token)
    if len(token) > 70:
        raise ValueError("unsupported length")
    result = Decimal(token)
    if not result.is_finite() or abs(result.as_tuple().exponent) > 300 or result.adjusted() > 300:
        raise ValueError("unsupported precision")
    return result


def _interval(x):
    step = Decimal(1).scaleb(x.as_tuple().exponent) / 2
    return x - step, x + step


def _compatible(actual, relation, shown):
    """May the unknown unrounded value satisfy the reported display?"""
    low, high = actual
    if relation == "=":
        pl, ph = map(float, _interval(shown))
        return high >= math.nextafter(pl, -math.inf) and low <= math.nextafter(ph, math.inf)
    p = float(shown)
    return {"<": low < p, "<=": low <= p, ">": high > p, ">=": high >= p}[relation]


def _range(test, val, df, tail):
    """Conservative bounds for conventional continuous reference distributions."""
    from scipy import stats
    v = float(val)
    lo, hi = map(float, _interval(val))
    if test in {"F", "chi2"}:
        # Do not vary F degrees of freedom continuously: its tails need not be monotone in both.
        if test == "F":
            sf = lambda x: stats.f.sf(x, *df)
        else:
            sf = lambda x: stats.chi2.sf(x, *df)
        center = sf(v)
        limits = [sf(hi), sf(max(0.0, lo))]
    else:
        def survival(x):
            if test == "z":
                return stats.norm.sf(x)
            if test == "r":
                if x <= -1 or x >= 1:
                    return float(x <= -1)
                x *= math.sqrt(df[0] / (1 - x*x))
            return stats.t.sf(x, df[0])
        if tail == "two-sided":
            near = 0 if lo <= 0 <= hi else min(abs(lo), abs(hi))
            far = max(abs(lo), abs(hi))
            center = 2 * survival(abs(v))
            limits = [2 * survival(far), 2 * survival(near)]
        else:
            sign = 1 if tail == "greater" else -1
            center = survival(sign * v)
            limits = sorted([survival(sign * lo), survival(sign * hi)])
    if any(not math.isfinite(x) or x < 0 or x > 1 for x in (*limits, center)) or center == 0:
        raise ValueError("numeric precision")
    return float(center), [float(z) for z in limits]


def _test_match(stat, p, context, tails="auto"):
    raw = stat["stat"].lower()
    test = raw.upper() if raw == "f" else raw if raw in {"t","r","z"} else "chi2"
    result = {"test": test, "status":"not_assessed", "reported":p.group(), "statistic":stat["value"]}

    def skip(reason, status="not_assessed"):
        return {**result, "status":status, "reason":reason}

    if ADJUSTED.search(context):
        return skip("可能是校正、重采样、精确检验或其他分析。需回看方法与原始输出。")
    if test in {"t","r","z"}:
        if tails == "auto":
            if ONE_SIDED.search(context):
                return skip("原文提到单侧检验，请按预设备择方向选择 greater 或 less。")
            tail = "two-sided"
        else:
            tail = tails
            if (tail == "two-sided" and ONE_SIDED.search(context)) or (tail != "two-sided" and TWO_SIDED.search(context)):
                return skip("指定的单/双侧口径和原文冲突。")
        result["tail_assumed"] = tails == "auto" and not TWO_SIDED.search(context)
    else:
        tail = "upper"
    result["tail"] = tail
    df_tokens = [stat["df1"]] if stat["df1"] else []
    if stat["df2"] and not (test == "chi2" and stat["df2"].casefold().startswith("n")):
        df_tokens.append(stat["df2"])
    if len(df_tokens) != {"F":2, "z":0}.get(test,1):
        return skip("无法确定所需的自由度，未复算。")
    df = [_number(token) for token in df_tokens]
    result["df"] = [float(x) for x in df]
    if any(d <= 0 for d in df):
        return skip("参考分布要求自由度大于零。", "invalid_parameters")
    if test == "r" and any(d != int(d) for d in df):
        return skip("相关检验的自由度不是整数，需确认检验定义。")
    val = _number(stat["value"])
    if (test in {"F","chi2"} and val < 0) or (test == "r" and not -1 <= val <= 1):
        return skip("统计量不在该统计量的取值范围内。", "invalid_parameters")
    if test == "r" and abs(val) == 1:
        return skip("相关系数显示为 ±1，需回查未舍入数值。")
    if any(d > 1e8 for d in df):
        return skip("超出这里支持的自由度范围。")
    try:
        center, bounds = _range(test, val, result["df"], tail)
    except ImportError:
        return skip("复算需要 SciPy；文本与数字检查仍保留。")
    except (ArithmeticError, ValueError):
        return skip("结果超出可稳定计算的精度。")
    result.update(p_recomputed=center, p_range=bounds)
    shown = _number(p["p"])
    if _compatible(bounds, p["op"], shown):
        return {**result, "status":"compatible_at_displayed_precision"}
    if any(x != int(x) for x in df):
        return skip("小数自由度可能也经过舍入，请用原始自由度复核。")
    if result.get("tail_assumed"):
        alternatives = []
        for side in ["less", "greater"]:
            try:
                _, limits = _range(test, val, result["df"], side)
            except (ArithmeticError, ValueError):
                continue
            if _compatible(limits, p["op"], shown):
                alternatives.append(side)
        if alternatives:
            return skip("单侧计算可能相符，未见方向；请核对预设假设，不事后选择方向。")
    return skip("与常规参考分布的复算区间不符。核对统计量、自由度、单双侧、校正及原始输出。",
                "review_mismatch")


def _check_intervals(text, warn):
    for ci in CI.finditer(text):
        try:
            lo = _number(ci["lo"])
            hi = _number(ci["hi"])
            if ci["level"] and not 0 < _number(ci["level"]) < 100:
                warn("ci_level", ci.group(), "置信水平通常应在 0% 和 100% 之间，请核对。")
            if lo > hi:
                warn("ci_order", ci.group(), "区间下限高于上限。核对负号、列顺序和原输出。")
                continue
            estimate = ESTIMATE.search(text[:ci.start()])
            if not estimate:
                continue
            x = _number(estimate["x"])
            pair = text[estimate.start():ci.end()]
            if estimate["kind"].casefold() in {"or","rr","hr","odds ratio","risk ratio","hazard ratio","优势比","比值比","风险比"}:
                if min(lo, hi, x) < 0:
                    warn("negative_ratio", pair, "非对数比值不应为负。核对是否误标了对数尺度。")
            if x < lo or x > hi:
                warn("estimate_outside_interval", pair,
                     "点估计不在相邻区间内。核对是否同一指标、尺度和分析方法；部分区间构造允许这种情况。")
        except (ValueError, InvalidOperation):
            warn("unsupported_number", ci.group(), "未能按常用数字格式核对这段区间。")
    for frac in COUNT.finditer(text):
        if max(map(len, frac.groups())) > 24:
            continue
        events, total = int(frac[1]), int(frac[2])
        if total == 0 or events > total:
            warn("count_denominator", frac.group(), "若是事件数/总数，请核对分子分母。")
        else:
            low, high = _interval(_number(frac[3]))
            if not low <= Decimal(events)*100/total <= high:
                warn("count_percent", frac.group(), f"简单相除为 {100*events/total:.6g}%。核对分母、加权或分析人群。")


def _count_words(text):
    """Normalize simple count words only for comparing stated samples and n."""
    english = "zero one two three four five six seven eight nine ten eleven twelve".split()
    chinese = "零一二三四五六七八九十"
    normalized = re.sub(r"\b(?:" + "|".join(english) + r")\b",
                        lambda m:str(english.index(m.group().lower())), text, flags=re.I)
    return re.sub(r"(?<![零一二三四五六七八九十百])([零一二三四五六七八九十两])(?=个|只|位|名|片|枚)",
                  lambda m:"2" if m[1] == "两" else str(chinese.index(m[1])), normalized)


def _design_risks(text, warn):
    """High-specificity reading cues. Each requires a substantive claim, not a lone term."""
    def has(pattern):
        return bool(re.search(pattern, text, re.I))

    def flag(categories, message):
        keys = categories.split()
        warn(keys[0], text[:240], message, keys)

    units = has(r"animals?|mice|donors?|subjects?|participants?|specimens?|samples?|批次|独立样本|样品|样片|受试者|小鼠|患者")
    subsamples = has(r"cells?|images?|fields of view|spectra|readings?|wells?|技术重复|细胞|视野|光谱|液滴|读数")
    independence = has(r"(?<!not )\bindependent (?:replicates|samples|observations|units)|as independent\b|"
                       r"(?:作为|视为|当作|均为|计作)(?:独立|相互独立)|相互独立的样本")
    if units and subsamples and independence and not has(
            r"not (?:treated|counted|analy[sz]ed)|不[应能将作]|并非|不视为|混合效应|averag|means?|hierarchical|nested model|summari[sz]|汇总"):
        counts = _count_words(text)
        n = re.search(r"(?<![a-z])n\s*=\s*(\d+)", counts, re.I)
        source_n = re.search(r"(\d+)\s*(?:个|只|位|枚|片|名)?\s*(?:animals?|samples?|specimens?|mice|participants?|donors?|样品|样本|样片|批次|受试者|小鼠|患者)", counts, re.I)
        if not (n and source_n and n.group(1) == source_n.group(1)) and has(
                r"each|per (?:animal|sample)|all (?:cells|fields|readings)|每|各|所有|全部"):
            flag("pseudoreplication experimental_unit", "可能把同一单位内的读数算作独立重复。列出独立单位数、每单位读数和分析层级。")
    if has(r"repeated measur|measured (?:\w+ )?times|multiple times|重复测量|多次测量|测量.{1,3}次") and independence:
        if not has(r"averag|means?|mixed model|均值|汇总|分层|不视为|不当作|not (?:treated|analy[sz]ed)"):
            flag("repeated_measures independence", "同一对象多次观测可能相关。核对分析是否处理了对象内相关。")
    if has(r"technical (?:\w+[ -]){0,3}(?:replicat|repeat|wells?|readings?|measurements?)|技术重复") and has(r"biological replicate|生物学重复") and has(
            r"(?:counted|treated|described|classified|considered|reported) as|等于|记为|按.{0,5}计算|当作|视为|算作"):
        if not has(r"not |不|并非|rather than|never |instead of|而非|无需"):
            flag("technical_vs_biological_replicate", "重复读数不自动产生新的独立样本。核对制样和重复层级。")
    if has(r"sample size|样本量") and has(
            r"habit|custom|convenience|no (?:power|precision|rationale|justification)|惯例|凭经验|沿用经验|未说明依据|没有.{0,8}依据"):
        flag("sample_size_rationale", "没有清楚的样本量依据。核对预设精度、功效或实际约束，不能事后虚构。")
    if has(r"outcomes|endpoints|multiple (?:tests|hypotheses|comparisons)|pairwise|多个|多项|多重|逐一|两两|个终点") and has(
            r"uncorrected|unadjusted|without (?:\w+ )?(?:correct|adjust)|no (?:\w+ )?(?:correct|adjust)|"
            r"未.{0,8}(?:校正|调整)|不做校正|未经校正|不校正"):
        if not has(r"(?:also|and) (?:report|adjusted|corrected)|同时报告|另列"):
            flag("multiplicity", "检查比较族、主要对比和调整方案；若是探索性结果，明确标注。")
    if has(r"lost|dropout|missing|attrition|失访|缺失|脱落") and has(
            r"(?:not|never) (?:reported|described|disclosed|defined|specified|addressed)|unclear|未.{0,6}(?:说明|报告|交代|定义)|不详"):
        labels = "missing_data"
        if has(r"analysis (?:set|population)|population analyzed|分析集|分析人群|分析对象"):
            labels += " analysis_population"
        flag(labels, "明确哪些单位失访或缺测、哪些进入分析以及采用的处理方法。")
    if has(r"post[- ]?hoc|after (?:looking at|seeing|viewing|examining)|data[- ]driven|事后|看完数据|看到结果|数据驱动") and has(
            r"subgroup|stratif|亚组|分层") and has(r"confirmatory|pre[- ]?specified|预先指定|验证性|确证性"):
        if not has(r"exploratory|not confirmatory|not pre|探索|并非|不作为|非验证"):
            flag("post_hoc_subgroup confirmatory_label", "核对亚组选择时间和原方案。结果出来后选出的亚组需说明探索性质。")
    if has(r"cluster[- ]randomi[sz]ed|clustered|整群|集群|簇随机|按学校随机|按班级随机") and has(
            r"without (?:\w+ )?(?:adjust|account|model|correct)|ignor(?:ed|ing)|未.{0,6}(?:考虑|调整|处理)|忽略"):
        flag("clustering unit_of_analysis", "分配单位和分析单位可能不同。核对是否考虑簇内相关。")
    if has(r"paired (?:cross[- ]?over|design|sample)|cross[- ]?over design|交叉设计|配对设计|前后配对") and has(
            r"unpaired (?:t[- ]?)?test|independent[- ]samples? test|非配对检验|独立样本检验") and not has(
            r"not |rather than|未采用|不采用|没有使用|不使用|而非"):
        flag("pairing", "同一对象的成对结果不应直接当作两组独立样本。回查配对、顺序与模型。")
    if has(r"outliers?|极端值|离群|异常值") and has(r"remov|delet|exclu|剔除|排除|移除|删除") and has(
            r"no (?:clear |predefined )?(?:rule|criter|exclu)|not (?:reported|given|specified|stated)|未说明|未报告|没有标准|未披露"):
        labels = "outlier_rule"
        if has(r"count|number|how many|数量|个数|多少"):
            labels += " exclusion_count"
        flag(labels, "给出排除标准、决定时间和排除数，必要时同时报告保留这些值时的结果。")
    if ONE_SIDED.search(text) and TWO_SIDED.search(text) and not has(
            r"exploratory|sensitivity|secondary|supplement|另行|探索|补充分析|敏感性|次要分析"):
        flag("sidedness_consistency", "方法与结果可能使用不同尾数。确认是否同一检验及预设备择方向。")
    if has(r"proportional hazards|比例风险") and has(r"crossing|交叉|相交") and has(
            r"not (?:tested|assessed)|no (?:test|assessment|check)|未检验|未评估|未经验证"):
        flag("model_assumption", "曲线相交时需要核对比例风险假设及其诊断，不能仅凭图形判定。")
    if has(r"(?:primary (?:endpoint|outcome)|主要(?:结局|终点|指标))") and has(
            r"registry|register|protocol|注册|方案") and has(
            r"differs? from|discrepanc|changed|switch|不一致|不相符|更换|不同|改为"):
        if not has(r"did not (?:differ|change)|未更换|未改|没有变化"):
            flag("outcome_switching", "比对注册记录与文稿主终点，列出变更时间、理由和分析性质。")
    if has(r"abstract|summary|摘要") and has(r"figure|table|results|表\s*\d|结果|图\s*\d") and has(
            r"increas|higher|升高|增加|上升") and has(r"decreas|lower|下降|降低|减少"):
        if has(r"while|whereas|but|却|相反|同一指标|不一致") and not has(r"分别|不同指标|different outcomes"):
            flag("direction_consistency", "两处报告的方向可能相反。核对结局、组别、比较方向、时点和人群。")
    if has(r"without (?:a )?conversion|not converted|未换算|没有换算|未转换|不一致") and len(set(re.findall(
            r"(?<![a-z])(?:[μu]?mol|mmol|nmol|[μumk]?g|ng)/(?:dl|l|ml|kg)(?![a-z])", text.casefold()))) > 1:
        flag("unit_consistency", "核对显示单位和换算方式，质量浓度与物质的量浓度不能直接比较。")
    counts = [re.search(part + r"\D{0,24}(\d{1,8})(?!\d)", text, re.I) for part in [
        r"(?:enrol(?:led|lment|ment)|纳入|入组)", r"(?:exclusions?|excluded|排除|剔除)",
        r"(?:analysis denominator|analysed|analyzed|最终分析|进入分析|纳入分析)"]]
    if all(counts):
        start, removed, end = [int(match.group(1)) for match in counts]
        if start - removed != end:
            flag("denominator_consistency", f"若为同一人群，{start} − {removed} = {start-removed}，与 {end} 不同。核对分析分母。")
    if has(r"equivalen|等效|完全相同|一样有效") and has(r"proof|prov(?:e|ed|es)|confirm|证明|因此|说明|表明"):
        p = P.search(text)
        if p and p["op"] in {"=",">",">="} and not has(
                r"not (?:proof|prove)|no proof|cannot|不代表|不能|未能|无法|并非|等效界值|equivalence margin|TOST|无证据|非劣"):
            try:
                if Decimal(".05") <= _number(p["p"]) <= 1:
                    flag("nonsignificance_as_equivalence", "未检出差异本身不能确立等效。核对等效界值和相应区间。")
            except (ValueError, InvalidOperation):
                pass
    if has(r"excludes? (?:zero|0)|不含0|不跨0|不包含0") and TWO_SIDED.search(text) and not ADJUSTED.search(text):
        stated = re.search(P_TAG + r"(?:is|为|=)\s*([.]\d+|0[.]\d+)", text, re.I)
        if stated and float(stated[1]) > .05:
            flag("interval_p_consistency", "若为同一参数、同一方法、双侧检验和 95% 区间，核对零值是否在区间内。先确认这些条件。")


def _check_wording(text, warn):
    if re.search(r"误差[线棒条]|error bars?", text, re.I) and not re.search(
            r"标准差|标准误|置信区间|百分位|四分位|标准偏差|(?<![a-z])(?:s\.?d|s\.?e\.?m?|ci|iqr)(?![a-z])|"
            r"standard (?:error|deviation)|confidence interval|percentile|range|范围", text, re.I):
        warn("error_bar_definition", text[:160], "这处没有说明误差线的定义。核对图注或通用说明。",
             ["figure_error_bar"] + (["unit_of_plot"] if re.search(r"point|点", text, re.I) else []))
    if re.search(r"(?:不显著|无统计学意义|not (?:statistically )?significant|non[- ]?significant)"
                 r".{0,45}(?:因此|说明|表明|证明|confirm|prove|therefore|hence)"
                 r".{0,25}(?:等效|完全相同|没有效应|无效|equivalent|no effect|identical)", text, re.I):
        if not re.search(r"不能|无法|不代表|并不|cannot|does not|not prove", text, re.I) and not P.search(text):
            warn("nonsignificance_as_equivalence", text[:200], "未检出差异本身不能确立等效。核对等效界值和相应区间。")
    if re.search(r"(?:独立样本|独立组|unpaired|independent[- ]samples?)\s*t\s*[- ]?(?:检验|test)", text, re.I) and re.search(
            r"同一(?:批|组|受试者|样品|个体|对象)|配对设计|前后配对|重复测量|same (?:participants|subjects|samples)|paired design", text, re.I):
        if not re.search(r"不采用|不使用|未采用|而非|rather than|instead of|not use", text, re.I):
            warn("possible_pairing", text[:200], "同处提到配对或重复测量与独立检验。先确认比较是否涉及同一单位。")


def scan(content: str, *, tails="auto", locations=None) -> dict[str, object]:
    if tails not in {"auto", "two-sided", "greater", "less"}:
        raise ValueError("unsupported tail")
    lines = content.splitlines()
    if locations is not None and len(lines) != len(locations):
        raise ValueError("line/locator count mismatch")
    material = _clean(content)
    checks = {name: bool(re.search(pattern, material, re.I)) for name, (pattern, _) in CHECKS.items()}
    warnings = [{"check":name, "severity":"triage_only", "message":f"未在所给材料中找到：{CHECKS[name][1]}。",
                 "kind":"not_located"}
                for name, passed in checks.items() if not passed]
    pairs, mentions = [], []
    methods = " ".join(line for line in material.splitlines() if re.search(
        r"all (?:test|compar|p[- ]?value)|所有(?:检验|比较|分析|P值)|均采用|全部采用|均为|统一使用", line, re.I)
        and (ADJUSTED.search(line) or ONE_SIDED.search(line)))
    for index, raw in enumerate(lines):
        location = locations[index] if locations is not None else f"line[{index+1}]"
        text = _clean(raw)
        def warn(check, observed, message, concerns=None):
            warnings.append({"check":check, "severity":"triage_only", "kind":"review", "location":location,
                             "source_text":raw[:500], "source_truncated":len(raw)>500,
                             "observed":observed, "message":message, "concerns":concerns or [check]})
        _check_intervals(text, warn)
        _check_wording(text, warn)
        _design_risks(text, warn)
        if P.search(text) and re.search(r"no (?:effect size|magnitude)|未(?:报告|给出).{0,8}效应量|缺少效应量", text, re.I):
            concerns = ["effect_size"] + (["confidence_interval"] if re.search(r"interval|区间", text, re.I) else [])
            warn("effect_size", text[:200], "原文明确提到缺少估计或区间，回查相应效应和不确定性。", concerns)
        for p in P.finditer(text):
            mentions.append(p.group())
            try:
                shown = _number(p["p"])
                if not 0 <= shown <= 1 or (shown == 0 and p["op"] == "<") or (shown == 1 and p["op"] == ">"):
                    warn("p_out_of_range", p.group(), "P 值或所用不等式超出可行范围。核对录入、单位和符号。")
                    continue
                if shown == 0 and p["op"] in {"=", "<="}:
                    warn("p_zero", p.group(), "不要把软件舍入或下溢的结果当作精确零。回查输出精度和报告规则。")
                    continue
                stat = STAT.search(text[:p.start()])
                if stat is None:
                    continue
                pair_text = text[stat.start():p.end()]
                result = _test_match(stat, p, text + " " + methods, tails)
                pairs.append({"location":location, "observed":pair_text, "source_text":raw[:500],
                              "source_truncated":len(raw)>500, **result})
                if result["status"] in {"review_mismatch","invalid_parameters"}:
                    warn("test_p_mismatch" if result["status"] == "review_mismatch" else "test_parameters",
                         pair_text, result["reason"])
            except (InvalidOperation, ValueError, OverflowError):
                warn("unsupported_number", p.group(), "数字精度或格式超出这里的处理范围。")
    if mentions and not checks["effect_size"]:
        warnings.append({"check":"p_without_effect_size", "severity":"triage_only", "kind":"not_located",
                         "message":"检测到 P 值，但没有找到效应量相关表述。请核对正文和表格。"})
    return {"status":"triage_only", "checks":checks, "warnings":warnings, "p_value_mentions":mentions,
            "test_pairs":pairs, "tail_policy":tails, "lines":len(lines),
            "scope":"Adjacent reported statistics only. Not a reanalysis or a certification of the test, design or manuscript."}


def markdown(result):
    pairs, flags = result["test_pairs"], result["warnings"]
    issues = [f for f in flags if f["kind"] == "review"]
    pending = [p for p in pairs if p["status"] == "not_assessed"]
    ok = len([p for p in pairs if p["status"] == "compatible_at_displayed_precision"])
    parts = ["# 统计报告初筛", "",
             f"识别到 {len(result['p_value_mentions'])} 处 P 值，{len(pairs)} 处有相邻统计量。"
             f"其中 {ok} 处与报告精度相容，{len(pending)} 处缺少可比条件。",
             "", "只检查提供的文字与表格。复算采用常规参考分布，不代替原始数据复算、设计审核或作者确认。"]
    for warning in result.get("source", {}).get("warnings", []):
        parts += ["", warning]
    parts += ["", "## 建议先查", ""]
    if not issues:
        parts.append("当前规则未标出具体疑点。未识别的表达仍需人工检查。")
    for i, finding in enumerate(issues, 1):
        parts += [f"{i}. {finding['location']} · {finding['observed']}", "",
                  "   " + finding["message"], ""]
    if pairs:
        parts += ["", "## 统计量和 P 值逐处复核", ""]
        for pair in pairs:
            info = ""
            if "p_range" in pair:
                a,b = pair["p_range"]
                mode = {"upper":"上尾","two-sided":"双侧","greater":"右尾","less":"左尾"}[pair["tail"]]
                mode += "，按默认假定" if pair.get("tail_assumed") else ""
                info = (f"{mode}，复算 P ≈ {pair['p_recomputed']:.5g}。"
                        f"考虑统计量舍入后约为 [{a:.5g}, {b:.5g}]。")
            verdict = pair.get("reason", "与所示精度相容。")
            parts += [f"- {pair['location']} · {pair['observed']}：{info}{verdict}"]
    absent = [w["message"] for w in flags if w["kind"] == "not_located"]
    if absent:
        parts += ["", "## 这份材料里没找到的说明", "",
                  "这些是待查项，可能写在别处或不适用，不计作已确认的缺陷。", ""]
        parts += ["- " + msg for msg in absent]
    return "\n".join(parts).rstrip() + "\n"


def read_source(path):
    if path.suffix.lower() != ".docx":
        if path.suffix.lower() not in {".txt", ".md", ".markdown", ".tex", ".rst", ".tsv", ".csv"}:
            raise ValueError("use DOCX or UTF-8 text (.md, .txt, .tex, .rst, .tsv, .csv)")
        raw = path.read_bytes()
        return raw.decode("utf-8-sig"), None, {"format":"utf-8","file_sha256":hashlib.sha256(raw).hexdigest()}
    reader = Path(__file__).resolve().parents[2]/"zju-scientific-writing/scripts/manuscript_source.py"
    if not reader.is_file():
        raise ValueError("DOCX requires zju-scientific-writing. Alternatively export the text to UTF-8.")
    spec = importlib.util.spec_from_file_location("stats_word_source", reader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_manuscript(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--tail", choices=["auto","two-sided","greater","less"], default="auto",
                        help="direction for t, z and Pearson r; only override for a uniform prespecified alternative")
    parser.add_argument("--output", type=Path, help="human report (.md) or JSON (.json or stdout)")
    args = parser.parse_args()
    try:
        if args.output and (args.input.resolve() == args.output.resolve() or
                            args.output.suffix.lower() not in {".json", ".md"}):
            raise ValueError("choose a distinct .md or .json output")
        text, locations, source = read_source(args.input)
        if not text.strip():
            raise ValueError("no readable text")
        result = scan(text, tails=args.tail, locations=locations)
        result["source"] = source
        human = args.output and args.output.suffix.lower() == ".md"
        body = markdown(result) if human else json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(body, encoding="utf-8")
        else:
            print(body, end="")
        return 0
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
