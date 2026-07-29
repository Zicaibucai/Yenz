# 燕子 Yenz Studio

企业流程的版本控制与治理系统。程序员改代码有 Git，企业改流程同样需要分支、合并、
影响判断、验证、审批、追溯和按环境交付。Yenz Studio 以 Application DSL 为唯一事实
来源，让 AI 文档起草、React Flow 拖拽和 Vibe Coding 产生的流程在进入版本库后受到
完全相同的治理。

钉钉审批和传统 OA 解决的是“单条审批流在线化”，是流程执行器；Yenz Studio 是其上方
的流程治理层，负责版本、影响和追溯，不与 OA 争夺执行场景。平台明确不做多 Agent
自主开会式协作、插件市场、Bot 渠道分发，也不允许流程文档在无人确认时全自动入库。

当前仓库是一个可运行平台。原有工作流编辑、结构化 Patch、LangGraph 运行、人工审批、
发布能力保持不变；流程 Git 已支持原生分支、版本 DAG、确定性三路合并、语义冲突、
结构化 diff 和 DSL CI，变更门禁已接入确定性影响分析与可追溯审批治理。“新建应用”
的第四入口可从公开采购/报销制度文档生成带证据链的待确认草稿。没有模型密钥时 API
拒绝启动，所有 AI 能力统一调用真实模型 API（DeepSeek、OpenAI、Qwen、Ollama 等 OpenAI 兼容端点）。发布治理内置 dev、staging、prod
三个环境：开发环境可直接发布，预发布和生产环境必须经 ADMIN 审批，各自独立绑定
不可变版本、模型和环境变量。

## 一键启动

前置条件：Docker Desktop / Docker Compose。

首次启动前必须复制 `.env.example` 为 `.env` 并填写 `LLM_API_KEY`（或旧版 `DEEPSEEK_API_KEY`）。启动会自动
执行 Alembic 迁移并写入演示数据：

```bash
cp .env.example .env
chmod 600 .env
docker compose up --build
```

- 产品页面：<http://localhost:3000>
- API 文档：<http://localhost:8000/docs>
- 健康检查：<http://localhost:8000/health>
- 内置发布页：<http://localhost:3000/published/project-data-quality>
- Demo 邮箱：`demo@yenz.ai`
- Demo 密码：`Yenz123!`

如果主机的 8000 端口已被占用，可显式改用其他 API 端口：

```bash
API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build
```

停止服务：

```bash
docker compose down
```

如需清空容器数据，可显式执行 `docker compose down -v`。该命令会删除数据库、
Redis 和上传文件卷，请只在确认不需要这些数据时使用。

## 模型 Provider 配置

平台通过统一的 OpenAI 兼容 Provider 层接入模型，支持 DeepSeek、OpenAI、
通义千问（DashScope 兼容模式）、Ollama 及任何自建兼容网关。复制环境变量样例
并填写密钥，密钥只由 FastAPI 读取：

```bash
cp .env.example .env
```

```dotenv
# 新版统一变量（推荐）
LLM_PROVIDER=deepseek            # deepseek | openai | qwen | ollama | custom
LLM_API_KEY=
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-v4-pro
LLM_FAST_MODEL=deepseek-v4-flash
LLM_TIMEOUT_SECONDS=120
MODELING_PASS_TIMEOUT_SECONDS=300

# 旧版 DEEPSEEK_* 变量继续有效（LLM_API_KEY 为空时回退）
DEEPSEEK_API_KEY=
```

未提供 `LLM_API_KEY`（或旧版 `DEEPSEEK_API_KEY`）时 API 会拒绝启动，不存在本地
模型降级。前端不包含任何 `NEXT_PUBLIC_*_API_KEY`；模型设置页只显示掩码，并通过
`POST /api/model-providers/test` 在后端测试连接。工作区与每个环境
（dev/staging/prod）都可以绑定独立 Provider 记录，密钥经 Fernet 加密入库。
文档建模每一趟默认最多运行 300 秒；超时只会把当前趟标记为可重试，已上传文档和
此前人工确认结果仍会保留。

