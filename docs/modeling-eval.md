# AI 文档建模评测

## 评测边界

本评测只覆盖首发承诺的采购审批与财务报销审批，不代表任意企业流程。5 份输入均为
政府或高校官网公开制度的原文条款快照，不是自编制度。
`examples/modeling-eval/sources.json` 保存发布方、原始 URL、抓取日期、快照范围和
SHA-256；人工标注图位于 `examples/modeling-eval/annotations/`。

公开来源：

1. [财政部《中央单位政府采购管理实施办法》](https://www.miit.gov.cn/datainfo/fgk/gytxyxxhlycsfg/zfcg/art/2020/art_f37c6d4ce43d45a79406201e79a22bbc.html)
2. [大兴安岭地区退役军人事务局采购管理制度（试行）](https://www.dxal.gov.cn/dxal/c100055/202508/c13_317706.shtml)
3. [东北石油大学政府采购管理办法（修订）](https://xxgk.nepu.edu.cn/info/1127/1501.htm)
4. [湖南人文科技学院财务报销管理办法](https://www.huhst.edu.cn/jcc/info/1992/5660.htm)
5. [上海交通大学附属中学财务报销管理办法](https://fz.sjtu.edu.cn/info/1173/25193.htm)

## 方法

脚本使用 `.env` 中配置的真实 DeepSeek API。每份文档依次执行实体抽取和关系抽取；
结构由 Pydantic 校验，证据引用必须能按页/段定位且 `excerpt` 是原文连续逐字子串。
证据不合法时，允许把完整输出和错误回送模型修复一次；仍失败的文档保留失败原因，
预测按空集合计分，不从分母剔除。

人工标注使用领域规范步骤 ID，对节点集合和有向边集合做精确匹配：

- Accuracy = TP / (TP + FP + FN)
- Precision = TP / (TP + FP)
- Recall = TP / (TP + FN)
- F1 = 2 × Precision × Recall / (Precision + Recall)

执行命令：

```bash
cd server
.venv/bin/python scripts/evaluate_modeling.py \
  --provider deepseek \
  --output ../docs/modeling-eval-results.json
```

## 2026-07-29 DeepSeek 实测

模型：`deepseek-v4-pro`。5/5 文档最终通过 Schema 与证据定位校验。完整未经修饰的
预测、人工基准、逐文档错误和哈希见
[`modeling-eval-results.json`](modeling-eval-results.json)。

| 对象 | TP | FP | FN | Accuracy | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 节点 | 28 | 52 | 6 | 0.3256 | 0.3500 | 0.8235 | 0.4912 |
| 边 | 7 | 75 | 22 | 0.0673 | 0.0854 | 0.2414 | 0.1261 |

逐文档结果：

| 文档 | 状态 | 节点 Accuracy | 边 Accuracy |
| --- | --- | ---: | ---: |
| 中央单位政府采购管理实施办法 | 成功 | 0.3158 | 0.0435 |
| 地区退役军人事务局采购管理制度 | 成功 | 0.4615 | 0.1176 |
| 东北石油大学政府采购管理办法 | 成功 | 0.2609 | 0.0370 |
| 湖南人文科技学院财务报销管理办法 | 成功 | 0.3333 | 0.0870 |
| 上海交通大学附属中学财务报销管理办法 | 成功 | 0.3077 | 0.0714 |

## 解读与限制

节点 Recall 为 0.8235，说明大部分人工基准步骤能被覆盖；但 Precision 只有 0.3500。
模型倾向于把人工基准中的粗粒度节点拆成金额判断、多人审批、合同、付款、归档等更细
步骤。精确集合评分将这些细步骤记为 FP，并使边的端点与基准不一致，因此边 Accuracy
只有 0.0673。这不是可对外宣称的高准确率。

样本只有 5 份且领域很窄，不能外推到其他企业流程。当前结果支持“AI 起草、人确认”
定位，不支持全自动入库；演示时必须展示证据、置信度和人工删改。真实运行还观察到
明显长尾延迟，长文建模应使用至少 120 秒模型超时，后续宜迁移到后台任务。
