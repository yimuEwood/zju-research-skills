# 哪些结论需要重看

输入两个版本的 `build_release_manifest.py` 清单、`package_inventory.py` 生成的两个 MANIFEST.json，或含 `artifacts` 的记录。前提是同一件材料的 `artifact_id` 在两版一致。未声明哈希的条目会提示复核。用 `audit_provenance_manifest.py` 另查实际字节，不能只看文件名和时间。

`derived_from` 表示本项从哪些上游文件生成。显式 `links` 用 `from_id`、`to_id` 和 `relation`。例如 A feeds B 和 B derived_from A 都会从 A 追到 B。关系不清先核实，不能猜方向。沿两版关系保留每个起点到每件受影响材料的一条最短路径，即使依赖有环也能停下。

例：D 是原始表，R 从 D 得到，F 从 R 绘出。若 D 的记录哈希改变，R 与 F 保持原哈希，仍会看到 D、D → R 和 D → R → F。先判断是否只是导出格式变化，再决定是否复算 R、更新 F 及正文。清单中没登记的稿件和手工复制值不会自动出现，可用 `$zju-scientific-writing` 对照两版。
