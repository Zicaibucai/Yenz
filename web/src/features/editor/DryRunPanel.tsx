"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Download,
  GitCompareArrows,
  LoaderCircle,
  Route,
  ShieldCheck,
  Timer,
  UserCheck,
} from "lucide-react";
import {
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  Badge,
  Button,
  ErrorNotice,
  LoadingBlock,
  Textarea,
  cn,
} from "../../components/ui";
import { backend } from "../../lib/api";
import type {
  DryRunReport,
  DryRunRequest,
  GovernanceComparison,
} from "../../lib/types";

const DEFAULT_INPUT = JSON.stringify(
  {
    amount: 1_200_000,
    approved: true,
    question: "模拟采购申请是否满足制度要求？",
    rows: [
      {
        project_name: "模拟项目 A",
        owner: "模拟用户",
        amount: 1_200_000,
      },
      {
        project_name: "模拟项目 B",
        owner: "",
        amount: 80_000,
      },
    ],
    fields: ["project_name", "owner", "amount"],
  },
  null,
  2,
);

export function DryRunPanel({
  appId,
  report,
  onReport,
}: {
  appId: string;
  report: DryRunReport | null;
  onReport: (report: DryRunReport) => void;
}) {
  const context = useQuery({
    queryKey: ["dry-run-context", appId],
    queryFn: () => backend.dryRunContext(appId),
  });
  const [source, setSource] = useState<"SYNTHETIC" | "HISTORICAL">(
    "SYNTHETIC",
  );
  const [historicalRunId, setHistoricalRunId] = useState("");
  const [inputText, setInputText] = useState(DEFAULT_INPUT);
  const [deleteNodeId, setDeleteNodeId] = useState("");
  const [comparison, setComparison] =
    useState<GovernanceComparison | null>(null);
  const [localError, setLocalError] = useState("");
  const resolvedHistoricalRunId =
    historicalRunId || context.data?.historical_runs[0]?.id || "";
  const resolvedDeleteNodeId =
    deleteNodeId || context.data?.deletable_nodes[0]?.id || "";

  function payload(): DryRunRequest {
    if (source === "HISTORICAL") {
      if (!resolvedHistoricalRunId) {
        throw new Error("当前应用没有可复用的历史运行");
      }
      return {
        data_source: source,
        input: {},
        historical_run_id: resolvedHistoricalRunId,
      };
    }
    let input: Record<string, unknown>;
    try {
      input = JSON.parse(inputText) as Record<string, unknown>;
    } catch {
      throw new Error("合成测试数据必须是合法 JSON");
    }
    return { data_source: source, input };
  }

  const simulate = useMutation({
    mutationFn: () => backend.dryRun(appId, payload()),
    onSuccess: (next) => {
      setComparison(null);
      setLocalError("");
      onReport(next);
    },
    onError: (error) => setLocalError(error.message),
  });
  const compare = useMutation({
    mutationFn: () =>
      backend.governanceDemo(appId, {
        ...payload(),
        delete_node_id: resolvedDeleteNodeId || undefined,
      }),
    onSuccess: (next) => {
      setComparison(next);
      setLocalError("");
      onReport(next.governed_change.dry_run);
    },
    onError: (error) => setLocalError(error.message),
  });
  const exporting = useMutation({
    mutationFn: () => backend.exportDryRun(appId, payload()),
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `SIMULATED-dry-run-${report?.simulation_id ?? "preview"}.json`;
      link.click();
      URL.revokeObjectURL(url);
    },
    onError: (error) => setLocalError(error.message),
  });

  const pending = simulate.isPending || compare.isPending;
  const selectedDeleteNode = useMemo(
    () =>
      context.data?.deletable_nodes.find(
        (item) => item.id === resolvedDeleteNodeId,
      ),
    [context.data, resolvedDeleteNodeId],
  );

  if (context.isLoading) {
    return <LoadingBlock label="正在准备模拟运行上下文" />;
  }
  if (context.error) {
    return (
      <ErrorNotice
        message={context.error.message}
        onRetry={() => void context.refetch()}
      />
    );
  }

  return (
    <div className="dry-run-panel" data-testid="dry-run-panel">
      <aside className="dry-run-controls">
        <div className="simulation-marker">
          <ShieldCheck size={15} />
          <div>
            <strong>模拟数据 / SIMULATED DATA</strong>
            <span>不会调用模型、HTTP、通知或子工作流</span>
          </div>
        </div>
        <div className="dry-source-switch">
          <button
            className={cn(source === "SYNTHETIC" && "active")}
            onClick={() => setSource("SYNTHETIC")}
          >
            合成测试数据
          </button>
          <button
            className={cn(source === "HISTORICAL" && "active")}
            onClick={() => setSource("HISTORICAL")}
          >
            历史输入副本
          </button>
        </div>
        {source === "SYNTHETIC" ? (
          <Textarea
            value={inputText}
            onChange={(event) => setInputText(event.target.value)}
            aria-label="模拟运行输入 JSON"
            spellCheck={false}
          />
        ) : (
          <label className="dry-select">
            <span>历史运行（只读取输入副本）</span>
            <select
              className="input"
              value={resolvedHistoricalRunId}
              onChange={(event) => setHistoricalRunId(event.target.value)}
            >
              {!context.data?.historical_runs.length ? (
                <option value="">暂无历史运行</option>
              ) : null}
              {context.data?.historical_runs.map((item) => (
                <option value={item.id} key={item.id}>
                  v{item.version_number ?? "?"} · {item.status} ·{" "}
                  {new Date(item.created_at).toLocaleString("zh-CN")}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="dry-actions">
          <Button
            size="sm"
            onClick={() => simulate.mutate()}
            disabled={pending}
            data-testid="start-dry-run"
          >
            {simulate.isPending ? (
              <LoaderCircle className="spin" size={14} />
            ) : (
              <Route size={14} />
            )}
            生成路径预测
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => exporting.mutate()}
            disabled={!report || exporting.isPending}
          >
            <Download size={14} /> 导出模拟 JSON
          </Button>
        </div>
        <div className="governance-demo-control">
          <label>
            <span>同一删除变更</span>
            <select
              className="input"
              value={resolvedDeleteNodeId}
              onChange={(event) => setDeleteNodeId(event.target.value)}
            >
              {context.data?.deletable_nodes.map((item) => (
                <option value={item.id} key={item.id}>
                  {item.name} · {item.type}
                </option>
              ))}
            </select>
          </label>
          <Button
            size="sm"
            variant="danger"
            disabled={!selectedDeleteNode || pending}
            onClick={() => compare.mutate()}
            data-testid="governance-comparison"
          >
            {compare.isPending ? (
              <LoaderCircle className="spin" size={14} />
            ) : (
              <GitCompareArrows size={14} />
            )}
            治理对比演示
          </Button>
        </div>
        {localError ? <ErrorNotice message={localError} /> : null}
      </aside>

      <section className="dry-run-results">
        {pending ? (
          <LoadingBlock
            label={
              compare.isPending
                ? "正在隔离应用同一删除变更并比较结果"
                : "正在确定性预测路径、审批与失败点"
            }
          />
        ) : comparison ? (
          <GovernanceComparisonView comparison={comparison} />
        ) : report ? (
          <DryRunReportView report={report} />
        ) : (
          <div className="dry-run-empty">
            <Route size={22} />
            <div>
              <strong>尚未生成模拟预测</strong>
              <p>选择数据来源后运行；路径会同步高亮到上方画布。</p>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

function DryRunReportView({ report }: { report: DryRunReport }) {
  return (
    <div className="dry-report">
      <header>
        <div>
          <span className="eyebrow">SIMULATION ONLY</span>
          <strong>{report.marker}</strong>
          <p>{report.summary}</p>
        </div>
        <Badge
          tone={report.possible_failures.length ? "warning" : "success"}
        >
          {report.possible_failures.length} 个可能失败项
        </Badge>
      </header>
      <div className="dry-metrics">
        <DryMetric
          icon={<Route size={14} />}
          label="预计路径"
          value={`${report.predicted_paths.length} 条`}
        />
        <DryMetric
          icon={<UserCheck size={14} />}
          label="审批等待"
          value={`${report.expected_approvals.length} 处`}
        />
        <DryMetric
          icon={<Timer size={14} />}
          label="估算总耗时"
          value={formatDuration(report.estimated_total_duration_ms)}
        />
        <DryMetric
          icon={<AlertTriangle size={14} />}
          label="外部调用"
          value="0 次"
        />
      </div>
      <div className="dry-report-columns">
        <section>
          <h4>逐节点预测</h4>
          <div className="dry-node-list">
            {report.node_predictions.map((item) => (
              <article
                key={item.node_id}
                className={cn(
                  item.status === "LIKELY_FAILURE" && "failure",
                  item.status === "WAITING_PREDICTED" && "waiting",
                )}
              >
                <span>{item.sequence}</span>
                <div>
                  <strong>{item.node_name}</strong>
                  <p>{item.rationale}</p>
                </div>
                <time>
                  {formatDuration(item.estimated_duration_ms)}
                  <small>
                    {item.duration_source === "HISTORICAL_AVERAGE"
                      ? `历史 ${item.historical_sample_count} 次`
                      : "类型基线"}
                  </small>
                </time>
              </article>
            ))}
          </div>
        </section>
        <section>
          <h4>分支、审批与失败依据</h4>
          {report.branch_evaluations.map((branch) => (
            <details key={branch.node_id}>
              <summary>{branch.node_name} · 分支判断</summary>
              {branch.evaluations.map((item) => (
                <p key={item.edge_id}>
                  <Badge tone={item.matched ? "success" : "neutral"}>
                    {item.matched ? "命中" : "未命中"}
                  </Badge>{" "}
                  {item.rationale}
                </p>
              ))}
            </details>
          ))}
          {report.expected_approvals.map((approval) => (
            <details key={approval.node_id}>
              <summary>{approval.node_name} · 预计等待审批</summary>
              <p>{approval.rationale}</p>
              <p>节点时限：{approval.timeout_hours} 小时</p>
            </details>
          ))}
          {report.possible_failures.map((failure, index) => (
            <article
              className="dry-failure"
              key={`${failure.node_id}-${failure.category}-${index}`}
            >
              <Badge
                tone={failure.severity === "HIGH" ? "danger" : "warning"}
              >
                {failure.severity}
              </Badge>
              <div>
                <strong>
                  {failure.node_name} · {failure.category}
                </strong>
                <p>{failure.reason}</p>
                <span>{failure.recommendation}</span>
              </div>
            </article>
          ))}
          {!report.branch_evaluations.length &&
          !report.expected_approvals.length &&
          !report.possible_failures.length ? (
            <p className="dry-inline-empty">当前输入未发现分支、审批或失败预测。</p>
          ) : null}
        </section>
      </div>
    </div>
  );
}

function GovernanceComparisonView({
  comparison,
}: {
  comparison: GovernanceComparison;
}) {
  return (
    <div className="governance-comparison-view">
      <header>
        <div>
          <span className="eyebrow">SAME CHANGE / ISOLATED DEMO</span>
          <strong>
            同一变更：删除“{comparison.same_change.node_name}”
          </strong>
          <p>{comparison.marker}；正式版本没有被修改。</p>
        </div>
      </header>
      <div className="comparison-grid">
        <article className="comparison-direct">
          <Badge tone="danger">FAILED</Badge>
          <h4>{comparison.direct_change.title}</h4>
          <p>{comparison.direct_change.explanation}</p>
          <p>
            失败运行 ID：{" "}
            <code>
              {comparison.direct_change.run_id?.slice(0, 8) ?? "未记录"}
            </code>{" "}
            · {comparison.direct_change.run_mode}
          </p>
          <ol>
            {comparison.direct_change.trace.map((item, index) => (
              <li key={`${item.node_id}-${index}`}>
                <strong>{item.node_id ?? "下游"}</strong>
                <span>{item.status}</span>
                <p>{item.message}</p>
              </li>
            ))}
          </ol>
        </article>
        <article className="comparison-governed">
          <Badge tone="success">发布前拦截</Badge>
          <h4>{comparison.governed_change.title}</h4>
          <p>
            风险{" "}
            {comparison.governed_change.impact_report.risk.level} · 波及{" "}
            {
              comparison.governed_change.impact_report.affected_nodes.length
            }{" "}
            个节点 · 干跑发现{" "}
            {
              comparison.governed_change.dry_run.possible_failures.length
            }{" "}
            项
          </p>
          <div className="comparison-affected">
            {comparison.governed_change.impact_report.affected_nodes.map(
              (item) => (
                <span key={item.id}>
                  {item.name} · {item.reason}
                </span>
              ),
            )}
          </div>
          <strong className="prevented-message">
            正式失败已在 experiment 候选分支中提前发现
          </strong>
        </article>
      </div>
    </div>
  );
}

function DryMetric({
  icon,
  label,
  value,
}: {
  icon: ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div>
      {icon}
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function formatDuration(milliseconds: number) {
  if (milliseconds >= 3_600_000) {
    return `${Math.round(milliseconds / 3_600_000)} 小时`;
  }
  if (milliseconds >= 60_000) {
    return `${Math.round(milliseconds / 60_000)} 分钟`;
  }
  if (milliseconds >= 1000) {
    return `${(milliseconds / 1000).toFixed(1)} 秒`;
  }
  return `${milliseconds} ms`;
}
