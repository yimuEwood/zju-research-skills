---
name: zju-drug-discovery
description: 整理已有靶点和化合物证据，核对 PubChem、ChEMBL、Open Targets 标识符、测定终点、单位、来源、排除理由及排序敏感性。适合前期文献和数据库记录核查，不能据此认定药效或安全性。
---

# 药物研究证据整理

先问这张表要支持哪个判断。只要查身份或文献出处时，不必给候选项打分。

1. 按 [数据库记录](references/database-routing.md) 和 `$zju-chemistry-databases` 核对结构、盐型、立体化学、靶点、版本和访问日期。同名不同物不合并，不向公开服务提交保密结构。
2. 对照 [候选记录约定](references/candidate-contract.md)，把每条数据对应到原始记录。终点、单位、物种、实验条件或不确定性不同，先分列再解释。保留阴性结果和安全性提示。
3. 复核 `scripts/prioritize_candidates.py` 生成的 `candidate-priority.json` 时，先列排除原因，再核对来源覆盖和去掉一类证据后名次的变化。缺失证据不等同于阴性证据。
4. 给出可追溯的对照表、排序变化范围、互相冲突或仍缺的证据。标记 `decision_support_not_validation`，分数只说明当前规则下的证据排序。药理、毒理、临床与监管问题分别交由相应专业人员判断。
