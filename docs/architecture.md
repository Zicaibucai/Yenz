# Yenz Studio 架构

## 设计原则

Application DSL 是唯一事实来源。对话不会直接覆盖前端或后端源码；画布位置、节点
配置、表达式、页面组件、权限和测试都先进入 DSL，随后经过 Schema、语义和风险
校验。每次保存、应用 Patch、合并或回滚都会在当前分支创建新的
`workflow_versions` 记录；版本父边组成 DAG，版本不会原地覆盖。

## 组件边界

```mermaid
flowchart TB
  subgraph Browser["浏览器"]
    Editor["React Flow 编辑器"]
    Vibe["Vibe Patch 预览"]
    RuntimeUI["运行调试 / 审批"]
    Page["Page Schema Renderer"]
  end
  subgraph API["FastAPI"]
    Auth["认证与 Workspace 权限"]
    AppSvc["项目 / 应用 / 版本 / 发布"]
    DSLSvc["DSL 校验、迁移、Patch"]
    GitSvc["分支 / 三路合并 / 结构化 Diff"]
    SemSvc["合并语义冲突检测"]
    ImpactSvc["确定性影响分析"]
    DeploySvc["三环境部署 / 审批 / 提升 / 回滚"]
    KnowledgeSvc["文档切分 / 元数据检索 / 冻结快照"]
    ModelingSvc["文档解析 / 三趟受约束建模"]
    DryRunSvc["确定性干跑 / 路径与失败预测"]
    ApprovalSvc["审批指派 / 超时 / 留痕"]
    RunSvc["运行调度与 SSE"]
    ModelSvc["ModelProvider 控制面"]
  end
  subgraph Runtime["执行层"]
    Compiler["DSL → StateGraph"]
    Nodes["15 类节点适配器"]
    Checkpoint["LangGraph Checkpointer"]
  end
  Editor --> AppSvc
  Vibe --> DSLSvc
  Editor --> ModelingSvc
  ModelingSvc --> DSLSvc
  RuntimeUI --> RunSvc
  Page --> RunSvc
  AppSvc --> DSLSvc
  AppSvc --> GitSvc
  GitSvc --> DSLSvc
  GitSvc --> SemSvc
  DSLSvc --> ImpactSvc
  GitSvc --> ImpactSvc
  AppSvc --> DeploySvc
  DeploySvc --> ImpactSvc
  Editor --> KnowledgeSvc
  DeploySvc --> KnowledgeSvc
  DSLSvc --> DryRunSvc
  RunSvc --> Compiler
  RunSvc --> ApprovalSvc
  ApprovalSvc --> RunSvc
  Compiler --> Nodes
  Compiler --> Checkpoint
  Nodes --> ModelSvc
  API --> PG[("PostgreSQL")]
  RunSvc <--> Redis[("Redis / 内存降级")]
```

前端使用 Zustand 保存正在编辑的 DSL 和 React Flow 映射，TanStack Query 管理服务端
对象。拖拽和连线先同步到同一份 DSL，保存时由后端重新校验，不存在画布模型与运行
模型两套事实。

## 流程 Git 与合并边界

`branches` 保存应用、分支名、拉取基版本、头版本、状态和创建人；每个应用初始化
`main`。`workflow_versions.branch_id` 记录版本产生在哪条分支，
`workflow_version_parents` 保存有序父边：普通提交有一个父版本，合并提交有目标分支
头和来源分支头两个父版本。`applications.current_branch_id/current_version_id` 是当前
编辑上下文的兼容指针，运行和发布仍只绑定不可变版本，不绑定可移动分支头。

三路合并完全由平台实现，不调用外部 Git：

```mermaid
flowchart LR
  DAG["版本 DAG"] --> BASE["最近共同祖先 base"]
  BASE --> OD["base → 目标分支结构化差异"]
  BASE --> TD["base → 来源分支结构化差异"]
  OD --> MERGE["按节点/边 ID 与嵌套字段三路合并"]
  TD --> MERGE
  MERGE --> TEXT["字段 / 删除-修改冲突"]
  MERGE --> SEM["语义冲突"]
  TEXT --> RESOLVE["用户逐条选择"]
  RESOLVE --> SEM
  SEM --> VALIDATE["Pydantic Schema + 图语义校验"]
  VALIDATE -->|"全部通过"| COMMIT["双父合并版本"]
```

