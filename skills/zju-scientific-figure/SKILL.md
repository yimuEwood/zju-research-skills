---
name: zju-scientific-figure
description: 科研绘图、误差线、森林图、多面板排版和图注核对。Use for reproducible data figures, visual audits and figure legends. Never invent quantitative panels from generated images.
---

# 科研绘图

让读者能从图上看出比较对象、结果幅度和不确定性。先确定用户要画新图、拼图、改已有图，还是只核对图注。保留其项目已有的 Python、R 或其他作图方式。

## Workflow

1. 按 `references/figure-contract.md` 给每个面板对应原始文件、变量、单位、独立样本、排除条件和 `result_id`。缺数据时标明 `BLOCKED_SOURCE_REQUIRED`，给出可填写的映射，不臆造点或曲线。
2. 独立样本尽量保留散点；配对数据连同一样品，不能按大小排序连线。比较组使用一致的颜色和符号，颜色之外再用线型或形状。标清误差是 SD、SE 还是置信区间，截轴、对数坐标和变换需注明。
3. 两组、多组、配对、简单回归或二项 Logistic 图读 `references/executable-figure-spec.md`。`scripts/render_from_registry.py` 读取分析时同一份数据、结果注册表和图形参数，导出 PNG、SVG、PDF。复杂数据按实际结构另选工具。
4. Meta 分析用 `scripts/render_forest.py`，输入 $zju-evidence-synthesis 的合并结果。保留每项研究、区间和权重；区分单项区间、汇总区间和预测区间。不要把置信区间窄直接解释为偏倚小。
5. 拼图保留原图和处理记录。区分全局与局部操作，裁剪或缩放后核对比例尺；生成的示意图与测量数据分开。只改画风或字体时保留数据、不重算显著性。
6. 交付前读 `references/qa-checklist.md`，按最终尺寸查看整图及局部，检查文字、轴、图例、字体和遮挡。数据图按需用 `scripts/validate_figure_manifest.py`、`$zju-statistics-audit/scripts/reconcile_result_registry.py` 和 `$zju-statistics-audit/scripts/validate_result_handoff.py` 核对，不能用文件签名代替看图。

直接绘制 Excel 数据时，`scripts/render_from_registry.py` 与统计技能共用读表逻辑。按登记表的 `worksheet` 复用工作表和百分数尺度，不能只换表不复算。

## Output Contract

Return the figure or requested edits first. 成图附可复现代码、源数据对应表、导出文件、图注和检查结果。图注解释各面板、n 的含义、统计方法、区间、缩写与符号；未核实项明确指出。只做审图时按影响列出位置和修法。
