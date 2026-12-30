---
name: zju-literature-search
description: 找论文、改检索式、追踪引文或合并文献导出。Use for scholarly searches, citation chasing, deduplication and checking which known papers a revised query misses. For recurring updates use zju-literature-monitor instead.
---

# 文献检索

先判断用户需要的是几篇有用的文章、一条能进数据库的检索式，还是可复查的系统检索。只要查一篇 DOI 时直接定位；用户要的是检索式时，不必凑结果表。

## Workflow

1. 用一句话界定研究对象、比较条件、结局和时间范围。跨学科题目把现象、机制、测量方法和反例拆开检索。例如“涂层透光率”与“润湿性”先分别查，再核对两组结果的交集。学科词表见 `references/domain-query-templates.md`，数据库选择见 `references/database-routing.md`。
2. 广泛检索时，优先搭配一个综合索引和一个专业库。生医用 MeSH 加自由词；化学确认结构和同义名；材料补工艺、性能及失效词；农业补物种学名和生产环境。记录各库实际语法、筛选范围、query ID、检索日期和失败页。方案与证据表见 `references/search-protocol.md`，外部记录处理见 `references/untrusted-content.md`。
3. 查 Crossref、OpenAlex、Europe PMC 或 PubMed，用 `scripts/query_providers.py`。离线重放指定 `--snapshot-dir`；实时请求需进程变量 `ZJU_RESEARCH_LIVE_API=1` 和 `--live`，可用 `--record-snapshot-dir` 保存快照。输出见 `references/provider-search-output.schema.json`。退出码 5 表示部分失败，保留已查结果；2/3/4 分别检查配置、返回内容、网络。不要把重放当成本次实时检索。
4. 从一篇论文往外找，读 `references/citation-neighborhood.md`，用 `scripts/citation_neighborhood.py`。边方向始终为引用者 → 被引者。向后找方法来源，向前找复现、更正和边界条件。题名或引用量不能代替纳入判断。
5. 合并 JSON(L)、CSV、TSV、RIS、BibTeX 或 NBIB，用 `python scripts/normalize_records.py --input a.ris --input b.bib --output library.json --ris-output library.ris`。按 DOI-first、PMID、PMCID 等标识去重；题名、年份和作者相同只算候选。核对 JSON 中的来源、冲突与导出时暂留的条目；只需合并时省略 `--ris-output`。
6. 要改检索式，读 `references/strategy-comparison.md`，用 `scripts/compare_search_strategies.py` 核对固定种子集的漏检与新增。要决定是否收尾，按 `references/discovery-closure.md` 用 `scripts/assess_search_saturation.py` 看各轮新增合格文献、反例和未覆盖概念。两者回答的问题不同。

## Incomplete-Input Fallback

没有导出文件时，给出下一步可直接用的查询或导出字段，计数留作 `pending_input`。没有稳定 ID 的行保留落地页并标 `identifier_missing`。不可访问的数据库明确写“未检索”，不得补造题录。

## Output Contract

Return the smallest useful result in the user's language. 快查给论文、相关理由、出处和标识符；调整检索式优先列出漏掉的关键论文和改法。完整检索才附来源日志、纳排原因、证据表、未覆盖范围和 `search-map.json`。要读原文转 $zju-fulltext-access；要综合结论转 $zju-evidence-synthesis。
