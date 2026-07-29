"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  FileSpreadsheet,
  LoaderCircle,
  Play,
  Workflow,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import {
  Badge,
  Button,
  Card,
  ErrorNotice,
  LoadingBlock,
} from "../../components/ui";
import {
  API_BASE,
  api,
  authHeaders,
  backend,
  streamPublicRun,
  streamRun,
} from "../../lib/api";
import type { Approval, PageComponent, Run } from "../../lib/types";
import { statusLabel, statusTone } from "../workspace/Workbench";
import { PageSchemaRenderer } from "./PageSchemaRenderer";

type PublishedMetadata = {
  name: string;
  description: string;
  slug: string;
  access_type: string;
  version_id: string;
  application_id: string;
  page_schema: {
    title: string;
    description: string;
    layout: string;
    components: PageComponent[];
  };
};

export function PublishedApplication({ slug }: { slug: string }) {
  const metadata = useQuery({
    queryKey: ["published", slug],
    queryFn: () => api<PublishedMetadata>(`/api/public/apps/${slug}`),
  });
  const [file, setFile] = useState<File | null>(null);
  const [fields, setFields] = useState("project_name,project_manager,budget,progress");
  const [question, setQuestion] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<Array<Record<string, unknown>>>([]);
  const [approval, setApproval] = useState<Approval | null>(null);
  const [approvalComment, setApprovalComment] = useState("");
  const [formError, setFormError] = useState("");

  const start = useMutation({
    mutationFn: async () => {
      if (!metadata.data) throw new Error("发布信息尚未加载");
      let fileId: string | undefined;
      if (file) {
        if (metadata.data.access_type === "PUBLIC") {
          const form = new FormData();
          form.append("upload", file);
          fileId = (
            await api<{ id: string }>(`/api/public/apps/${slug}/files`, {
              method: "POST",
              body: form,
            })
          ).id;
        } else {
          fileId = (await backend.upload(file)).id;
        }
      }
      const input: Record<string, unknown> = {
        file_id: fileId,
        fields: fields.split(",").map((item) => item.trim()).filter(Boolean),
        question,
      };
      if (!fileId && metadata.data.name.includes("数据质量")) {
        input.rows = [
          { project_name: "示例项目 A", project_manager: "", budget: 8200000, progress: 68 },
          { project_name: "示例项目 B", project_manager: "李经理", budget: 9100000, progress: 52 },
          { project_name: "示例项目 B", project_manager: "李经理", budget: 9100000, progress: 52 },
        ];
      }
      const created =
        metadata.data.access_type === "PUBLIC"
          ? await api<Run>(`/api/public/apps/${slug}/runs`, {
              method: "POST",
              body: JSON.stringify({ input, mode: "FORMAL" }),
            })
          : await backend.createRun(metadata.data.application_id, input, "FORMAL");
      setRun(created);
      setEvents([]);
      const stream =
        metadata.data.access_type === "PUBLIC"
          ? streamPublicRun.bind(null, slug)
          : streamRun;
      void stream(created.id, (event) => {
        setEvents((current) => [...current.slice(-99), event]);
        const status = event.status;
        if (typeof status === "string" && ["WAITING_APPROVAL", "SUCCEEDED", "FAILED", "CANCELLED"].includes(status)) {
          void refreshRun(created.id);
        }
      }).catch(() =>
        setEvents((current) => [
          ...current.slice(-99),
          { type: "stream.fallback", status: "RUNNING" },
        ]),
      );
      void monitorRun(created.id).catch((error: unknown) =>
        setFormError(error instanceof Error ? error.message : "运行状态同步失败"),
      );
      return created;
    },
  });

  async function refreshRun(runId: string) {
    if (!metadata.data) return null;
    const nextRun =
      metadata.data.access_type === "PUBLIC"
        ? await api<Run>(`/api/public/apps/${slug}/runs/${runId}`)
        : await backend.run(runId);
    setRun(nextRun);
    if (nextRun.node_runs.length) {
      setEvents(
        nextRun.node_runs.map((nodeRun) => ({
          type: nodeRun.status === "WAITING_APPROVAL" ? "node.waiting" : "node.completed",
          node_name: nodeRun.node_name,
          status: nodeRun.status,
          duration_ms: nodeRun.duration_ms,
        })),
      );
    }
    if (nextRun.status === "WAITING_APPROVAL" && metadata.data.access_type !== "PUBLIC") {
      const task = (await backend.approvals()).find(
        (item) => item.run_id === runId && item.status === "PENDING",
      );
      setApproval(task ?? null);
    }
    return nextRun;
  }

  async function monitorRun(runId: string) {
    let lastError: unknown;
    for (let attempt = 0; attempt < 120; attempt += 1) {
      try {
        const nextRun = await refreshRun(runId);
        if (!nextRun) return;
        if (["WAITING_APPROVAL", "SUCCEEDED", "FAILED", "CANCELLED"].includes(nextRun.status)) {
          return;
        }
        lastError = undefined;
      } catch (error: unknown) {
        lastError = error;
      }
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
    if (lastError) throw lastError;
  }

  async function decide(decision: "approve" | "reject") {
    if (!approval || !run) return;
    const comment = approvalComment.trim();
    if (decision === "reject" && !comment) {
      setFormError("驳回必须填写意见");
      return;
    }
    if (decision === "approve") {
      await backend.approve(approval.id, comment || "审批通过");
    } else {
      await backend.reject(approval.id, comment);
    }
    setApproval(null);
    setApprovalComment("");
    setFormError("");
    await new Promise((resolve) => setTimeout(resolve, 300));
    void streamRun(run.id, (event) => {
      setEvents((current) => [...current.slice(-99), event]);
      if (event.status === "SUCCEEDED" || event.status === "FAILED" || event.status === "WAITING_APPROVAL") {
        void refreshRun(run.id);
      }
    }).catch(() =>
      setEvents((current) => [
        ...current.slice(-99),
        { type: "stream.fallback", status: "RUNNING" },
      ]),
    );
    void monitorRun(run.id).catch((error: unknown) =>
      setFormError(error instanceof Error ? error.message : "恢复运行状态同步失败"),
    );
  }

  async function downloadReport() {
    if (!run) return;
    const publicAccess = metadata.data?.access_type === "PUBLIC";
    const response = await fetch(
      publicAccess
        ? `${API_BASE}/api/public/apps/${slug}/runs/${run.id}/report`
        : `${API_BASE}/api/runs/${run.id}/report`,
      { headers: publicAccess ? {} : authHeaders() },
    );
    if (!response.ok) {
      setFormError("报告尚不可下载");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `yenz-report-${run.id.slice(0, 8)}.md`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  const report = useMemo(() => {
    const result = run?.output_data.result;
    return typeof result === "string" ? result : result ? JSON.stringify(result, null, 2) : "";
  }, [run]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setFormError("");
    start.mutate();
  }

  if (metadata.isLoading) return <LoadingBlock label="正在加载发布应用" />;
  if (metadata.error) return <ErrorNotice message={metadata.error.message} />;
  if (!metadata.data) return null;

  return (
    <main className="published-page">
      <header className="published-nav">
        <div><div className="brand-mark"><Workflow size={19} /></div><strong>Yenz Studio</strong></div>
        <Badge tone="neutral">已发布版本 · {metadata.data.version_id.slice(0, 8)}</Badge>
      </header>
      <section className="published-shell">
        <div className="published-title">
          <span className="eyebrow">PUBLISHED ENTERPRISE APPLICATION</span>
          <h1>{metadata.data.page_schema.title || metadata.data.name}</h1>
          <p>{metadata.data.page_schema.description || metadata.data.description}</p>
          <PageSchemaRenderer
            section="intro"
            components={metadata.data.page_schema.components}
            file={file}
            fields={fields}
            question={question}
            run={run}
            approval={approval}
            report={report}
            approvalComment={approvalComment}
            onFile={setFile}
            onFields={setFields}
            onQuestion={setQuestion}
            onApprovalComment={setApprovalComment}
            onDecision={(decision) => void decide(decision)}
            onDownload={() => void downloadReport()}
          />
        </div>
        <section className="published-grid">
          <Card className="published-form-card">
            <div className="section-head compact">
              <div><h2>运行输入</h2><p>数据仅用于本次工作流运行</p></div>
              <FileSpreadsheet size={19} />
            </div>
            <form onSubmit={submit}>
              <PageSchemaRenderer
                section="input"
                components={metadata.data.page_schema.components}
                file={file}
                fields={fields}
                question={question}
                run={run}
                approval={approval}
                report={report}
                approvalComment={approvalComment}
                onFile={setFile}
                onFields={setFields}
                onQuestion={setQuestion}
                onApprovalComment={setApprovalComment}
                onDecision={(decision) => void decide(decision)}
                onDownload={() => void downloadReport()}
              />
              {(start.error || formError) ? <ErrorNotice message={start.error?.message ?? formError} /> : null}
              <Button type="submit" className="published-run-button" disabled={start.isPending}>
                {start.isPending ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />}
                {start.isPending ? "正在启动…" : "开始数据质量巡检"}
              </Button>
            </form>
          </Card>
          <Card className="published-progress-card">
            <div className="section-head compact">
              <div><h2>运行进度</h2><p>{run ? `运行 ${run.id.slice(0, 8)}` : "等待输入"}</p></div>
              {run ? <Badge tone={statusTone(run.status)}>{statusLabel(run.status)}</Badge> : null}
            </div>
            {!run ? (
              <div className="published-waiting">
                <div className="workflow-route">
                  <span /><span /><span /><span /><span />
                </div>
                <p>提交表单后，这里会实时显示节点事件和审批状态。</p>
              </div>
            ) : (
              <>
                <PageSchemaRenderer
                  section="runtime"
                  components={metadata.data.page_schema.components}
                  file={file}
                  fields={fields}
                  question={question}
                  run={run}
                  approval={approval}
                  report={report}
                  approvalComment={approvalComment}
                  onFile={setFile}
                  onFields={setFields}
                  onQuestion={setQuestion}
                  onApprovalComment={setApprovalComment}
                  onDecision={(decision) => void decide(decision)}
                  onDownload={() => void downloadReport()}
                />
                {run.status === "WAITING_APPROVAL" &&
                metadata.data.access_type === "PUBLIC" ? (
                  <div className="schema-alert info">
                    已暂停等待内部审批人处理；公开访问者不能执行审批动作。
                  </div>
                ) : null}
                <div className="published-event-list">
                  {events.map((event, index) => (
                    <div key={`${String(event.type)}-${index}`}>
                      <span className={`status-dot ${String(event.status ?? "pending").toLowerCase()}`} />
                      <strong>{event.node_name ? String(event.node_name) : eventLabel(String(event.type))}</strong>
                      <time>{event.duration_ms ? `${String(event.duration_ms)} ms` : ""}</time>
                    </div>
                  ))}
                </div>
                {run.error ? <div className="published-error"><AlertTriangle size={16} /> {run.error}</div> : null}
              </>
            )}
          </Card>
        </section>
        {report ? (
          <Card className="published-report">
            <div className="section-head compact">
              <div><h2>数据质量报告</h2><p>Markdown 以安全纯文本方式渲染</p></div>
              <PageSchemaRenderer
                section="result"
                components={metadata.data.page_schema.components.filter((item) => item.type === "Button")}
                file={file}
                fields={fields}
                question={question}
                run={run}
                approval={approval}
                report={report}
                approvalComment={approvalComment}
                onFile={setFile}
                onFields={setFields}
                onQuestion={setQuestion}
                onApprovalComment={setApprovalComment}
                onDecision={(decision) => void decide(decision)}
                onDownload={() => void downloadReport()}
              />
            </div>
            <PageSchemaRenderer
              section="result"
              components={metadata.data.page_schema.components.filter((item) => item.type === "Markdown")}
              file={file}
              fields={fields}
              question={question}
              run={run}
              approval={approval}
              report={report}
              approvalComment={approvalComment}
              onFile={setFile}
              onFields={setFields}
              onQuestion={setQuestion}
              onApprovalComment={setApprovalComment}
              onDecision={(decision) => void decide(decision)}
              onDownload={() => void downloadReport()}
            />
          </Card>
        ) : null}
      </section>
    </main>
  );
}

function eventLabel(type: string) {
  return {
    "run.started": "工作流已启动",
    "node.started": "节点开始执行",
    "node.completed": "节点执行完成",
    "node.waiting": "等待人工审批",
    "run.completed": "工作流运行成功",
    "run.failed": "工作流运行失败",
    "stream.fallback": "实时通道已切换为状态轮询",
  }[type] ?? (type && type !== "undefined" ? type : "运行状态更新");
}
