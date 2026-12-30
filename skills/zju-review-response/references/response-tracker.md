# Response tracker

Minimum item:

```yaml
comment_id: R1.1
concern_id: R1-M1
action_id: ACT-R1-01
source_role: editor | reviewer_1 | reviewer_2
verbatim_comment: ""
action_type: clarification | manuscript_edit | new_analysis | new_experiment | citation | disagreement | impossible | author_input
requested_action: ""
evidence_status: verified | partial | absent | not_applicable
evidence_ids: []
result_ids: []
response_text: ""
manuscript_change: ""
manuscript_diff:
  before: ""
  after: ""
  dependent_artifacts: []
result_reconciliation:
  status: pending | passed | failed
  registry_version: ""
location: "section/page/line or LOCATION_PENDING"
status: open | in_progress | verified_complete | disagreed_with | author_input_needed
owner: ""
```

Use `verified_complete` only when the action/evidence, response wording, manuscript change, and location agree. A defensible disagreement still needs a clear response and any clarifying manuscript edit.

Use `workflow_version: "2.0"` for the closed-loop form. It requires concern/action IDs, evidence IDs, and an exact manuscript diff for completed actions. A completed new analysis also requires result IDs plus a passed `result_reconciliation` tied to the registry version. `dependent_artifacts` names the Abstract, Results, Methods, figure/table, supplement, data package, or response quotation that must be regenerated or rechecked.

## 一条原话，两个动作

例：“Please quantify the difference and add a comparison at 72 h.” 两条记录沿用 `source_comment_id: R2.1` 和完全相同的 `verbatim_comment`，各用独立的 `comment_id`（R2.1a、R2.1b）与 `action_id`。前一条量化修改已有证据，后一条尚未测量。当前给作者的英文草稿可以是：

> We now report both values on page 4, paragraph 2: after 24 h, transmittance was 91.1% for coated films and 90.2% for controls. We have not measured transmittance at 72 h, so we cannot yet provide that comparison.

不要把这条草稿标成两项均已完成。若工作尚未决定，不代替作者许诺补做实验。下次复查重新读取正文和修订位置。

`reconcile_responses.py` 接受 UTF-8 纯文本/Markdown 的两版稿件，使用统一换行的行号。`before` 和 `after` 填实际连续原文；新增或删除句子时连同未改变的相邻句一起引用，不能写成 “N/A”。多次命中时加 `before_line` 和 `after_line`（从 1 起）或扩大引文。工具核对文本实际所在行，不替作者核实排版页码。已改动但大幅移段可能需要人工复查。正式回信仅导出选定角色已通过检查的回应和修订原文，不能代替阅读其余待办。
