"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowUpRight,
  Bot,
  CheckCircle2,
  Clock3,
  FileCheck2,
  FileText,
  FolderKanban,
  Plus,
  RadioTower,
  Search,
  ShieldCheck,
  Sparkles,
  TableProperties,
  Workflow,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  LoadingBlock,
  Modal,
  Textarea,
  cn,
} from "../../components/ui";
import { api, backend } from "../../lib/api";
import type { Application } from "../../lib/types";
import { DocumentModelingWizard } from "./DocumentModelingWizard";

type Dashboard = {
  metrics: {
    calls: number;
    success_rate: number;
    avg_duration_ms: number;
    published_apps: number;
    pending_approvals: number;
  };
  recent_runs: Array<{
    id: string;
    application_id: string;
    status: string;
    created_at: string;
    duration_ms: number | null;
  }>;
};

const TEMPLATES = [
  {
    id: "data-quality",
    title: "项目数据质量巡检",
    description: "上传 CSV/XLSX，检查缺失、重复、类型与异常值。",
    icon: TableProperties,
    tone: "cyan",
  },
  {
    id: "policy-qa",
    title: "企业制度问答",
    description: "知识检索、引用回答与反馈收集。",
    icon: Bot,
    tone: "blue",
  },
  {
    id: "weekly-report",
    title: "项目周报生成",
    description: "聚合项目进度并生成结构化周报。",
    icon: FileText,
    tone: "violet",
  },
  {
    id: "document-approval",
    title: "文档审查与人工审批",
    description: "文档检查、风险说明与负责人审批。",
    icon: FileCheck2,
    tone: "amber",
  },
] as const;

