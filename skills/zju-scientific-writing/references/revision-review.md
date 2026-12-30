# 投稿前，先看会影响结论的改动

只改一段时直接改。用户需要检查整篇稿件、确认两稿有没有改错意思，或把答复对回终稿时，准备一个新输出目录。需要相邻的统计、引用、检索技能；答审和测量复算另需对应技能。

```text
python scripts/review_revision.py --input 修改稿.docx --before 原稿.docx --library library.bib --output-dir 核查
python scripts/review_revision.py --input 带修订.docx --tracked --tracker tracker.json --output-dir 返修
python scripts/review_revision.py --input 新报告.docx --study study-folder --source measurements.xlsx --output-dir 读数复核
```

- 只有一个文件时只给 `--input` 和 `--output-dir`，不推断哪处是新改的。支持 Word 正文及表格、UTF-8 文本、Markdown 的可见文字。DOCX 的 `paragraph[4]` 指结构段落；不是排版页码。不接受 PDF 直接当改稿文件。
- 两稿用 `--before`；同一份 DOCX 的原始与最终视图用 `--tracked`，不能同时指定。只有明确的配对关系才加 `--group-aliases`。看两稿全文差异和变更位置，不机械地按是否新增关键词下结论。
- `--library` 可重复指定本地 BibTeX、RIS 或题录 JSON。标识符变更只在同编号、同一处可唯一定位的局部引文上下文中比较同类 DOI 或 PMID。改号、改句、同号多次出现仍要查原文。未找到相同编号的文末列表，不等于引文不存在。
- 统计和语言提示排除已识别的参考文献区及代码段。统计量和 P 值用展示精度复算，具体假定见 `statistics.md`。仅当全文同一方向、同一种预设检验时指定 `--tail greater` 或 `--tail less`。显著性不能反推决定用哪一种检验。
- 有 2.0 答审记录就加 `--tracker`。逐条看 `responses.md`，保留未完成的请求、原话与修改稿不符的地方、需同步的图表和附录。只校对明确的 `line[n]`、`paragraph[n]` 等位置，不核实印刷页码。同一段还有统计或引用提示，逐条确认是否影响这份答复。内部记录不是对外回信。
- 对 `run_study.py` 生成的 Word 做复查时加 `--study` 指向成套报告目录。若用户另存了一份稿件，默认以该目录的 `report.docx` 作原稿。随附读数按原方案重算；原 Excel 需另给 `--source` 才能与导入时对照。前一版被覆盖后，登记值仍可查，其他改文要有旧稿才可比。与该研究无关的稿件不要用这个选项。

先读 `index.md`。有问题时给出最值得回看的位置、两个值、判别依据和下一步。作者要动笔时，用证据改写那句话，再核对摘要、图注与回复信。完整证据在 `review.json`。同一条提示可能因移位、删文或表达改变而消失，不能据此宣称已修复。
