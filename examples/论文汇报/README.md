# 两分钟读图课

取 Rougier、Droettboom 和 Bourne 的 [Ten Simple Rules for Better Figures](https://doi.org/10.1371/journal.pcbi.1003833) 第 6 图做一次短汇报。原文采用 [CC0](https://creativecommons.org/publicdomain/zero/1.0/)，示例仅提供本项目编写的讲稿、定位信息及短引文，不附整篇 PDF。图中两排圆使用同一组读数。为什么下排看起来差别更大？

1. 从期刊下载[该文的 PDF](https://journals.plos.org/ploscompbiol/article/file?id=10.1371%2Fjournal.pcbi.1003833&type=printable)，保存为仓库根目录下的 `figures.pdf`。下面两步用两个新目录，命令都在仓库根目录执行。
2. 建索引，查看 `paper-prep/index.md`、`paper-prep/blocks.json` 和第 5 页预览。
3. 用本例随附的计划生成讲稿。打开 `paper-talk/meeting.pptx`，切换到备注看引文和讲解边界。`paper-talk/sources.md` 把每页观点与引文放在一起。

```text
python -X utf8 tools/zju_skills.py run paper --pdf figures.pdf --pages 1,5 --query "disc radius" --output-dir paper-prep
python -X utf8 tools/zju_skills.py run paper --pdf figures.pdf --plan examples/论文汇报/读图课.json --output-dir paper-talk
```

这份计划只适用于 SHA-256 为 `95b6714aa1ce1e058475c9a807fa85e058bdaa5c3261e792dc5e8dfd9ae83ad6` 的出版版本。期刊若换了文件、或解析器给出了不同的文本块编号，须用新的草稿逐条重选、核对。不要只换哈希绕过检查。

换成自己的论文时，直接告诉助手：“用这篇 PDF 做 6 分钟组会，留 1 分钟讨论。把最关键的对照讲透，说明还排除不了什么，交可编辑 PPT 和逐页出处。”手动操作见[从 PDF 到汇报](../../skills/zju-research-director/references/paper-talk.md)。

## 没有 PDF，先查论文里怎么解释图 6

下面用同一篇论文的 [PMC 开放全文](https://pmc.ncbi.nlm.nih.gov/articles/PMC4161295/)。运行第一条前在当前 PowerShell 会话设置 `$env:ZJU_RESEARCH_LIVE_API='1'`；第二、三条完全离线。

```text
python -X utf8 tools/zju_skills.py run open-text --pmcid PMC4161295 --provider pmc-oai --live --output-dir open-paper
python -X utf8 tools/zju_skills.py run jats --input open-paper --output source.json
python -X utf8 tools/zju_skills.py run read --bundle source.json --plan examples/论文汇报/取图注.json --output packet.json
```

看 `packet.json` 的 `requests` 和 `passages`。按图号和关键词搜索会定位到同一段图注，不能当成两份证据。这个接口取得的是文字与图片文件名；需要看原图、确认公式或做带原图的汇报时，仍要核对原始 PDF。