export function Workbench({
  onOpenApp,
  onOpenRuns,
  onOpenApprovals,
}: {
  onOpenApp: (app: Application) => void;
  onOpenRuns: () => void;
  onOpenApprovals: () => void;
}) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [createMode, setCreateMode] = useState<
    "prompt" | "blank" | "template" | "document"
  >("template");
  const [selectedTemplate, setSelectedTemplate] = useState("data-quality");
  const [name, setName] = useState("新的企业 AI 应用");
  const [prompt, setPrompt] = useState("创建一个项目数据质量巡检应用，生成报告后需要负责人审批。");

  const projects = useQuery({ queryKey: ["projects"], queryFn: backend.projects });
  const apps = useQuery({ queryKey: ["apps"], queryFn: backend.apps });
  const dashboard = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<Dashboard>("/api/dashboard/summary"),
  });
  const create = useMutation({
    mutationFn: async () => {
      const project = projects.data?.[0];
      if (!project) throw new Error("工作区中没有可用项目");
      return backend.createApp({
        project_id: project.id,
        name,
        template: createMode === "template" ? selectedTemplate : undefined,
        prompt: createMode === "prompt" ? prompt : undefined,
      });
    },
    onSuccess: async (application) => {
      await queryClient.invalidateQueries({ queryKey: ["apps"] });
      setModalOpen(false);
      onOpenApp(application);
    },
  });

  const filteredApps = useMemo(
    () =>
      (apps.data ?? []).filter((app) =>
        `${app.name}${app.description}`.toLowerCase().includes(search.toLowerCase()),
      ),
    [apps.data, search],
  );

  function submitCreate(event: FormEvent) {
    event.preventDefault();
    if (createMode === "document") return;
    create.mutate();
  }

  if (projects.isLoading || apps.isLoading || dashboard.isLoading) {
    return <LoadingBlock label="正在加载工作台" />;
  }

  return (
    <div className="page workspace-page" data-testid="workbench">
      <header className="page-heading workbench-heading">
        <div>
          <span className="eyebrow">YENZ STUDIO / WORKSPACE</span>
          <h1>下午好，继续构建可靠的 AI 应用</h1>
          <p>从需求到运行时，每一次变更都有结构、有验证、有版本。</p>
        </div>
        <Button onClick={() => setModalOpen(true)} data-testid="new-app">
          <Plus size={17} /> 新建应用
        </Button>
      </header>

      {dashboard.error ? <ErrorNotice message={dashboard.error.message} /> : null}
      <section className="metric-grid">
        <Metric
          label="近期开调用"
          value={String(dashboard.data?.metrics.calls ?? 0)}
          detail="工作区累计"
          icon={<RadioTower size={18} />}
        />
        <Metric
          label="运行成功率"
          value={`${dashboard.data?.metrics.success_rate ?? 100}%`}
          detail="正式与测试隔离"
          icon={<CheckCircle2 size={18} />}
          accent="success"
        />
        <Metric
          label="平均耗时"
          value={`${dashboard.data?.metrics.avg_duration_ms ?? 0} ms`}
          detail="节点级计时"
          icon={<Clock3 size={18} />}
        />
        <Metric
          label="已发布应用"
          value={String(dashboard.data?.metrics.published_apps ?? 0)}
          detail="绑定明确版本"
          icon={<Activity size={18} />}
        />
        <Metric
          label="待我审批"
          value={String(dashboard.data?.metrics.pending_approvals ?? 0)}
          detail="高风险节点已暂停"
          icon={<ShieldCheck size={18} />}
          accent={dashboard.data?.metrics.pending_approvals ? "warning" : "neutral"}
          onClick={onOpenApprovals}
        />
      </section>

      <section className="workbench-grid">
        <div className="workbench-main">
          <div className="section-head">
            <div>
              <h2>应用</h2>
              <p>{filteredApps.length} 个可编辑应用</p>
            </div>
            <label className="search-control">
              <Search size={16} />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="搜索应用"
                aria-label="搜索应用"
              />
            </label>
          </div>
          {filteredApps.length ? (
            <div className="app-grid">
              {filteredApps.map((application) => (
                <button
                  className="app-card"
                  key={application.id}
                  onClick={() => onOpenApp(application)}
                  data-testid={`app-card-${application.id}`}
                >
                  <div className={cn("app-icon", application.app_type.toLowerCase())}>
                    {application.app_type === "DATA_APP" ? (
                      <TableProperties size={20} />
                    ) : (
                      <Workflow size={20} />
                    )}
                  </div>
                  <div className="app-card-top">
                    <Badge tone={application.status === "PUBLISHED" ? "success" : "neutral"}>
                      {application.status === "PUBLISHED" ? "已发布" : "草稿"}
                    </Badge>
                    <ArrowUpRight size={17} />
                  </div>
                  <h3>{application.name}</h3>
                  <p>{application.description || "尚未添加应用说明"}</p>
                  <div className="app-meta">
                    <span>{application.app_type === "DATA_APP" ? "数据应用" : "AI 工作流"}</span>
                    <span>更新于 {formatRelative(application.updated_at)}</span>
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <EmptyState
              icon={<FolderKanban size={22} />}
              title="没有匹配的应用"
              description="清除搜索条件，或创建一个新的企业 AI 应用。"
              action={<Button onClick={() => setModalOpen(true)}>新建应用</Button>}
            />
          )}
        </div>

        <aside className="workbench-side">
          <Card>
            <div className="section-head compact">
              <div>
                <h2>最近运行</h2>
                <p>节点级状态</p>
              </div>
              <Button variant="ghost" size="sm" onClick={onOpenRuns}>查看全部</Button>
            </div>
            <div className="run-list">
              {(dashboard.data?.recent_runs ?? []).length ? (
                dashboard.data?.recent_runs.map((run) => (
                  <button key={run.id} onClick={onOpenRuns} className="run-row">
                    <StatusDot status={run.status} />
                    <div>
                      <strong>运行 {run.id.slice(0, 8)}</strong>
                      <span>{formatRelative(run.created_at)}</span>
                    </div>
                    <Badge tone={statusTone(run.status)}>{statusLabel(run.status)}</Badge>
                  </button>
                ))
              ) : (
                <p className="subtle-block">尚无运行记录，进入应用编辑器开始测试。</p>
              )}
            </div>
          </Card>
          <Card className="provider-status-card">
            <div className="provider-status-orb"><Sparkles size={18} /></div>
            <div>
              <strong>DeepSeek V4 已连接</strong>
              <p>AI 建模、Vibe Coding 与流程节点均调用真实模型。</p>
            </div>
          </Card>
        </aside>
      </section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="新建应用"
        description="选择创建方式。无论入口如何，最终都会生成同一份 Application DSL。"
      >
        <form onSubmit={submitCreate}>
          <div className="mode-tabs" role="tablist" aria-label="创建方式">
            {[
              ["prompt", "自然语言创建"],
              ["blank", "空白画布"],
              ["template", "从模板创建"],
              ["document", "AI 文档建模"],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={createMode === id}
                className={cn("mode-tab", createMode === id && "active")}
                onClick={() => setCreateMode(id as typeof createMode)}
              >
                {label}
              </button>
            ))}
          </div>
          <Field label="应用名称">
            <Input value={name} onChange={(event) => setName(event.target.value)} required />
          </Field>
          {createMode === "prompt" ? (
            <Field label="描述你要构建的应用" hint="AI 会先生成结构化规格，不会直接覆盖代码。">
              <Textarea
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                rows={5}
              />
            </Field>
          ) : null}
          {createMode === "template" ? (
            <div className="template-grid">
              {TEMPLATES.map((template) => {
                const Icon = template.icon;
                return (
                  <button
                    type="button"
                    key={template.id}
                    className={cn(
                      "template-card",
                      selectedTemplate === template.id && "selected",
                    )}
                    onClick={() => {
                      setSelectedTemplate(template.id);
                      setName(template.title);
                    }}
                  >
                    <div className={`template-icon ${template.tone}`}><Icon size={19} /></div>
                    <strong>{template.title}</strong>
                    <p>{template.description}</p>
                  </button>
                );
              })}
            </div>
          ) : null}
          {createMode === "document" ? (
            <DocumentModelingWizard
              projectId={projects.data?.[0]?.id}
              applicationName={name}
              onComplete={(application) => {
                void queryClient.invalidateQueries({ queryKey: ["apps"] });
                setModalOpen(false);
                onOpenApp(application);
              }}
            />
          ) : (
            <>
              {create.error ? <ErrorNotice message={create.error.message} /> : null}
              <div className="modal-actions">
                <Button variant="secondary" onClick={() => setModalOpen(false)}>取消</Button>
                <Button type="submit" disabled={create.isPending} data-testid="create-app-confirm">
                  {create.isPending ? "正在创建…" : "创建并打开"}
                </Button>
              </div>
            </>
          )}
        </form>
      </Modal>
    </div>
  );
}

function Metric({
  label,
  value,
  detail,
  icon,
  accent = "neutral",
  onClick,
}: {
  label: string;
  value: string;
  detail: string;
  icon: React.ReactNode;
  accent?: "neutral" | "success" | "warning";
  onClick?: () => void;
}) {
  const content = (
    <>
      <div className={`metric-icon ${accent}`}>{icon}</div>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </>
  );
  return onClick ? (
    <button className="metric-card interactive" onClick={onClick}>{content}</button>
  ) : (
    <div className="metric-card">{content}</div>
  );
}

function StatusDot({ status }: { status: string }) {
  return <span className={`status-dot ${status.toLowerCase()}`} />;
}

export function statusTone(status: string): "neutral" | "success" | "warning" | "danger" | "info" {
  if (status === "SUCCEEDED") return "success";
  if (status === "WAITING_APPROVAL") return "warning";
  if (status === "FAILED" || status === "CANCELLED") return "danger";
  if (status === "RUNNING") return "info";
  return "neutral";
}

export function statusLabel(status: string) {
  return {
    PENDING: "等待",
    RUNNING: "运行中",
    WAITING_APPROVAL: "待审批",
    SUCCEEDED: "成功",
    FAILED: "失败",
    CANCELLED: "已取消",
  }[status] ?? status;
}

function formatRelative(value: string) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 60_000));
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return `${minutes} 分钟前`;
  if (minutes < 1440) return `${Math.round(minutes / 60)} 小时前`;
  return `${Math.round(minutes / 1440)} 天前`;
}
