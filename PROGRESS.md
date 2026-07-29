# Yenz Studio 实施进度

## 阶段 1：工作区检查与项目骨架（已完成）

- 已完成功能
  - 确认工作区为空，无既有业务代码或项目规范需要兼容。
  - 初始化 `web/` 前端工程并启动开发预览。
  - 建立 `server/`、`infra/`、`docs/`、`examples/` 目录。
  - 建立 Docker Compose、环境变量样例和密钥忽略规则。
- 运行命令
  - `npm run dev`（`web/`）
- 测试结果
  - 前端骨架成功在 `http://localhost:3000` 运行。
- 当前遗留问题
  - 业务前后端尚在实现。
- 下一阶段任务
  - 数据库、认证、项目与应用管理。

## 阶段 2：数据库、认证、项目和应用管理（已完成）

- 已完成功能
  - SQLAlchemy 2.x 数据模型覆盖用户、工作区、成员、项目、应用、版本、发布、运行、节点运行、审批、模型、工具、文件和审计日志。
  - Alembic 初始迁移，兼容 SQLite 本地开发与 PostgreSQL 容器。
  - JWT 登录、Workspace 隔离、ADMIN / EDITOR / VIEWER 权限检查。
  - 项目与应用 CRUD、软删除、种子数据和 Demo 账号。
- 运行命令
  - `alembic upgrade head`
  - `python -m app.seed`
- 测试结果
  - Demo 登录、项目列表、应用列表和文件上传接口已实际调用成功。
- 当前遗留问题
  - 前端业务页面尚未接入。
- 下一阶段任务
  - DSL、验证器与 LangGraph 编译器。

## 阶段 3：DSL、验证器与 LangGraph 编译器（已完成）

- 已完成功能
  - Pydantic Application DSL、JSON Schema、版本迁移与语义校验。
  - 15 类 MVP 节点的运行适配器。
  - 受限 Transform 表达式、HTTP SSRF 检查、文件解析与数据质量检查。
  - DSL 到 LangGraph `StateGraph` 的真实编译，支持条件边、循环和节点重试。
- 运行命令
  - `python -m compileall -q app`
  - `ruff check app tests`
- 测试结果
  - 内置数据质量 DSL 通过 Schema 与语义校验；LangGraph 已执行到审批节点。
- 当前遗留问题
  - Subworkflow MVP 当前验证并解析已发布版本，嵌套运行边界保留给隔离 Worker。
- 下一阶段任务
  - 运行记录、SSE 与人工审批。

## 阶段 4：运行记录、SSE 与人工审批（已完成）

- 已完成功能
  - PostgreSQL/SQLite 运行与节点日志，Redis 状态发布与内存降级。
  - SSE 运行事件、取消、失败恢复、节点重试、检查点持久化。
  - LangGraph `interrupt` 人工审批，批准/驳回与 `Command(resume=...)` 恢复。
  - 报告下载与输入输出脱敏。
- 运行命令
  - `uvicorn app.main:app --host 127.0.0.1 --port 8000`
- 测试结果
  - 实际完成：上传 CSV → 解析 → 质量检查 → AI → 报告 → 等待审批 → 批准 → 通知 → 成功结束。
- 当前遗留问题
  - 浏览器 UI 尚未接入该链路。
- 下一阶段任务
  - 可视化工作流编辑器与 Vibe Coding 界面。

## 阶段 5：可视化工作流编辑器（已完成）

- 已完成功能
  - React Flow 拖拽、连线、缩放、MiniMap 与按类别着色的 15 类节点库。
  - Zustand 同步画布与 DSL，右侧 Monaco 配置/DSL，底部运行日志与测试。
  - 四区 IDE 布局、深浅主题、键盘保存、加载/错误/空状态和基础响应式。
- 运行命令
  - `npm run dev`
  - `npx tsc --noEmit`
- 测试结果
  - 浏览器成功登录、打开内置应用、加载节点和边；TypeScript 严格检查通过。
- 当前遗留问题
  - 窄屏保留查看与基础操作，复杂画布建议桌面使用。
- 下一阶段任务
  - Vibe Coding 结构化 Patch。

## 阶段 6：Vibe Coding 结构化 Patch（已完成）

- 已完成功能
  - 初版本地规则引擎识别审批、删除、重命名、条件、温度、报告和驳回目标（后续已移除）。
  - DeepSeek JSON Object 结构化输出、Pydantic 校验与最多两次修复重试。
  - AI 理解、Patch 操作、风险、DSL 明细、确认/取消和确认后新版本。
- 运行命令
  - 浏览器输入“在报告生成后增加项目经理审批，驳回后回到报告节点”。
- 测试结果
  - 实际生成 `update_node` Patch，确认后画布立即更新，版本从 v1 变为 v2。
- 当前遗留问题
  - 当时的本地解析器仅是确定性 MVP 指令集；现已移除，统一由 DeepSeek 承担。
- 下一阶段任务
  - 版本、发布和 Page Schema。

## 阶段 7：版本、发布与 Page Schema（已完成）

- 已完成功能
  - 不可变版本列表、DSL 差异、复制恢复和发布版本标记。
  - 内部/公开网页与 REST API 发布、停用和重新发布。
  - 通用 Page Schema Renderer 覆盖 15 种页面组件。
  - 公开访问的受限文件、运行、SSE 和报告接口；审批保留成员权限。
- 运行命令
  - `npm run build`
- 测试结果
  - SSR 构建测试通过；端到端测试完成版本页检查和网页发布。
- 当前遗留问题
  - 公开访问者不能审批，需由工作区成员在审批中心处理。
- 下一阶段任务
  - 数据质量巡检示例。

## 阶段 8：项目数据质量巡检示例（已完成）