文本层允许双方修改不同节点或同一节点的不同字段自动合并；同字段不同值和一方删除、
另一方修改会返回含 base/目标/来源值的结构化冲突。语义层独立检查悬空节点与端口
引用、端口类型、入口不可达、新产生的非受控环和审批链断裂。带 `LOOP` 节点的受控环
以及明确的审批驳回边保持原运行语义；普通死锁环不能入库。

结构化 diff 按节点和边分别返回新增、删除与逐字段修改，并补充入口/出口和 DSL
其他顶层字段变化。规范化导出使用 UTF-8、排序键和两空格缩进；导入与 CI CLI 共用
服务端 Schema 和语义校验器。

## 影响分析边界

`impact_analysis.py` 是不依赖模型的确定性核心。它比较变更前后 DSL 或直接投影
Workflow Patch，在变更前后图的并集上计算修改/删除节点与连线端点的全部下游，并
递归扫描节点配置、变量、页面表达式和测试用例对变更节点输出的引用。循环图用已访问
集合终止遍历，同时单独报告本次新增的循环。

分析器接收由 API 查询出的发布绑定，输出结构化的受影响节点、引用、环境、测试、
图问题和风险。风险规则固定为：涉及审批、新增循环或波及至少 8 个节点为高风险；
波及 3–7 个节点为中风险；其余为低风险。模型不参与节点遍历、引用识别或风险分级。

影响报告没有独立顶级入口，固定嵌入三个写入门槛：

```mermaid
flowchart LR
  PATCH["Patch 预览"] --> IMPACT["确定性影响报告"]
  MERGE["合并预检"] --> IMPACT
  PUBLISH["发布确认"] --> IMPACT
  IMPACT --> STRUCT["节点 / 引用 / 环境 / 测试 / 风险"]
  STRUCT --> NARRATIVE["说明（结构化报告之后）"]
```

发布预检 API 和发布 POST 会分别计算报告；后者把报告 ID 与风险等级写入审计明细，
避免调用方绕过前端确认后完全丢失影响证据。

## AI 文档建模边界

文档建模不是独立顶级模块，而是“新建应用”的第四入口，首发只接受采购和报销领域的
`pdf/docx/txt/md`。上传文件先解析为带页码/段落号的只读证据段，随后分三趟执行：

```mermaid
flowchart LR
  DOC["公开制度文档"] --> PARSE["解析并固化证据段"]
  PARSE --> ENTITY["第一趟：实体 JSON"]
  ENTITY --> HUMAN1["人确认实体"]
  HUMAN1 --> REL["第二趟：关系 JSON"]
  REL --> HUMAN2["人确认步骤/边"]
  HUMAN2 --> PATCH["第三趟：DSL Patch JSON"]
  PATCH --> VALIDATE["Schema + 语义校验"]
  VALIDATE --> PREVIEW["证据/置信度预览"]
  PREVIEW --> HUMAN3["人最终确认"]
  HUMAN3 --> VERSION["创建应用 / main / v1"]
```

三趟均通过 `ModelProvider.structured_output` 强制 `json_object`，再用 Pydantic 校验；
下一趟只接收上一趟人工确认的数据。每个实体、步骤、节点和边都必须引用已解析的文档
名、页码/段落与不超过 200 字且确实存在于原文的片段；无法验证的引用会让本趟失败。
明确原文标为高置信度，推测项标为低置信度并在 UI 默认不选。失败只更新
`document_modeling_sessions` 的阶段和可理解错误，不能创建应用或污染已有 DSL，可从
失败趟重试。最终确认仍复用空白 DSL → Patch → Schema → 语义校验 → 版本入库链路。

## 干跑模拟边界

`dry_run.py` 读取不可变版本 DSL，在内存中预测节点状态与条件边，不提交 LangGraph
任务。输入只能是带 `模拟数据 / SIMULATED DATA` 标记的合成 JSON，或同一应用历史
运行的脱敏输入副本。模型、HTTP、通知和子工作流适配器在此路径中没有调用入口，只会
返回 `EXTERNAL_SKIPPED` 占位和需在 dev/staging 验证的风险。

```mermaid
flowchart LR
  INPUT["合成数据 / 历史输入副本"] --> ROUTE["条件边确定性求值"]
  ROUTE --> PATH["预计路径与画布高亮"]
  ROUTE --> APPROVAL["审批人 / 等待节点"]
  HISTORY["FORMAL / TEST 节点运行历史"] --> DURATION["历史均值 / 类型基线"]
  PATH --> REPORT["模拟报告"]
  APPROVAL --> REPORT
  DURATION --> REPORT
  STATIC["Schema / 语义 / 节点配置检查"] --> FAILURE["可能失败节点与原因"]
  FAILURE --> REPORT
```

