---
name: zju-fulltext-access
description: 找论文全文、补充材料、勘误和浙大校外访问入口。Use for lawful full-text access, version matching and assembling local paper files for reading. Never treat a URL as verified text.
---

# 找到可读的全文

先回答用户最关心的问题：现在能读哪一版，缺什么，下一步点哪里。已有文件时直接核版本，不必重新上网搜索。

## Four-Route Workflow

1. **开放全文。** 对齐 DOI、题名、作者和 `record_id`，区分预印本、接收稿和正式发表版。先查出版商、开放仓储和作者公开版本。`scripts/classify_access.py` 可整理候选链接；`source_package_complete` 在这里仅代表所需链接齐全，不能当作拿到了文件。
2. **官方接口。** 用 `scripts/fetch_open_fulltext.py` 按 DOI、PMID 或 PMCID 获取单篇开放 JATS。默认 Europe PMC，全文超时可按[访问说明](references/access-routes.md)换 `--provider pmc-oai`；已有 PMCID 就直接用它。重放用 `--snapshot`，联网同时需要 `ZJU_RESEARCH_LIVE_API=1` 和 `--live`。结果见 `references/open-fulltext-output.schema.json`。配置、内容、网络问题分别返回 2、3、4；没有开放副本不等于没有馆藏。
3. **浙大订阅。** 按 `references/zju-library-access.md` 用数据库导航确认资源，再给 WebVPN、CARSI 或 RVPN 中与该库匹配的入口。提供 safe interactive route：由用户在官方页面登录并自行取回授权文件，不要求提供密码、cookie or session token，也不用下载工具批量取文。
4. **人工查找。** 找不到或订阅失效时，给用户可直接复制的完整引文、目标版本和文献传递入口。按 `references/access-routes.md` 说明卡在哪一步，避免反复让用户切换登录方式。

文件齐备后读 `references/source-package.md`。用 `scripts/assemble_source_pack.py` 检查本地正文及所需的补充材料、协议、数据、更正和撤稿通知。核对哈希与版本，有不同正文时明确选择。不要把已阅读撤稿通知解读为论文结论可采信。

## Output Contract

Return the best available route and exact version first. 只问入口就给链接和操作；整理资料包时给 `source-pack.json`、缺失项和下一步。只将已核对的文件路径、版本与 `record_id` 交给 $zju-paper-reader，说明哪些材料只看到了题录。
