# Application DSL

## 目标

DSL 连接自然语言、可视化画布、运行时和发布页，是唯一事实来源。当前 Schema 版本
为 `1.0`。Pydantic 模型位于 `server/app/domain/dsl.py`，前端 Zod 模型位于
`web/src/lib/types.ts`，JSON Schema 由 `GET /api/apps/dsl/schema` 生成。

## 顶层结构

```json
{
  "schema_version": "1.0",
  "application": {},
  "workflow": {
    "entry": "start",
    "exits": ["end"],
    "nodes": [],
    "edges": []
  },
  "variables": [],
  "page_schema": {},
  "permissions": {},
  "tests": [],
  "metadata": {}
}
```

- `application`：名称、说明、图标、状态和应用类型。
- `workflow`：节点、边、唯一入口与一个或多个出口。
- `variables`：application/environment/secret 三种作用域。
- `page_schema`：通用发布页组件及 single/two-column 布局。
- `permissions`：运行、编辑、审批允许的角色。
- `tests`：输入与 equals/contains/exists/gte/lte 断言。
- `metadata`：创建/更新时间、创建人、版本号和变更说明。

## 节点

```json
{
  "id": "quality_check",
  "type": "DATA_QUALITY",
  "name": "检查数据质量",
  "position": { "x": 540, "y": 220 },
  "inputs": [{ "name": "state", "data_type": "object" }],
  "outputs": [{ "name": "state", "data_type": "object" }],
  "config": {
    "checks": ["missing", "duplicate", "type", "outlier"]
  },
  "source": {
    "document_name": "政府采购内控制度.txt",
    "page": null,
    "paragraph": 12,
    "excerpt": "采购需求部门负责提出采购申请并履行内部审核程序。"
  },
  "confidence": "high",
  "retry": 0,
  "timeout_seconds": 60,
  "disabled": false
}
```

`source` 和 `confidence` 是 AI 文档建模生成节点的可选治理元数据。`source` 必须包含
文档名、段落号、可选页码和不超过 200 字的原文片段；服务端还会确认片段确实存在于
上传文档。`confidence` 只能是 `high` 或 `low`。拖拽和 Vibe Coding 产生的节点可以
不携带这两个字段，进入版本库后在分支、影响分析、运行和发布中与 AI 节点完全等价。

| 类型 | 运行语义 |
| --- | --- |
| START / END | 定义输入与最终输出 |
| LLM | ModelProvider 的复杂/快速模型调用 |
| PROMPT_TEMPLATE | 安全模板变量替换 |
| CONDITION | 计算状态并选择条件边 |
| TRANSFORM | 受限 JSON 表达式 |
| HTTP_REQUEST | 带 SSRF 防护的外部请求 |
| KNOWLEDGE_SEARCH | 应用文档切分、元数据过滤、确定性检索与引用 |
| FILE_PARSER | CSV/XLSX 解析 |
| DATA_QUALITY | 缺失、重复、类型和简单异常检查 |
| HUMAN_APPROVAL | LangGraph interrupt 暂停与恢复 |
| REPORT_GENERATOR | Markdown/结构化报告 |
| NOTIFICATION | 站内通知事件 |
| LOOP | 有最大次数限制的数组循环 |
| SUBWORKFLOW | 解析发布版本；执行边界保留给隔离 Worker |

### 人工审批配置与反馈

```json
{
  "id": "approval",
  "type": "HUMAN_APPROVAL",
  "name": "财务审批",
  "position": {"x": 800, "y": 220},
  "config": {
    "assignee_type": "ROLE",
    "assignee_role": "EDITOR",
    "timeout_hours": 72,
    "output_key": "report",
    "reject_target": "report"
  }
}
```

`assignee_type` 支持 `FIXED_USER`、`ROLE`、`REQUESTER_SELECT`。固定用户必须填写
工作区成员 ID；角色支持 ADMIN/EDITOR/VIEWER；发起人自选要求运行输入提供
`approval_assignees.<node_id>`。`timeout_hours` 为节点级整数，默认 72；到期催办，
2 倍时限标记逾期。`output_key` 指定批准时可修订并继续流转的数据字段。

驳回意见不能为空。恢复运行后，退回路径收到以下结构化上下文，LLM 节点会把它作为
必须处理的修订依据，而不是只把意见留在审批记录里：

```json
{
  "approval_feedback": {
    "decision": "rejected",
    "comment": "请补充预算异常原因",
    "approval_node_id": "approval",
    "output_key": "report",
    "previous_output": "# 原始报告",
    "rejected_at": "2026-07-29T02:00:00+00:00"
  }
}
```