- 已完成功能
  - 脱敏 CSV、字段选择、缺失/重复/类型/异常检查、AI 建议和 Markdown 报告。
  - 数据负责人审批、驳回回到报告、批准后下载和发布页面。
  - Seed 自动创建示例项目、应用、版本、发布路径、模型和工具配置。
- 运行命令
  - `python -m app.seed`
- 测试结果
  - 内部与公开运行均真实执行到审批，批准后成功并可下载报告。
- 当前遗留问题
  - 示例只使用脱敏数据。
- 下一阶段任务
  - 测试、安全检查和文档。

## 阶段 9：测试、安全与文档（已完成）

- 已完成功能
  - 后端 DSL、图、条件、LangGraph、审批、Patch、权限、API、Provider 与安全测试。
  - 前端 Zustand、Patch Preview、Page Schema 组件测试和 Chromium 核心 E2E。
  - 密钥掩码、SSRF、文件限制、权限、速率限制、XSS 边界和审计检查。
  - 根 README、架构文档、DSL 文档和逐阶段进度。
- 运行命令
  - `.venv/bin/pytest`
  - `.venv/bin/ruff check app tests`
  - `npm test && npx tsc --noEmit && npm run lint && npm run build`
  - `npm run test:html`
  - `npm run test:e2e`
- 测试结果
  - 后端 13 项、前端 4 项、SSR 2 项、Chromium E2E 1 项全部通过。
- 当前遗留问题
  - 真实 DeepSeek 连接只在环境存在密钥时执行，自动化测试不消耗额度。
- 下一阶段任务
  - Docker Compose 全栈启动与最终浏览器验收。

## 阶段 10：全栈启动与最终验收（已完成）

- 已完成功能
  - 使用锁定的前后端依赖重建 Web、API、PostgreSQL、Redis 四个容器。
  - 自动执行 Alembic 迁移和 Seed，API 健康检查通过。
  - 修复画布初始缩放、发布页重复标题、快速运行 SSE 竞态、状态轮询与日志回填问题。
  - 浏览器实际完成发布应用巡检、审批暂停、批准恢复、成功状态和报告下载入口检查。
  - 生产依赖审计通过，未把密钥、认证头或敏感输入输出到前端和日志。
  - 已保存并部署 Sites 私有生产前端版本；完整 API/数据库运行仍由本地 Docker 栈提供。