历史耗时只统计真实 `FORMAL/TEST` 成功节点，不把模拟对比记录混入均值。没有样本时明确
显示节点类型基线，审批节点用配置时限作为等待估算。导出响应的文件名、响应头和 JSON
正文都带模拟标记。

治理对比对同一 `delete_node` 做两次隔离计算：直接变更侧在副本中应用删除、沿原路径
生成下游失败轨迹，并写一条 `DIRECT_FORMAL_DEMO` 的真实失败运行记录供调试页复核；
正式版本本身不被修改。治理侧把同一 Patch 作为虚拟 experiment 候选，先输出确定性
影响报告，再对候选 DSL 干跑，以 `BLOCKED_BEFORE_RELEASE` 表达发布前拦截。

## 运行状态机

```mermaid
stateDiagram-v2
  [*] --> PENDING
  PENDING --> RUNNING
  RUNNING --> WAITING_APPROVAL: LangGraph interrupt
  WAITING_APPROVAL --> RUNNING: Command(resume)
  RUNNING --> SUCCEEDED
  RUNNING --> FAILED
  FAILED --> RUNNING: 从检查点恢复
  PENDING --> CANCELLED
  RUNNING --> CANCELLED
  WAITING_APPROVAL --> CANCELLED
```

每个 `Run` 绑定一个不可变 `WorkflowVersion`。发布新版本不会迁移或重启已有实例；
发布预检显示所有运行中旧版本实例数量，运行详情同时显示绑定版本与当前最新版本。
`NodeExecutor` 在执行前后写入 `node_runs`，记录脱敏输入、输出、尝试次数、耗时和
错误。LangGraph 的
`AsyncSqliteSaver` 保留检查点；业务记录在 PostgreSQL，运行事件同时发送至 Redis，
Redis 不可用时使用进程内队列降级。

Human Approval 节点使用 LangGraph `interrupt()`。创建运行前先解析固定用户、角色或
发起人自选策略；运行暂停时把策略、待审输出、72 小时默认时限、催办时间和 2 倍时限
逾期时间固化到 `approval_tasks`。API 只允许命中指派策略的成员（或 ADMIN）决策，
然后发送 `Command(resume=...)`。

驳回意见必填，并以 `approval_feedback` 结构化字段写回状态；退回节点和后续 LLM
都读取同一运行上下文。批准可携带 `modified_output` 覆盖该审批节点声明的
`output_key`，审计同时保留脱敏后的原始值与修订值。后台确定性扫描每分钟检查一次
时限：到期生成站内催办留痕，2 倍时限标为逾期；读取审批列表时也会同步扫描，避免
后台任务短暂中断造成状态长期不更新。

## 数据模型

核心表包括 `users`、`workspaces`、`workspace_members`、`projects`、
`applications`、`branches`、`workflow_versions`、`workflow_version_parents`、
`published_apps`（旧接口兼容）、`environments`、`deployments`、`runs`、
`node_runs`、`approval_tasks`、`model_providers`、`knowledge_documents`、
`knowledge_chunks`、`knowledge_snapshots`、
`model_calls`、`document_modeling_sessions`、`tools`、`files` 和 `audit_logs`。
`approval_tasks` 还保存待审输出键、原始/修订输出、指派策略、固定用户/角色、时限、
催办和逾期时间；文档建模会话保存各趟候选/确认值、证据段、候选 Patch 与错误状态。

核心主键为 UUID。可编辑资源使用 `deleted_at` 软删除；工作流版本不可原地覆盖。
`environments` 为每个应用固化 dev/staging/prod、环境 slug、当前版本、访问方式、
模型策略和非密钥环境变量；`deployments` 以追加记录保存发布、提升、回滚及请求人、
审批人、审批状态和生效时间。环境运行通过 `runs.environment_id` 和 `version_id`
同时绑定环境上下文与不可变版本。

## 知识检索与复现边界

知识文档属于应用，不属于工作区全局池。上传的 PDF/DOCX/TXT/Markdown 先解析为文本，
再按段落、固定长度+重叠或 Markdown 标题层级生成 `knowledge_chunks`；策略参数同时
保存在知识文档索引记录和 `KNOWLEDGE_SEARCH.config.knowledge` 中。检索器使用
确定性词项分数并在排序前应用文件名、文档日期和标签过滤，不调用大模型决定命中项。

