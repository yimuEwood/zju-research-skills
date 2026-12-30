# Fast Mode：只做眼前这一件事

用户只想核一条 DOI、比较两版文字、算一组配对差或核对一页图注时，直接给结果。无需先建项目、写研究计划或保存任务状态。

## 不知道技能叫什么

在仓库根目录执行 `python tools/zju_skills.py find "核对摘要里的 DOI"`，或在安装好的总控目录执行 `python scripts/find_actions.py "核对摘要里的 DOI"`。后者直接返回 JSON。

- `skills` 按用途推荐技能，`matched_terms` 写明匹配到的词。例：“校外访问 WOS”优先给全文入口；没有专门命令时，仍可读该技能的说明处理。
- `actions` 是可运行程序的候选。`suggested` 标出与任务关系较大的命令，`available` 只代表本地有脚本。`find` 不执行命令，不联网，不鉴定数据；分词有歧义时，以用户要的交付物为准。
- 仓库命令默认最多展示三个技能、三条命令，`--all` 或 `--json` 查看全部匹配。不给关键词时列出目录。知道名字可以直接搜 `$zju-reference-audit`、`resolve` 或 `resolve_reference.py`。
- 例如 `find diff --have source_text` 会提示还差 `revised_manuscript`。不同组之间都要满足，组内任选一种；`--have` 可重复。没有标出输入组的程序仍要看 `run 名字 --help`。
- 涉及实际数据库查询，先确认用户要联网。`search`、`resolve`、`graph` 和 `open-text` 用 `--live` 时还需要在当前进程设置 `ZJU_RESEARCH_LIVE_API=1`。可用本地快照离线复查。`graph` 要有种子标识符，不能拿题录文件名充当 DOI。
- `find` 只是关键词查找。只提“论文”“数据”时，先看用户要查找、理解、改写还是汇报，不能见到第一个命令就直接执行。

## 已经知道要交什么

用 `scripts/route_fast_request.py` 将单项需求交给一个专用技能。传请求编号、目的、唯一目标产物、已有输入类型与位置、限制、缺失材料和必要的人工确认。材料不足时明确说缺什么，并先做不依赖它的部分。

下列情况改用 `plan` 或 `execute`：需要第二个专用技能、多文件联动检查、持续跟踪、跨次保存进度，或涉及提交发布、对外写入、账号操作、伦理、知识产权、隐私和诚信判断。快速模式不替人做这些决定。