- 运行命令
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `curl --fail http://localhost:8010/health`
  - `PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
  - `npm audit --omit=dev`
- 测试结果
  - 四个容器启动成功，API/PostgreSQL/Redis 健康，Web 返回 HTTP 200。
  - 后端 13 项、前端 4 项、SSR 2 项、Chromium E2E 1 项全部通过。
  - 容器 E2E 在 3.5 秒内完成登录、模板、Vibe Patch、LangGraph、审批、版本和发布链路。
  - `npm audit --omit=dev` 返回 0 个生产依赖漏洞。
- 当前遗留问题
  - 当前主机已有其他服务占用 8000，因此本次验收将 API 映射到 8010；默认 Compose 配置仍使用 8000。
  - 当时环境未配置 `DEEPSEEK_API_KEY`，真实计费连接留待后续阶段验证。
  - Subworkflow 的嵌套执行仍保留在未来隔离 Worker 边界，MVP 已实现发布版本解析与校验。
- 下一阶段任务
  - MVP 验收完成；后续可增加独立 Worker、多租户配额和公开审批身份联邦。

## 企业流程治理升级·方向一：流程 Git（已完成）

- 已完成功能
  - 新增 `branches`、`workflow_version_parents` 及版本 `branch_id`，所有应用默认
    `main`；Alembic 会把旧版本按版本号回填为 main 的线性父边。
  - 版本关系升级为 DAG：普通提交单父，合并提交双父；支持从任意历史版本拉分支、
    切换分支编辑和查看各分支头。
  - 原生三路合并以最近共同祖先为 base，按节点/边 ID 和嵌套字段自动合并；结构化
    返回同字段冲突与删除/修改冲突，支持逐条选择目标值、来源值或 API 自定义值。
  - 独立语义合并检测覆盖悬空节点/端口/配置引用、端口类型不匹配、入口不可达、
    新增非受控环和审批链断裂；语义冲突无法通过字段偏好绕过。
  - 合并结果只有在 Pydantic Schema、通用语义校验和合并语义检查全部通过后才创建
    双父版本；全程不调用外部 Git。
  - 版本 diff 改为节点/边分组的新增、删除和逐字段修改，并覆盖入口/出口及其他
    DSL 字段；Patch/保存/恢复/合并会自动生成可读变更摘要。
  - 新增规范 JSON 导出、校验导入，以及
    `server/scripts/workflow_dsl_ci.py` 的 export/validate/diff 命令。
  - 原“版本管理”页改为“版本与分支”：具备加载、错误、空状态，支持分支创建/切换、
    DAG 父信息、结构化 diff、导入导出、三路预检、逐条冲突选择和语义冲突展示。
  - README 已更新企业流程治理定位、与 OA 的边界、明确不做事项和当前可执行演示；
    架构与 DSL 文档补充分支/DAG/合并边界及冲突模型。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts && .venv/bin/pytest`
  - `cd web && npm test && npx tsc --noEmit && npm run lint && npm run build`
  - `cd web && npm run test:html && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
  - 使用全新临时 SQLite 数据库执行 `.venv/bin/alembic upgrade head` 与
    `.venv/bin/alembic current`。
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
- 测试结果
  - 后端 20 项全部通过；新增 7 项覆盖节点/边结构化 diff、不同节点自动合并、同字段
    冲突及解决、删除/修改冲突、悬空引用、类型不匹配、环、不可达、审批链断裂、
    分支切换、共同祖先、双父合并、导入拒绝、规范导出和 CLI。
  - 原有后端 13 项全部继续通过；前端 4 项、SSR HTML 2 项、Chromium E2E 1 项、
    TypeScript、ESLint 和生产构建全部通过。
  - Alembic 从初始 schema 实际升级到 `9c41f5a82d10 (head)`，确认
    `branches`、`workflow_version_parents` 和 `applications.current_branch_id` 存在。
  - 集成演示已由 API 测试实际执行：创建应用/main → 从 v1 拉 experiment → 分支各自
    提交 → 共同祖先预检 → 无冲突双父合并 → 结构化 diff → 规范导出 → 循环 DSL 导入
    被 422 拒绝。
  - Docker PostgreSQL/Redis/API/Web 四容器已用新代码重建；PostgreSQL 日志确认执行
    `6ee4c233d580 -> 9c41f5a82d10`，API 健康，浏览器 E2E 在 3.5 秒内完成原有核心链路。
- 当前遗留问题
  - 方向二至八尚未开始；README 中只开放已可实际执行的流程 Git 演示，未为后续能力
    放置空按钮或伪造结果。
  - 当前“切换分支”是应用级编辑上下文；多人同时编辑时的用户级工作区分支上下文留给
    后续协作会话设计，不影响版本 DAG、运行和发布绑定不可变版本的正确性。
- 下一阶段任务
  - 方向二：确定性影响分析器、三处自动触发位置、充分单元测试与全量回归。

## 企业流程治理升级·方向二：影响分析（已完成）

- 已完成功能
  - 新增不调用模型的 `impact_analysis.py`：支持直接比较两份 DSL，或在不要求候选图
    先通过语义校验时投影 Workflow Patch。
  - 以修改/删除/新增节点及增删改连线端点为种子，在变更前后图并集上计算全部下游；
    循环图使用已访问集合安全终止，并单独返回本次新增循环。
  - 递归扫描节点配置、变量、页面表达式和测试用例，识别对变更节点输出的引用；API
    注入该应用当前发布绑定，后续多环境表可直接替换绑定来源。
  - 结构化报告固定返回变更节点/边、受影响节点、引用、环境、测试、图问题、diff
    计数和风险原因；审批节点、新循环或波及至少 8 个节点为高风险，3–7 个为中风险，
    其余为低风险。
  - 自动嵌入三个固定时机且不设独立入口：Vibe Patch 预览、分支合并预检、发布确认
    弹窗；结构化报告在前，说明在后。
  - 发布预检与发布 POST 都重新计算影响；发布审计明细记录报告 ID 和风险等级，直接
    调 API 也不会丢失影响证据。
  - 新增复用型前端影响报告组件，覆盖加载、错误、无引用/无环境/无测试空态；修复
    小视口下 Vibe 预览越过运行面板导致确认按钮被遮挡的问题。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts && .venv/bin/pytest`
  - `cd web && npm test && npx tsc --noEmit && npm run lint && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 24 项全部通过；新增 4 组测试覆盖修改节点全下游、删除节点、添加节点、改
    连线、变量/表达式引用、测试引用、发布绑定、循环引用和低/中/高三级风险。
  - API 集成测试确认 Patch、合并、发布预检三处自动返回报告，发布 POST 返回同一
    预检报告并写入发布流程。
  - 前端 4 项、SSR HTML 2 项、TypeScript、ESLint 与生产构建全部通过。
  - Docker 四容器按最新代码重建；Chromium E2E 实际看到 Patch 影响报告和发布确认
    影响报告，随后完成原登录→Patch→运行→审批→版本→发布链路，1 项 2.6 秒通过。
- 当前遗留问题
  - 该阶段最初以 `published_apps` 作为环境绑定适配层；方向六完成后已切换为真实
    `environments/deployments` 多环境绑定，旧表仅用于兼容接口。
  - 未调用大模型生成额外说明；当前说明由报告数据确定性拼装，避免把模型输出误当作
    风险计算。若后续加入模型润色，仍必须置于结构化报告之后。
- 下一阶段任务
  - 方向三：审批意见上下文、修改后批准、超时/催办、审批人策略、中心筛选/导出和
    版本解耦提示。

## 企业流程治理升级·方向三：审批能力升级（已完成）

- 已完成功能
  - 驳回意见在 API 和所有内部审批界面强制必填；意见、审批节点、待审字段、原始输出
    和时间作为 `approval_feedback` 注入退回路径，LLM 节点显式把该字段加入提示词。
  - 支持“修改后批准”：审批中心可编辑任意 JSON 节点输出（含字符串/对象/null），
    修订值覆盖节点 `output_key` 后继续流转；任务与审计同时保留脱敏原值和修订值。
  - 审批节点支持 `FIXED_USER`、`ROLE`、`REQUESTER_SELECT` 三种指派策略；固定用户
    和发起人选择必须是当前工作区成员，ADMIN 可处理工作区内全部任务。
  - 新增节点级 `timeout_hours`（默认 72）；到期站内催办，2 倍时限标记逾期。后台
    每分钟扫描，列表读取也同步补偿扫描；催办和逾期均写审计。
  - 审批中心完成“待我审批 / 我已处理 / 已逾期”筛选，逾期置顶、加载/错误/空态、
    原输出查看、JSON 修订和完整审批留痕导出。
  - 发布预检显示运行中旧版本实例数量和“继续按旧版本执行完毕”提示；运行详情显示
    “该实例基于 vX（已有更新版本 vY）”，不改变既有实例绑定的不可变版本。
  - 新增 `c2d76f4b91aa_approval_governance.py`，为历史审批回填角色策略、72/144 小时
    时间点；SQLite 与 PostgreSQL 均验证实际升级。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts alembic && .venv/bin/pytest -q`
  - 使用既有 SQLite 和全新临时 SQLite 执行 `.venv/bin/alembic upgrade head`。
  - `cd web && npm run lint && npm test && npm run build && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 28 项全部通过；新增 4 项端到端集成测试覆盖驳回必填、反馈重新进入运行
    上下文、修改输出后的最终结果、原值/修订值审计、JSON 导出、催办、逾期、三种
    指派策略、发起人缺失拒绝、旧版本运行提示和发布旧实例计数。
  - 原有 24 项全部继续通过；前端 4 项、SSR HTML 2 项、ESLint、生产构建全部通过。
  - Alembic 从空库依次升级到 `c2d76f4b91aa (head)`；既有本地 SQLite 从方向一
    revision 升级成功；Docker PostgreSQL 也确认处于同一 head。
  - Docker API/PostgreSQL/Redis 健康，Web 正常启动；Chromium E2E 真实完成原登录、
    Patch、影响报告、LangGraph 审批、版本与发布链路，1 项 2.7 秒通过。
- 当前遗留问题
  - 催办为平台内审批状态和审计事件，不做本次明确排除的 Bot/外部渠道分发。
  - 发起人自选通过运行输入 `approval_assignees` 提交；通用 Page Schema 的成员选择
    控件可在后续表单组件扩展中增加，当前 API、DSL 和运行时均非硬编码成功。
- 下一阶段任务
  - 方向四：限定采购/报销领域的文档三趟建模、证据链/置信度、真实公开评测集和
    “新建应用”第四入口。

## 企业流程治理升级·方向四：AI 辅助流程建模（已完成）

- 已完成功能
  - “新建应用”增加第四种“AI 文档建模”入口，不增加独立顶级模块；首发领域明确
    限定为采购审批和财务报销，支持 `pdf/docx/txt/md`，空白扫描 PDF 会返回可理解
    错误。
  - 新增持久化 `document_modeling_sessions` 和 `e83a4f2c7d19` Alembic 迁移。会话
    保存原文证据段、三趟候选/确认结果、候选 Patch、校验结果与失败状态。
  - 三趟流水线均使用 `structured_output`（真实 Provider 强制
    `response_format=json_object`）和 Pydantic 校验：实体 → 基于已确认实体的步骤/
    关系 → DSL Patch；下一趟不会读取未确认候选。
  - 第三趟复用空白 DSL → Patch → Pydantic Schema → 图语义校验 → 预览；在最终人工
    确认前不创建应用、分支或版本，单趟失败不污染已有 DSL，并支持从失败趟重试。
  - 节点增加可选 `source/confidence`，边增加 `source_ref/confidence`。每条证据必须
    匹配上传文档名、页码/段落和实际存在的原文片段，片段上限 200 字；无法验证的
    幻觉引用会被拒绝。
  - 明确陈述项为高置信度，推测项为低置信度；三个确认界面都将低置信度标黄且默认
    不勾选。最终入库后可在原有节点配置面板展开“AI 依据”，所有来源的 DSL 后续治理
    语义一致。
  - 收录 5 份政府/高校官网公开采购或报销制度的相关原文快照、来源 URL、抓取日期、
    内容 SHA-256 和人工节点/边基准；评测脚本启动前校验哈希，防止语料被无声替换。
  - `server/scripts/evaluate_modeling.py` 输出真实 Provider 的逐文档和总体
    TP/FP/FN、Accuracy/Precision/Recall/F1；方法、原始来源、逐文档误差和限制如实
    写入 `docs/modeling-eval.md`。
  - README 已加入可实际执行的文档建模演示入口；架构文档补充三趟人工门禁和失败
    隔离，DSL 文档补充证据链、置信度和文档 Patch 生命周期。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts alembic && .venv/bin/pytest -q`
  - `cd server && .venv/bin/python scripts/evaluate_modeling.py --provider deepseek --output ../docs/modeling-eval-results.json`
  - 既有 SQLite、全新临时 SQLite 与 Docker PostgreSQL 分别执行
    `alembic upgrade head` / `alembic current`。
  - `cd web && npm run lint && npx tsc --noEmit && npm test && npm run build && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 33 项全部通过；新增 5 项覆盖三趟 API、最终确认前零写入、证据保留、低置信度
    过滤后语义拒绝、全部确认后创建 `main/v1`、失败隔离/重试、PDF/DOCX/TXT 解析、
    幻觉证据拒绝，以及评测哈希与精确指标回归。
  - 前端 5 项、SSR HTML 2 项、TypeScript、ESLint 与生产构建全部通过；新增组件测试
    确认低置信度默认不选且证据可展开。
  - Chromium E2E 2 项全部通过：原登录→模板→Vibe→影响→运行→审批→版本→发布链路
    继续通过；新链路真实上传公开采购制度快照，完成三趟确认，创建应用后在画布看到
    节点证据。
  - 此处早期确定性领域适配器的结果已被后续真实 DeepSeek 评测取代；当前可信数字
    统一见 `docs/modeling-eval.md` 与原始 JSON。
  - 既有 SQLite 从 `c2d76f4b91aa` 升级、全新 SQLite 从初始 revision 完整升级、
    Docker PostgreSQL 均到 `e83a4f2c7d19 (head)`；新表实际可检查。
- 当前遗留问题
  - PDF 首发依赖文本层，不做 OCR；扫描件会明确提示转换为可检索 PDF 或文本，不会
    用空内容生成流程。
  - 公开语料是官网相关条款的可复核快照，不重新分发完整制度附件；清单保留原始 URL、
    发布方、抓取日、范围和哈希。
  - 本阶段当时尚未配置付费模型密钥；后续迁移阶段已补充真实实测数字。
- 下一阶段任务
  - 方向五：不调用真实外部服务的干跑模拟、路径/审批/耗时/失败预测、画布高亮与
    “直接改正式流程失败 vs 分支治理提前发现”的对比演示。

## 企业流程治理升级·方向五：干跑模拟（已完成）

- 已完成功能
  - 编辑器“测试运行”旁新增“模拟运行”，不设顶级模块；自动保存未提交 DSL 后复用
    原底部运行面板，具备加载、错误、无结果和完整结果状态。
  - 新增确定性 `dry_run.py`：使用编译器相同的条件边求值规则，预测一条或多条路径，
    为每个条件分支返回命中/未命中及依据，并对循环设置确定性遍历保护。
  - 输入支持合成 JSON 或同一应用 `FORMAL/TEST` 历史运行的脱敏输入副本；API、UI、
    导出文件名、响应头和 JSON 正文全程标记 `模拟数据 / SIMULATED DATA`。
  - 逐节点预测返回类型、顺序、状态、依据、预计输出字段和耗时。耗时优先使用该应用
    真实 `FORMAL/TEST` 成功节点的历史均值与样本数；没有样本时明确标注“类型基线”，
    不把模拟对比记录混入统计。
  - 人工审批节点返回固定用户/角色/发起人自选的预计审批人、等待状态与节点时限；
    默认沿批准路径，也可由合成输入指定拒绝并验证回退循环。
  - 静态失败预测覆盖 Schema/语义错误、空数据、表达式错误、无命中分支、死路、循环、
    缺失子流程和外部依赖。LLM、HTTP、通知、子工作流在干跑路径中全部
    `EXTERNAL_SKIPPED`，没有调用真实服务的代码入口。
  - 模拟结果驱动 React Flow 节点/边高亮；高风险节点、审批等待节点使用独立状态，
    面板按节点展示历史/基线耗时、分支依据、审批信息、失败原因和修复建议。
  - 治理价值对比使用同一个 `delete_node` Patch：直接侧在隔离副本应用删除、沿原路径
    生成下游崩溃轨迹，并写入可从运行详情读取的 `DIRECT_FORMAL_DEMO` 真实失败记录；
    治理侧以虚拟 experiment 候选计算影响报告和干跑，在发布前返回
    `BLOCKED_BEFORE_RELEASE`。正式版本经 API 回读确认没有被演示修改。
  - README 演示路径已加入模拟运行与同一变更对比；架构和 DSL 文档补充模拟输入、
    外部调用边界、历史耗时口径和隔离失败记录。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts alembic && .venv/bin/pytest -q`
  - `cd web && npm run lint && npx tsc --noEmit && npm test && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 39 项全部通过；新增 6 项覆盖合成路径、审批预测、带标记导出、历史输入、
    历史均值/样本数、条件高低分支、审批拒绝回环、循环保护、缺失历史实例拒绝、
    同一删除影响/失败运行/正式版本不变。
  - 外部调用隔离测试同时给模型接口和 `httpx` 安装“调用即失败”的测试替身，含 LLM、
    HTTP、通知、子工作流的完整模拟路径仍通过，调用计数均为 0。
  - 前端 6 项、SSR HTML 2 项、TypeScript、ESLint 与生产构建全部通过；新增组件测试
    确认模拟标记、合成请求和逐节点预测展示。
  - Chromium E2E 3 项全部通过：原核心链路、真实公开文档三趟建模均继续通过；新增
    干跑链路实际看到节点/边高亮、下载 `SIMULATED` JSON、生成失败运行 ID，并显示
    experiment 候选在发布前拦截同一删除变更。
- 当前遗留问题
  - 类型基线是无历史样本时的保守估算，不冒充实测；UI 对每个节点明确显示来源。
  - 外部服务的真实可用性只能在后续 dev/staging 环境通过受控契约测试验证；
    干跑只报告该风险，绝不为了“验证”而偷偷发送请求。
  - `DIRECT_FORMAL_DEMO` 是带模拟标记的隔离失败运行，绑定当前不可变版本用于权限和
    调试上下文；候选 Patch 保存在运行状态中，正式版本没有被覆盖。
- 下一阶段任务
  - 方向六：`dev/staging/prod` 环境、部署审批、环境独立版本/路径/模型变量、提升和
    按环境回滚。

## 企业流程治理升级·方向六：多环境发布治理（已完成）

- 已完成功能
  - 新增 `environments`、`deployments` 及 `runs.environment_id`，所有新旧应用均有
    dev/staging/prod；新增 `f4b8d2a91c63` Alembic 迁移为已有单环境发布回填生产
    环境和生效部署记录。
  - dev 发布直接生效；staging/prod 的发布、staging→prod 提升和按环境回滚都会先
    创建 `PENDING_APPROVAL` 记录，只有 ADMIN 独立调用批准接口后才切换环境版本。
    驳回、请求、生效与审批动作均写审计。
  - 三环境各自绑定不可变版本、访问范围和含环境标识的网页/API slug；可同时运行
    不同版本。旧 `/publish` 接口保留兼容，并明确映射为 dev 直接发布，不提供绕过
    staging/prod 审批的路径。
  - 环境可选择工作区默认或指定模型提供方并保存普通 JSON 环境变量。运行时
    注入变量和 `_environment` 元数据，LLM 节点按 `Run.environment_id` 选择 Provider；
    dev、staging、prod 均默认工作区 DeepSeek 配置。
  - 环境公开运行、上传、SSE、报告和子工作流解析优先使用环境绑定；Run 同时固化
    `environment_id/version_id`，后续部署不会迁移运行中实例。
  - 发布影响报告改为目标环境维度，发布、提升、回滚前均显示该环境的旧/新版本、
    影响节点和旧版本运行实例提示。
  - 原发布页原位升级：三环境状态卡、版本选择、访问范围、模型/变量配置、影响确认、
    待审批队列、staging→prod 提升、部署历史与回滚；具备加载、错误和空状态。
  - README 演示路径和架构文档已加入多环境发布、审批、提升、回滚、Provider 与运行
    绑定边界。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts alembic && .venv/bin/pytest -q`
  - 使用全新临时 SQLite 执行 `.venv/bin/alembic upgrade head`、schema 检查；
    Docker PostgreSQL 执行 `alembic current` 和表/列检查。
  - `cd web && npm run lint && npm test && npm run build && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 42 项全部通过；新增 3 组集成测试覆盖默认三环境、dev 直发与环境公开路径、
    环境变量真实注入、DeepSeek Provider 选择、staging 审批、prod 提升、历史版本回滚、
    审计记录和 EDITOR 越权审批拒绝。
  - 原有 39 项全部继续通过；前端新增发布页组件测试，实际完成影响预检→dev 发布并
    展示环境路径。
  - 全新 SQLite 从初始 revision 完整升级到 `f4b8d2a91c63 (head)`；Docker
    PostgreSQL 同样处于该 head，实际存在环境、部署数据和 `runs.environment_id`。
  - Chromium 原 3 条 E2E 继续通过；新增 E2E 实际执行新建应用→dev 直发→staging
    提交/ADMIN 批准→staging 提升 prod/ADMIN 批准，未使用硬编码成功。
- 当前遗留问题
  - 环境变量字段用于普通配置，不承担密钥管理；API Key 仍只保存在加密的模型提供方
    记录或服务端环境中，前端不会回显密钥。
  - 方向七知识库快照尚未实现，当前环境版本只冻结 DSL 和模型/变量绑定。
- 下一阶段任务
  - 方向七：可配置切分、元数据过滤、引用脚注、发布快照和知识库管理页。

## 企业流程治理升级·方向七：知识检索增强（已完成）

- 已完成功能
  - 新增 `knowledge_documents`、`knowledge_chunks`、`knowledge_snapshots`，部署和
    运行增加 `knowledge_snapshot_id`；`a71e6c94d2bf` Alembic 迁移已覆盖 SQLite
    与 PostgreSQL。
  - 实现三种真实切分：按段落、固定长度+重叠、Markdown 标题层级；长度/重叠边界在
    API 与服务层双重校验，重切分替换活索引但不修改历史快照。
  - 确定性检索先应用文件名、文档日期、标签过滤，再以词项频率/文档频率和长度归一
    计算分数；结构化返回命中原文、分数、标题路径、日期、标签和引用，不用模型决定
    命中或分数。
  - `KNOWLEDGE_SEARCH` 运行时读取节点 DSL 的 `top_k/metadata_filters`，环境运行优先
    查询 `Run.knowledge_snapshot_id`；未冻结运行查询当前活知识库，同时兼容旧内联
    文档配置。
  - `REPORT_GENERATOR` 对知识命中生成 `[^n]` Markdown 脚注；知识问答模板升级为
    START→检索→引用回答→脚注报告→END 的实际流程。
  - 发布、提升和回滚均支持冻结知识：快照保存文档清单、SHA-256、切分参数和完整
    分块，部署及后续运行固化快照 ID。删除活文档后，冻结部署仍可复现原命中。
  - `KNOWLEDGE_SEARCH` 节点配置面板新增切分策略、长度、重叠、Top K，并从该节点进入
    应用知识库管理，不增加侧栏顶级模块。
  - 知识库管理页包含文档列表、上传、日期/标签、重新切分、组合过滤检索测试、命中
    段落/得分/引用和冻结快照历史；具备加载、错误、文档空态和零命中空态。
- 运行命令
  - `cd server && .venv/bin/ruff check app tests scripts alembic && .venv/bin/pytest -q`
  - 全新临时 SQLite 执行 `alembic upgrade head` 及表/列检查；Docker PostgreSQL
    执行真实升级。
  - `cd web && npm run lint && npm test && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 46 项全部通过；新增 4 组测试覆盖三种切分、重叠边界、上传/列表/重切分、
    文件名/日期/标签过滤、分数与引用、运行时命中、报告脚注、快照冻结、删除活文档
    后快照检索和公开运行快照绑定。
  - 原有 42 项继续通过；前端 8 项、SSR HTML 2 项、ESLint、生产构建全部通过；新增
    组件测试验证文档列表、检索得分和引用展示。
  - 全新 SQLite 与 Docker PostgreSQL 均到 `a71e6c94d2bf (head)`；容器 API 健康。
  - Chromium 原 4 条 E2E 继续通过；新增 E2E 使用真实公开采购制度快照，实际完成
    企业制度问答应用→节点内知识管理→上传/切分→检索命中→dev 发布冻结快照。