```mermaid
flowchart LR
  DOC["应用知识文档"] --> SPLIT["三种可配置切分"]
  SPLIT --> CHUNK["KnowledgeChunk + 元数据"]
  QUERY["问题 + 文件/日期/标签过滤"] --> SEARCH["确定性检索评分"]
  CHUNK --> SEARCH
  SEARCH --> CITE["命中原文 + 分数 + 引用"]
  CITE --> REPORT["Report Generator 脚注"]
  CHUNK --> SNAPSHOT["发布时只读快照"]
  SNAPSHOT --> DEPLOY["Deployment.knowledge_snapshot_id"]
  DEPLOY --> RUN["Run.knowledge_snapshot_id"]
  RUN --> SEARCH
```

发布选择冻结时，文档清单、哈希、切分配置和全部分块写入只读
`knowledge_snapshots`，部署与运行分别固化其 ID。即使活知识库随后删除、更新或重新
切分，已经发布的环境运行仍查询原快照。未冻结的运行显式查询当前活索引。模型只消费
已经返回的结构化命中，来源和分数不会被模型改写。

## ModelProvider

业务节点只调用统一的 `chat`、`structured_output`、`stream` 和
`test_connection` 接口。`DeepSeekProvider` 使用 `AsyncOpenAI` 和 OpenAI 兼容
接口。复杂任务使用 `deepseek-v4-pro`，快速文本任务使用
`deepseek-v4-flash`。结构化生成强制 JSON Object 并用 Pydantic 校验；非法输出
最多修复两次，仍失败则不修改工作流。证据链未能逐字定位时额外允许一次模型自修复，
修复后仍执行相同校验。缺少密钥时 API 拒绝启动，不存在本地 Provider 降级。运行由
环境选择工作区默认提供方或指定的 `model_provider_id`；dev、staging、prod 默认都
使用工作区 DeepSeek 配置。

## 发布架构

发布不生成新的前端工程。每个应用初始化 dev、staging、prod 三个环境，环境自己的
slug、当前版本和配置都是发布控制面的事实来源；`published_apps` 只保留给旧 API
兼容。通用
`PageSchemaRenderer` 映射 Text、Heading、Markdown、Form、TextInput、TextArea、
FileUpload、Select、Button、Table、MetricCard、Alert、JSONViewer、RunStatus 和
ApprovalCard。

```mermaid
flowchart LR
  VERSION["不可变 WorkflowVersion"] --> REQUEST["部署申请 + 发布影响报告"]
  REQUEST -->|"dev"| ACTIVE["环境当前版本"]
  REQUEST -->|"staging / prod"| ADMIN["ADMIN 审批"]
  ADMIN --> ACTIVE
  STAGING["staging 当前部署"] --> PROMOTE["提升申请"]
  PROMOTE --> ADMIN
  HISTORY["该环境历史部署"] --> ROLLBACK["回滚申请"]
  ROLLBACK -->|"dev 直接 / 其余审批"| ACTIVE
  ACTIVE --> PATH["/published/{environment-slug}"]
  ACTIVE --> RUN["Run(version_id, environment_id)"]
```

环境 slug 强制包含 dev/staging/prod 标识，因此网页和 REST API 路径互相隔离。运行
开始时把该环境普通变量与 `_environment` 元数据注入输入，并按环境模型策略选择
Provider；已经启动的实例仍继续使用原 `version_id`。公开路径使用受限 slug 作用域的
文件、运行、SSE 和报告接口；内部发布继续执行 Workspace 权限校验。人工审批无论
发布范围如何都要求登录。staging→prod 提升和 prod/staging 回滚也不会绕过审批。

## 安全边界

- JWT 身份与 Workspace 成员关系在路由依赖层校验，查询再次限定 `workspace_id`。
- API 密钥只在后端环境或加密字段中出现；查询只返回掩码。
- HTTP 节点拒绝本地、内网、保留地址与元数据服务。
- 受限表达式解释器不调用 `eval`/`exec`，API 进程不执行 Shell。
- 文件名经过清理，内容限制扩展名和大小，存储名使用 UUID。
- 请求速率按 Workspace/IP 限制，错误包含 request ID。
- 发布 Markdown 不注入 HTML；输入输出、日志和审计明细经过敏感信息掩码。

## 部署

Docker Compose 提供四个容器。API 启动顺序为 Alembic 迁移、幂等 Seed、Uvicorn；
前端等待 API 健康后启动。PostgreSQL、Redis 和上传文件分别使用命名卷。