批准接口可显式传入 `modified_output`（包括 JSON `null`）；运行时用该值覆盖
`output_key` 后继续，审批留痕同时保存原始值、修订值、处理人和意见。

### 知识检索配置与引用

```json
{
  "id": "search",
  "type": "KNOWLEDGE_SEARCH",
  "name": "检索采购制度",
  "position": {"x": 320, "y": 180},
  "config": {
    "knowledge": {
      "split_strategy": "MARKDOWN_HEADING",
      "chunk_size": 800,
      "overlap": 100,
      "top_k": 5,
      "metadata_filters": {
        "file_names": ["采购制度.md"],
        "date_from": "2025-01-01",
        "date_to": "2026-12-31",
        "tags": ["采购", "审批"]
      }
    }
  }
}
```

`split_strategy` 为 `PARAGRAPH`、`FIXED` 或 `MARKDOWN_HEADING`；固定长度限制
100–4000，`overlap` 必须小于长度。节点输出 `knowledge_results`，每项包含原文、
确定性分数、文件名、日期、标签、标题路径和 `citation`。`REPORT_GENERATOR` 设置
`render_citations: true` 时会将命中项渲染为 `[^1]` Markdown 脚注。

切分与过滤参数属于 DSL，文档内容和分块属于应用知识库。部署选择冻结知识库时，
`Deployment` 与之后创建的 `Run` 都绑定同一个只读快照；活文档后续变化不会改变该
运行的检索结果。快照不是新的 DSL 来源，也不会绕过版本的 Schema/语义校验。

## 边与条件

```json
{
  "id": "e-approval-approved",
  "source": "approval",
  "target": "notify",
  "condition": "approval == 'approved'",
  "label": "批准",
  "source_ref": {
    "document_name": "政府采购内控制度.txt",
    "page": null,
    "paragraph": 18,
    "excerpt": "采购事项经审批后进入组织实施环节。"
  },
  "confidence": "high"
}
```

条件支持 `==`、`!=`、`>`、`>=`、`<`、`<=`。条件节点至少需要两个带条件的出边，
审批驳回目标必须引用现有节点。由于 `source` 已表示边的起点节点 ID，边的证据字段
命名为 `source_ref`；约束与节点 `source` 相同。

### 文档建模 Patch

文档建模固定经过“实体 → 已确认实体上的流转关系 → DSL Patch”三趟约束 JSON 输出。
低置信度实体、步骤、关系和 Patch 项默认不选；每趟人工确认后才为下一趟提供输入。
第三趟候选结果会应用到空白 DSL 并完成 Schema 与语义校验，但此时仍不是版本；只有
最终人工确认才创建应用、默认 `main` 分支和 `v1`。任一趟 Pydantic、证据链或语义
校验失败都不会写入版本库，可从失败趟重试。

## 受限 Transform

允许 `$.quality_summary.score`、`len($.issues)`、`upper($.name)`、
`lower($.name)`、数字、布尔值和单/双引号字符串。不允许任意函数、属性调用、
Python、JavaScript、Shell 或文件系统访问。

## 结构化 Patch

```json
{
  "operations": [
    {
      "op": "update_node",
      "node_id": "approval",
      "changes": {
        "name": "项目经理审批",
        "config": { "reject_target": "report" }
      }
    }
  ],
  "summary": "更新审批节点并设置驳回目标",
  "warnings": []
}
```

支持 `add_node`、`add_edge`、`delete_node`、`delete_edge`、`update_node` 和
`update_edge`。

```mermaid
flowchart LR
  NL["自然语言"] --> SUMMARY["当前 DSL 摘要"]
  SUMMARY --> PATCH["结构化 Patch"]
  PATCH --> SCHEMA["Pydantic Schema"]
  SCHEMA --> SEM["图语义校验"]
  SEM --> RISK["风险检查"]
  RISK --> PREVIEW["预览"]
  PREVIEW --> CONFIRM["用户确认"]
  CONFIRM --> APPLY["应用 Patch"]
  APPLY --> VERSION["新版本"]
  VERSION --> COMPILE["重新编译"]
```

模型返回非法 JSON、包含非法字段或导致图不连通时，现有版本保持不变。

每次 Patch 应用后，服务端会比较父版本和候选版本，自动生成可读变更摘要。摘要按
“新增/删除/修改节点、边和流程级字段”组织，不依赖大模型，也不会只保存原始指令。

Patch 预览还会对变更前后图做确定性影响分析：修改/删除节点和连线端点作为起点，在
前后图并集上计算全部下游；扫描节点配置、变量、页面表达式和测试对变更节点输出的
引用，并附带当前发布绑定。报告按节点数、审批节点和新增循环分为低/中/高风险。
这一计算不调用模型，结构化报告始终显示在自然语言说明之前。

