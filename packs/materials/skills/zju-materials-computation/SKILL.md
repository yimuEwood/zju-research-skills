---
name: zju-materials-computation
description: 检查 POSCAR、CONTCAR、CIF 或 JSON 晶体结构，计算晶胞参数、密度和周期距离，复核占位或过近接触。也可整理 DFT、MD 计算交接记录。不能由几何检查推断稳定性或材料性能。
---

# 晶胞检查与计算交接

先回答用户最具体的疑问。若只问“这两个原子怎么这么近”，先给原始行号、跨晶胞平移、距离和单位，不必先问计算方法。

1. 按 [输入与复核方法](references/structure-contract.md) 分清分数坐标和笛卡尔坐标，核对缩放、元素顺序、占位与来源。运行 `python scripts/analyze_structure.py --input POSCAR --output structure-analysis.json`。静态 POSCAR 和结构 JSON 只需 NumPy；CIF 或扩展格式需 pymatgen。
2. 报告晶胞参数、组成、密度是否可算、最近一对位点及其周期像。保留输入文件的哈希值和解析器版本。遇到共占位、重复位置或物种不明先标明，别擅自改晶胞。
3. 若要交给后续模拟，按 [方法记录](references/calculation-handoff.md) 补充目标、代码版本、磁态、无序处理、势函数、截断、网格和收敛依据。设置不兼容的总能量分开列。每次变换保留原结构和新编号。
4. 有多组计算结果需要比较或作图时，把结构编号和计算编号交给 `$zju-statistics-audit` 或 `$zju-scientific-figure`。

交付检查结论和 `structure-analysis.json`。几何检查可发现输入问题，不能证明相稳定性、带隙或催化性能。
