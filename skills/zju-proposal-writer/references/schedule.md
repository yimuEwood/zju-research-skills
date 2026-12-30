# 一个延期会影响哪些工作

把已有周计划作为 JSON 输入。起止周均计入工期，依赖任务最早在前序结束后的下一周开始。下面是一个虚构的设备预约例子：

```json
{
  "project_weeks": 7,
  "resource_capacities": {"仪器": 1},
  "work_packages": [
    {"wp_id":"A","owner":"甲","start_week":1,"end_week":2,"resource_demand":{"仪器":1}},
    {"wp_id":"B","owner":"乙","start_week":4,"end_week":6,"dependencies":["A"],"resource_demand":{"仪器":1},"critical":true}
  ],
  "milestones":[{"wp_id":"B","due_week":6,"decision_rule":"按预设标准判断是否重测"}],
  "risks":[{"wp_ids":["B"],"probability":"medium","impact":"high","trigger":"排队超一周","mitigation":"提前确认档期","contingency":"调整复测批次","owner":"乙"}],
  "scenario_extra_weeks":{"A":2}
}
```

`python scripts/audit_feasibility.py feasibility.json` 的 `schedule` 同时给出：

- `lower_bound_weeks` 和 `critical_work_packages`：只考虑依赖且没有资源约束时，最短 5 周，A、B 均在关键路径。并列路径不会被漏掉。`critical: true` 是作者认为必须管理的节点，含义不同。
- `timing`：最早周次、可推迟周数、计入里程碑后的最晚完成周。原计划第 3 周空出一周，可以消化一次小延误。
- `scenario`：若 A 延长两周，B 最早第 5 周启动，第 7 周结束。项目总期限未超，但第 6 周的检查点已经赶不上。别只看 `overrun_weeks`。

资源超订检查只对应原计划，模拟不自动改排班。根据实际可借用的仪器和人员另拟一版，再运行检查。
