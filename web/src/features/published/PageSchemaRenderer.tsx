import {
  Check,
  Download,
  ShieldCheck,
  UploadCloud,
  X,
} from "lucide-react";
import type { ChangeEvent } from "react";

import { Badge, Button, Field, Input, Textarea } from "../../components/ui";
import type { Approval, PageComponent, Run } from "../../lib/types";
import { statusLabel, statusTone } from "../workspace/Workbench";

type RendererProps = {
  components: PageComponent[];
  file: File | null;
  fields: string;
  question: string;
  run: Run | null;
  approval: Approval | null;
  report: string;
  approvalComment?: string;
  onFile: (file: File | null) => void;
  onFields: (value: string) => void;
  onQuestion: (value: string) => void;
  onApprovalComment?: (value: string) => void;
  onDecision: (decision: "approve" | "reject") => void;
  onDownload: () => void;
};

type RuntimeProps = Omit<RendererProps, "components">;

const inputTypes = new Set(["FileUpload", "Select", "TextInput", "TextArea"]);
const runtimeTypes = new Set(["RunStatus", "MetricCard", "Table", "JSONViewer", "ApprovalCard"]);
const resultTypes = new Set(["Markdown", "Button"]);

export function PageSchemaRenderer({
  components,
  section,
  ...props
}: RendererProps & { section: "intro" | "input" | "runtime" | "result" }) {
  const accepted =
    section === "input"
      ? inputTypes
      : section === "runtime"
        ? runtimeTypes
        : section === "result"
          ? resultTypes
          : new Set(["Text", "Alert"]);

  return (
    <>
      {components
        .filter((component) => accepted.has(component.type))
        .map((component) => (
          <SchemaComponent key={component.id} component={component} {...props} />
        ))}
    </>
  );
}

function SchemaComponent({
  component,
  file,
  fields,
  question,
  run,
  approval,
  report,
  approvalComment = "",
  onFile,
  onFields,
  onQuestion,
  onApprovalComment,
  onDecision,
  onDownload,
}: RuntimeProps & { component: PageComponent }) {
  const { props } = component;
  const label = stringProp(props.label) || stringProp(props.text) || component.id;

  if (component.type === "Heading") {
    return <h2 className="schema-heading">{label}</h2>;
  }
  if (component.type === "Text") {
    return <p className="schema-text">{label}</p>;
  }
  if (component.type === "Alert") {
    return <div className={`schema-alert ${stringProp(props.tone) || "info"}`}>{label}</div>;
  }
  if (component.type === "FileUpload") {
    return (
      <Field label={label} hint="未选择文件时会使用内置脱敏样例。">
        <label className="file-drop">
          <UploadCloud size={22} />
          <strong>{file?.name ?? "选择或拖入文件"}</strong>
          <span>CSV / XLSX · 最大 20MB</span>
          <input
            type="file"
            accept={stringProp(props.accept) || ".csv,.xlsx"}
            onChange={(event: ChangeEvent<HTMLInputElement>) =>
              onFile(event.target.files?.[0] ?? null)
            }
          />
        </label>
      </Field>
    );
  }
  if (component.type === "Select") {
    return (
      <Field label={label} hint="使用英文逗号分隔">
        <Input value={fields} onChange={(event) => onFields(event.target.value)} />
      </Field>
    );
  }
  if (component.type === "TextInput") {
    return (
      <Field label={label}>
        <Input value={question} onChange={(event) => onQuestion(event.target.value)} />
      </Field>
    );
  }
  if (component.type === "TextArea") {
    return (
      <Field label={label}>
        <Textarea
          rows={3}
          value={question}
          onChange={(event) => onQuestion(event.target.value)}
          placeholder={stringProp(props.placeholder) || "填写补充说明"}
        />
      </Field>
    );
  }
  if (component.type === "RunStatus") {
    return run ? (
      <div className="schema-status">
        <span>运行状态</span>
        <Badge tone={statusTone(run.status)}>{statusLabel(run.status)}</Badge>
      </div>
    ) : null;
  }
  if (component.type === "MetricCard") {
    const summary = objectAt(run?.state_data, ["data", "quality_summary"]);
    return summary ? (
      <div className="schema-metrics">
        {Object.entries(summary).slice(0, 5).map(([key, value]) => (
          <div key={key}><span>{metricLabel(key)}</span><strong>{String(value)}</strong></div>
        ))}
      </div>
    ) : null;
  }
  if (component.type === "Table") {
    const issues = arrayAt(run?.state_data, ["data", "issues"]);
    return issues.length ? (
      <div className="schema-table-wrap">
        <table className="schema-table">
          <thead><tr><th>问题</th><th>字段</th><th>数量</th><th>等级</th></tr></thead>
          <tbody>
            {issues.map((issue, index) => (
              <tr key={`${String(issue.type)}-${index}`}>
                <td>{String(issue.type ?? "—")}</td>
                <td>{String(issue.field ?? "—")}</td>
                <td>{String(issue.count ?? "—")}</td>
                <td>{String(issue.severity ?? "—")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    ) : null;
  }
  if (component.type === "JSONViewer") {
    return run ? <pre className="schema-json">{JSON.stringify(run.output_data, null, 2)}</pre> : null;
  }
  if (component.type === "ApprovalCard") {
    return approval ? (
      <div className="published-approval">
        <ShieldCheck size={22} />
        <div><strong>{approval.title}</strong><p>{approval.risk_summary}</p></div>
        <div>
          <Textarea
            rows={2}
            value={approvalComment}
            onChange={(event) => onApprovalComment?.(event.target.value)}
            placeholder="驳回时必须填写意见"
            aria-label="发布页审批意见"
          />
          <Button
            variant="danger"
            size="sm"
            onClick={() => onDecision("reject")}
            disabled={!approvalComment.trim()}
          >
            <X size={14} /> 驳回
          </Button>
          <Button size="sm" onClick={() => onDecision("approve")}>
            <Check size={14} /> 批准
          </Button>
        </div>
      </div>
    ) : null;
  }
  if (component.type === "Markdown") {
    return report ? <pre className="markdown-output">{report}</pre> : null;
  }
  if (component.type === "Button" && stringProp(props.action) === "download_report") {
    return (
      <Button size="sm" onClick={onDownload} disabled={run?.status !== "SUCCEEDED"}>
        <Download size={15} /> {label || "下载报告"}
      </Button>
    );
  }
  return null;
}

function stringProp(value: unknown) {
  return typeof value === "string" ? value : "";
}

function objectAt(source: unknown, path: string[]): Record<string, unknown> | null {
  let current = source;
  for (const key of path) {
    if (!current || typeof current !== "object" || Array.isArray(current)) return null;
    current = (current as Record<string, unknown>)[key];
  }
  return current && typeof current === "object" && !Array.isArray(current)
    ? (current as Record<string, unknown>)
    : null;
}

function arrayAt(source: unknown, path: string[]): Array<Record<string, unknown>> {
  let current = source;
  for (const key of path) {
    if (!current || typeof current !== "object" || Array.isArray(current)) return [];
    current = (current as Record<string, unknown>)[key];
  }
  return Array.isArray(current)
    ? current.filter((item): item is Record<string, unknown> =>
        Boolean(item) && typeof item === "object" && !Array.isArray(item))
    : [];
}

function metricLabel(key: string) {
  return {
    total_rows: "数据行数",
    total_columns: "字段数",
    issue_count: "问题数",
    score: "质量评分",
    duplicate_rows: "重复行",
  }[key] ?? key;
}
