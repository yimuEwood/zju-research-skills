# Lawful access routes

Apply the routes in order and stop once the requested version is obtained lawfully.

| Priority | Route | Evidence required | Typical fallback |
|---|---|---|---|
| 1 | Open publisher or repository copy | Full-text URL and license/access statement | Search by DOI/title in another repository |
| 2 | Official API or public supplement | Documented endpoint, terms, and successful item-level response | Publisher landing page |
| 3 | ZJU licensed access | Current library entry and interactive institutional authentication | Alternate library route or librarian help |
| 4 | Manual request | Complete verified citation and contact/request route | Interlibrary/document delivery or author contact |

Version labels matter: version of record, accepted manuscript, preprint, data supplement, correction, and retraction notice are not interchangeable. Record what was obtained.

For each attempt capture: `target_id`, `route`, `url`, `attempted_at`, `status`, `version`, `license_or_entitlement_basis`, `supplement_status`, and `notes`.

## 单篇文章的两条开放接口

用 `scripts/fetch_open_fulltext.py`，不要把图书馆订阅交给它。默认用 Europe PMC；`--provider pmc-oai` 切换到 [PMC OAI-PMH 的 GetRecord 接口](https://pmc.ncbi.nlm.nih.gov/tools/oai/)，只请求允许复用的单篇全文，不接受只有元数据的响应。直接给 PMCID 时只请求一次；DOI / PMID 先通过 Europe PMC 解析 PMCID，若连题录接口也不通，改用已核实的 PMCID。没有结果时保留失败原因，继续查人工路径。

先核对查到的记录是否真的命中指定标识符，再比对正文自身的标识符。成功后把整个输出目录交给 `$zju-paper-reader`。`--record-snapshot` 保存用于重放的 JATS 和元数据；PMC OAI-PMH 路径保存的是从响应中抽出的文章 XML，哈希针对这个本地文件，不是整个 OAI 信封。论文许可不自动适用于另有署名的第三方图表。
