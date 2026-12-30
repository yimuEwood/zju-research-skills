# Database routing

Choose sources by evidence type and access, not by a single universal ranking.

| Need | Public or broad starting points | Domain or institutional complements |
|---|---|---|
| Cross-disciplinary papers | OpenAlex, Crossref, Semantic Scholar | Web of Science, Scopus |
| Biomedicine | PubMed, Europe PMC, ClinicalTrials.gov | Embase and subscribed clinical databases |
| Chemistry | Crossref, PubChem, ChEMBL | SciFinder, Reaxys, Web of Science |
| Materials | OpenAlex, Crossref, arXiv | Web of Science, Scopus, specialized property databases |
| Agriculture | PubMed, OpenAlex, AGRICOLA where available | CAB Abstracts, Web of Science, CNKI |
| Chinese literature | Public DOI/metadata services where available | CNKI and other licensed platforms |
| Patents | Google Patents, Espacenet, WIPO Patentscope | Licensed patent analytics platforms |

Use at least one source that supports stable metadata export. Confirm current Zhejiang University database availability through the library navigation page; subscriptions change. Do not claim that a named database is available merely because it appears in this routing table.

## 先检查检索有没有跑完

- 查具体文章时用完整 DOI；PubMed 和 Europe PMC 也接受 `PMID:32939066`。加 `--record-snapshot-dir run-01` 可保留成功的响应，重放时用同一检索词、页数和页大小。
- `execution.provider_progress` 按库标明 `exhausted`（已读至本次接口返回的末尾）、`page_limit`（仅取了指定页数）和 `failed`（未读完）。达到页数上限不代表查全。重放时缺页与在线限流是不同原因，不要把它们当作检索无结果。
- 例如第一页有 20 条、第二页遇到 HTTP 429：保留这 20 条，报告失败库和页码。若有 `retry_after_seconds`，按服务给出的等待时间再尝试。OpenAlex 可读取进程变量 `ZJU_OPENALEX_API_KEY`，不需要写进查询、项目文件或报告。

## 几份文献库合成一份

可重复传 `--input`。`import_origins` 采用“输入序号:文件名#条目序号”，条目序号从 1 起，指逻辑记录，不是文本行。只有一条记录同时给出 DOI 和 PMID 时，才可能把只含其中一个编号的两份题录连起来。只要整组里出现两个不同 DOI 等冲突，就保留不同编号组合，检查 `identifier_conflict`。RIS 的 ID 和 BibTeX 引用键仅在本地库内有意义。

`--output` 保存全部规范化题录。可选的 `--ris-output` 生成交换文件，缺题名、缺标识或有编号冲突的条目只留在 JSON，终端列出 `withheld` 供复核。PMID、PMCID、文章号写在 N1 备注；不同文献管理器未必会自动映射到专门字段。导入前抽查一条中文作者和一条带增刊页码的记录。RIS 不保留完整来源日志、附件或数据库特有字段，不能替代原始导出。
