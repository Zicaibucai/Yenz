"use client";

import Editor from "@monaco-editor/react";
import {
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  Beaker,
  Bot,
  Braces,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleStop,
  Clock3,
  CloudUpload,
  Code2,
  Database,
  FileInput,
  FileText,
  GitBranch,
  History,
  LoaderCircle,
  MessageSquareCode,
  Network,
  Play,
  Plus,
  Route,
  Save,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  TableProperties,
  Webhook,
  Workflow,
  X,
  XCircle,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";

import {
  Badge,
  Button,
  Card,
  ErrorNotice,
  Field,
  Input,
  LoadingBlock,
  Textarea,
  cn,
} from "../../components/ui";
import { backend } from "../../lib/api";
import type {
  Application,
  DryRunReport,
  ImpactReport,
  NodeRun,
  NodeType,
  Run,
  WorkflowPatch,
} from "../../lib/types";
import {
  NODE_LABELS,
  type CanvasNodeData,
  useEditorStore,
} from "../../store/editor";
import { statusLabel, statusTone } from "../workspace/Workbench";
import { DryRunPanel } from "./DryRunPanel";
import { PatchPreview } from "./PatchPreview";

const NODE_GROUPS: Array<{
  label: string;
  items: Array<{ type: NodeType; icon: typeof Workflow }>;
}> = [
  {
    label: "AI 与内容",
    items: [
      { type: "LLM", icon: Bot },
      { type: "PROMPT_TEMPLATE", icon: MessageSquareCode },
      { type: "KNOWLEDGE_SEARCH", icon: Database },
      { type: "REPORT_GENERATOR", icon: FileText },
    ],
  },
  {
    label: "数据处理",
    items: [
      { type: "FILE_PARSER", icon: FileInput },
      { type: "DATA_QUALITY", icon: TableProperties },
      { type: "TRANSFORM", icon: Braces },
      { type: "LOOP", icon: Workflow },
    ],
  },
  {
    label: "流程与集成",
    items: [
      { type: "CONDITION", icon: GitBranch },
      { type: "HUMAN_APPROVAL", icon: ShieldCheck },
      { type: "HTTP_REQUEST", icon: Webhook },
      { type: "NOTIFICATION", icon: Send },
      { type: "SUBWORKFLOW", icon: Network },
    ],
  },
];

const FLOW_NODE_TYPES = { yenzNode: YenzNode };

export function WorkflowEditor({
  application,
  onBack,
  onVersions,
  onPublish,
  onManageKnowledge,
  onRunDebug,
}: {
  application: Application;
  onBack: () => void;
  onVersions: () => void;
  onPublish: () => void;
  onManageKnowledge: () => void;
  onRunDebug: (runId?: string) => void;
}) {
  return (
    <ReactFlowProvider>
      <EditorInner
        application={application}
        onBack={onBack}
        onVersions={onVersions}
        onPublish={onPublish}
        onManageKnowledge={onManageKnowledge}
        onRunDebug={onRunDebug}
      />
    </ReactFlowProvider>
  );
}

function EditorInner({
  application,
  onBack,
  onVersions,
  onPublish,
  onManageKnowledge,
  onRunDebug,
}: {
  application: Application;
  onBack: () => void;
  onVersions: () => void;
  onPublish: () => void;
  onManageKnowledge: () => void;
  onRunDebug: (runId?: string) => void;
}) {
  const queryClient = useQueryClient();
  const dslQuery = useQuery({
    queryKey: ["dsl", application.id],
    queryFn: () => backend.dsl(application.id),
  });
  const {
    dsl,
    nodes,
    edges,
    selectedNodeId,
    dirty,
    setDsl,
    selectNode,
    onNodesChange,
    onEdgesChange,
    onConnect,
    addNode,
    updateSelectedNode,
    markSaved,
  } = useEditorStore();
  const [rightTab, setRightTab] = useState<"config" | "dsl">("config");
  const [bottomTab, setBottomTab] = useState<
    "logs" | "tests" | "details" | "simulation"
  >("logs");
  const [bottomOpen, setBottomOpen] = useState(true);
  const [currentRun, setCurrentRun] = useState<Run | null>(null);
  const [dryRunReport, setDryRunReport] = useState<DryRunReport | null>(null);
  const [actionError, setActionError] = useState("");
  const [validation, setValidation] = useState<{
    valid: boolean;
    errors: string[];
    warnings: string[];
  } | null>(null);

  useEffect(() => {
    if (dslQuery.data) setDsl(dslQuery.data);
  }, [dslQuery.data, setDsl]);

  const save = useMutation({
    mutationFn: async () => {
      if (!dsl) throw new Error("DSL 尚未加载");
      const result = await backend.validateDsl(application.id, dsl);
      setValidation(result);
      if (!result.valid) throw new Error(result.errors.join("；"));
      return backend.saveDsl(application.id, dsl);
    },
    onSuccess: (result) => {
      setDsl(result.dsl);
      markSaved();
      void queryClient.invalidateQueries({ queryKey: ["versions", application.id] });
    },
  });

  const runTest = useMutation({
    mutationFn: async () => {
      if (!dsl) throw new Error("DSL 尚未加载");
      if (dirty) await save.mutateAsync();
      const result = await backend.createRun(
        application.id,
        {
          rows: [
            {
              project_code: "P-101",
              project_name: "示例研发中心",
              project_manager: "周经理",
              budget: 8000000,
              progress: 65,
            },
            {
              project_code: "P-102",
              project_name: "示例运营中心",
              project_manager: "",
              budget: 9600000,
              progress: 44,
            },
            {
              project_code: "P-102",
              project_name: "示例运营中心",
              project_manager: "",
              budget: 9600000,
              progress: 44,
            },
          ],
          fields: ["project_name", "project_manager", "budget", "progress"],
        },
        "TEST",
      );
      setCurrentRun(result);
      setBottomOpen(true);
      setBottomTab("logs");
      return result;
    },
    onSuccess: (run) => {
      void pollRun(run.id).catch((error: unknown) => {
        setActionError(error instanceof Error ? error.message : "运行状态同步失败");
      });
    },
  });

  const pollRun = useCallback(async (runId: string) => {
    let transientFailures = 0;
    for (let count = 0; count < 120; count += 1) {
      let run: Run;
      try {
        run = await backend.run(runId);
        transientFailures = 0;
      } catch (error) {
        transientFailures += 1;
        if (transientFailures >= 3) throw error;
        await new Promise((resolve) => setTimeout(resolve, 500 * transientFailures));
        continue;
      }
      setCurrentRun(run);
      if (["WAITING_APPROVAL", "SUCCEEDED", "FAILED", "CANCELLED"].includes(run.status)) {
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
  }, []);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        if (!save.isPending) save.mutate();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [save]);

  const selectedNode = dsl?.workflow.nodes.find(
    (node) => node.id === selectedNodeId,
  );
  const simulationFailures = useMemo(
    () =>
      new Set(
        dryRunReport?.possible_failures
          .filter((item) => item.severity === "HIGH" && item.node_id)
          .map((item) => item.node_id as string) ?? [],
      ),
    [dryRunReport],
  );
  const simulationWaiting = useMemo(
    () =>
      new Set(
        dryRunReport?.expected_approvals.map((item) => item.node_id) ?? [],
      ),
    [dryRunReport],
  );
  const renderedNodes = useMemo(
    () =>
      nodes.map((node) => {
        const latest = [...(currentRun?.node_runs ?? [])]
          .reverse()
          .find((item) => item.node_id === node.id);
        const simulated =
          bottomTab === "simulation" &&
          dryRunReport?.traversed_node_ids.includes(node.id);
        return {
          ...node,
          data: {
            ...node.data,
            status:
              simulated && simulationFailures.has(node.id)
                ? "SIMULATION_WARNING"
                : simulated && simulationWaiting.has(node.id)
                  ? "SIMULATION_WAITING"
                  : simulated
                    ? "SIMULATED"
                    : currentRun?.current_node_id === node.id &&
                        currentRun.status === "RUNNING"
                ? "RUNNING"
                : latest?.status,
          },
        };
      }),
    [
      nodes,
      currentRun,
      bottomTab,
      dryRunReport,
      simulationFailures,
      simulationWaiting,
    ],
  );
  const renderedEdges = useMemo(
    () =>
      edges.map((edge) => {
        const simulated =
          bottomTab === "simulation" &&
          dryRunReport?.traversed_edge_ids.includes(edge.id);
        return simulated
          ? {
              ...edge,
              animated: true,
              className: "simulation-path-edge",
              style: { ...edge.style, stroke: "#2563eb", strokeWidth: 3 },
            }
          : edge;
      }),
    [edges, bottomTab, dryRunReport],
  );

  if (dslQuery.isLoading || !dsl) return <LoadingBlock label="正在载入工作流编辑器" />;
  if (dslQuery.error) {
    return (
      <ErrorNotice message={dslQuery.error.message} onRetry={() => void dslQuery.refetch()} />
    );
  }

  return (
    <div className="editor-page" data-testid="workflow-editor">
      <header className="editor-topbar">
        <div className="editor-title">
          <Button variant="ghost" size="sm" onClick={onBack} aria-label="返回工作台">
            <ArrowLeft size={18} />
          </Button>
          <div className="app-icon data_app"><TableProperties size={18} /></div>
          <div>
            <div>
              <strong>{application.name}</strong>
              <Badge tone={dirty ? "warning" : "success"}>{dirty ? "未保存" : "已保存"}</Badge>
            </div>
            <span>v{dsl.metadata.version} · {dsl.application.app_type === "DATA_APP" ? "数据应用" : "AI 工作流"}</span>
          </div>
        </div>
        <div className="editor-actions">
          <Button variant="ghost" size="sm" onClick={onVersions}>
            <History size={16} /> 版本
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => save.mutate()}
            disabled={save.isPending || !dirty}
            data-testid="save-dsl"
          >
            {save.isPending ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
            保存
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => runTest.mutate()}
            disabled={runTest.isPending}
            data-testid="run-test"
          >
            {runTest.isPending ? <LoaderCircle className="spin" size={16} /> : <Beaker size={16} />}
            测试运行
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              void (async () => {
                try {
                  if (dirty) await save.mutateAsync();
                  await queryClient.invalidateQueries({
                    queryKey: ["dry-run-context", application.id],
                  });
                  setBottomOpen(true);
                  setBottomTab("simulation");
                } catch (error) {
                  setActionError(
                    error instanceof Error
                      ? error.message
                      : "打开模拟运行失败",
                  );
                }
              })();
            }}
            disabled={save.isPending}
            data-testid="open-dry-run"
          >
            <Route size={16} /> 模拟运行
          </Button>
          <Button size="sm" onClick={onPublish}>
            <CloudUpload size={16} /> 发布
          </Button>
        </div>
      </header>

      {(save.error || runTest.error || actionError) ? (
        <div className="editor-alert">
          <ErrorNotice
            message={save.error?.message ?? runTest.error?.message ?? actionError}
          />
        </div>
      ) : null}

      <div
        className={cn(
          "editor-layout",
          bottomOpen && "with-bottom",
          bottomOpen && bottomTab === "simulation" && "simulation-open",
        )}
      >
        <aside className="node-library">
          <div className="panel-heading">
            <div>
              <strong>节点库</strong>
              <span>点击添加到画布</span>
            </div>
            <Plus size={16} />
          </div>
          <div className="node-groups">
            {NODE_GROUPS.map((group) => (
              <section key={group.label}>
                <h3>{group.label}</h3>
                <div className="node-list">
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    return (
                      <button
                        key={item.type}
                        onClick={() => addNode(item.type)}
                        data-testid={`add-node-${item.type}`}
                      >
                        <span className={`node-library-icon node-${item.type.toLowerCase()}`}>
                          <Icon size={15} />
                        </span>
                        {NODE_LABELS[item.type]}
                        <Plus size={13} />
                      </button>
                    );
                  })}
                </div>
              </section>
            ))}
          </div>
          <VibePanel
            appId={application.id}
            onApplied={(nextDsl) => {
              setDsl(nextDsl);
              void queryClient.invalidateQueries({ queryKey: ["versions", application.id] });
            }}
            onError={setActionError}
          />
        </aside>

        <main className="flow-canvas">
          <div className="canvas-toolbar">
            <Badge tone="info"><Workflow size={13} /> 主工作流</Badge>
            {validation ? (
              <Badge tone={validation.valid ? "success" : "danger"}>
                {validation.valid ? <Check size={13} /> : <X size={13} />}
                {validation.valid ? "校验通过" : `${validation.errors.length} 个错误`}
              </Badge>
            ) : null}
          </div>
          <ReactFlow
            nodes={renderedNodes}
            edges={renderedEdges}
            nodeTypes={FLOW_NODE_TYPES}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={(_, node) => selectNode(node.id)}
            onPaneClick={() => selectNode(null)}
            minZoom={0.25}
            maxZoom={1.6}
            defaultViewport={{ x: 20, y: 175, zoom: 0.72 }}
            defaultEdgeOptions={{ type: "smoothstep" }}
          >
            <Background gap={18} size={1} color="var(--canvas-grid)" />
            <MiniMap
              nodeColor={(node) => NODE_COLORS[String(node.data.nodeType)] ?? "#64748b"}
              maskColor="rgba(238, 242, 247, 0.75)"
              pannable
            />
            <Controls position="bottom-right" />
          </ReactFlow>
        </main>

        <aside className="config-panel">
          <div className="panel-tabs">
            <button
              className={cn(rightTab === "config" && "active")}
              onClick={() => setRightTab("config")}
            >
              <Settings2 size={15} /> 节点配置
            </button>
            <button
              className={cn(rightTab === "dsl" && "active")}
              onClick={() => setRightTab("dsl")}
            >
              <Code2 size={15} /> DSL
            </button>
          </div>
          {rightTab === "config" ? (
            selectedNode ? (
              <NodeConfig
                key={selectedNode.id}
                node={selectedNode}
                onChange={updateSelectedNode}
                onError={setActionError}
                onManageKnowledge={onManageKnowledge}
              />
            ) : (
              <div className="config-empty">
                <Settings2 size={24} />
                <h3>选择一个节点</h3>
                <p>在画布中选择节点后，可编辑名称、重试策略、表达式与节点配置。</p>
              </div>
            )
          ) : (
            <div className="dsl-editor">
              <div className="dsl-editor-head">
                <div>
                  <strong>Application DSL</strong>
                  <span>统一事实来源 · 只读预览</span>
                </div>
                <Badge tone="neutral">JSON</Badge>
              </div>
              <Editor
                height="100%"
                language="json"
                value={JSON.stringify(dsl, null, 2)}
                options={{
                  readOnly: true,
                  minimap: { enabled: false },
                  fontSize: 12,
                  lineNumbersMinChars: 3,
                  wordWrap: "on",
                  scrollBeyondLastLine: false,
                  automaticLayout: true,
                }}
                theme="vs-light"
              />
            </div>
          )}
        </aside>

        <section className="run-console">
          <div className="console-head">
            <div className="console-tabs">
              {[
                ["logs", "运行日志"],
                ["tests", "测试结果"],
                ["details", "调用详情"],
                ["simulation", "模拟预测"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  className={cn(bottomTab === id && "active")}
                  onClick={() => {
                    setBottomTab(id as typeof bottomTab);
                    setBottomOpen(true);
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="console-meta">
              {bottomTab === "simulation" ? (
                dryRunReport ? (
                  <Badge
                    tone={
                      dryRunReport.possible_failures.length
                        ? "warning"
                        : "success"
                    }
                  >
                    模拟 · {dryRunReport.possible_failures.length} 个风险项
                  </Badge>
                ) : (
                  <span>模拟数据，不触发外部服务</span>
                )
              ) : currentRun ? (
                <>
                  <Badge tone={statusTone(currentRun.status)}>
                    {statusLabel(currentRun.status)}
                  </Badge>
                  <button
                    onClick={() => onRunDebug(currentRun.id)}
                    className="text-button"
                  >
                    打开调试页
                  </button>
                </>
              ) : (
                <span>尚未运行</span>
              )}
              <button
                onClick={() => setBottomOpen((value) => !value)}
                aria-label={bottomOpen ? "收起底部面板" : "展开底部面板"}
              >
                <ChevronDown className={cn(!bottomOpen && "rotate")} size={16} />
              </button>
            </div>
          </div>
          {bottomOpen ? (
            bottomTab === "simulation" ? (
              <DryRunPanel
                appId={application.id}
                report={dryRunReport}
                onReport={setDryRunReport}
              />
            ) : (
              <ConsoleContent
                tab={bottomTab}
                run={currentRun}
                dslTests={dsl.tests.length}
              />
            )
          ) : null}
        </section>
      </div>
    </div>
  );
}

function YenzNode({ data, selected }: NodeProps<import("@xyflow/react").Node<CanvasNodeData>>) {
  const status = typeof data.status === "string" ? data.status : "";
  const Icon = NODE_ICONS[data.nodeType] ?? Workflow;
  return (
    <div
      className={cn(
        "flow-node",
        `flow-node-${String(data.nodeType).toLowerCase()}`,
        selected && "selected",
        status && `status-${status.toLowerCase()}`,
      )}
    >
      <Handle type="target" position={Position.Left} />
      <div className="flow-node-icon"><Icon size={16} /></div>
      <div className="flow-node-copy">
        <span>{NODE_CATEGORY[data.nodeType]}</span>
        <strong>{data.label}</strong>
      </div>
      {status ? <NodeStatus status={status} /> : <div className="flow-node-menu">•••</div>}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

function NodeStatus({ status }: { status: string }) {
  if (status === "SIMULATED") return <Route size={16} className="node-status simulated" />;
  if (status === "SIMULATION_WAITING") return <Clock3 size={16} className="node-status waiting" />;
  if (status === "SIMULATION_WARNING") return <AlertTriangle size={16} className="node-status failed" />;
  if (status === "RUNNING") return <LoaderCircle size={16} className="spin node-status running" />;
  if (status === "SUCCEEDED") return <CheckCircle2 size={16} className="node-status success" />;
  if (status === "FAILED") return <XCircle size={16} className="node-status failed" />;
  if (status === "WAITING_APPROVAL") return <Clock3 size={16} className="node-status waiting" />;
  return <CircleStop size={15} className="node-status" />;
}

function NodeConfig({
  node,
  onChange,
  onError,
  onManageKnowledge,
}: {
  node: import("../../lib/types").WorkflowNode;
  onChange: (changes: Partial<import("../../lib/types").WorkflowNode>) => void;
  onError: (message: string) => void;
  onManageKnowledge: () => void;
}) {
  const [configText, setConfigText] = useState(JSON.stringify(node.config, null, 2));

  function commitConfig() {
    try {
      const parsed = JSON.parse(configText) as Record<string, unknown>;
      onChange({ config: parsed });
      onError("");
    } catch {
      onError("节点配置不是合法 JSON，未保存该修改。");
    }
  }

  function updateKnowledgeConfig(changes: Record<string, unknown>) {
    const current =
      node.config.knowledge && typeof node.config.knowledge === "object"
        ? (node.config.knowledge as Record<string, unknown>)
        : {};
    const config = {
      ...node.config,
      knowledge: { ...current, ...changes },
    };
    setConfigText(JSON.stringify(config, null, 2));
    onChange({ config });
  }

  return (
    <div className="config-form">
      <div className="selected-node-summary">
        <div className={`node-library-icon node-${node.type.toLowerCase()}`}>
          {(() => {
            const Icon = NODE_ICONS[node.type] ?? Workflow;
            return <Icon size={16} />;
          })()}
        </div>
        <div>
          <strong>{node.name}</strong>
          <span>{node.type} · {node.id}</span>
        </div>
      </div>
      {node.source ? (
        <details
          className={cn(
            "node-evidence",
            node.confidence === "low" && "low",
          )}
        >
          <summary>
            <span>AI 依据</span>
            <Badge tone={node.confidence === "low" ? "warning" : "success"}>
              {node.confidence === "low" ? "低置信度" : "高置信度"}
            </Badge>
          </summary>
          <p>
            {node.source.document_name} ·{" "}
            {node.source.page ? `第 ${node.source.page} 页 · ` : ""}
            第 {node.source.paragraph} 段
          </p>
          <blockquote>{node.source.excerpt}</blockquote>
        </details>
      ) : null}
      <Field label="节点名称">
        <Input value={node.name} onChange={(event) => onChange({ name: event.target.value })} />
      </Field>
      <Field label="说明">
        <Textarea
          rows={3}
          value={node.description}
          onChange={(event) => onChange({ description: event.target.value })}
        />
      </Field>
      <div className="field-row">
        <Field label="失败重试">
          <Input
            type="number"
            min={0}
            max={5}
            value={node.retry}
            onChange={(event) => onChange({ retry: Number(event.target.value) })}
          />
        </Field>
        <Field label="超时（秒）">
          <Input
            type="number"
            min={1}
            max={300}
            value={node.timeout_seconds}
            onChange={(event) => onChange({ timeout_seconds: Number(event.target.value) })}
          />
        </Field>
      </div>
      {node.type === "KNOWLEDGE_SEARCH" ? (
        <Card className="knowledge-node-config">
          <div className="section-head compact">
            <div>
              <strong>检索与切分策略</strong>
              <p>参数写入节点 DSL，文档索引由应用知识库管理。</p>
            </div>
            <Database size={17} />
          </div>
          <Field label="默认切分策略">
            <select
              className="input"
              value={String(
                (
                  node.config.knowledge as Record<string, unknown> | undefined
                )?.split_strategy ?? "PARAGRAPH",
              )}
              onChange={(event) =>
                updateKnowledgeConfig({
                  split_strategy: event.target.value,
                })
              }
            >
              <option value="PARAGRAPH">按段落</option>
              <option value="FIXED">固定长度 + 重叠</option>
              <option value="MARKDOWN_HEADING">Markdown 标题层级</option>
            </select>
          </Field>
          <div className="field-row">
            <Field label="分块长度">
              <Input
                type="number"
                min={100}
                max={4000}
                value={Number(
                  (
                    node.config.knowledge as
                      | Record<string, unknown>
                      | undefined
                  )?.chunk_size ?? 800,
                )}
                onChange={(event) =>
                  updateKnowledgeConfig({
                    chunk_size: Number(event.target.value),
                  })
                }
              />
            </Field>
            <Field label="重叠长度">
              <Input
                type="number"
                min={0}
                value={Number(
                  (
                    node.config.knowledge as
                      | Record<string, unknown>
                      | undefined
                  )?.overlap ?? 100,
                )}
                onChange={(event) =>
                  updateKnowledgeConfig({
                    overlap: Number(event.target.value),
                  })
                }
              />
            </Field>
          </div>
          <Field label="返回条数">
            <Input
              type="number"
              min={1}
              max={20}
              value={Number(
                (
                  node.config.knowledge as Record<string, unknown> | undefined
                )?.top_k ?? 5,
              )}
              onChange={(event) =>
                updateKnowledgeConfig({
                  top_k: Number(event.target.value),
                })
              }
            />
          </Field>
          <Button
            variant="secondary"
            onClick={onManageKnowledge}
            data-testid="manage-knowledge"
          >
            <Database size={15} /> 管理文档与测试检索
          </Button>
        </Card>
      ) : null}
      <Field
        label="节点配置"
        hint="表达式运行在受限解释器中，不执行 Python、Shell 或浏览器脚本。"
      >
        <div className="config-code">
          <Editor
            height="220px"
            language="json"
            value={configText}
            onChange={(value) => setConfigText(value ?? "{}")}
            options={{
              minimap: { enabled: false },
              fontSize: 12,
              lineNumbersMinChars: 2,
              scrollBeyondLastLine: false,
              automaticLayout: true,
            }}
          />
        </div>
      </Field>
      <Button variant="secondary" onClick={commitConfig}>
        <Check size={15} /> 应用节点配置
      </Button>
      <Card className="security-card">
        <ShieldCheck size={17} />
        <div>
          <strong>安全策略已启用</strong>
          <p>输入输出自动脱敏；HTTP 节点拦截本机、内网与云元数据地址。</p>
        </div>
      </Card>
    </div>
  );
}

function VibePanel({
  appId,
  onApplied,
  onError,
}: {
  appId: string;
  onApplied: (dsl: import("../../lib/types").ApplicationDSL) => void;
  onError: (message: string) => void;
}) {
  const [instruction, setInstruction] = useState(
    "在报告生成后增加项目经理审批，驳回后回到报告修改节点。",
  );
  const [plan, setPlan] = useState<{
    understanding: string;
    patch: WorkflowPatch;
    risks: string[];
    impact_report: ImpactReport;
  } | null>(null);
  const planMutation = useMutation({
    mutationFn: () => backend.vibePlan(appId, instruction),
    onSuccess: (result) => {
      setPlan(result);
      onError("");
    },
    onError: (error) => onError(error.message),
  });
  const applyMutation = useMutation({
    mutationFn: () => {
      if (!plan) throw new Error("没有可应用的 Patch");
      return backend.vibeApply(appId, plan.patch, instruction);
    },
    onSuccess: (result) => {
      onApplied(result.dsl);
      setPlan(null);
    },
    onError: (error) => onError(error.message),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    planMutation.mutate();
  }

  return (
    <section className="vibe-panel" data-testid="vibe-panel">
      <div className="vibe-head">
        <div className="vibe-orb"><Sparkles size={14} /></div>
        <div>
          <strong>Vibe Coding</strong>
          <span>生成结构化 Patch</span>
        </div>
        <Badge tone="info">DeepSeek API</Badge>
      </div>
      <form onSubmit={submit}>
        <Textarea
          rows={4}
          value={instruction}
          onChange={(event) => setInstruction(event.target.value)}
          aria-label="Vibe Coding 指令"
          data-testid="vibe-input"
        />
        <Button type="submit" size="sm" disabled={planMutation.isPending}>
          {planMutation.isPending ? <LoaderCircle size={14} className="spin" /> : <Sparkles size={14} />}
          生成变更预览
        </Button>
      </form>
      {plan ? (
        <PatchPreview
          understanding={plan.understanding}
          patch={plan.patch}
          impactReport={plan.impact_report}
          risks={plan.risks}
          pending={applyMutation.isPending}
          onCancel={() => setPlan(null)}
          onApply={() => applyMutation.mutate()}
        />
      ) : null}
    </section>
  );
}

function ConsoleContent({
  tab,
  run,
  dslTests,
}: {
  tab: "logs" | "tests" | "details";
  run: Run | null;
  dslTests: number;
}) {
  if (!run) {
    return (
      <div className="console-empty">
        <Play size={18} /> 点击“测试运行”查看节点输入、输出、耗时与错误。
      </div>
    );
  }
  if (tab === "tests") {
    return (
      <div className="test-summary">
        <CheckCircle2 size={18} />
        <div>
          <strong>{dslTests} 个 DSL 测试用例已生成</strong>
          <p>本次运行模式：{run.mode}；测试运行与正式运行记录相互隔离。</p>
        </div>
        <Badge tone={run.status === "FAILED" ? "danger" : "success"}>
          {run.status === "FAILED" ? "未通过" : "执行中/已通过"}
        </Badge>
      </div>
    );
  }
  if (tab === "details") {
    return (
      <div className="details-grid">
        <Detail label="运行 ID" value={run.id} />
        <Detail label="绑定版本" value={run.version_id.slice(0, 8)} />
        <Detail label="运行模式" value={run.mode} />
        <Detail label="当前节点" value={run.current_node_id ?? "—"} />
        <pre>{JSON.stringify(run.output_data, null, 2)}</pre>
      </div>
    );
  }
  return (
    <div className="node-run-table">
      <div className="node-run-head">
        <span>节点</span><span>状态</span><span>耗时</span><span>尝试</span><span>错误</span>
      </div>
      {run.node_runs?.map((nodeRun) => (
        <NodeRunRow nodeRun={nodeRun} key={nodeRun.id} />
      ))}
      {!run.node_runs?.length ? (
        <div className="console-empty"><LoaderCircle className="spin" size={16} /> 等待第一个节点事件…</div>
      ) : null}
    </div>
  );
}

function NodeRunRow({ nodeRun }: { nodeRun: NodeRun }) {
  return (
    <div className="node-run-row">
      <span><StatusDot status={nodeRun.status} /><strong>{nodeRun.node_name}</strong></span>
      <Badge tone={statusTone(nodeRun.status)}>{statusLabel(nodeRun.status)}</Badge>
      <span>{nodeRun.duration_ms == null ? "—" : `${nodeRun.duration_ms} ms`}</span>
      <span>{nodeRun.attempt}</span>
      <span className={nodeRun.error ? "error-text" : ""}>{nodeRun.error ?? "—"}</span>
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return <div><span>{label}</span><strong>{value}</strong></div>;
}

function StatusDot({ status }: { status: string }) {
  return <i className={`status-dot ${status.toLowerCase()}`} />;
}

const NODE_ICONS: Partial<Record<NodeType, typeof Workflow>> = {
  START: Play,
  END: CircleStop,
  LLM: Bot,
  PROMPT_TEMPLATE: MessageSquareCode,
  CONDITION: GitBranch,
  TRANSFORM: Braces,
  HTTP_REQUEST: Webhook,
  KNOWLEDGE_SEARCH: Database,
  FILE_PARSER: FileInput,
  DATA_QUALITY: TableProperties,
  HUMAN_APPROVAL: ShieldCheck,
  REPORT_GENERATOR: FileText,
  NOTIFICATION: Send,
  LOOP: Workflow,
  SUBWORKFLOW: Network,
};

const NODE_CATEGORY: Record<NodeType, string> = {
  START: "入口",
  END: "出口",
  LLM: "AI",
  PROMPT_TEMPLATE: "内容",
  CONDITION: "逻辑",
  TRANSFORM: "数据",
  HTTP_REQUEST: "集成",
  KNOWLEDGE_SEARCH: "知识",
  FILE_PARSER: "数据",
  DATA_QUALITY: "数据",
  HUMAN_APPROVAL: "审批",
  REPORT_GENERATOR: "内容",
  NOTIFICATION: "流程",
  LOOP: "逻辑",
  SUBWORKFLOW: "流程",
};

const NODE_COLORS: Record<string, string> = {
  START: "#10b981",
  END: "#334155",
  LLM: "#7c3aed",
  PROMPT_TEMPLATE: "#8b5cf6",
  CONDITION: "#f59e0b",
  TRANSFORM: "#0891b2",
  HTTP_REQUEST: "#2563eb",
  KNOWLEDGE_SEARCH: "#6366f1",
  FILE_PARSER: "#0f766e",
  DATA_QUALITY: "#0e7490",
  HUMAN_APPROVAL: "#d97706",
  REPORT_GENERATOR: "#7c3aed",
  NOTIFICATION: "#0284c7",
  LOOP: "#f59e0b",
  SUBWORKFLOW: "#475569",
};