- 当前遗留问题
  - 当前检索是可解释的本地确定性词项排序，不冒充向量语义检索；中文同义词召回需要
    后续可替换检索适配器，但引用、过滤和快照契约保持不变。
  - PDF 依赖文本层，不做 OCR；扫描文档会返回明确错误。
- 下一阶段任务
  - 方向八：离线镜像包、部署/备份/升级文档和关于/授权接口与 UI 占位。

## 企业流程治理升级·方向八：企业交付能力（已完成）

- 已完成功能
  - 新增 `scripts/export-offline-bundle.sh`：在联网构建机真实构建 API/Web，拉取固定
    `postgres:17.5-alpine`、`redis:7.4.2-alpine`，打版本标签并将四个镜像导出为
    单一 tar；同时交付离线 Compose、`.env` 模板、初始化脚本、安装说明和
    `SHA256SUMS`，最终生成目录与 `.tar.gz`。
  - 导出脚本拒绝覆盖已有目标，临时工作目录由 `mktemp` 创建；`--check` 会验证全部
    源文件、占位符和 Shell 语法。真实导出过程中发现 Compose 的瞬态旧镜像 ID 问题
    后，已改为检查并标记最终 Compose 镜像名，重跑成功。
  - `offline/install-offline.sh` 在加载镜像前校验全部文件；第一次运行只生成权限为
    `600` 的 `.env` 并要求替换数据库密码/签名密钥，不覆盖已有配置。再次运行会启动
    四服务，API 自动执行 Alembic 和幂等 seed，并通过容器内真实 `/health` 后才完成。
  - 新增 `docs/deployment.md`，包含三档资源起始规格、联网/离线部署、数据库与上传卷
    备份恢复、数据库迁移约束、升级回退流程，以及服务端、Compose、授权和模型相关
    环境变量完整清单。
  - README 新增“离线环境部署”，演示路径加入交付检查和设置页核对；登录页与侧栏
    定位更新为“企业流程版本控制与治理”，明确版本、影响、模拟、审批和环境发布叙事。
  - 配置新增 `APP_VERSION`、`BUILD_TIME`、`LICENSEE`、`LICENSE_EXPIRES_AT`；默认
    License 永久有效。`GET /api/system/about` 需登录，结构化返回
    `PERPETUAL/VALID/EXPIRING/EXPIRED/CONFIG_ERROR`，无效日期不会静默当成永久授权。
  - 原“模型与工具设置”页原位新增“关于 / 授权”卡，不增加顶级模块；显示版本、构建
    时间、授权主体、到期提示及状态色，具备加载、错误、重试和窄屏布局。
