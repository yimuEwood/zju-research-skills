---
name: zju-chemistry-databases
description: 查化合物身份、分子式、分子量和物性，核对 PubChem、ChEMBL 或浙大可用的 SciFinder、Reaxys 记录。Use for chemical identifiers, structural identity checks and condition-aware comparison of published property values. Do not merge records by name alone.
---

# 同一物质、同一条件，再谈可比性

问“这两个编号是同一个东西吗”，先说明是完全匹配、存在冲突，还是现有字段不足。把导致这个判断的字段并排放，原始编号和出处都留下。不要只给一个搜索链接。

## Workflow

1. 先看 [身份核对](references/chemical-identity.md)。保留用户原名、结构、数据库编号和样品描述。核对母体、构型、同位素、电荷、互变异构、盐与溶剂化物。CAS 号、分子式或货号单独都不足以判定精确结构。未知项写 `UNKNOWN`。
2. 依据 [数据库分工](references/database-routing.md) 选择入口。公开小分子标识符可用 [PubChem 查询与离线重放](references/pubchem-lookup.md)。有完整键就核对整串。来源只是名称时，列出候选及待核字段，不自动取第一条。未公开的研发信息不要作为公网检索词。
3. 用户授权查询公开名称时，`python scripts/lookup_pubchem.py --live --namespace name --term ethanol --save-capture raw.json --output evidence.json`。本地已有响应时用 `--replay raw.json`。校内订阅资源通过图书馆导航和用户交互查询，记录检索方式、时间和实际范围。
4. 物性或材料对照先看 [比较清单](references/comparison-playbook.md)。保留单位与基准、温度、压力、时长、溶剂、方法、不确定度。区分实测、计算、预测、提交和供应商值。若是文献活性记录，另保留测定对象、端点、关系符号与原始出处，不能把上限当均值。
5. 结构化数据先用 `scripts/validate_chemistry_records.py` 查身份与来源。`scripts/build_evidence_matrix.py` 按来源类型和条件分层，`scripts/compare_conditions.py` 核对条件单位。条件不匹配时列出差别及缺少什么，不直接平均。单个字段不能用作安全结论。

## Output Contract

Never collapse an identity task to a one-line yes/no answer. Return the identity table with a salt/stereochemistry/isotope/charge assessment. 每个标识符一行，给来源和 `match / conflict / not_verified` 的依据。比较任务另列哪些记录可比、哪些有冲突、下一步要查哪份原始记录。
