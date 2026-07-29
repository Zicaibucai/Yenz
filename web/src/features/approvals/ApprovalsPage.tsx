"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock3,
  Download,
  Pencil,
  ShieldCheck,
  UserCheck,
  X,
} from "lucide-react";
import { useState } from "react";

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
import { backend } from "../../lib/api";
import type { Approval } from "../../lib/types";

type ApprovalScope = "pending" | "processed" | "overdue";

export function ApprovalsPage({
  onOpenRun,
}: {
  onOpenRun: (runId: string) => void;
}) {
  const queryClient = useQueryClient();
  const [scope, setScope] = useState<ApprovalScope>("pending");
  const approvals = useQuery({
    queryKey: ["approvals", scope],
    queryFn: () => backend.approvals(scope),
    refetchInterval: 2000,
  });
  const [selectedId, setSelectedId] = useState("");
  const [comment, setComment] = useState("");
  const [modifyOutput, setModifyOutput] = useState(false);
  const [outputDraft, setOutputDraft] = useState("");
  const [exportError, setExportError] = useState("");
  const selected =
    approvals.data?.find((item) => item.id === selectedId) ??
    approvals.data?.[0];

  function selectTask(task?: Approval) {
    setSelectedId(task?.id ?? "");
    setComment("");
    setModifyOutput(false);
    setOutputDraft("");
  }

  const decide = useMutation({
    mutationFn: ({
      task,
      decision,
    }: {
      task: Approval;
      decision: "approve" | "reject";
    }) => {
      if (decision === "reject") {
        if (!comment.trim()) throw new Error("驳回必须填写意见");
        return backend.reject(task.id, comment.trim());
      }
      let value: unknown;
      if (modifyOutput) {
        try {
          value = JSON.parse(outputDraft);
        } catch {
          throw new Error("修改后的节点输出必须是有效 JSON");
        }
      }
      return backend.approve(task.id, comment.trim() || "审批通过", {
        enabled: modifyOutput,
        value,
      });
    },
    onSuccess: async () => {
      setComment("");
      setModifyOutput(false);
      await queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
  });

  async function exportAudit() {
    setExportError("");
    try {
      const blob = await backend.downloadApprovalAudit();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "yenz-approval-audit.json";
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setExportError(
        error instanceof Error ? error.message : "审批留痕导出失败",
      );
    }
  }

  if (approvals.isLoading) return <LoadingBlock label="正在加载审批任务" />;
  if (approvals.error) return <ErrorNotice message={approvals.error.message} />;

  return (
    <div className="page approvals-page">
      <header className="page-heading">
        <div>
          <span className="eyebrow">HUMAN-IN-THE-LOOP CONTROL</span>
          <h1>审批中心</h1>
          <p>驳回意见回流运行上下文；批准可直接修订节点输出并完整留痕。</p>
        </div>
        <Button variant="secondary" onClick={() => void exportAudit()}>
          <Download size={15} /> 导出留痕 JSON
        </Button>
      </header>
      {exportError ? <ErrorNotice message={exportError} /> : null}
      <div className="approval-filters" role="tablist" aria-label="审批筛选">
        {(
          [
            ["pending", "待我审批"],
            ["processed", "我已处理"],
            ["overdue", "已逾期"],
          ] as const
        ).map(([value, label]) => (
          <button
            role="tab"
            aria-selected={scope === value}
            className={scope === value ? "active" : ""}
            key={value}
            onClick={() => {
              setScope(value);
              selectTask();
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {!approvals.data?.length ? (
        <EmptyState
          icon={<UserCheck size={24} />}
          title={emptyTitle(scope)}
          description="任务会按审批人策略、处理人和逾期状态自动进入对应列表。"
        />
      ) : (
        <section className="approvals-layout">
          <Card className="approval-list-card">
            <div className="section-head compact">
              <div>
                <h2>{scopeLabel(scope)}</h2>
                <p>逾期任务自动置顶</p>
              </div>
              <ShieldCheck size={18} />
            </div>
            <div className="approval-list">
              {approvals.data.map((task) => (
                <button
                  key={task.id}
                  onClick={() => selectTask(task)}
                  className={cn(
                    "approval-list-row",
                    selected?.id === task.id && "selected",
                    task.is_overdue && "overdue",
                  )}
                >
                  <span
                    className={`approval-state ${task.is_overdue ? "overdue" : task.status.toLowerCase()}`}
                  >
                    {task.status === "PENDING" ? (
                      <Clock3 size={16} />
                    ) : (
                      <CheckCircle2 size={16} />
                    )}
                  </span>
                  <div>
                    <strong>{task.title}</strong>
                    <span>
                      运行 {task.run_id.slice(0, 8)} ·{" "}
                      {assignmentLabel(task)}
                    </span>
                  </div>
                  <Badge
                    tone={
                      task.is_overdue
                        ? "danger"
                        : task.status === "PENDING"
                          ? "warning"
                          : task.status === "APPROVED"
                            ? "success"
                            : "danger"
                    }
                  >
                    {task.is_overdue
                      ? "已逾期"
                      : task.status === "PENDING"
                        ? task.reminder_sent_at
                          ? "已催办"
                          : "待审批"
                        : task.status === "APPROVED"
                          ? "已批准"
                          : "已驳回"}
                  </Badge>
                </button>
              ))}
            </div>
          </Card>
          <Card className="approval-detail">
            {selected ? (
              <>
                <div className="approval-detail-head">
                  <div className="approval-detail-icon">
                    <ShieldCheck size={22} />
                  </div>
                  <div>
                    <span className="eyebrow">APPROVAL GATE</span>
                    <h2>{selected.title}</h2>
                    <button
                      className="text-button"
                      onClick={() => onOpenRun(selected.run_id)}
                    >
                      打开运行 {selected.run_id.slice(0, 8)}
                    </button>
                  </div>
                </div>
                <div className="approval-governance-facts">
                  <span>{assignmentLabel(selected)}</span>
                  <span>时限 {selected.timeout_hours} 小时</span>
                  <span>
                    截止{" "}
                    {selected.due_at
                      ? new Date(selected.due_at).toLocaleString("zh-CN")
                      : "—"}
                  </span>
                </div>
                <div className="risk-box">
                  <AlertTriangle size={17} />
                  <div>
                    <strong>风险说明</strong>
                    <p>
                      {selected.risk_summary ||
                        "审批通过前，后续节点不会执行。"}
                    </p>
                  </div>
                </div>
                <details className="json-section">
                  <summary>工作流上下文（已脱敏）</summary>
                  <pre>{JSON.stringify(selected.context, null, 2)}</pre>
                </details>
                <details className="json-section" open>
                  <summary>
                    待审批节点输出 · {selected.output_key ?? "result"}
                  </summary>
                  <pre>{JSON.stringify(selected.original_output, null, 2)}</pre>
                </details>
                {selected.status === "PENDING" ? (
                  <>
                    <label className="field">
                      <span className="field-label">
                        审批意见
                        <small>驳回时必填</small>
                      </span>
                      <Textarea
                        rows={3}
                        value={comment}
                        onChange={(event) => setComment(event.target.value)}
                        placeholder="说明批准依据，或明确写出驳回原因"
                      />
                    </label>
                    <label className="approval-modify-toggle">
                      <input
                        type="checkbox"
                        checked={modifyOutput}
                        onChange={(event) => {
                          const checked = event.target.checked;
                          setModifyOutput(checked);
                          if (checked) {
                            setOutputDraft(
                              JSON.stringify(
                                selected.original_output,
                                null,
                                2,
                              ) ?? "",
                            );
                          }
                        }}
                      />
                      <Pencil size={14} />
                      修改节点输出后批准
                    </label>
                    {modifyOutput ? (
                      <label className="field">
                        <span className="field-label">
                          修改后的输出（JSON）
                        </span>
                        <Textarea
                          rows={7}
                          value={outputDraft}
                          onChange={(event) =>
                            setOutputDraft(event.target.value)
                          }
                          className="approval-output-editor"
                        />
                      </label>
                    ) : null}
                    {decide.error ? (
                      <ErrorNotice message={decide.error.message} />
                    ) : null}
                    <div className="approval-actions">
                      <Button
                        variant="danger"
                        onClick={() =>
                          decide.mutate({
                            task: selected,
                            decision: "reject",
                          })
                        }
                        disabled={!comment.trim() || decide.isPending}
                      >
                        <X size={15} /> 驳回并返回修改
                      </Button>
                      <Button
                        onClick={() =>
                          decide.mutate({
                            task: selected,
                            decision: "approve",
                          })
                        }
                        disabled={decide.isPending}
                        data-testid="approve-task"
                      >
                        <Check size={15} />{" "}
                        {modifyOutput ? "修改后批准" : "直接批准"}
                      </Button>
                    </div>
                  </>
                ) : (
                  <div className="decision-complete">
                    <CheckCircle2 size={18} />
                    <div>
                      <strong>
                        {selected.modified_output !== null
                          ? "已修改输出并批准"
                          : "该任务已处理"}
                      </strong>
                      <p>
                        {selected.decision_comment || "未填写审批意见"}
                      </p>
                    </div>
                  </div>
                )}
              </>
            ) : null}
          </Card>
        </section>
      )}
    </div>
  );
}

function assignmentLabel(task: Approval) {
  if (task.assigned_user_id) {
    return `指定用户 ${task.assigned_user_id.slice(0, 8)}`;
  }
  return `角色 ${task.assigned_role ?? "EDITOR"}`;
}

function scopeLabel(scope: ApprovalScope) {
  return {
    pending: "待我审批",
    processed: "我已处理",
    overdue: "已逾期",
  }[scope];
}

function emptyTitle(scope: ApprovalScope) {
  return {
    pending: "没有待我审批的任务",
    processed: "尚未处理审批任务",
    overdue: "没有已逾期任务",
  }[scope];
}
