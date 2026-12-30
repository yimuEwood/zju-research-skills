# Field-level reference audit

## Source hierarchy

Prefer primary metadata from DOI registration records, publisher landing pages, PubMed/Europe PMC, clinical-trial registries, dataset repositories, and patent offices. Use broad indexes for discovery and cross-checking. Record URL and access date for every canonical source.

## Comparison rules

| Field | Material checks |
|---|---|
| DOI/PMID/accession | Normalize prefix and case; exact identifier must resolve to the intended work |
| Title | Ignore punctuation/case; flag additions, omissions, translations, or changed meaning |
| Authors | Compare family names, order, group authors, and truncation policy |
| Year | Distinguish online-first, issue, repository, and DOI registration dates |
| Venue | Normalize accepted abbreviation; detect wrong journal or conference |
| Volume/issue | Compare independently; do not infer one from the other |
| Pages/article number | Preserve e-location versus page range |
| Version/status | Check correction, retraction, expression of concern, preprint, and version of record |

## Report row

Include `audit_id`, `field`, `submitted`, `canonical`, `status`, `severity`, `source_urls`, `retrieved_at`, `confidence`, and `recommended_action`. When sources conflict, list each source value.

## Correction and retraction freshness

Keep bibliographic comparison time separate from publication-status checking. For every correction, retraction, expression-of-concern, or version verdict, record:

- `status_checked_at` in ISO-8601 form;
- authoritative `status_sources` such as a publisher notice, DOI registry relation, PubMed record, or retraction index;
- `version_status` and any linked notice identifier;
- the audit window or `max_age_days` used.

A cached check outside the audit window is `stale`, not negative evidence. If the task affects a manuscript submission, evidence synthesis, clinical claim, or high-stakes decision, refresh the status at the time of audit and retain the retrieval date. Never state “not retracted” from absence in a single secondary index.

## Zotero actions

Recommend granular edits: update DOI; refresh metadata; merge exact duplicates after preserving attachments/notes; link preprint to published version; attach correction or retraction notice; or leave unchanged pending confirmation. Do not claim to have modified Zotero unless the action was actually performed.

## 多库核验怎么读

按 `field_evidence` 看每个字段的一致程度，`canonical_field_sources` 给出推荐值来自哪个库。例如 Crossref 有 DOI，PubMed 另给 PMID，就可以在题录里补上 PMID，但它仍然只经过一个来源核对。`verified_two_source` 表示至少两个库返回同一标识且没有检出的字段冲突，不表示每个字段都有两个独立来源，也不表示文章支持某个结论。

完全没有精确命中时，先看是否有数据库失败。`search_incomplete` 要补查；`not_found` 也只表示本次查询范围内没有命中。遇到卷期、页码、文章号或作者顺序冲突时保留原值和来源，回到出版方页面或最终版 PDF 裁决。
