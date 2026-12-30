# Direct scientific prose

Use this pass when drafting or editing a paper, abstract, poster, or technical explanation. Keep the requested language and edit size. A paragraph edit needs a paragraph-sized answer; use the full manuscript machinery only when the task calls for it.

## Decide what the sentence contributes

For each awkward sentence, identify the observation, interpretation, procedure, boundary, or argument it supplies. Lead with that information. Remove prefatory self-assessment and repeated qualifications that add no information. When a condition changes the meaning of a claim, keep it next to that claim, including in the abstract.

Three different problems need different edits:

| Problem | Useful edit | What stays |
|---|---|---|
| The result is buried under apologies | Put the measured finding first | The design, values, comparison, and uncertainty |
| Several words qualify the same proposition | Express its uncertainty once, at the appropriate strength | A warranted `may`, `suggests`, `可能`, or `提示` |
| A claim exceeds the evidence | Narrow the claim to the measured setting | Unfavorable results and alternative explanations |

Do not infer the appropriate certainty from tone alone. `May reduce` and `reduces` make different claims. A nonsignificant test does not establish equivalence; an observational association does not establish a causal mechanism. Stronger language requires stronger evidence supplied by the author, not another synonym.

## Connect prose to the experiment

Name what each result contributes: efficacy, mechanism, discrimination between explanations, or applicability. Put that question before the supporting result when it helps the reader follow the experiment. An absent control matters because it leaves a particular explanation unresolved; identify that explanation and the affected claim rather than writing “the experiments are insufficient.”

Describe tradeoffs using the same conditions and comparison in which they were measured. Keep both the gain and the loss. A slower or less accurate result may narrow one claim without invalidating the entire method. Do not invent a mechanism for the tradeoff or change the primary metric after seeing the result.

For example, given measurements of 42 and 31 ms latency and 94.0% and 93.6% accuracy under the same evaluation, write: “Latency decreased from 42 to 31 ms, while accuracy decreased from 94.0% to 93.6%.” Whether the tradeoff is useful requires the stated application criterion.

## English and Chinese editing

- English: reduce a stack such as `may potentially suggest` after checking whether the uncertainty concerns the observation or its interpretation. Keep a necessary qualification such as `in this cohort` attached to its claim.
- Chinese: replace vague self-assessment such as “只能提供一些有限参考” with the supplied observation or question. Retain “初步” for genuinely exploratory work and “可能” for an unresolved mechanism. Use “显著” only when its statistical or substantive meaning is supported.
- Positive scope: “在三种已测溶剂中，转化率均超过 80%” is useful only if those solvents and values were supplied. If the draft says only that other solvents were not tested, preserve that boundary and request or omit the missing positive claim.
- Technical text: keep prerequisites, order of operations, prohibitions, units, and purpose. “仅在暗电流稳定后测量” cannot become “测量”. “两种方法不可互相替代” cannot become “两种方法分别记录”. A concise verb must describe the same operation; measuring is not automatically calibration or mechanistic characterization.
- Preserve established notation, chemical identity, citations, quotations, and code. If “研磨/干燥” has an ambiguous order, flag the ambiguity rather than choosing an experimental sequence.

## A practical editing pass

1. Identify the paragraph's main statement and its supporting evidence.
2. Make the observation, action, or argument easy to find; remove repeated setup.
3. Compare the revision with the original for magnitude, direction, uncertainty, scope, comparison, methods, and citations.
4. Return usable prose first. Explain only consequential edits or unresolved scientific ambiguities, unless the user asks for a full change table.

For a long Markdown/text draft, `scripts/diagnose_prose.py` can locate a small set of repeated phrases for editorial review. Its output includes exact character spans and phrase-level suggestions; it does not determine scientific validity, rewrite the source, or produce a writing-quality score. Quoted material and code are excluded from automatic phrase detection. Review each finding in context.

## Adapting the same approach to other genres

For a proposal, distinguish a promised investigation from a demonstrated result: “We will test whether…” is a concrete objective; “We will establish that…” may pre-decide the answer. For a reviewer response, answer the actual concern with the supported action and its location. For mock review, distinguish an evidenced defect, an unresolved question, and an optional extension. Use the respective Skill's local reference for the full workflow.

This is an original adaptation of the claim-first, positive-scope, calibrated-uncertainty, and experiment-purpose ideas in Kiterlin/anti-defensive-writing. The pinned source and MIT attribution are recorded in the repository provenance and NOTICE.

## 中文改稿：看读者需要做哪个判断

| 原稿中容易写错的地方 | 可以怎样改 | 为什么 |
|---|---|---|
| 我们并非试图证明全面优越，只是希望能够初步尝试比较…… | 24 h 时，涂层组和对照组的透过率分别为 91.1% 和 90.2%。 | 比较本身交代了范围，无需先声明谦逊。 |
| 涂层显著改善了综合性能。 | 涂层组透过率高 0.9 个百分点，接触角小 4°。 | 未给检验不能加显著性；两项指标方向不同，需应用标准才能判断优劣。 |
| 浸泡和加热分别各取一批。 | We used separate batches for immersion and heating. | 不能写成“浸泡后再加热”。 |
| 本研究仅有 4 片。 | Each group comprised four films. We measured each film three times. | 仅在每组确有 4 片时这样写，读数多不意味着独立样本多。 |

这些数字均为示例，不是待改稿件的证据。若任务要求忠实翻译，消去空话的同时要保留作者明确表达的研究目的和探索性。先核查“分别”的对应顺序，再把有歧义的长句拆成两个带主语的短句。

### 两版对照

`compare_manuscripts.py` 可读 Word DOCX、UTF-8 Markdown 或纯文本，保留换行使行号可定位。查看 `changes[].review` 中增删的单位和数值、方向/因果/否定词、平行与序列词、引文或顺序变化。没有标记不代表语义相同；多个值即便顺序没变，也要核对主语与组名。长稿按自然段分行，可缩小每个差异块。跨语种或重排段落要回到论点 ID 逐项比，不按告警数量评分。

#### 两种常见的 Word 稿件

```text
python scripts/compare_manuscripts.py --before 初稿.docx --after 修改稿.docx --output 核对.md
python scripts/compare_manuscripts.py --tracked 修订稿.docx --group-aliases 组名.json --output changes.json
python scripts/diagnose_prose.py --input 修改稿.docx --view final --output prose.json
```

两份稿件按各自修改后的正文比较；单份修订稿则区分插入、删除和移动的文字。程序不接受或拒绝修订。设 `--output` 后缀为 `.md`，先读需要复核的几处；设为 `.json` 保留可逐条处理的位置和输入摘要。多语言稿件可提供组名对照，如 `{"试制组":"pilot","Pilot":"pilot","标准组":"standard","Standard":"standard"}`。对照只用于识别组名的先后，不会替换文稿，也不保证数字和主语一定配对正确。

`paragraph[4]` 指正文第 4 个段落，`table[1].row[2].cell[3].paragraph[1]` 指表 1 第 2 行第 3 个物理单元格的首段。它们是文档结构编号，从 1 开始。Word 中的视觉行号会随字体和纸张变化，不能据此填页码。DOCX 的文字偏移量针对抽取文本，文件摘要另列。字段只读已保存的显示值，不刷新引文。图中文字、公式、批注、脚注和复杂修订要另查。

**改前**：试制组比对照组高 0.4 dB [6]。

**改后**：对照组比试制组高 0.4 dB [6]。

数值与编号都相同，但比较方向反了。先查图的组别和测量条件，再决定保留哪一句。单纯重排也会触发提示，不应看见提示就回滚。
