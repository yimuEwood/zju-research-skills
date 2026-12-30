# 改稿时，哪些地方把意思改了？

拿这两份短稿和一份答审记录试试。这里的数字来自模拟练习；修改稿和答审记录里特意放了错，不能直接当论文用。

在仓库根目录运行，输出目录名每次换一个：

```powershell
python -X utf8 tools/zju_skills.py run revise --input examples/改稿复查/修改稿.md --before examples/改稿复查/原稿.md --library examples/引用核对/文献库.bib --tracker examples/改稿复查/答审记录.json --output-dir revision
```

先打开 `revision/index.md`，再按问题去看原文。这里最值得先确认的是：

| 位置 | 你会看到什么 | 怎么判断 |
|---|---|---|
| 第 3 行 [1] | 这句话一字没改，文末 DOI 却换了 | 用 NumPy 处理数据，应核对 Harris 等的那篇文章。另一篇讲的是绘图。 |
| 第 5 行 | `n = 6` 变成了 `n = 24` | 6 片玻璃各测两个条件，每个条件测两次。这是 24 条读数、6 个配对差。 |
| 第 7 行 | `P = .151` 变成 `P = .015`，结论也变成了“显著升高” | 由双侧 t(5) = 1.696 复算，考虑显示舍入，P 约在 0.15055 到 0.15075 之间。查原始分析，再决定改哪里。 |
| 第 11 行 | 正文 [3] 没有对应题录 | 回到图形设计引用的原文，连同 [1] 一起核对。 |

在这份模拟记录下，结果可以写成：

> 6 片玻璃的透光率平均提高了 0.67 个百分点（95% 置信区间 −0.34 至 1.68 个百分点，双侧配对 t 检验，P = 0.151）。这组数据还不能确定变化方向。

`responses.md` 按审稿人和原问题拆开看。第一位审稿人提了三个要求：回复声称写了计数方式，但修改稿里找不到那句话；检验结果能定位，但同段 P 值需复核；长期测量还没做。第二位要改标题，两个版本的文字均能定位。脚本只做交叉对照，不代人认定答复已经充分。

## 换成自己的 Word

```powershell
python -X utf8 tools/zju_skills.py run revise --input 新稿.docx --before 原稿.docx --output-dir check-1
python -X utf8 tools/zju_skills.py run revise --input 带修订.docx --tracked --output-dir check-2
```

只有一份普通稿件就省去 `--before`。没有答审记录或本地文献库就省去相应选项。`--tracker` 接受[答审记录 2.0](../../skills/zju-review-response/references/response-tracker.md)。若原稿由[测量示例](../测量表/)生成，另加 `--study` 还能回查样品、组别和读数。要知道哪些内容无法自动比对，见[使用范围](../../skills/zju-scientific-writing/references/revision-review.md)。