- 运行命令
  - `./scripts/export-offline-bundle.sh --check`
  - `docker compose --env-file offline/.env.offline.template -f offline/docker-compose.offline.yml config --quiet`
  - 使用独立 `/tmp/yenz-offline-export.*` 目录真实执行
    `./scripts/export-offline-bundle.sh <output>`，再执行
    `shasum -a 256 -c SHA256SUMS`。
  - `cd server && .venv/bin/ruff check app tests scripts alembic && .venv/bin/pytest -q`
  - `cd web && npm test && npx tsc --noEmit && npm run lint && npm run build && npm run test:html`
  - `API_PORT=8010 API_PUBLIC_URL=http://localhost:8010 docker compose up --build -d`
  - `cd web && PLAYWRIGHT_EXTERNAL=1 npm run test:e2e`
- 测试结果
  - 后端 52 项全部通过；新增 6 个测试实例覆盖默认永久授权、有效/临期/过期边界、无效
    日期显式错误、登录门禁、离线交付物和校验脚本，原 46 项继续通过。
  - 前端 8 个测试文件、10 项测试全部通过；新增设置卡成功态与接口错误/重试测试。
    TypeScript、ESLint、生产构建和 SSR HTML 2 项全部通过。
  - Chromium 原 5 条 E2E 全部继续通过；新增第 6 条真实登录并进入设置页，核对
    `v0.8.0`、构建信息、授权主体、“永久有效”和“无需续期”。
  - 真实离线产物目录约 598 MiB、压缩包约 593 MiB；镜像 tar、Compose、环境模板、
    安装脚本、说明文件 5 项逐一通过 SHA-256 校验，不是空壳或 dry-run。
  - Docker PostgreSQL 保持 `a71e6c94d2bf (head)`；本方向不增加持久化表，无多余
    Alembic revision。升级后的 API 健康，在线关于接口返回默认永久授权。
