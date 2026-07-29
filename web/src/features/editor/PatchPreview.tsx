"use client";

import { AlertTriangle, CheckCircle2 } from "lucide-react";

import { Button } from "../../components/ui";
import type { ImpactReport, WorkflowPatch } from "../../lib/types";
import { ImpactReportView } from "../impact/ImpactReport";

export function PatchPreview({
  understanding,
  patch,
  impactReport,
  risks,
  pending = false,
  onCancel,
  onApply,
}: {
  understanding: string;
  patch: WorkflowPatch;
  impactReport: ImpactReport;
  risks: string[];
  pending?: boolean;
  onCancel: () => void;
  onApply: () => void;
}) {
  return (
    <div className="patch-preview" data-testid="patch-preview">
      <ImpactReportView report={impactReport} compact />
      <div className="patch-summary">
        <CheckCircle2 size={15} />
        <div>
          <strong>AI 理解</strong>
          <p>{understanding}</p>
        </div>
      </div>
      <div className="patch-ops">
        {patch.operations.map((operation, index) => (
          <div key={`${operation.op}-${index}`}>
            <span>{operationIcon(operation.op)}</span>
            <code>{operation.op}</code>
            <small>
              {operation.node?.name ??
                operation.node_id ??
                operation.edge_id ??
                operation.edge?.id}
            </small>
          </div>
        ))}
      </div>
      {risks.map((risk) => (
        <div className="patch-risk" key={risk}>
          <AlertTriangle size={14} /> {risk}
        </div>
      ))}
      <details>
        <summary>查看 DSL Patch</summary>
        <pre>{JSON.stringify(patch, null, 2)}</pre>
      </details>
      <div className="patch-actions">
        <Button variant="ghost" size="sm" onClick={onCancel}>取消</Button>
        <Button
          size="sm"
          onClick={onApply}
          disabled={pending}
          data-testid="apply-patch"
        >
          {pending ? "正在应用…" : "确认并创建版本"}
        </Button>
      </div>
    </div>
  );
}

function operationIcon(op: string) {
  if (op.startsWith("add")) return "+";
  if (op.startsWith("delete")) return "−";
  return "↻";
}
