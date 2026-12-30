# 一篇论文，讲清一个判断

用户给了 PDF 和听众，就读原文、选图、写讲稿并交文件。助手负责准备中间材料，无需让用户填写 JSON。只有摘要时先说明缺什么。用户只问图 2 的横轴，直接回答；已有模板、多篇合讲或要修改旧稿，改走 `$zju-paper2ppt` 的单独流程。

## 先找能改变结论的证据

已有图号或表号，单独用 `--query "图 2" --query "Table A.1"`，先读题注，再看正文怎么引用它。“同一编号”不一定是连续原话。遇到多行子图，核对最上面一行、最下面一行和相邻栏的边界；预览框没有切到字，也不能证明没漏面板。

在本技能目录运行，或把 `python -X utf8 scripts/run_paper.py` 换成仓库根目录的 `python -X utf8 tools/zju_skills.py run paper`。需要相邻的 `zju-paper-reader`、`zju-paper2ppt` 和 `zju-scientific-writing`，安装完整集合时已有。

```text
python -X utf8 scripts/run_paper.py --pdf article.pdf --query "primary outcome" --query "limitation" --pages 1,3-5 --output-dir prep
```

1. 看 `prep/index.md`，按问题找比较、结果和反例。`blocks.json` 是完整文字块，`p4b12` 指 PDF 第 4 页第 12 块。完整文本索引覆盖全部页；`--pages` 仅限制预览，长文默认预览前 20 页。关键词部分命中不是逐字命中。看不全的页对照原件或 OCR，不把提取当成读完。
2. 对照原页和 `preview/page-N.png`，核对图例、坐标、误差、对照和裁切框。页码是文件页码，不一定等于印刷页码。若对照后发现图不支持原来的讲法，改讲法或换证据。用户需要深度精读卡片或逐段翻译时，另按阅读技能完成，不能拿定位表代替。
3. 从 `plan.draft.json` 另存为 `plan.json`。保留 PDF 指纹；`source_id` 用简短出处，`credit` 放完整引文、来源链接、许可及对图表的处理。先给听众一个可以作答的问题，再展示关键比较，最后说明什么证据会改变当前判断。可以只讲一张图，不必逐章复述。先扣除讨论时间再分配各页秒数。

## 如何填一页

```json
{
  "title": "半径放大 3 倍，面积就变成 9 倍",
  "claim": "看左侧最大和最小的圆：黑圆面积比为 3∶1，红圆为 9∶1。",
  "speaker_notes": "先看左上角的黑圆，面积直接对应读数。左下角改用半径，读数相差三倍，面积却变成了九倍。",
  "boundary": "面积比按圆面积公式计算，不是作者报告的新测量。",
  "estimated_seconds": 36,
  "figure_ids": ["P5-Fig6-2"],
  "evidence": [{"block":"p5b8","quotation":"used the disc radius","inspected":true}]
}
```

这个示例对应 Rougier 等人的[原文图 6](https://doi.org/10.1371/journal.pcbi.1003833.g006)。换论文要重新选块和图。每页至少一个短引句，多条独立事实分别定位。`quotation` 保留原文，不能用译文或数字串代替；`inspected` 仅在看过原页后填写。推算写明依据，提问和建议用自己的口吻。脚本只比对引文位置，不会判定中文结论是否成立。

在顶层 `figures` 里只核准要用的图。检查 `rect`、修改简明中文 `caption`、补 `alt_text`，最后把 `crop_confirmed` 设为 true。没有自动匹配图题时，按 `figure_id`、`source_sha256`、`page`、`label`、`rect`、`caption`、`crop_confirmed` 手选，并在 `manual_reason` 写清原图位置和依据。`rect` 顺序是旋转显示后页面左上角为原点的 [左, 上, 右, 下]，单位为 PDF 点；预览像素坐标要除以 `pixel_scale`。发现切边先修框，确认无误的特殊情况才写 `edge_review`。每页最多两图，图形对象可移动，原图内部曲线不可编辑。若要改数值，用原始表格和原生数据图。

## 生成并回读

```text
python -X utf8 scripts/run_paper.py --pdf article.pdf --plan plan.json --output-dir talk
```

打开 `talk/meeting.pptx` 并逐页看渲染。看裁图能否投影读清、页脚能否定位、备注是否保留细节。`sources.md` 是给听众的逐页出处，`rehearsal.md` 是估时讲稿；`reading-packet.json` 可交给引文核验，`evidence.json` 保留逐页对应。只交用户需要的文件，不默认打包原始论文、全文索引或长片段。新一轮输出用新目录。
