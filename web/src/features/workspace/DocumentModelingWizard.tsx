"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  Clock3,
  FileSearch,
  FileUp,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Workflow,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import {
  Badge,
  Button,
  Card,
  ErrorNotice,
  Field,
  LoadingBlock,
  cn,
} from "../../components/ui";
import { backend } from "../../lib/api";
import type {
  Application,
  DocumentModelingSession,
  SourceReference,
} from "../../lib/types";

export function DocumentModelingWizard({
  projectId,
  applicationName,
  onComplete,
}: {
  projectId: string | undefined;
  applicationName: string;
  onComplete: (application: Application) => void;
}) {
  const [domain, setDomain] = useState<"procurement" | "reimbursement">(
    "procurement",
  );
  const [file, setFile] = useState<File | null>(null);
  const [session, setSession] = useState<DocumentModelingSession | null>(null);
  const [selectedEntities, setSelectedEntities] = useState<Set<string>>(
    new Set(),
  );
  const [selectedSteps, setSelectedSteps] = useState<Set<string>>(new Set());
  const [selectedRelations, setSelectedRelations] = useState<Set<string>>(
    new Set(),
  );
  const [selectedPatchItems, setSelectedPatchItems] = useState<Set<string>>(
    new Set(),
  );

  const acceptSession = useCallback((next: DocumentModelingSession) => {
    setSession(next);
    if (next.status === "ENTITIES_READY" && next.entities) {
      setSelectedEntities(
        new Set(
          next.entities.items
            .filter((item) => item.confidence === "high")
            .map((item) => item.id),
        ),
      );
    }
    if (next.status === "RELATIONSHIPS_READY" && next.relationships) {
      setSelectedSteps(
        new Set(
          next.relationships.steps
            .filter((item) => item.confidence === "high")
            .map((item) => item.id),
        ),
      );
      setSelectedRelations(
        new Set(
          next.relationships.relations
            .filter((item) => item.confidence === "high")
            .map((item) => item.id),
        ),
      );
    }
    if (next.status === "PATCH_READY") {
      setSelectedPatchItems(
        new Set(
          next.patch_items
            .filter((item) => item.selected_default)
            .map((item) => item.id),
        ),
      );
    }
  }, []);

  const unfinishedSessions = useQuery({
    queryKey: ["modeling-sessions", projectId],
    queryFn: () => backend.modelingSessions(projectId),
    enabled: Boolean(projectId) && !session,
    refetchOnWindowFocus: true,
  });
  const activeSession = useQuery({
    queryKey: ["modeling-session", session?.id],
    queryFn: () => backend.modelingSession(session!.id),
    enabled: Boolean(session && isProcessingStatus(session.status)),
    refetchInterval: 2_000,
  });

  useEffect(() => {
    if (
      activeSession.data &&
      (activeSession.data.status !== session?.status ||
        activeSession.data.updated_at !== session?.updated_at)
    ) {
      const timer = window.setTimeout(
        () => acceptSession(activeSession.data!),
        0,
      );
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, [
    acceptSession,
    activeSession.data,
    session?.status,
    session?.updated_at,
  ]);

  const upload = useMutation({
    mutationFn: () => {
      if (!projectId) throw new Error("工作区中没有可用项目");
      if (!applicationName.trim()) throw new Error("请先填写应用名称");
      if (!file) throw new Error("请选择制度文档");
      return backend.createModelingSession(
        projectId,
        applicationName.trim(),
        domain,
        file,
      );
    },
    onSuccess: acceptSession,
  });
  const confirmEntities = useMutation({
    mutationFn: () => {
      if (!session) throw new Error("建模会话不存在");
      return backend.confirmModelingEntities(
        session.id,
        [...selectedEntities],
      );
    },
    onSuccess: acceptSession,
  });
  const confirmRelationships = useMutation({
    mutationFn: () => {
      if (!session) throw new Error("建模会话不存在");
      return backend.confirmModelingRelationships(
        session.id,
        [...selectedSteps],
        [...selectedRelations],
      );
    },
    onSuccess: acceptSession,
  });
  const confirmPatch = useMutation({
    mutationFn: () => {
      if (!session) throw new Error("建模会话不存在");
      return backend.confirmModelingPatch(
        session.id,
        [...selectedPatchItems],
      );
    },
    onSuccess: ({ application }) => onComplete(application),
  });
  const retry = useMutation({
    mutationFn: (
      passName?: "entities" | "relationships" | "patch",
    ) => {
      if (!session) throw new Error("建模会话不存在");
      return backend.retryModeling(session.id, passName);
    },
    onSuccess: acceptSession,
  });

  const pending =
    upload.isPending ||
    confirmEntities.isPending ||
    confirmRelationships.isPending ||
    confirmPatch.isPending ||
    retry.isPending;
  const error =
    upload.error ??
    confirmEntities.error ??
    confirmRelationships.error ??
    confirmPatch.error ??
    retry.error;

  if (pending) {
    return (
      <div className="modeling-wizard">
        <ModelingSteps status={session?.status ?? "UPLOADED"} />
        <LoadingBlock label={loadingLabel(session?.status)} />
        <p className="modeling-durable-hint">
          文档和每趟确认结果都会保存在服务器。你可以离开此页；重新打开“AI
          文档建模”后，可从未完成草稿继续。
        </p>
      </div>
    );
  }

  if (session && isProcessingStatus(session.status)) {
    const passName = passForStatus(session.status);
    const stale = isStale(session.updated_at);
    return (
      <div className="modeling-wizard">
        <ModelingSteps status={session.status} />
        <LoadingBlock label={loadingLabel(session.status)} />
        <Card className="modeling-progress-note">
          <Clock3 size={20} />
          <div>
            <strong>本次建模已保存，可安全离开页面</strong>
            <p>
              会话 {session.id.slice(0, 8)} · {session.document_name}
              <br />
              重新打开后会自动从服务器读取进度，不会丢掉已经确认的前几趟结果。
            </p>
            {stale && passName ? (
              <Button
                type="button"
                variant="secondary"
                onClick={() => retry.mutate(passName)}
              >
                <RefreshCw size={15} /> 已长时间无进展，重试当前趟
              </Button>
            ) : null}
          </div>
        </Card>
      </div>
    );
  }

  if (session?.last_error && session.status.endsWith("_FAILED")) {
    return (
      <div className="modeling-wizard">
        <ModelingSteps status={session.status} />
        <Card className="modeling-failure">
          <ShieldAlert size={22} />
          <div>
            <h3>本趟建模失败，未创建或修改任何应用</h3>
            <p>{session.last_error.message}</p>
            {session.last_error.source_segment ? (
              <blockquote>
                原文第 {session.last_error.source_segment.paragraph} 段：
                {session.last_error.source_segment.text}
              </blockquote>
            ) : null}
            <Button
              type="button"
              variant="secondary"
              onClick={() => retry.mutate(passForStatus(session.status))}
            >
              <RefreshCw size={15} /> 重试本趟
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => setSession(null)}
            >
              <ArrowLeft size={15} /> 返回草稿列表
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="modeling-wizard">
      <ModelingSteps status={session?.status ?? "UPLOADED"} />
      {!session ? (
        <>
          {unfinishedSessions.isLoading ? (
            <LoadingBlock label="正在检查未完成的建模草稿" />
          ) : null}
          {unfinishedSessions.error ? (
            <ErrorNotice message={unfinishedSessions.error.message} />
          ) : null}
          {unfinishedSessions.data?.length ? (
            <Card className="modeling-resume">
              <div className="modeling-resume-heading">
                <Clock3 size={20} />
                <div>
                  <strong>继续未完成的 AI 建模</strong>
                  <p>刷新、返回或关闭页面都不会删除这些服务器草稿。</p>
                </div>
              </div>
              <div className="modeling-resume-list">
                {unfinishedSessions.data.map((item) => (
                  <button
                    type="button"
                    key={item.id}
                    onClick={() => acceptSession(item)}
                  >
                    <span>
                      <strong>{item.application_name}</strong>
                      <small>
                        {item.document_name} · {statusLabel(item.status)}
                      </small>
                    </span>
                    <span>继续</span>
                  </button>
                ))}
              </div>
            </Card>
          ) : null}
          <div className="modeling-domain">
            <button
              type="button"
              className={cn(domain === "procurement" && "selected")}
              onClick={() => setDomain("procurement")}
            >
              <Workflow size={18} />
              <strong>采购审批</strong>
              <span>需求、预算、采购方式、执行、验收</span>
            </button>
            <button
              type="button"
              className={cn(domain === "reimbursement" && "selected")}
              onClick={() => setDomain("reimbursement")}
            >
              <FileSearch size={18} />
              <strong>财务报销</strong>
              <span>票据、负责人、财务、领导、支付</span>
            </button>
          </div>
          <Field
            label="公开制度文档"
            hint="首发仅支持采购/报销；建议使用政府、高校或上市公司公开原文。"
          >
            <label className="modeling-file">
              <FileUp size={20} />
              <strong>{file?.name ?? "选择 docx / pdf / txt / md"}</strong>
              <span>AI 只起草，确认前不会创建应用或版本</span>
              <input
                type="file"
                accept=".docx,.pdf,.txt,.md"
                onChange={(event) =>
                  setFile(event.target.files?.[0] ?? null)
                }
              />
            </label>
          </Field>
          <Button
            type="button"
            onClick={() => upload.mutate()}
            disabled={!file || !applicationName.trim()}
          >
            <Sparkles size={15} /> 第一趟：抽取实体
          </Button>
        </>
      ) : null}

      {session ? (
        <Button
          type="button"
          variant="ghost"
          className="modeling-back"
          onClick={() => setSession(null)}
        >
          <ArrowLeft size={15} /> 返回未完成草稿
        </Button>
      ) : null}

      {session?.status === "ENTITIES_READY" && session.entities ? (
        <section className="modeling-review">
          <ReviewHeading
            title="第一趟 · 确认实体"
            description="角色、金额阈值、系统与文档类型。低置信度默认不勾选。"
          />
          <div className="modeling-item-list">
            {session.entities.items.map((item) => (
              <ReviewItem
                key={item.id}
                checked={selectedEntities.has(item.id)}
                confidence={item.confidence}
                title={item.name}
                detail={`${entityCategory(item.category)} · ${item.value}`}
                source={item.source}
                onChange={() =>
                  setSelectedEntities(
                    toggled(selectedEntities, item.id),
                  )
                }
              />
            ))}
          </div>
          <Button
            type="button"
            onClick={() => confirmEntities.mutate()}
            disabled={!selectedEntities.size}
          >
            <Check size={15} /> 确认实体并抽取流转关系
          </Button>
        </section>
      ) : null}

      {session?.status === "RELATIONSHIPS_READY" &&
      session.relationships ? (
        <section className="modeling-review">
          <ReviewHeading
            title="第二趟 · 确认流转关系"
            description="先确认步骤，再确认有向关系；低置信度仍默认不勾选。"
          />
          <h4>步骤</h4>
          <div className="modeling-item-list">
            {session.relationships.steps.map((item) => (
              <ReviewItem
                key={item.id}
                checked={selectedSteps.has(item.id)}
                confidence={item.confidence}
                title={item.name}
                detail={`${item.node_type} · ${item.action}`}
                source={item.source}
                onChange={() =>
                  setSelectedSteps(toggled(selectedSteps, item.id))
                }
              />
            ))}
          </div>
          <h4>有向关系</h4>
          <div className="modeling-item-list">
            {session.relationships.relations.map((item) => (
              <ReviewItem
                key={item.id}
                checked={selectedRelations.has(item.id)}
                confidence={item.confidence}
                title={`${item.source_step_id} → ${item.target_step_id}`}
                detail={item.label ?? "流转"}
                source={item.source}
                onChange={() =>
                  setSelectedRelations(
                    toggled(selectedRelations, item.id),
                  )
                }
              />
            ))}
          </div>
          <Button
            type="button"
            onClick={() => confirmRelationships.mutate()}
            disabled={!selectedSteps.size || !selectedRelations.size}
          >
            <Check size={15} /> 确认关系并编译 DSL Patch
          </Button>
        </section>
      ) : null}

      {session?.status === "PATCH_READY" && session.patch ? (
        <section className="modeling-review">
          <ReviewHeading
            title="第三趟 · 确认 DSL Patch"
            description="Schema 与语义检查已运行；只有本次确认才会创建应用和 v1。"
          />
          <div className="modeling-validation">
            <Badge tone={session.validation?.valid ? "success" : "danger"}>
              {session.validation?.valid ? "候选草稿校验通过" : "候选草稿校验失败"}
            </Badge>
            <span>
              {session.preview_dsl?.workflow.nodes.length ?? 0} 个节点 ·{" "}
              {session.preview_dsl?.workflow.edges.length ?? 0} 条边
            </span>
          </div>
          <div className="modeling-item-list patch-items">
            {session.patch_items.map((item) => (
              <ReviewItem
                key={item.id}
                checked={selectedPatchItems.has(item.id)}
                confidence={item.confidence}
                title={item.label}
                detail={`${item.operation} · ${item.id}`}
                source={item.source}
                onChange={() =>
                  setSelectedPatchItems(
                    toggled(selectedPatchItems, item.id),
                  )
                }
              />
            ))}
          </div>
          {session.patch.warnings.map((warning) => (
            <p className="modeling-warning" key={warning}>
              {warning}
            </p>
          ))}
          <Button
            type="button"
            onClick={() => confirmPatch.mutate()}
            disabled={!selectedPatchItems.size}
          >
            <Check size={15} /> 人工确认并创建应用版本
          </Button>
        </section>
      ) : null}

      {error ? <ErrorNotice message={error.message} /> : null}
    </div>
  );
}

function ModelingSteps({ status }: { status: string }) {
  const active = status.includes("ENTIT")
    ? 1
    : status.includes("RELATION")
      ? 2
      : status.includes("PATCH") || status === "CONFIRMED"
        ? 3
        : 0;
  return (
    <div className="modeling-steps" aria-label="文档建模进度">
      {["上传", "实体", "关系", "Patch"].map((label, index) => (
        <span key={label} className={cn(index <= active && "active")}>
          {index < active ? <Check size={12} /> : index + 1}
          {label}
        </span>
      ))}
    </div>
  );
}

function ReviewHeading({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <header className="modeling-review-heading">
      <div>
        <span className="eyebrow">AI DRAFT / HUMAN CONFIRM</span>
        <h3>{title}</h3>
        <p>{description}</p>
      </div>
    </header>
  );
}

function ReviewItem({
  checked,
  confidence,
  title,
  detail,
  source,
  onChange,
}: {
  checked: boolean;
  confidence: "high" | "low";
  title: string;
  detail: string;
  source: SourceReference | null;
  onChange: () => void;
}) {
  return (
    <div className={cn("modeling-review-item", confidence === "low" && "low")}>
      <label>
        <input type="checkbox" checked={checked} onChange={onChange} />
        <div>
          <strong>{title}</strong>
          <span>{detail}</span>
        </div>
        <Badge tone={confidence === "high" ? "success" : "warning"}>
          {confidence === "high" ? "高置信度" : "低置信度"}
        </Badge>
      </label>
      {source ? (
        <details>
          <summary>查看 AI 依据</summary>
          <p>
            {source.document_name} ·{" "}
            {source.page ? `第 ${source.page} 页 · ` : ""}
            第 {source.paragraph} 段
          </p>
          <blockquote>{source.excerpt}</blockquote>
        </details>
      ) : null}
    </div>
  );
}

function toggled(current: Set<string>, id: string) {
  const next = new Set(current);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  return next;
}

function entityCategory(value: string) {
  return {
    role: "角色",
    threshold: "金额阈值",
    system: "系统",
    document_type: "文档类型",
  }[value] ?? value;
}

function loadingLabel(status?: string) {
  if (status?.includes("ENTIT")) return "正在约束 JSON 输出并校验实体";
  if (status?.includes("RELATION")) return "正在基于已确认实体抽取流转关系";
  if (status?.includes("PATCH")) return "正在编译并校验 DSL Patch";
  return "正在解析文档并执行第一趟抽取";
}

function isProcessingStatus(status: string) {
  return [
    "UPLOADED",
    "EXTRACTING_ENTITIES",
    "ENTITIES_CONFIRMED",
    "EXTRACTING_RELATIONSHIPS",
    "RELATIONSHIPS_CONFIRMED",
    "COMPILING_PATCH",
  ].includes(status);
}

function passForStatus(
  status: string,
): "entities" | "relationships" | "patch" | undefined {
  if (["UPLOADED", "EXTRACTING_ENTITIES", "ENTITY_FAILED"].includes(status)) {
    return "entities";
  }
  if (
    [
      "ENTITIES_CONFIRMED",
      "EXTRACTING_RELATIONSHIPS",
      "RELATION_FAILED",
    ].includes(status)
  ) {
    return "relationships";
  }
  if (
    ["RELATIONSHIPS_CONFIRMED", "COMPILING_PATCH", "PATCH_FAILED"].includes(
      status,
    )
  ) {
    return "patch";
  }
  return undefined;
}

function isStale(updatedAt: string) {
  return Date.now() - new Date(updatedAt).getTime() > 10 * 60 * 1_000;
}

function statusLabel(status: string) {
  return {
    UPLOADED: "文档已上传",
    EXTRACTING_ENTITIES: "第一趟抽取中",
    ENTITIES_READY: "待确认实体",
    ENTITY_FAILED: "第一趟可重试",
    ENTITIES_CONFIRMED: "实体已确认",
    EXTRACTING_RELATIONSHIPS: "第二趟抽取中",
    RELATIONSHIPS_READY: "待确认流转关系",
    RELATION_FAILED: "第二趟可重试",
    RELATIONSHIPS_CONFIRMED: "关系已确认",
    COMPILING_PATCH: "第三趟编译中",
    PATCH_READY: "待确认 DSL Patch",
    PATCH_FAILED: "第三趟可重试",
  }[status] ?? status;
}