- 当前遗留问题
  - License 是按要求提供的环境变量驱动接口和 UI 占位，不包含在线签名验证、硬件绑定
    或授权服务器；不能宣称为防篡改商业 License 系统。
  - Web 的 `NEXT_PUBLIC_API_BASE_URL` 在浏览器 bundle 构建时固化；改变外部 API 地址
    必须在联网构建机重新生成离线包，运行时只改 Web 容器变量不会重写既有 bundle。
  - 中型生产资源规格是压测前的起点，不是容量承诺；真实并发、模型时延和文档保留策略
    确定后仍需企业现场压测。
- 下一阶段任务
  - 按工程验收要求执行 a–g 完整演示链，覆盖真实文档建模、分支/Vibe、影响、模拟、
    三类合并、审批发布、失败对比和历史版本回滚，并把实际结果写入本文件。

## AI 文档建模会话恢复与超时治理（2026-07-29）

- 问题与恢复结果
  - 实际复现“第三趟抽取时返回上一页，再打开后进度消失”：服务端会话和前两趟确认
    数据仍在，但前端只持有 React 临时状态，且浏览器连接中断可能让状态停在处理中。
  - 已恢复原会话 `8e54ec32-9f71-4165-8741-c91004a56c5f`；真实 DeepSeek 第三趟
    最终生成 30 个 Patch 操作、29 个可人工选择项，候选 DSL 为 12 个节点、17 条边，
    Schema 与语义校验均通过。未替用户执行最终确认或创建应用。
