---
name: zju-research-integrity
description: 检查研究记录和文件版本，追踪数据改动牵涉的结论、图表与稿件，梳理署名、AI 披露和待核实问题。Use to map provenance, trace downstream changes, or triage an integrity concern with explicit evidence. Never infer intent from an anomaly.
---

# 科研记录核查与修订影响

先说明现在能确认什么。版本不同、图像相似、重复数值和文件缺失，分别需要哪些证据才能解释？把原始记录留在原处，检查副本。不要用自动标记判定个人动机或责任。

## Workflow

1. 选对范围：投稿前自查、原始数据或代码核对、署名与披露、异常记录整理。按需读 [核对清单](references/integrity-checklist.md)。若结论依赖浙大现行制度，按 [校内来源](references/zju-policy-routing.md) 核实正式文件、日期和适用对象。
2. 记录文件版本、保管人、时间、审批、贡献和来源。`python scripts/audit_provenance_manifest.py manifest.json` 核对本地文件、哈希和关系。缺文件先找其他版本或导出副本，不回写原件，不把缺失当作行为证据。
3. 数据更新后，读 [变更影响](references/changes.md)，用 `python scripts/trace_changes.py --previous old.json --current new.json --output review.json`。沿旧版和新版依赖找受影响的结果、图表与段落。即使下游文件字节没变，也可能需要重新生成。保留不受影响的范围和判断依据。
4. 具体异常按 [事件初筛](references/incident-triage.md) 分列事实、他人陈述、缺失记录、可能解释和下一步。`python scripts/triage_integrity_case.py incident.json --check all` 只用于组织已有材料。先核查可重复的技术原因，再列需要有权限人员确认的事项。
5. 说明修正动作、负责人、复查时点和判据。必要时附经核实的校内咨询途径，保护当事人隐私。不代表用户联系他人、修改原始记录或对外发布判断。

## Output Contract

Return observed facts, affected outputs and the smallest useful verification step. 文件核查优先列变化路径与待复算项，具体事件另列信息来源、其他解释、仍缺的证据以及谁可以决定下一步。不给自动“诚信分”。