### 干跑投影

干跑不产生新的 DSL 字段，也不创建工作流版本。服务端读取当前分支头的不可变 DSL，
用合成数据或历史输入副本确定性求值条件边，返回路径、逐节点预测、审批等待、耗时来源
和可能失败项。模型、HTTP、通知和子工作流不会执行。报告固定包含：

```json
{
  "marker": "模拟数据 / SIMULATED DATA",
  "is_simulation": true,
  "external_calls_executed": false,
  "predicted_paths": [],
  "expected_approvals": [],
  "node_predictions": [],
  "possible_failures": []
}
```

治理对比使用普通 `delete_node` Patch 的同一语义，但只在隔离副本和虚拟分支候选上
投影；不会绕过 `PUT /dsl`、导入或合并的 Schema/语义门禁。

## 版本 DAG、结构化 Diff 与三路合并

每个应用有默认 `main` 分支。普通版本记录一个父版本，合并版本记录目标分支头与来源
分支头两个父版本，因此版本关系是 DAG 而不是单链。分支只移动自己的头指针；运行和
发布仍绑定具体版本 ID。

结构化 diff 的稳定输出模型为：

```json
{
  "nodes": {
    "added": [],
    "removed": [],
    "modified": [
      {
        "id": "approval",
        "name": "项目经理审批",
        "changes": [
          {
            "field": "config.reject_target",
            "before": "end",
            "after": "report"
          }
        ]
      }
    ]
  },
  "edges": {"added": [], "removed": [], "modified": []},
  "workflow_changes": [],
  "document_changes": [],
  "counts": {},
  "empty": false
}
```

三路合并先从版本 DAG 找最近共同祖先 `base`，再按节点/边 ID 和嵌套字段比较目标分支
（`ours`）与来源分支（`theirs`）。双方改不同节点或不同字段自动合并；同字段产生
不同值、一方删除而另一方修改会返回文本冲突：

```json
{
  "id": "b94c0b8b6cd8f814",
  "category": "TEXT",
  "conflict_type": "FIELD",
  "entity_type": "node",
  "entity_id": "approval",
  "node_id": "approval",
  "field": "config.assignee_role",
  "base_value": "MANAGER",
  "ours_value": "FINANCE",
  "theirs_value": "LEGAL",
  "resolved": false
}
```

用户按冲突 ID 选择 `ours`、`theirs` 或 API 级 `custom` 值后重新预检。字段冲突解决后
仍必须通过独立语义冲突检测；语义冲突不能通过偏好选择绕过：

```json
{
  "id": "6c48ef67c02e2d6a",
  "category": "SEMANTIC",
  "semantic_type": "DANGLING_REFERENCE",
  "node_id": "report",
  "edge_id": null,
  "field": "config.source_node_id",
  "message": "节点 report 引用了不存在的节点 extract",
  "details": {"referenced_node_id": "extract"}
}
```

`semantic_type` 包括 `DANGLING_REFERENCE`、`TYPE_MISMATCH`、`CYCLE`、
`ENTRY_UNREACHABLE`、`APPROVAL_CHAIN_BROKEN`、`SCHEMA` 和兜底 `VALIDATION`。
只有文本冲突全部解决，且 Schema 与语义冲突均为空时，合并版本才会入库。

## 语义校验与迁移

验证器检查唯一 Start、至少一个 End、entry/exits、边与配置引用、端口存在及类型、
可达性、非受控环、条件分支、审批下游和审批驳回目标。显式 `LOOP` 控制环与审批驳回
边保持可用。`migrate_dsl()` 可把 `0.9` 补齐权限并迁移到 `1.0`，未知版本会被拒绝。

`GET /api/apps/{id}/dsl` 导出完整 JSON，`PUT /api/apps/{id}/dsl` 先迁移、Schema
校验和语义校验，再创建新版本；不会覆盖旧版本。

`GET /api/apps/{id}/dsl/export` 输出排序键、两空格缩进、UTF-8 的规范 JSON；
`POST /api/apps/{id}/dsl/import` 只有在 Schema 与语义校验通过后才在当前分支创建
版本。`server/scripts/workflow_dsl_ci.py` 在 CI 中复用相同校验与结构化 diff。

## Page Schema

支持 Text、Heading、Markdown、Form、TextInput、TextArea、FileUpload、Select、
Button、Table、MetricCard、Alert、JSONViewer、RunStatus、ApprovalCard。发布渲染器
按 DSL 顺序映射组件，Markdown 按安全纯文本输出。
