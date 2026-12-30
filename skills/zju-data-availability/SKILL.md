---
name: zju-data-availability
description: 起草 Data/Code Availability、清点结果所需的文件、整理共享条件和数据字典，打包可复核的本地研究副本。Use for manuscript availability statements, repository plans or a local research archive with documented columns and checksums. Do not upload files by default.
---

# 写清数据在哪儿、怎样取得

用户只要一句英文声明，就先交可以放进稿件的句子。只知道“放在实验室电脑”不能改写成公开可下载。要交数据包时，再检查别人拿到这些文件能否找到一张图或复算一个结果。

## Workflow

1. 按结果反查数据、原图、分析代码、环境和补充材料。每件一行，记录 `artifact_id`、版本、责任人、当前位置、`supports_claims`、`supports_results` 和 `derived_from`。大致位置照录，细节未知标 `DETAILS_NOT_SUPPLIED`，不要把多个文件糅成一条。
2. 按 [访问路径](references/data-routing.md) 给每件选一个实际入口。已公开的要核对仓库、版本、标识符和许可。受限资料说明限制依据、谁能申请、如何决定。延期公开分别写当前可用性、解禁时间或条件、存放计划，不把“拟上传”写成“已存档”。
3. 结构化清单用 `python scripts/validate_data_inventory.py inventory.json`。每组计算结果记录输入文件、环境、执行入口、种子、预期输出和实际复跑状态。缺少任何必要项都说明，不把可下载说成可复现。
4. 文件在手时，`python scripts/build_release_manifest.py inventory.json --output manifest.json` 计算文件大小与哈希。需要本地副本时按 [打包说明](references/local-archive.md) 用 `scripts/package_inventory.py` 检查表头、数据字典和依赖，生成 ZIP 并回读。`local_package_ready` 只代表本地字节检查；即便 `publication_release_ready` 为真还要看实际授权和仓库状态。
5. 用 [声明写法](references/statement-contract.md) 将每条数据和访问方式说清。`scripts/validate_statement_consistency.py` 对照结构化声明，已有结果登记表再查 `$zju-statistics-audit` 的跨文件对应关系。按期刊要求核实当前指南，不猜 DOI、许可和审查安排。

## Output Contract

Return the requested statement, inventory or verified local copy. 完整交接附数据及代码引用、访问限制、未覆盖结果和待负责人决定的事项。明确区分已核对文件、已复跑和已公开三件事。
