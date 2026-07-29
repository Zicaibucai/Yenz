"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUpRight,
  Check,
  Clipboard,
  Code2,
  ExternalLink,
  GitCommitHorizontal,
  Globe2,
  History,
  LockKeyhole,
  Rocket,
  RotateCcw,
  Save,
  ServerCog,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";

import {
  Badge,
  Button,
  Card,
  ErrorNotice,
  Field,
  LoadingBlock,
  Modal,
  Textarea,
  cn,
} from "../../components/ui";
import { api, backend } from "../../lib/api";
import type {
  Application,
  ApplicationEnvironment,
  Deployment,
} from "../../lib/types";
import { ImpactReportView } from "../impact/ImpactReport";

type ReleaseAction =
  | { kind: "DEPLOY"; versionId: string }
  | { kind: "PROMOTE"; versionId: string }
  | { kind: "ROLLBACK"; versionId: string };

type ProviderSummary = {
  id: string;
  display_name: string;
  model: string;
  mode: string;
};

type EnvironmentDraft = {
  accessType?: ApplicationEnvironment["access_type"];
  providerMode?: ApplicationEnvironment["model_provider_mode"];
  providerId?: string;
  variablesText?: string;
};

export function PublishPage({
  application,
  onBack,
}: {
  application: Application;
  onBack: () => void;
}) {
  const queryClient = useQueryClient();
  const environments = useQuery({
    queryKey: ["environments", application.id],
    queryFn: () => backend.environments(application.id),
  });
  const versions = useQuery({
    queryKey: ["versions", application.id],
    queryFn: () => backend.versions(application.id),
  });
  const providers = useQuery({
    queryKey: ["models"],
    queryFn: () => api<ProviderSummary[]>("/api/models"),
  });
  const [selectedName, setSelectedName] =
    useState<ApplicationEnvironment["name"]>("dev");
  const selected = environments.data?.find(
    (item) => item.name === selectedName,
  );
  const staging = environments.data?.find((item) => item.name === "staging");
  const [versionId, setVersionId] = useState(
    application.current_version_id ?? "",
  );
  const [drafts, setDrafts] = useState<Record<string, EnvironmentDraft>>({});
  const selectedDraft = selected ? drafts[selected.id] : undefined;
  const accessType =
    selectedDraft?.accessType ?? selected?.access_type ?? "INTERNAL";
  const providerMode =
    selectedDraft?.providerMode ?? selected?.model_provider_mode ?? "WORKSPACE";
  const providerId =
    selectedDraft?.providerId ?? selected?.model_provider_id ?? "";
  const variablesText =
    selectedDraft?.variablesText ??
    JSON.stringify(selected?.variables ?? {}, null, 2);
  const [variablesError, setVariablesError] = useState("");
  const [freezeKnowledge, setFreezeKnowledge] = useState(true);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [pendingAction, setPendingAction] = useState<ReleaseAction | null>(null);
  const [lastDeployment, setLastDeployment] = useState<Deployment | null>(null);
  const [lastEnvironment, setLastEnvironment] =
    useState<ApplicationEnvironment | null>(null);
  const [copied, setCopied] = useState("");

  const targetVersionId =
    versionId || application.current_version_id || versions.data?.[0]?.id || "";

  function updateDraft(change: EnvironmentDraft) {
    if (!selected) return;
    setDrafts((current) => ({
      ...current,
      [selected.id]: { ...current[selected.id], ...change },
    }));
  }

  const pendingApproval = selected?.deployments.find(
    (item) => item.status === "PENDING_APPROVAL",
  );
  const rollbackVersions = (() => {
    const seen = new Set<string>();
    return (
      selected?.deployments.filter((item) => {
        if (
          item.status !== "SUPERSEDED" ||
          item.version_id === selected.current_version_id ||
          seen.has(item.version_id)
        ) {
          return false;
        }
        seen.add(item.version_id);
        return true;
      }) ?? []
    );
  })();

  const impact = useMutation({
    mutationFn: (action: ReleaseAction) => {
      if (!selected) throw new Error("请先选择发布环境");
      return backend.environmentImpact(
        application.id,
        selected.id,
        action.versionId,
      );
    },
    onSuccess: () => setConfirmOpen(true),
  });
  const release = useMutation({
    mutationFn: async (action: ReleaseAction) => {
      if (!selected) throw new Error("请先选择发布环境");
      if (action.kind === "PROMOTE") {
        if (!staging) throw new Error("staging 环境不存在");
        return backend.promoteEnvironment(
          application.id,
          selected.id,
          staging.id,
          accessType,
          freezeKnowledge,
        );
      }
      if (action.kind === "ROLLBACK") {
        return backend.rollbackEnvironment(
          application.id,
          selected.id,
          action.versionId,
          accessType,
          freezeKnowledge,
        );
      }
      return backend.deployEnvironment(
        application.id,
        selected.id,
        action.versionId,
        accessType,
        freezeKnowledge,
      );
    },
    onSuccess: async (result) => {
      setLastDeployment(result.deployment);
      setLastEnvironment(result.environment);
      setConfirmOpen(false);
      setPendingAction(null);
      await queryClient.invalidateQueries({
        queryKey: ["environments", application.id],
      });
    },
  });
  const configure = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("请先选择环境");
      let variables: Record<string, unknown>;
      try {
        const parsed = JSON.parse(variablesText) as unknown;
        if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
          throw new Error("环境变量必须是 JSON 对象");
        }
        variables = parsed as Record<string, unknown>;
      } catch (error) {
        const message =
          error instanceof Error ? error.message : "环境变量 JSON 无效";
        setVariablesError(message);
        throw new Error(message);
      }
      setVariablesError("");
      return backend.updateEnvironment(application.id, selected.id, {
        access_type: accessType,
        model_provider_mode: providerMode,
        model_provider_id: providerId || null,
        variables,
      });
    },
    onSuccess: async (updated) => {
      setDrafts((current) => {
        const next = { ...current };
        delete next[updated.id];
        return next;
      });
      await queryClient.invalidateQueries({
        queryKey: ["environments", application.id],
      });
    },
  });
  const decision = useMutation<
    { deployment: Deployment; environment: ApplicationEnvironment } | Deployment,
    Error,
    { deploymentId: string; approve: boolean }
  >({
    mutationFn: ({
      deploymentId,
      approve,
    }: {
      deploymentId: string;
      approve: boolean;
    }) =>
      approve
        ? backend.approveDeployment(application.id, deploymentId)
        : backend.rejectDeployment(
            application.id,
            deploymentId,
            "发布申请未通过",
          ),
    onSuccess: async (result) => {
      if ("environment" in result) {
        setLastDeployment(result.deployment);
        setLastEnvironment(result.environment);
      }
      await queryClient.invalidateQueries({
        queryKey: ["environments", application.id],
      });
    },
  });

  function begin(action: ReleaseAction) {
    setPendingAction(action);
    impact.mutate(action);
  }

  async function copy(value: string, key: string) {
    await navigator.clipboard.writeText(value);
    setCopied(key);
    window.setTimeout(() => setCopied(""), 1200);
  }

  if (environments.isLoading || versions.isLoading) {
    return <LoadingBlock label="正在加载三环境发布状态" />;
  }
  if (environments.error || versions.error) {
    return (
      <ErrorNotice
        message={
          environments.error?.message ??
          versions.error?.message ??
          "环境发布信息加载失败"
        }
        onRetry={() => {
          void environments.refetch();
          void versions.refetch();
        }}
      />
    );
  }
  if (!environments.data?.length || !selected) {
    return <ErrorNotice message="尚未初始化发布环境，请刷新后重试" />;
  }

  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const shownEnvironment = lastEnvironment ?? selected;
  const shownUrl = `${origin}${shownEnvironment.url}`;
  const curl = `curl -X POST '${origin}${shownEnvironment.api_url}' \\\n  -H 'Content-Type: application/json' \\\n  -d '{"input":{"question":"请开始处理"}}'`;

  return (
    <div className="page publish-page environment-publish-page">
      <header className="page-heading compact-heading">
        <div className="heading-with-back">
          <Button variant="ghost" size="sm" onClick={onBack}>
            <ArrowLeft size={18} />
          </Button>
          <div>
            <span className="eyebrow">ENVIRONMENT RELEASE GOVERNANCE</span>
            <h1>发布应用</h1>
            <p>
              {application.name} · dev 直接发布，staging / prod 经 ADMIN
              审批后绑定不可变版本。
            </p>
          </div>
        </div>
      </header>

      <section className="environment-grid" aria-label="环境状态">
        {environments.data.map((environment) => (
          <button
            key={environment.id}
            className={cn(
              "environment-card",
              environment.name === selectedName && "selected",
            )}
            onClick={() => {
              setSelectedName(environment.name);
              setVariablesError("");
            }}
            data-testid={`environment-${environment.name}`}
          >
            <div>
              <Badge
                tone={
                  environment.current_version_id
                    ? "success"
                    : environment.name === "prod"
                      ? "warning"
                      : "neutral"
                }
              >
                {environment.name.toUpperCase()}
              </Badge>
              <strong>{environment.display_name}</strong>
            </div>
            <span>
              {environment.current_version_number
                ? `当前 v${environment.current_version_number}`
                : "尚未发布"}
            </span>
            <small>
              {environment.publisher_name
                ? `${environment.publisher_name} · ${formatTime(environment.published_at)}`
                : "等待首次部署"}
            </small>
          </button>
        ))}
      </section>

      <section className="publish-layout">
        <Card className="publish-config">
          <div className="section-head compact">
            <div>
              <h2>{selected.display_name}设置</h2>
              <p>访问路径含环境标识，各环境可独立绑定版本与运行配置。</p>
            </div>
            <ServerCog size={20} />
          </div>

          <Field label="目标版本">
            <select
              className="input"
              value={targetVersionId}
              onChange={(event) => setVersionId(event.target.value)}
            >
              {versions.data?.map((version) => (
                <option key={version.id} value={version.id}>
                  v{version.version_number} · {version.change_summary}
                </option>
              ))}
            </select>
          </Field>

          <Field label="访问范围">
            <div className="access-cards">
              <button
                className={accessType === "INTERNAL" ? "selected" : ""}
                onClick={() => updateDraft({ accessType: "INTERNAL" })}
              >
                <LockKeyhole size={18} />
                <strong>内部访问</strong>
                <span>仅登录工作区成员运行</span>
              </button>
              <button
                className={accessType === "PUBLIC" ? "selected" : ""}
                onClick={() => updateDraft({ accessType: "PUBLIC" })}
              >
                <Globe2 size={18} />
                <strong>公开访问</strong>
                <span>拥有环境链接即可运行</span>
              </button>
            </div>
          </Field>

          <div className="environment-config-grid">
            <Field label="模型提供方式">
              <select
                className="input"
                value={providerMode}
                onChange={(event) =>
                  updateDraft({
                    providerMode: event.target
                      .value as ApplicationEnvironment["model_provider_mode"],
                  })
                }
              >
                <option value="WORKSPACE">工作区默认提供方</option>
                <option value="CUSTOM">指定模型提供方</option>
              </select>
            </Field>
            {providerMode === "CUSTOM" ? (
              <Field label="模型提供方">
                <select
                  className="input"
                  value={providerId}
                  onChange={(event) =>
                    updateDraft({ providerId: event.target.value })
                  }
                >
                  <option value="">请选择</option>
                  {providers.data?.map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.display_name} · {provider.model}
                    </option>
                  ))}
                </select>
              </Field>
            ) : null}
          </div>

          <Field
            label="环境变量（JSON）"
            hint="运行时注入流程输入；密钥仍应通过后端安全变量管理。"
          >
            <Textarea
              value={variablesText}
              onChange={(event) =>
                updateDraft({ variablesText: event.target.value })
              }
              rows={5}
              spellCheck={false}
            />
          </Field>
          {variablesError ? <ErrorNotice message={variablesError} /> : null}
          {configure.error ? (
            <ErrorNotice message={configure.error.message} />
          ) : null}
          <Button
            variant="secondary"
            onClick={() => configure.mutate()}
            disabled={configure.isPending}
          >
            <Save size={15} />
            {configure.isPending ? "保存中…" : "保存环境配置"}
          </Button>

          <div className="release-checks">
            <div>
              <Check size={15} /> DSL Schema、语义校验与影响分析
            </div>
            <div>
              <Check size={15} /> 运行实例继续绑定原有版本直到结束
            </div>
            <div>
              <Check size={15} /> 发布、提升、回滚均写入审计日志
            </div>
            <div>
              <ShieldCheck size={15} />{" "}
              {selected.name === "dev"
                ? "开发环境无需审批"
                : "需 ADMIN 显式审批后生效"}
            </div>
          </div>
          <label className="freeze-knowledge-control">
            <input
              type="checkbox"
              checked={freezeKnowledge}
              onChange={(event) => setFreezeKnowledge(event.target.checked)}
            />
            <div>
              <strong>冻结知识库快照</strong>
              <span>
                将当前文档、元数据和分块固化到本次部署，后续文档更新不影响已发布运行。
              </span>
            </div>
          </label>

          {impact.error ? <ErrorNotice message={impact.error.message} /> : null}
          {release.error ? (
            <ErrorNotice message={release.error.message} />
          ) : null}
          <Button
            onClick={() =>
              begin({ kind: "DEPLOY", versionId: targetVersionId })
            }
            disabled={!targetVersionId || impact.isPending || release.isPending}
            className="publish-button"
            data-testid="publish-app"
          >
            <Rocket size={16} />
            {impact.isPending ? "正在计算发布影响…" : `发布到 ${selected.name}`}
          </Button>
          {selected.name === "prod" ? (
            <Button
              variant="secondary"
              onClick={() =>
                staging?.current_version_id &&
                begin({
                  kind: "PROMOTE",
                  versionId: staging.current_version_id,
                })
              }
              disabled={!staging?.current_version_id}
            >
              <ArrowUpRight size={16} />
              从 staging 提升到 prod（仍需审批）
            </Button>
          ) : null}
        </Card>

        <div className="environment-release-column">
          <Card className="publish-result">
            {lastDeployment ? (
              <ReleaseResult
                deployment={lastDeployment}
                environment={shownEnvironment}
                url={shownUrl}
                curl={curl}
                copied={copied}
                onCopy={copy}
              />
            ) : selected.current_version_id ? (
              <ReleaseResult
                deployment={selected.deployments.find(
                  (item) => item.status === "ACTIVE",
                )}
                environment={selected}
                url={shownUrl}
                curl={curl}
                copied={copied}
                onCopy={copy}
              />
            ) : (
              <div className="publish-empty compact">
                <Rocket size={34} />
                <h2>{selected.display_name}等待发布</h2>
                <p>选择版本并审阅影响报告后，环境才会绑定该版本。</p>
              </div>
            )}
          </Card>

          {pendingApproval ? (
            <Card className="pending-deployment-card">
              <div className="section-head compact">
                <div>
                  <h2>待审批发布申请</h2>
                  <p>
                    v{pendingApproval.version_number} ·{" "}
                    {actionLabel(pendingApproval.action)}
                  </p>
                </div>
                <Badge tone="warning">ADMIN 审批</Badge>
              </div>
              {decision.error ? (
                <ErrorNotice message={decision.error.message} />
              ) : null}
              <div className="deployment-actions">
                <Button
                  onClick={() =>
                    decision.mutate({
                      deploymentId: pendingApproval.id,
                      approve: true,
                    })
                  }
                  disabled={decision.isPending}
                  data-testid="approve-deployment"
                >
                  审批并生效
                </Button>
                <Button
                  variant="danger"
                  onClick={() =>
                    decision.mutate({
                      deploymentId: pendingApproval.id,
                      approve: false,
                    })
                  }
                  disabled={decision.isPending}
                >
                  驳回申请
                </Button>
              </div>
            </Card>
          ) : null}

          <Card className="deployment-history">
            <div className="section-head compact">
              <div>
                <h2>部署历史与回滚</h2>
                <p>回滚是一次新的版本绑定，不改写历史记录。</p>
              </div>
              <History size={19} />
            </div>
            {selected.deployments.length ? (
              <div className="deployment-list">
                {selected.deployments.map((item) => (
                  <div className="deployment-row" key={item.id}>
                    <GitCommitHorizontal size={16} />
                    <div>
                      <strong>
                        v{item.version_number} · {actionLabel(item.action)}
                      </strong>
                      <span>
                        {item.requester_name} · {formatTime(item.created_at)}
                        {item.knowledge_snapshot_id ? " · 已冻结知识" : ""}
                      </span>
                    </div>
                    <Badge tone={deploymentTone(item.status)}>
                      {deploymentStatus(item.status)}
                    </Badge>
                    {rollbackVersions.some(
                      (candidate) => candidate.id === item.id,
                    ) ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() =>
                          begin({
                            kind: "ROLLBACK",
                            versionId: item.version_id,
                          })
                        }
                      >
                        <RotateCcw size={14} /> 回滚
                      </Button>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : (
              <p className="empty-copy">该环境尚无部署记录。</p>
            )}
          </Card>
        </div>
      </section>

      <Modal
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title={`确认${pendingAction ? actionLabel(pendingAction.kind) : "发布"}到 ${selected.name}`}
        description={
          impact.data
            ? `v${impact.data.from_version_number ?? "未发布"} → v${impact.data.to_version_number}；结构化影响报告审阅通过后才能继续。`
            : "正在准备环境影响报告。"
        }
      >
        {impact.data ? (
          <>
            <div
              className={cn(
                "running-version-warning",
                impact.data.running_old_instances.count > 0 && "active",
              )}
            >
              <AlertTriangle size={16} />
              <span>{impact.data.running_old_instances.message}</span>
            </div>
            <ImpactReportView report={impact.data.impact_report} />
          </>
        ) : null}
        {release.error ? (
          <ErrorNotice message={release.error.message} />
        ) : null}
        <div className="modal-actions">
          <Button variant="secondary" onClick={() => setConfirmOpen(false)}>
            取消
          </Button>
          <Button
            onClick={() => pendingAction && release.mutate(pendingAction)}
            disabled={!impact.data || !pendingAction || release.isPending}
            data-testid="confirm-publish"
          >
            {release.isPending
              ? "正在提交…"
              : selected.name === "dev"
                ? "确认并立即发布"
                : "确认并提交审批"}
          </Button>
        </div>
      </Modal>
    </div>
  );
}

function ReleaseResult({
  deployment,
  environment,
  url,
  curl,
  copied,
  onCopy,
}: {
  deployment?: Deployment;
  environment: ApplicationEnvironment;
  url: string;
  curl: string;
  copied: string;
  onCopy: (value: string, key: string) => Promise<void>;
}) {
  const active =
    deployment?.status === "ACTIVE" || Boolean(environment.current_version_id);
  return (
    <>
      <div className="published-hero">
        <div className="published-check">
          {active ? <Check size={24} /> : <ShieldCheck size={24} />}
        </div>
        <div>
          <Badge tone={active ? "success" : "warning"}>
            {active ? "环境已生效" : "等待 ADMIN 审批"}
          </Badge>
          <h2>
            {active
              ? "应用页面与 API 已就绪"
              : "发布申请已进入审批队列"}
          </h2>
          <p>
            {environment.name.toUpperCase()} ·{" "}
            {environment.access_type === "PUBLIC" ? "公开访问" : "内部访问"}
          </p>
        </div>
      </div>
      <div className="published-link">
        <span>独立环境路径</span>
        <div>
          <code>{url}</code>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onCopy(url, "url")}
          >
            {copied === "url" ? (
              <Check size={15} />
            ) : (
              <Clipboard size={15} />
            )}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => window.open(url, "_blank", "noopener,noreferrer")}
          >
            <ExternalLink size={15} />
          </Button>
        </div>
      </div>
      <div className="api-example">
        <div>
          <span>REST API 示例</span>
          <Badge tone="neutral">
            <Code2 size={13} /> cURL
          </Badge>
        </div>
        <pre>{curl}</pre>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => onCopy(curl, "curl")}
        >
          {copied === "curl" ? <Check size={15} /> : <Clipboard size={15} />}
          {copied === "curl" ? "已复制" : "复制调用示例"}
        </Button>
      </div>
    </>
  );
}

function formatTime(value: string | null) {
  return value ? new Date(value).toLocaleString("zh-CN") : "—";
}

function actionLabel(action: Deployment["action"] | ReleaseAction["kind"]) {
  return { DEPLOY: "发布", PROMOTE: "环境提升", ROLLBACK: "回滚" }[action];
}

function deploymentStatus(status: Deployment["status"]) {
  return {
    ACTIVE: "当前生效",
    PENDING_APPROVAL: "待审批",
    SUPERSEDED: "历史版本",
    REJECTED: "已驳回",
  }[status];
}

function deploymentTone(
  status: Deployment["status"],
): "success" | "warning" | "danger" | "neutral" {
  if (status === "ACTIVE") return "success";
  if (status === "PENDING_APPROVAL") return "warning";
  if (status === "REJECTED") return "danger";
  return "neutral";
}
