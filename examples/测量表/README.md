# 24 条读数，为什么只有 6 对？

[模拟测量.xlsx](模拟测量.xlsx) 里有两张工作表。透过率来自同一批玻璃的两次测量，厚度来自两组不同的样片。可以先在 Excel 看一遍，再从仓库根目录试跑。都是教学数据。

## 透过率：先核对，再出报告

```powershell
python -X utf8 tools/zju_skills.py run study --data examples/测量表/模拟测量.xlsx --spec examples/测量表/透过率.json --inspect --output-dir check-input
python -X utf8 tools/zju_skills.py run study --input-dir check-input --output-dir glass
python -X utf8 tools/zju_skills.py run check-study glass --source examples/测量表/模拟测量.xlsx --reanalyze --output 复算.md
```

1. 第一步只整理读数，检查 `check-input/units.json`。编号 `001` 第一次测量在第 2、3 行，平均 89.3%。单元格按百分数显示，读入的分数要乘 100。`001` 和 `1` 是不同的编号。
2. 6 片玻璃各在两个条件下测两次，先把 24 条读数汇成 12 个均值，再算 6 个片内差。得到第二次减第一次的平均差 **+0.67 个百分点**（95% 置信区间 −0.34 到 +1.68，P = 0.151）。不能据此说两次相同。
3. 看 `glass/report.docx`、`glass/meeting.pptx` 和 `glass/rehearsal.md`。把 PowerPoint 切到备注页可以看到出处，第三页的区间图可编辑。
4. 最后一行按原配置重读 Excel，并从随报告保存的 `raw.csv` 重算；`复算.md` 会列出每片玻璃的原表行号和汇总结果。原始报告有 60 个登记位置。只有部分数字被登记，标题和解释还得自己读。

## 改过 Word 以后

把 `glass/report.docx` 另存成仓库根目录的 `新稿.docx`，在副本中把一个均值改大，试试：

```powershell
python -X utf8 tools/zju_skills.py run revise --input 新稿.docx --study glass --source examples/测量表/模拟测量.xlsx --output-dir 稿件复查
```

打开 `稿件复查/index.md` 看改动，`study.md` 查组别、原始表格位置和复算结果。如果只是想核对成品，可以用 `check-study glass --document 新稿.docx --reanalyze`。成品修改后返回码 1 表示需要复核，另存文件时也可能触发；只有返回码 2 才是未完成检查。

## 厚度：两组独立样品

```powershell
python -X utf8 tools/zju_skills.py run study --data examples/测量表/模拟测量.xlsx --spec examples/测量表/厚度.json --output-dir thickness
```

8 片独立样片，B 组减 A 组，Welch 均值差 +0.148 mm（95% 置信区间 +0.004 到 +0.291 mm，P = 0.0454）。A01 与 B01 是不同样片，编号后缀相同并不表示它们是一对。

自己的数据先说明独立单位、条件、比较方向、技术重复和计量单位。模板仅适用于一个连续结局的两组比较。详见[列映射](../../skills/zju-research-director/references/import-measurements.md)。