- 已完成修复
  - 新增未完成建模会话列表 API，按当前用户和项目返回服务器草稿；新建应用的
    “AI 文档建模”入口展示可恢复草稿，支持刷新、返回和重新打开后继续。
  - 处理中会话每 2 秒读取服务端状态，并明确提示数据已保存；失败时只重试当前趟，
    不重复已确认的实体或流转关系。
  - 浏览器请求取消会把当前趟标记为可重试并提交数据库；成功结果强制清理历史错误，
    防止并发请求留下“READY 但显示失败”的不一致状态。
  - 建模单趟总时限新增 `MODELING_PASS_TIMEOUT_SECONDS`，默认 300 秒；超过时限停止
    当前趟的嵌套重试并保留此前结果。运行中会话禁止重复触发，服务异常遗留超过
    10 分钟后才允许恢复重试。
- 验证结果
  - 后端 54 项完整回归全部通过（包含真实 DeepSeek 连接、Vibe 与三趟文档建模）；
    其中新增 2 项覆盖未完成会话列表与按 ID 重开、浏览器取消后的可重试持久化。
    相关 Ruff 检查通过。
  - 前端 8 个测试文件、11 项测试全部通过；新增“服务器草稿恢复”组件测试。
    ESLint 与生产构建通过。
  - Docker API/Web 以 `8010/3000` 重建并健康运行；真实浏览器验证
    “登录 → 新建应用 → AI 文档建模 → 继续集团设备采购审批治理”成功进入
    “第三趟 · 确认 DSL Patch”，显示 29 项、校验通过，未执行最终人工确认。

