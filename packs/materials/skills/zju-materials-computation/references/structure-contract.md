# 晶胞文件怎么读

## 先选格式

- `POSCAR`、`CONTCAR`、`*.vasp`、`*.poscar` 和 `*.contcar`：内置解析器只读带元素符号、每种元素数量为正的静态结构。支持 Direct / Cartesian、单一缩放值、负数目标体积、三个正的分量缩放值及可选 Selective dynamics。坐标行严格要求三项或三项加 T/F 标记，行末注释用 `!` 或 `#` 分隔。
- 带速度、重启信息或特殊物种标签的结构先确认物种来源，用 `--pymatgen` 显式选择专用解析器。CIF 自动走此路径，需另装 pymatgen。不能从标题猜元素，也不能拿 POSCAR 表头代替 POTCAR 顺序核对。
- 需要记录无序或部分占位时，提供如下 JSON，示例为合成数据：

```json
{
  "structure_id": "MAT-001",
  "lattice_angstrom": [[4,0,0],[0,4,0],[0,0,4]],
  "sites": [
    {"element":"Na","fractional":[0.95,0,0],"occupancy":0.6},
    {"element":"K","fractional":[0.95,0,0],"occupancy":0.4},
    {"element":"Cl","fractional":[0.05,0,0],"occupancy":1.0}
  ]
}
```

矩阵每行是一个晶格矢量，长度单位为 Å。分数坐标允许跨出晶胞，距离计算前回到主晶胞。占位率大于零、至多为 1，同一位置占位率之和也不能超过 1。轻量工具最多接受 1,000 项，适合小晶胞。

## 回查一对距离

看 `periodic_distance_check`。上例的 `source_index_groups` 应为 `[[0,1],[2]]`，表示前两个条目共享位置，编号从 0 开始。第二个位点沿第一个晶格矢量平移 +1 后，与第一个位点的位移是 (0.4, 0, 0) Å。

按 `(第二个折回坐标 + shift_of_second_wrapped_site − 第一个折回坐标) × 晶格矩阵` 复核输出的 `displacement_angstrom`。同一位点也可以和它在相邻晶胞中的像配对。等距时只返回其中一对。POSCAR 的 `first_position_line` 从 1 开始，加上源条目编号即为文件行号。密度若缺原子量就保留为空。

格式依据：[VASP POSCAR](https://vasp.at/wiki/index.php/POSCAR)；专用解析器：[pymatgen](https://pymatgen.org/)。检查晶胞并不确定结构稳定性或计算是否收敛。
