# 换检索式时，哪些文献不见了？

先冻结问题、年份、纳入范围与独立挑选的种子文章。保留挑选理由，特别是容易被术语、语种和索引覆盖遗漏的文章。重复用同一批种子调参后，只能说覆盖了这批种子；若要检验推广效果，另留一组未用于调参的论文。

`python scripts/compare_search_strategies.py benchmark.json --output comparison.json`

示例使用虚构标识符，只演示输入格式：

```json
{"benchmark_id":"film-01","frozen_scope":{"through":2025},
 "seeds":[{"seed_id":"m","doi":"10.1234/m","in_scope":true,"stratum":"method"},
          {"seed_id":"a","pmid":123,"in_scope":true,"stratum":"application"}],
 "runs":[{"run_id":"r1","query":"optical film","source":"demo","retrieved_at":"2026-12-27",
          "status":"completed","scope":{"through":2025},"records":[{"doi":"10.1234/m"}]},
         {"run_id":"r2","query":"transparent coating","source":"demo","retrieved_at":"2026-12-27",
          "status":"completed","scope":{"through":2025},"records":[{"pmid":"123"}]}],
 "portfolios":[{"portfolio_id":"old","run_ids":["r1"]},{"portfolio_id":"new","run_ids":["r2"]}],
 "baseline_portfolio_id":"old"}
```

两套各命中 1/2，却丢了方法论文 m、找到了应用论文 a。把 r1、r2 一起放进第三个组合，可以看到删掉哪条查询会损失哪些种子。

- 输入真实记录时，按实际查询拆出 `records`，保留来源、范围、检索时间。未完成分页或限流用 `partial`；未取回任何页面用 `failed`。不要把失败写成空结果的 `completed`。
- 检查 `comparison_ready` 后再解释差值。`observed_seed_recall` 的分母只有 `in_scope:true` 的种子；未匹配的新论文并非误报。不同库共享的 DOI/PMID 只算一次，缺身份的行单列。
- 如果一个标识符把两条已知种子连成同一篇，先解决版本、补充材料或引用错误，别用题名强行拆分。
