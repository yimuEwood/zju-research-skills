# 一份可带走的本地副本

在清单同目录放好自己有权打包的文件。示例 `data.csv` 的表头是 `film,angle`。输入 `inventory.json`：

```json
{
  "title":"演示测量",
  "workflow_version":"2.0",
  "include_artifact_ids":["D1"],
  "artifacts":[
    {"artifact_id":"D1","description":"演示样片读数","version":"1","format":"csv","artifact_class":"raw_data","controller":"演示项目组",
     "access_route":"within_article","status":"planned","supports_claims":["C1"],"supports_results":["R1"],"current_location":"data.csv",
     "columns":{"film":{"description":"样片编号"},"angle":{"description":"接触角","unit":"°","missing_value":"NA"}}}
  ]
}
```

```text
python scripts/package_inventory.py --inventory inventory.json --output review.zip
python scripts/package_inventory.py --verify review.zip
```

只收录 `include_artifact_ids` 点名的本地相对路径，保留目录层级。受控、按申请提供或第三方受限的材料另走授权流程，不能把它们混入 ZIP。打包前检查列名、行宽和依赖。表头需要每列的定义，单位和缺失码按实际填写，不能猜测。未写入的原始输入、依赖和环境要先补齐或改做受限交接说明。

打开 `README.md` 看文件用途、执行入口和声明的复跑状态；`data-dictionary.csv` 对应 CSV 和 TSV 的列，`MANIFEST.json` 给出文件字节、哈希、结果和来源。`--verify` 检查内部一致性，另存外部压缩包哈希才能识别整包被替换。脚本不执行随包代码、不证明许可、不上传。