## Vibe Patch 审批回退语义修复（2026-07-29）

- 问题与根因
  - 真实复现“100 万以上增加财务总监审批”在预览阶段失败：DeepSeek 将业务职务
    “财务总监”写入只接受 `ADMIN/EDITOR/VIEWER` 的平台权限角色，并用非规范条件描述
    驳回边，导致合法的审批回退环被误判为未受控循环。
  - 当前流程没有同名“财务预算确认”节点；原生成结果还臆造了定位锚点和重复条件节点。
- 已完成修复
  - Vibe 约束补充平台角色、`business_role`、批准/驳回条件、数值表达式和定位锚点规则；
    不存在的锚点映射到职责最接近的已有节点并明确警告，禁止为定位而臆造节点。
  - 新增确定性规范化：业务职务保留在 `business_role`，高管审批映射 `ADMIN`；中文批准/
    驳回条件转换为运行时可执行的 `approval == 'approved'/'rejected'`。
  - DeepSeek Patch 在 Schema 通过后立即执行语义校验；首次不合格会携带具体错误自动修复
    重试一次，第二次仍失败才向前端返回可理解错误。预览仍不写版本，保留人工确认门。
- 验证结果
  - 使用应用 `集团设备采购审批治理` 和用户原始指令真实调用 DeepSeek，80.3 秒返回 200；
    生成 8 个必要操作，复用 `large_approval` 作为最接近的预算确认步骤，新增金额判断与
    财务总监审批，批准/驳回条件规范，Schema/语义校验通过；仅预览，未应用 Patch。
  - 影响分析如实返回 `HIGH`：波及 10 个节点、涉及审批节点并产生 1 个受控回退环。
  - 后端完整回归 `56 passed`（含真实 DeepSeek 集成），Ruff 通过；前端 8 个测试文件、
    11 项测试全部通过。Docker API 在 `8010` 健康运行。

## 阶段 19：工程化修复与 Coze 优点集成（2026-07-29，已完成）

- 已完成功能
  - 工程化修复：重建因目录改名失效的 `.venv`；`.gitignore` 补充 `*.egg-info/`；积压修改按粒度提交；全仓版本号统一 0.9.0。
  - 测试健壮性：真实模型集成测试（`test_model_provider.py`、`test_patch.py`）加 `skipif`，CI 无密钥环境全绿（58 通过 + 2 跳过）；演示账号 `demo@yenz.ai` 仅在 dev/test 环境创建（`SEED_DEMO_DATA` + `APP_ENV` 双重门禁）。
  - 多模型 Provider 层（移植 Coze 可插拔设计）：Provider 抽象为 OpenAI 兼容层，支持 deepseek/openai/qwen/ollama/custom；新增 `LLM_*` 环境变量并保留 `DEEPSEEK_*` 兼容回退；`GET /api/model-providers/templates` 提供模板；`POST /api/model-providers/test` 通用测试接口（旧 deepseek 路径保留别名）；工作区 Provider 记录支持多 provider 类型，密钥 Fernet 加密入库。
  - 多实例安全：`DATABASE_URL` 为 Postgres 时 LangGraph checkpoint 自动切换 `AsyncPostgresSaver`（审批中断跨实例可恢复），连接失败回退本地 SQLite 并告警；审批超时扫描加 `pg_try_advisory_lock`，多实例只有一个执行扫描。
  - 语义检索：新增 `EMBEDDING_*` 配置，知识检索支持向量语义模式（余弦相似度）；未配置或调用失败时诚实回退确定性词项评分，API 响应与结果项均标注 `retrieval_mode`（SEMANTIC/TERM），不冒充向量检索；发布快照冻结机制两种模式兼容。
  - 前端：模型设置页升级为多 Provider 控制台（模板快速选择、显示名称、连接测试展示 provider 名），画布 MiniMap/Controls 确认齐备。
  - CI：新增 `.github/workflows/ci.yml`——后端 ruff + pytest（无密钥）、前端 eslint + tsc + vitest + build。
- 运行命令
  - `cd server && .venv/bin/python -m pytest tests -q`
  - `cd server && .venv/bin/ruff check app tests`
  - `cd web && npm run lint && npx tsc --noEmit && npm test && npm run build`
- 测试结果
  - 无密钥（CI 形态）：58 passed + 2 skipped（live-key 测试正确跳过）。
  - 带真实密钥全量：60 项全部通过（含真实 DeepSeek 集成，约 6 分钟）。
  - ruff：25 个问题自动修复后全通过；前端 lint/tsc/11 项单测/生产构建全部通过。
- 当前遗留问题
  - AI 文档建模精度边界不变（节点 F1 0.49 / 边 F1 0.13，见 `docs/modeling-eval.md`），维持"AI 起草、人确认"定位。
  - 文档建模仍在 API 进程内异步执行；独立 Worker（`WORKER_ENABLED` 配置项已预留）尚未实现。
  - License 仍为占位展示，无签名验证。
  - 单实例 SSE 降级（Redis 不可用时的进程内存通道）在多实例下不一致，属已知边界。
- 下一阶段任务
  - 独立 Worker 进程承载建模任务与 Subworkflow 嵌套执行。
  - 前端组件测试覆盖面扩充（当前 11 项）。