### 语义检索（可选）

配置 OpenAI 兼容 Embedding 端点后，知识检索自动切换为向量语义模式：

```dotenv
EMBEDDING_BASE_URL=https://api.deepseek.com
EMBEDDING_API_KEY=
EMBEDDING_MODEL=deepseek-embedding
```

未配置或调用失败时，检索诚实回退到确定性词项评分，API 响应中的
`retrieval_mode` 字段（`SEMANTIC` / `TERM`）始终标明实际使用的模式，
不会把词项评分冒充为向量检索。

### 多实例部署

`DATABASE_URL` 指向 PostgreSQL 时，LangGraph checkpoint 自动使用共享的
Postgres 存储（审批中断可跨实例恢复），审批超时扫描通过 pg 咨询锁保证只有
一个实例执行；checkpoint 连接失败会回退本地 SQLite 并输出警告日志（此时
运行不可跨实例恢复）。SSE 事件经 Redis 广播，Redis 不可用时降级为进程内
（仅单实例有效）。

## 离线环境部署

在可联网的构建机生成自包含离线包：

```bash
./scripts/export-offline-bundle.sh
```

产物包含 API、Web、PostgreSQL、Redis 四个 Docker 镜像 tar、环境变量模板、Compose、
初始化/健康检查脚本、离线安装说明与 SHA-256 清单。复制到隔离服务器并解压后执行
`./install-offline.sh`；首次运行会生成 `.env` 并要求替换数据库密码和签名密钥，已有
配置不会被覆盖。资源规格、备份恢复、升级回退和环境变量全清单见
[`docs/deployment.md`](docs/deployment.md)。

设置页“关于 / 授权”从服务端显示版本、构建时间与 License 状态。默认永久有效；可用
`APP_VERSION`、`BUILD_TIME`、`LICENSEE`、`LICENSE_EXPIRES_AT` 控制展示，到期时间使用
ISO 8601 UTC。

## 当前演示路径

1. 使用 Demo 账号登录，点击“新建应用 → AI 文档建模”。
2. 选择“采购审批”或“财务报销”，上传
   [`examples/modeling-eval/documents`](examples/modeling-eval/documents) 中带公开
   来源登记的制度原文快照。第一趟确认角色、金额阈值、系统和文档类型；低置信度项
   标黄且默认不选。
3. 第二趟确认步骤与有向关系，第三趟查看 Schema/语义校验后的 DSL Patch。展开
   “查看 AI 依据”核对文档名、页码/段落和原文；只有点击“人工确认并创建应用版本”
   才生成应用、`main` 和 `v1`。评测方法和如实结果见
   [`docs/modeling-eval.md`](docs/modeling-eval.md)。
4. 在新流程或“项目数据质量巡检应用”中输入“在报告生成后增加项目经理审批，驳回后
   回到报告节点”。
5. 打开“版本与分支”，从任意版本创建 `experiment`，切换后继续编辑；保存只推进该
   分支的头版本。
6. 在 `experiment` 用 Vibe Coding 修改流程，先检查确定性影响报告中的下游节点、
   引用、绑定环境、测试与风险等级，再确认结构化 Patch。
7. 点击“测试运行”旁的“模拟运行”，选择带全程标记的合成数据或历史输入副本；检查
   预计路径和分支依据、审批人/等待点、历史均值或类型基线耗时、可能失败节点。画布
   会高亮预测节点和边，导出 JSON 文件名与内容都包含 `SIMULATED` 标记。
8. 在模拟面板选择一个中间节点并运行“治理对比演示”。左侧会在隔离副本实际应用同一
   删除并写入 `DIRECT_FORMAL_DEMO` 失败运行记录；右侧用 experiment 候选的影响分析
   和干跑在发布前拦截。正式版本不会为了演示而被破坏。
9. 分别在 `main` 和 `experiment` 修改不同节点，在合并影响报告后自动合并；再让
   双方修改同一节点同一字段，逐条选择目标或来源值。
10. 制造“一个分支删除节点、另一个分支新增对该节点输出的引用”，查看独立的
   `DANGLING_REFERENCE` 语义冲突；语义冲突不能用字段偏好绕过。
