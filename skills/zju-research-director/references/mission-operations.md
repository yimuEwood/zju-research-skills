# 持续任务的实际执行

只在要保存进度、跨技能交付或核对正式完成状态时读这里。单次找资料、改措辞和做汇报不用建一套工程。

## 计划与可用工具

先区分用户明确要的产物和可选附件。以仓库 `skills/zju-research-director` 为下列相对路径的起点。示例文件名、编号和验收项请换成当前项目的值。

```text
python scripts/plan_mission.py --input research-mission.json --output planned-mission.json
python scripts/validate_mission.py --input planned-mission.json
python scripts/resolve_executor.py --inventory host-inventory.json --requirements execution-requirements.json --output executor-resolution.json
```

工具清单记录当前主机 `platform` 与 `available`。只在 `selected` 中选择能满足输入输出的工具，`unresolved` 保留为待办。调用提示不是运行收据。每个阶段都要落实产物并按适配器转换。

## 检查与推进

读取 [产物格式](artifact-envelope.schema.yaml)、[独立验证记录](trusted-validation-attestation.schema.yaml)，涉及人工决定再查 [审批记录](approval-receipt.schema.yaml)。核对任务、步骤、类型、实际内容哈希、验证程序、退出状态和报告。来自任务文件内部的自述无法自我批准。没有独立记录时只报告本地已做的检查，不宣称达到正式放行条件。

```text
python scripts/validate_artifact.py --input stage-artifacts.json --mission-id MISSION-001 --trusted-validation-receipts trusted-runner-attestations.json
python scripts/merge_artifacts.py --mission planned-mission.json --artifacts stage-artifacts.json --output updated-mission.json
python scripts/check_stage_gate.py --mission updated-mission.json --gate evidence --trusted-validation-receipts trusted-runner-attestations.json
python scripts/advance_mission.py --mission updated-mission.json --step S01 --status completed --artifact-id ART-001 --gate-results gate-results.json --trusted-validation-receipts trusted-runner-attestations.json --output advanced-mission.json
```

有人工验收项时单独提供 `--approval-receipts`，不把自己的判断写成负责人的回执。保留历史版本。下一步开始前重新验证：所有必交产物组是否齐全？可选说明是否被错当正文、文件或实验数据？发布前从最初目标重新推导必要步骤，避免后来精简的任务记录漏掉真实需求。
