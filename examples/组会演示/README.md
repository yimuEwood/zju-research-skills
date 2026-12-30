# 一张结果表怎么讲三分钟

这是一次模拟组会。只有 24 小时的汇总值，没有逐片数据。可以比较两组的读数，不能把一个时间点讲成趋势，也不能凭均值判断显著性。

从仓库根目录生成三页 PPT 和单独的原生图表示例：

```powershell
python -X utf8 tools/zju_skills.py run ppt --plan examples/组会演示/deck-plan.json --output talk.pptx
python -X utf8 tools/zju_skills.py run ppt --plan examples/组会演示/charts.json --output charts.pptx
python -X utf8 tools/zju_skills.py run slide-qa talk.pptx --output qa.json
```

打开 `talk.pptx`，第二页可以直接修改表格。`charts.pptx` 有两页，图表附可编辑的数据工作簿。`qa.json` 只核对可读取的文件结构、对象范围、重叠和备注；投影时字够不够大、图片裁切得对不对，仍要打开看。

## 试讲后调整时间

```powershell
python -X utf8 tools/zju_skills.py run rehearse --pptx talk.pptx --minutes 3 --discussion 30 --output 排练.md
python -X utf8 tools/zju_skills.py run rehearse --plan examples/组会演示/deck-plan.json --times examples/组会演示/模拟秒数.json --output 试讲核对.md
```

第一条从现有幻灯片提取讲稿。按普通放映顺序读取，默认跳过隐藏页；没有备注的页面不会算作零秒。第二条对照原计划和**模拟**试讲秒数。讲了 36 + 85 + 49 = 170 秒，加上 30 秒提问，总共 200 秒，比 3 分钟的限时多 20 秒。第二页比计划多 25 秒，可先删逐格读表。

如果改了页序，请用第一种命令加 `--times`，把本次试讲秒数写成 `{"p1":36,"p2":85,"p3":49}`。键名按当前文稿的页面序号，不是原计划的 `S01` 等编号。只计了一部分，就只填对应几页。更多用法见[排练说明](../../skills/zju-paper2ppt/references/rehearsal.md)。

想用一篇真实论文做汇报，试试[两分钟读图课](../论文汇报/)。