11. 查看按节点/边分组的结构化 diff，导出规范 JSON，或用 CLI 在流水线中校验并生成
   diff 报告。
12. 点击“测试运行”，在 `WAITING_APPROVAL` 状态填写驳回意见，让意见作为
   `approval_feedback` 回流；也可直接编辑待审节点输出后批准，原值和修订值都会进入
   审批留痕。
13. 在审批中心切换“待我审批 / 我已处理 / 已逾期”，导出 JSON 留痕；发布前再审阅
    影响报告和仍绑定旧版本的运行实例数量。既有实例继续按启动时的不可变版本完成。
14. 打开原“发布”页查看 dev、staging、prod 三张环境状态卡。选择 dev 和目标版本，
    审阅自动生成的影响报告后直接发布；环境路径和 REST API 均包含 `-dev` 标识。
15. 切换到 staging，分别配置工作区默认/指定 DeepSeek 提供方和 JSON 环境变量。提交发布
    后版本不会立即生效，使用 ADMIN 的“审批并生效”完成预发布绑定。
16. 切换到 prod，执行“从 staging 提升到 prod”；提升仍会生成独立部署申请和影响
    报告，ADMIN 审批后才改变生产环境当前版本。三环境可同时运行不同版本。
17. 创建并发布新版本后，在部署历史选择旧版本“回滚”。回滚不是改写历史，而是新的
    `ROLLBACK` 部署记录；staging/prod 回滚同样必须审批并写入审计日志。
18. 新建“企业制度问答”应用，选择画布中的 `KNOWLEDGE_SEARCH` 节点，在配置面板设置
    按段落、固定长度+重叠或 Markdown 标题层级切分，然后进入“管理文档与测试检索”。
19. 上传 PDF/DOCX/TXT/Markdown，填写日期和标签；在知识库管理页重新切分，并用
    文件名、日期、标签组合过滤执行检索测试，核对命中原文、分数和 `[1]` 来源。
20. 运行知识问答流程，`REPORT_GENERATOR` 会把检索引用渲染为 Markdown 脚注。发布时
    保持“冻结知识库快照”勾选；删除或重切分活文档后，该部署的新运行仍使用已冻结
    分块，可通过部署历史中的“已冻结知识”标识复核。
21. 打开“模型与工具设置 → 关于 / 授权”，核对版本、构建时间和 License 提示；执行
    `./scripts/export-offline-bundle.sh --check` 验证离线交付源，再按
    [`docs/deployment.md`](docs/deployment.md) 在隔离环境安装。

示例数据位于 [`examples/project-ledger.csv`](examples/project-ledger.csv)，不含真实企业
信息。

## 架构

```mermaid
flowchart LR
  UI["React / React Flow / Monaco"] --> API["FastAPI API"]
  UI <-->|"SSE"| RT["运行观测"]
  API --> DSL["Application DSL"]
  API --> GIT["分支 / 版本 DAG / 三路合并"]
  GIT --> DSL
  GIT --> PG
  DSL --> COMP["LangGraph 编译器"]
  COMP --> LG["LangGraph + Checkpoint"]
  LG --> PG["PostgreSQL"]
  LG --> REDIS["Redis 事件与状态"]
  API --> MP["ModelProvider"]
  MP --> DS["DeepSeek OpenAI-compatible"]
```

- `web/`：Next/React TypeScript 严格模式、Tailwind、React Flow、Zustand、
  TanStack Query、Zod、Monaco、Lucide。
- `server/`：FastAPI、Pydantic、SQLAlchemy 2、Alembic、LangGraph、Redis、pytest。
- `docker-compose.yml`：前端、API、PostgreSQL、Redis 四个独立服务。
- `docs/architecture.md`：运行、持久化、权限与安全边界。
- `docs/dsl.md`：DSL、Patch、校验、迁移和节点语义。
- `PROGRESS.md`：逐阶段命令、测试和遗留边界。

## 本地开发

后端：

```bash
cd server
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload
```

