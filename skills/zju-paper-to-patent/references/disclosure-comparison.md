# 技术特征逐篇比较

只整理用户已经核实的技术标注。把研究材料和比较材料分开。下例内容完全虚构，日期仅用于给记录分组。

`claims.json`：

```json
{"features":[{"feature_id":"F1","support_state":"explicit","source_anchors":["实验 1，图 1"]},{"feature_id":"F2","support_state":"explicit","source_anchors":["实验 2，图 2"]}],"claims":[{"claim_id":"C1","role":"independent","feature_ids":["F1"]},{"claim_id":"C2","role":"dependent","parent_claim_ids":["C1"],"feature_ids":["F2"]}]}
```

`sources.json`：

```json
{"critical_date":"2026-06-01","invention_source_ids":["LAB"],"candidate_records":[{"record_id":"A","source_id":"DOC-A","publication_date":"2025-04-01","declared_lane":"prior_art_candidate","matched_feature_ids":["F1"],"feature_evidence":{"F1":{"anchor":"图 1","excerpt":"标尺固定在滑轨上。"}}},{"record_id":"B","source_id":"DOC-B","publication_date":"2026-03-01","declared_lane":"prior_art_candidate","matched_feature_ids":["F2"],"feature_evidence":{"F2":{"anchor":"第 4 页，图 2","excerpt":"指针两侧各有一道刻线。"}}}]}
```

每行只看一个技术方案与一份材料。C2 继承 F1，所以单独看到 F2 不够。`located` 仅表示用户给了可定位的材料和摘录；`unlocated_matches` 是已标注但没有定位，`not_mapped` 是本次没标。不能据此断定文本必然含有或不含某个特征。多父项的可选分支应先拆成独立变体。当天、时间未明或较晚的记录不进入早期候选复核队列。队列用于安排人工阅读，不能代替专业判断。
