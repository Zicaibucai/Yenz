"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  Clipboard,
  Clock3,
  LoaderCircle,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  Square,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";

import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  LoadingBlock,
  Textarea,
  cn,
} from "../../components/ui";
import { api, backend } from "../../lib/api";
import type { Approval } from "../../lib/types";
import { statusLabel, statusTone } from "../workspace/Workbench";

type DashboardRuns = {
  recent_runs: Array<{ id: string; status: string; created_at: string }>;
};

export function RunDebugPage({
  initialRunId,
  onBack,
}: {
  initialRunId?: string;
  onBack: () => void;
}) {
  const queryClient = useQueryClient();
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [approvalComment, setApprovalComment] = useState("");
  const dashboard = useQuery({
    queryKey: ["dashboard-runs"],
    queryFn: () => api<DashboardRuns>("/api/dashboard/summary"),
    enabled: !initialRunId,
  });

  const runId = initialRunId ?? dashboard.data?.recent_runs[0]?.id ?? "";

  const run = useQuery({
    queryKey: ["run", runId],
    queryFn: () => backend.run(runId),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && ["SUCCEEDED", "FAILED", "CANCELLED", "WAITING_APPROVAL"].includes(status)
        ? false
        : 700;
    },
  });
  const approvals = useQuery({
    queryKey: ["approvals"],
    queryFn: () => backend.approvals(),
    refetchInterval: run.data?.status === "WAITING_APPROVAL" ? 800 : false,
  });
  const activeApproval = approvals.data?.find(
    (item) => item.run_id === runId && item.status === "PENDING",
  );
  const decide = useMutation({
    mutationFn: ({ approval, decision }: { approval: Approval; decision: "approve" | "reject" }) =>
      decision === "approve"
        ? backend.approve(
            approval.id,
            approvalComment.trim() || "审批通过",
          )
        : backend.reject(approval.id, approvalComment.trim()),
    onSuccess: async () => {
      setApprovalComment("");
      await queryClient.invalidateQueries({ queryKey: ["approvals"] });
      await queryClient.invalidateQueries({ queryKey: ["run", runId] });
    },
  });
  const cancel = useMutation({
    mutationFn: () =>
      api<{ success: boolean }>(`/api/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["run", runId] }),
  });
  const resume = useMutation({
    mutationFn: () =>
      api<{ success: boolean }>(`/api/runs/${runId}/resume`, {
        method: "POST",
        body: JSON.stringify({ comment: "", changes: {} }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["run", runId] }),
  });

  const selectedNode = useMemo(
    () =>
      run.data?.node_runs.find((item) => item.node_id === selectedNodeId) ??
      run.data?.node_runs.at(-1),
    [run.data, selectedNodeId],
  );

  if (dashboard.isLoading && !runId) return <LoadingBlock label="正在载入运行记录" />;

  return (
    <div className="page run-debug-page">
      <header className="page-heading compact-heading">
        <div className="heading-with-back">
          <Button variant="ghost" size="sm" onClick={onBack}><ArrowLeft size={18} /></Button>
          <div>
            <span className="eyebrow">RUNTIME OBSERVABILITY</span>
            <h1>运行调试</h1>
            <p>检查每个节点的脱敏输入、输出、耗时、重试与错误。</p>
          </div>
        </div>
        {run.data ? (
          <div className="run-debug-actions">
            <Badge tone={statusTone(run.data.status)}>{statusLabel(run.data.status)}</Badge>
            <Button
              variant="secondary"
              size="sm"
              onClick={async () => {
                await navigator.clipboard.writeText(run.data.id);
                setCopied(true);
                setTimeout(() => setCopied(false), 1200);
              }}
            >
              {copied ? <Check size={15} /> : <Clipboard size={15} />}
              {copied ? "已复制" : "复制运行 ID"}
            </Button>
            {["PENDING", "RUNNING", "WAITING_APPROVAL"].includes(run.data.status) ? (
              <Button variant="danger" size="sm" onClick={() => cancel.mutate()}>
                <Square size={14} /> 取消
              </Button>
            ) : null}
            {run.data.status === "FAILED" ? (
              <Button size="sm" onClick={() => resume.mutate()}>
                <RotateCcw size={15} /> 从失败检查点恢复
              </Button>
            ) : null}
          </div>
        ) : null}
      </header>

      {run.isLoading ? <LoadingBlock label="读取运行状态" /> : null}
      {run.error ? <ErrorNotice message={run.error.message} onRetry={() => void run.refetch()} /> : null}
      {!runId ? (
        <EmptyState
          icon={<Play size={22} />}
          title="尚无运行记录"
          description="进入应用编辑器执行测试或正式运行后，这里会显示节点级时间线。"
        />
      ) : null}
      {run.data ? (
        <>
          <section className="runtime-strip">
            <RuntimeFact label="运行 ID" value={run.data.id} mono />
            <RuntimeFact label="模式" value={run.data.mode} />
            <RuntimeFact label="绑定版本" value={`…${run.data.version_id.slice(-8)}`} mono />
            <RuntimeFact
              label="开始时间"
              value={run.data.started_at ? new Date(run.data.started_at).toLocaleString("zh-CN") : "—"}
            />
            <RuntimeFact
              label="节点进度"
              value={`${run.data.node_runs.filter((item) => item.status === "SUCCEEDED").length} / ${run.data.node_runs.length}`}
            />
          </section>

          {run.data.version_context ? (
            <div
              className={cn(
                "run-version-notice",
                run.data.version_context.has_newer_version && "has-update",
              )}
            >
              该实例基于 v
              {run.data.version_context.bound_version_number ?? "—"}
              {run.data.version_context.has_newer_version
                ? `（已有更新版本 v${run.data.version_context.latest_version_number}）；该实例继续按旧版本执行完毕。`
                : "（当前最新版本）"}
            </div>
          ) : null}

          {run.data.status === "WAITING_APPROVAL" && activeApproval ? (
            <Card className="approval-banner">
              <div className="approval-banner-icon"><ShieldCheck size={22} /></div>
              <div>
                <span className="eyebrow">HUMAN IN THE LOOP</span>
                <h2>{activeApproval.title}</h2>
                <p>{activeApproval.risk_summary || "审批前已暂停所有后续节点。"}</p>
              </div>
              <div className="approval-banner-actions">
                <Textarea
                  rows={2}
                  value={approvalComment}
                  onChange={(event) =>
                    setApprovalComment(event.target.value)
                  }
                  placeholder="驳回时必须填写意见"
                  aria-label="运行审批意见"
                />
                <Button
                  variant="danger"
                  size="sm"
                  onClick={() => decide.mutate({ approval: activeApproval, decision: "reject" })}
                  disabled={!approvalComment.trim() || decide.isPending}
                >
                  <X size={15} /> 驳回
                </Button>
                <Button
                  size="sm"
                  onClick={() => decide.mutate({ approval: activeApproval, decision: "approve" })}
                  data-testid="approve-run"
                >
                  <Check size={15} /> 批准并继续
                </Button>
              </div>
            </Card>
          ) : null}

          <section className="runtime-layout">
            <Card className="runtime-timeline-card">
              <div className="section-head compact">
                <div><h2>执行时间线</h2><p>按实际执行顺序</p></div>
                {run.data.status === "RUNNING" ? (
                  <Badge tone="info"><LoaderCircle className="spin" size={13} /> 实时</Badge>
                ) : null}
              </div>
              <div className="runtime-timeline">
                {run.data.node_runs.map((node, index) => (
                  <button
                    className={cn(
                      "timeline-node",
                      selectedNode?.id === node.id && "selected",
                    )}
                    key={node.id}
                    onClick={() => setSelectedNodeId(node.node_id)}
                  >
                    <div className="timeline-rail">
                      <StatusIcon status={node.status} />
                      {index < run.data.node_runs.length - 1 ? <span /> : null}
                    </div>
                    <div className="timeline-copy">
                      <div>
                        <strong>{node.node_name}</strong>
                        <Badge tone={statusTone(node.status)}>{statusLabel(node.status)}</Badge>
                      </div>
                      <span>{node.node_type} · 尝试 {node.attempt} 次</span>
                    </div>
                    <time>{node.duration_ms == null ? "—" : `${node.duration_ms} ms`}</time>
                  </button>
                ))}
              </div>
            </Card>

            <Card className="runtime-inspector">
              <div className="section-head compact">
                <div><h2>节点调用详情</h2><p>{selectedNode?.node_name ?? "选择节点"}</p></div>
                {selectedNode ? <Badge tone={statusTone(selectedNode.status)}>{statusLabel(selectedNode.status)}</Badge> : null}
              </div>
              {selectedNode ? (
                <div className="inspector-content">
                  <div className="inspector-metrics">
                    <RuntimeFact label="耗时" value={`${selectedNode.duration_ms ?? 0} ms`} />
                    <RuntimeFact label="尝试次数" value={String(selectedNode.attempt)} />
                    <RuntimeFact label="节点 ID" value={selectedNode.node_id} mono />
                  </div>
                  <JsonSection title="脱敏输入" value={selectedNode.input} />
                  <JsonSection title="脱敏输出" value={selectedNode.output} />
                  {selectedNode.error ? (
                    <div className="node-error-panel">
                      <strong>错误</strong><p>{selectedNode.error}</p>
                    </div>
                  ) : null}
                </div>
              ) : (
                <EmptyState icon={<Clock3 size={20} />} title="等待节点" description="运行开始后，节点调用详情会显示在这里。" />
              )}
            </Card>
          </section>
        </>
      ) : null}
    </div>
  );
}

function RuntimeFact({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div className="runtime-fact"><span>{label}</span><strong className={mono ? "mono" : ""}>{value}</strong></div>;
}

function StatusIcon({ status }: { status: string }) {
  if (status === "RUNNING") return <span className="timeline-status running"><LoaderCircle className="spin" size={15} /></span>;
  if (status === "SUCCEEDED") return <span className="timeline-status success"><Check size={15} /></span>;
  if (status === "WAITING_APPROVAL") return <span className="timeline-status waiting"><Pause size={14} /></span>;
  if (status === "FAILED") return <span className="timeline-status failed"><X size={15} /></span>;
  return <span className="timeline-status pending"><Clock3 size={14} /></span>;
}

function JsonSection({ title, value }: { title: string; value: Record<string, unknown> }) {
  return (
    <details className="json-section" open>
      <summary>{title}</summary>
      <pre>{JSON.stringify(value, null, 2)}</pre>
    </details>
  );
}