前端：

```bash
cd web
npm ci
npm run dev
```

本地默认使用 `server/storage/yenz.db` 和内存事件通道；Docker Compose 使用
PostgreSQL 与 Redis。本地 API 同样要求 `.env` 中存在有效模型密钥。

## 测试与质量

```bash
cd server
.venv/bin/pytest
.venv/bin/ruff check app tests
```

```bash
cd web
npm test
npx tsc --noEmit
npm run lint
npm run build
npm run test:html
npm run test:e2e
npm audit --omit=dev
```

端到端测试真实执行：登录 → 模板创建 → Vibe Patch → LangGraph 运行 → 人工审批 →
成功 → 版本 → 发布。真实模型集成测试会调用 DeepSeek 并产生额度消耗；纯单元测试仍
使用隔离的 SDK 传输替身验证超时、错误分类和重试，不会形成产品运行降级路径。

审批治理 API 包括：

- `GET /api/approvals?scope=pending|processed|overdue`：按当前用户的指派和处理记录筛选，
  逾期任务置顶；
- `POST /api/approvals/{id}/reject`：驳回意见必填，结构化反馈随退回分支继续流转；
- `POST /api/approvals/{id}/approve`：可携带 `modified_output`，以修订值继续运行；
- `GET /api/approvals/export`：导出任务、催办、逾期与原始/修订输出的 JSON 留痕；
- `GET /api/apps/{id}/publish/impact`：除影响报告外返回仍绑定旧版本的运行实例数量。

## API 与 DSL

FastAPI 自动生成 OpenAPI 文档。DSL JSON Schema 可通过登录后访问
`GET /api/apps/dsl/schema`；`GET /api/apps/{id}/dsl` 是导出，
`PUT /api/apps/{id}/dsl` 是校验后导入/保存。

流程 Git API 包括：

- `GET/POST /api/apps/{id}/branches`：列出分支、从任意版本拉分支；
- `POST /api/apps/{id}/branches/{branch_id}/switch`：切换当前编辑分支；
- `POST /api/apps/{id}/merge/preview`：共同祖先三路预检与结构化冲突；
- `POST /api/apps/{id}/merge`：仅在 Schema 与语义校验均通过后创建双父合并版本；
- `GET /api/apps/{id}/versions/diff`：节点/边/流程级结构化差异；
- `GET /api/apps/{id}/dsl/export` 与 `POST /api/apps/{id}/dsl/import`：规范导出和
  校验后导入。

CI 示例：

```bash
cd server
.venv/bin/python scripts/workflow_dsl_ci.py export workflow.json normalized.json
.venv/bin/python scripts/workflow_dsl_ci.py validate normalized.json
.venv/bin/python scripts/workflow_dsl_ci.py diff base.json normalized.json -o diff-report.json
```

所有错误统一为：

```json
{
  "error": {
    "code": "HTTP_422",
    "message": "请求失败原因",
    "details": null,
    "request_id": "uuid"
  }
}
```

## 安全说明

- 工作区资源在查询条件中隔离；角色为 ADMIN、EDITOR、VIEWER。
- 密钥使用 Fernet 加密保存，日志、节点输入输出和错误自动掩码。
- HTTP 节点拒绝 localhost、内网、保留地址和云元数据地址。
- Transform 只支持路径、`len/upper/lower`、数字、布尔和字符串，不执行
  Python、Shell 或浏览器脚本。
- 文件限制类型和大小；公开发布仅允许 CSV/XLSX，并受基础速率限制。
- 发布页 Markdown 以安全纯文本渲染，避免未清洗 HTML/XSS。
- 登录、发布、回滚、审批和模型配置写入审计日志。

## MVP 边界

15 种节点均有运行适配器。`Subworkflow` 在本 MVP 中解析并验证已发布子工作流版本，
但嵌套执行保持在隔离 Worker 边界，避免 API 进程递归失控；任意 Python/Shell
沙箱默认不存在。公开访问者可以上传、运行、查看 SSE 与下载成功报告，但人工审批
只能由已登录的工作区成员在审批中心完成。
