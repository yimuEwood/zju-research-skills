# Source-package assembly

Use this reference when the downstream task is close reading or evidence synthesis rather than merely opening one PDF.

## Resolve a source family

Treat these as related but non-interchangeable artifacts: preprint versions, accepted manuscript, version of record, correction or retraction notices, supplementary methods/figures/tables/data, protocol/registration, and linked data/code. Match artifacts by stable identifiers, explicit version links, title/authors, and publisher/repository metadata. Do not silently replace the requested version with an easier-to-access version.

## Acquisition queue

Prioritize components by the downstream question:

1. Obtain the exact version needed for the claim or citation.
2. Obtain correction/retraction notices before interpreting results.
3. Obtain supplements containing methods, exclusions, robustness checks, or outcomes used downstream.
4. Obtain protocol/registration when prespecification matters.
5. Obtain linked data/code for reproduction or reanalysis.

If a component is unavailable, keep it in `missing_components`; do not treat the package as complete.

## `source-pack.json` handoff

```yaml
record_id: REC-00001
target_identifiers: {doi: "", pmid: "", other: ""}
version_requested: version_of_record
version_obtained: ""
primary_source: {url: "", local_path: "", source_level: full_text}
notices: [{type: correction, identifier: "", url: ""}]
supplements: [{component_id: SUP-01, type: methods, url: "", local_path: ""}]
related_assets: {protocol: [], registration: [], data: [], code: []}
missing_components: []
access_log: []
reader_handoff: {record_id: REC-00001, ready: false, blocker: ""}
```

Reuse the upstream `record_id`. The reader must report exactly which package components it inspected.

## 组装已取得的本地文件

`python scripts/assemble_source_pack.py --input inventory.json --output source-pack.json`。路径相对于清单所在目录。示例：

```json
{"record_id":"P1","version_requested":"VoR",
 "required_components":[{"role":"full_text","component_id":"body"},{"role":"supplement"}],
 "components":[{"record_id":"P1","component_id":"body","role":"full_text","version":"VoR","local_path":"paper.pdf"},
               {"record_id":"P1","component_id":"appendix","role":"supplement","version":"VoR","local_path":"si.pdf"}]}
```

`role` 还可为 protocol、registration、data、code、correction、retraction。每个文件可给预期 `sha256`。正文和补充材料应对应目标论文版本；数据或代码可另指定要求的版本。只有读过的通知才写 `review_status: reviewed`。有多个不同的正文文件时用所需 `component_id` 指明本次阅读对象。程序只核文件与清单，不认证文献真伪；退出 3 时先看 `missing_components`、`notice_review_pending` 和 `primary_content_conflict`。正文使用 `reader_handoff.sources` 的真实路径和哈希进行解析。
