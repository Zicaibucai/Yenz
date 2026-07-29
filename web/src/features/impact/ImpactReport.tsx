"use client";

import {
  AlertTriangle,
  Boxes,
  FlaskConical,
  GitFork,
  Link2,
  ServerCog,
} from "lucide-react";

import { Badge } from "../../components/ui";
import type { ImpactReport } from "../../lib/types";

export function ImpactReportView({
  report,
  compact = false,
}: {
  report: ImpactReport;
  compact?: boolean;
}) {
  const tone =
    report.risk.level === "HIGH"
      ? "danger"
      : report.risk.level === "MEDIUM"
        ? "warning"
        : "success";
  return (
    <section className={`impact-report ${compact ? "compact" : ""}`}>
      <header>
        <div>
          <strong>确定性影响报告</strong>
          <span>报告 {report.report_id}</span>
        </div>
        <Badge tone={tone}>{riskLabel(report.risk.level)}</Badge>
      </header>
      <div className="impact-metrics">
        <ImpactMetric
          icon={<Boxes size={14} />}
          label="受影响节点"
          value={report.affected_nodes.length}
        />
        <ImpactMetric
          icon={<Link2 size={14} />}
          label="变量/表达式引用"
          value={report.references.length}
        />
        <ImpactMetric
          icon={<ServerCog size={14} />}
          label="绑定环境"
          value={report.environments.length}
        />
        <ImpactMetric
          icon={<FlaskConical size={14} />}
          label="关联测试"
          value={report.tests.length}
        />
      </div>
      <div className="impact-sections">
        <ImpactSection
          icon={<GitFork size={13} />}
          title="节点波及链"
          empty="没有节点受到波及"
          items={report.affected_nodes.map(
            (node) =>
              `${node.name} (${node.id}) · ${node.reason}${node.distance ? ` · 下游 ${node.distance} 跳` : ""}`,
          )}
        />
        <ImpactSection
          icon={<Link2 size={13} />}
          title="引用位置"
          empty="没有变量或表达式引用变更节点输出"
          items={report.references.map(
            (reference) =>
              `${reference.owner_type}:${reference.owner_id} · ${reference.field} → ${reference.referenced_node_id}`,
          )}
        />
        <ImpactSection
          icon={<ServerCog size={13} />}
          title="绑定环境"
          empty="当前没有已绑定发布环境"
          items={report.environments.map(
            (environment) =>
              `${environment.name}${environment.version_id ? ` · ${environment.version_id.slice(0, 8)}` : ""}`,
          )}
        />
        <ImpactSection
          icon={<FlaskConical size={13} />}
          title="关联测试"
          empty="没有测试用例引用变更节点"
          items={report.tests.map(
            (test) =>
              `${test.name} · ${test.referenced_node_ids.join("、")}`,
          )}
        />
        {report.graph_findings.introduced_cycles.length ? (
          <ImpactSection
            icon={<AlertTriangle size={13} />}
            title="图结构问题"
            empty=""
            danger
            items={report.graph_findings.introduced_cycles.map(
              (cycle) => `新循环：${cycle.nodes.join(" → ")}`,
            )}
          />
        ) : null}
      </div>
      <div className="impact-risk-reasons">
        {report.risk.reasons.map((reason) => (
          <span key={reason}>{reason}</span>
        ))}
      </div>
      <p className="impact-narrative">
        <strong>说明：</strong>
        {report.summary}
      </p>
    </section>
  );
}

function ImpactMetric({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: number;
}) {
  return (
    <div>
      {icon}
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}

function ImpactSection({
  icon,
  title,
  items,
  empty,
  danger = false,
}: {
  icon: React.ReactNode;
  title: string;
  items: string[];
  empty: string;
  danger?: boolean;
}) {
  return (
    <details className={danger ? "danger" : ""} open={danger}>
      <summary>
        {icon}
        {title} <span>{items.length}</span>
      </summary>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      ) : (
        <p>{empty}</p>
      )}
    </details>
  );
}

function riskLabel(level: ImpactReport["risk"]["level"]) {
  return { HIGH: "高风险", MEDIUM: "中风险", LOW: "低风险" }[level];
}
