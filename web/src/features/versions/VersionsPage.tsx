"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Download,
  GitBranch,
  GitCompareArrows,
  GitMerge,
  History,
  Plus,
  RotateCcw,
  Upload,
} from "lucide-react";
import { useMemo, useRef, useState } from "react";

import {
  Badge,
  Button,
  Card,
  ErrorNotice,
  LoadingBlock,
  Modal,
  cn,
} from "../../components/ui";
import { backend } from "../../lib/api";
import type {
  Application,
  MergeResolution,
  StructuredDiff,
  WorkflowVersion,
} from "../../lib/types";
import { ImpactReportView } from "../impact/ImpactReport";

export function VersionsPage({
  application,
  onBack,
}: {
  application: Application;
  onBack: () => void;
}) {
  const queryClient = useQueryClient();
  const versions = useQuery({
    queryKey: ["versions", application.id],
    queryFn: () => backend.versions(application.id),
  });
  const branches = useQuery({
    queryKey: ["branches", application.id],
    queryFn: () => backend.branches(application.id),
  });
  const [selectedId, setSelectedId] = useState("");
  const [restoreId, setRestoreId] = useState("");
  const [branchModal, setBranchModal] = useState(false);
  const [branchName, setBranchName] = useState("");
  const [sourceBranchId, setSourceBranchId] = useState("");
  const [targetBranchId, setTargetBranchId] = useState("");
  const [resolutionChoices, setResolutionChoices] = useState<
    Record<string, "ours" | "theirs">
  >({});
  const fileInput = useRef<HTMLInputElement>(null);

  const selected =
    versions.data?.find((version) => version.id === selectedId) ??
    versions.data?.[0];
  const current =
    versions.data?.find((version) => version.is_current) ?? versions.data?.[0];
  const activeBranch = branches.data?.find((branch) => branch.is_current);
  const resolvedSource =
    sourceBranchId ||
    branches.data?.find((branch) => !branch.is_current)?.id ||
    "";
  const resolvedTarget = targetBranchId || activeBranch?.id || "";
  const resolutions: MergeResolution[] = useMemo(
    () =>
      Object.entries(resolutionChoices).map(([conflict_id, choice]) => ({
        conflict_id,
        choice,
      })),
    [resolutionChoices],
  );

  const diff = useQuery({
    queryKey: ["version-diff", application.id, selected?.id, current?.id],
    queryFn: () =>
      backend.versionDiff(application.id, selected!.id, current!.id),
    enabled: Boolean(selected && current && selected.id !== current.id),
  });
  const restore = useMutation({
    mutationFn: () => backend.restore(application.id, restoreId),
    onSuccess: async () => {
      setRestoreId("");
      await invalidateVersionData(queryClient, application.id);
    },
  });
  const createBranch = useMutation({
    mutationFn: () =>
      backend.createBranch(application.id, branchName, selected!.id),
    onSuccess: async () => {
      setBranchName("");
      setBranchModal(false);
      await queryClient.invalidateQueries({
        queryKey: ["branches", application.id],
      });
    },
  });
  const switchBranch = useMutation({
    mutationFn: (branchId: string) =>
      backend.switchBranch(application.id, branchId),
    onSuccess: async () => {
      await invalidateVersionData(queryClient, application.id);
    },
  });
  const mergePreview = useMutation({
    mutationFn: () =>
      backend.mergePreview(
        application.id,
        resolvedSource,
        resolvedTarget,
        resolutions,
      ),
  });
  const merge = useMutation({
    mutationFn: () =>
      backend.merge(
        application.id,
        resolvedSource,
        resolvedTarget,
        resolutions,
      ),
    onSuccess: async () => {
      mergePreview.reset();
      setResolutionChoices({});
      await invalidateVersionData(queryClient, application.id);
    },
  });
  const importDsl = useMutation({
    mutationFn: async (file: File) => {
      const raw = JSON.parse(await file.text()) as Record<string, unknown>;
      return backend.importDsl(application.id, raw);
    },
    onSuccess: async () => {
      if (fileInput.current) fileInput.current.value = "";
      await invalidateVersionData(queryClient, application.id);
    },
  });

  async function download(version?: WorkflowVersion) {
    const blob = await backend.downloadDsl(application.id, version?.id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `yenz-${application.id.slice(0, 8)}-v${version?.version_number ?? current?.version_number}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  if (versions.isLoading || branches.isLoading) {
    return <LoadingBlock label="正在加载版本与分支" />;
  }
  if (versions.error || branches.error) {
    return (
      <ErrorNotice
        message={
          versions.error?.message ??
          branches.error?.message ??
          "版本与分支加载失败"
        }
      />
    );
  }

  return (
    <div className="page versions-page">
      <header className="page-heading compact-heading">
        <div className="heading-with-back">
          <Button variant="ghost" size="sm" onClick={onBack}>
            <ArrowLeft size={18} />
          </Button>
          <div>
            <span className="eyebrow">PROCESS VERSION GOVERNANCE</span>
            <h1>版本与分支</h1>
            <p>
              {application.name} · 当前分支 {activeBranch?.name ?? "—"}，保存与
              Vibe Patch 均在该分支创建不可变版本。
            </p>
          </div>
        </div>
        <div className="heading-actions">
          <input
            ref={fileInput}
            hidden
            type="file"
            accept="application/json,.json"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) importDsl.mutate(file);
            }}
          />
          <Button
            variant="secondary"
            size="sm"
            onClick={() => fileInput.current?.click()}
            disabled={importDsl.isPending}
          >
            <Upload size={15} /> {importDsl.isPending ? "校验导入中…" : "导入 DSL"}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void download(selected)}
            disabled={!selected}
          >
            <Download size={15} /> 导出规范 JSON
          </Button>
        </div>
      </header>

      {importDsl.error ? <ErrorNotice message={importDsl.error.message} /> : null}

      <section className="versions-layout">
        <Card className="version-list-card">
          <div className="section-head compact">
            <div>
              <h2>分支头</h2>
              <p>{branches.data?.length ?? 0} 条治理分支</p>
            </div>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setBranchModal(true)}
              disabled={!selected}
            >
              <Plus size={14} /> 从所选版本拉分支
            </Button>
          </div>
          <div className="version-list">
            {branches.data?.length ? (
              branches.data.map((branch) => (
                <div
                  className={cn("version-row", branch.is_current && "selected")}
                  key={branch.id}
                >
                  <span className="branch-name">
                    <GitBranch size={15} /> {branch.name}
                  </span>
                  <div>
                    <strong>头版本 v{branch.head_version_number ?? "—"}</strong>
                    <span>状态 {branch.status}</span>
                  </div>
                  <div className="version-badges">
                    {branch.is_current ? (
                      <Badge tone="info">正在编辑</Badge>
                    ) : (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => switchBranch.mutate(branch.id)}
                        disabled={switchBranch.isPending}
                      >
                        切换
                      </Button>
                    )}
                  </div>
                </div>
              ))
            ) : (
              <div className="same-version">尚无分支。</div>
            )}
          </div>
        </Card>

        <Card className="version-list-card">
          <div className="section-head compact">
            <div>
              <h2>版本 DAG</h2>
              <p>{versions.data?.length ?? 0} 个不可变版本</p>
            </div>
            <History size={18} />
          </div>
          <div className="version-list">
            {versions.data?.length ? (
              versions.data.map((version) => (
                <button
                  key={version.id}
                  className={cn(
                    "version-row",
                    selected?.id === version.id && "selected",
                  )}
                  onClick={() => setSelectedId(version.id)}
                >
                  <span className="version-number">v{version.version_number}</span>
                  <div>
                    <strong>{version.change_summary}</strong>
                    <span>
                      {version.branch_name ?? "legacy"} · 父版本{" "}
                      {version.parent_version_ids.length || "根"}
                    </span>
                  </div>
                  <div className="version-badges">
                    {version.is_branch_head ? (
                      <Badge tone="info">分支头</Badge>
                    ) : null}
                    {version.is_published ? (
                      <Badge tone="success">已发布</Badge>
                    ) : null}
                  </div>
                </button>
              ))
            ) : (
              <div className="same-version">尚无版本。</div>
            )}
          </div>
        </Card>
      </section>

      <section className="versions-layout">
        <Card className="version-diff-card">
          <div className="section-head compact">
            <div>
              <h2>
                <GitCompareArrows size={18} /> 结构化 DSL 差异
              </h2>
              <p>
                v{selected?.version_number ?? "—"} → 当前 v
                {current?.version_number ?? "—"}
              </p>
            </div>
            {selected && !selected.is_current ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setRestoreId(selected.id)}
              >
                <RotateCcw size={15} /> 恢复到当前分支
              </Button>
            ) : null}
          </div>
          {diff.isLoading ? (
            <LoadingBlock label="正在计算节点与边差异" />
          ) : diff.error ? (
            <ErrorNotice message={diff.error.message} />
          ) : diff.data ? (
            <StructuredDiffView diff={diff.data.diff} />
          ) : (
            <div className="same-version">
              <Check size={18} /> 选择的是当前版本，没有差异。
            </div>
          )}
        </Card>

        <Card className="version-diff-card">
          <div className="section-head compact">
            <div>
              <h2>
                <GitMerge size={18} /> 三路合并
              </h2>
              <p>以 DAG 共同祖先为 base，字段冲突与语义冲突分层处理。</p>
            </div>
          </div>
          <div className="form-grid">
            <label>
              来源分支
              <select
                value={resolvedSource}
                onChange={(event) => {
                  setSourceBranchId(event.target.value);
                  mergePreview.reset();
                }}
              >
                <option value="">选择来源分支</option>
                {branches.data?.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {branch.name} · v{branch.head_version_number}
                  </option>
                ))}
              </select>
            </label>
            <label>
              目标分支
              <select
                value={resolvedTarget}
                onChange={(event) => {
                  setTargetBranchId(event.target.value);
                  mergePreview.reset();
                }}
              >
                <option value="">选择目标分支</option>
                {branches.data?.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {branch.name} · v{branch.head_version_number}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {mergePreview.error ? (
            <ErrorNotice message={mergePreview.error.message} />
          ) : null}
          {merge.error ? <ErrorNotice message={merge.error.message} /> : null}
          {mergePreview.data ? (
            <>
              <ImpactReportView
                report={mergePreview.data.impact_report}
                compact
              />
              <MergeConflicts
                preview={mergePreview.data}
                choices={resolutionChoices}
                onChoose={(id, choice) => {
                  setResolutionChoices((currentChoices) => ({
                    ...currentChoices,
                    [id]: choice,
                  }));
                }}
              />
            </>
          ) : (
            <div className="same-version">
              选择两个不同分支后预检；合并结果通过 Schema 与语义校验才可入库。
            </div>
          )}
          <div className="modal-actions">
            <Button
              variant="secondary"
              disabled={
                !resolvedSource ||
                !resolvedTarget ||
                resolvedSource === resolvedTarget ||
                mergePreview.isPending
              }
              onClick={() => mergePreview.mutate()}
            >
              {mergePreview.isPending
                ? "正在计算共同祖先…"
                : mergePreview.data
                  ? "按选择重新校验"
                  : "预检合并"}
            </Button>
            <Button
              disabled={
                !mergePreview.data ||
                mergePreview.data.has_conflicts ||
                merge.isPending
              }
              onClick={() => merge.mutate()}
            >
              {merge.isPending ? "正在创建合并版本…" : "合并并创建版本"}
            </Button>
          </div>
        </Card>
      </section>

      <Modal
        open={branchModal}
        onClose={() => setBranchModal(false)}
        title="从任意版本拉分支"
        description={`基于 v${selected?.version_number ?? "—"} 创建分支；新分支头最初指向该版本。`}
      >
        <label>
          分支名
          <input
            value={branchName}
            onChange={(event) => setBranchName(event.target.value)}
            placeholder="例如 experiment/finance-approval"
          />
        </label>
        {createBranch.error ? (
          <ErrorNotice message={createBranch.error.message} />
        ) : null}
        <div className="modal-actions">
          <Button variant="secondary" onClick={() => setBranchModal(false)}>
            取消
          </Button>
          <Button
            onClick={() => createBranch.mutate()}
            disabled={!branchName.trim() || !selected || createBranch.isPending}
          >
            {createBranch.isPending ? "正在创建…" : "创建分支"}
          </Button>
        </div>
      </Modal>

      <Modal
        open={Boolean(restoreId)}
        onClose={() => setRestoreId("")}
        title="恢复历史版本？"
        description="不会覆盖任何历史记录；系统会在当前分支复制所选 DSL 并创建新版本。"
      >
        {restore.error ? <ErrorNotice message={restore.error.message} /> : null}
        <div className="modal-actions">
          <Button variant="secondary" onClick={() => setRestoreId("")}>
            取消
          </Button>
          <Button
            onClick={() => restore.mutate()}
            disabled={restore.isPending}
          >
            {restore.isPending ? "正在恢复…" : "创建恢复版本"}
          </Button>
        </div>
      </Modal>
    </div>
  );
}

function StructuredDiffView({ diff }: { diff: StructuredDiff }) {
  if (diff.empty) {
    return (
      <div className="same-version">
        <Check size={18} /> 两个版本的有效 DSL 内容一致。
      </div>
    );
  }
  return (
    <div className="diff-viewer structured-diff">
      <DiffGroup title="节点" data={diff.nodes} />
      <DiffGroup title="边" data={diff.edges} />
      {[...diff.workflow_changes, ...diff.document_changes].map((change) => (
        <div className="diff-line" key={change.field}>
          <code>
            {change.field}: {renderValue(change.before)} →{" "}
            {renderValue(change.after)}
          </code>
        </div>
      ))}
    </div>
  );
}

function DiffGroup({
  title,
  data,
}: {
  title: string;
  data: StructuredDiff["nodes"];
}) {
  return (
    <>
      {data.added.map((item) => (
        <div className="diff-line add" key={`${title}-add-${item.id}`}>
          <span>+</span>
          <code>
            {title} {item.id}
          </code>
        </div>
      ))}
      {data.removed.map((item) => (
        <div className="diff-line remove" key={`${title}-remove-${item.id}`}>
          <span>−</span>
          <code>
            {title} {item.id}
          </code>
        </div>
      ))}
      {data.modified.flatMap((item) =>
        item.changes.map((change) => (
          <div
            className="diff-line"
            key={`${title}-${item.id}-${change.field}`}
          >
            <span>~</span>
            <code>
              {title} {item.id}.{change.field}: {renderValue(change.before)} →{" "}
              {renderValue(change.after)}
            </code>
          </div>
        )),
      )}
    </>
  );
}

function MergeConflicts({
  preview,
  choices,
  onChoose,
}: {
  preview: Awaited<ReturnType<typeof backend.mergePreview>>;
  choices: Record<string, "ours" | "theirs">;
  onChoose: (id: string, choice: "ours" | "theirs") => void;
}) {
  if (!preview.text_conflicts.length && !preview.semantic_conflicts.length) {
    return (
      <div className="same-version">
        <Check size={18} /> 自动合并完成；共同祖先 v
        {preview.base_version.version_number}，Schema 与语义校验通过。
      </div>
    );
  }
  return (
    <div className="merge-conflicts">
      {preview.text_conflicts.map((conflict) => (
        <div className="conflict-card" key={conflict.id}>
          <strong>
            字段冲突 · {conflict.entity_type} {conflict.entity_id ?? ""}
          </strong>
          <span>{conflict.field}</span>
          <div className="conflict-options">
            <Button
              size="sm"
              variant={choices[conflict.id] === "ours" ? "primary" : "secondary"}
              onClick={() => onChoose(conflict.id, "ours")}
            >
              目标分支：{renderValue(conflict.ours_value)}
            </Button>
            <Button
              size="sm"
              variant={
                choices[conflict.id] === "theirs" ? "primary" : "secondary"
              }
              onClick={() => onChoose(conflict.id, "theirs")}
            >
              来源分支：{renderValue(conflict.theirs_value)}
            </Button>
          </div>
        </div>
      ))}
      {preview.semantic_conflicts.map((conflict) => (
        <div className="conflict-card semantic" key={conflict.id}>
          <strong>
            <AlertTriangle size={15} /> 语义冲突 · {conflict.semantic_type}
          </strong>
          <span>{conflict.message}</span>
        </div>
      ))}
      {preview.text_conflicts.length ? (
        <p className="field-help">
          逐条选择后点击“按选择重新校验”；语义冲突不能用字段偏好绕过，需修改分支
          DSL。
        </p>
      ) : null}
    </div>
  );
}

function renderValue(value: unknown) {
  const rendered =
    typeof value === "string" ? value : JSON.stringify(value, null, 0);
  return rendered && rendered.length > 80
    ? `${rendered.slice(0, 77)}…`
    : (rendered ?? "∅");
}

async function invalidateVersionData(
  queryClient: ReturnType<typeof useQueryClient>,
  appId: string,
) {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: ["versions", appId] }),
    queryClient.invalidateQueries({ queryKey: ["branches", appId] }),
    queryClient.invalidateQueries({ queryKey: ["dsl", appId] }),
    queryClient.invalidateQueries({ queryKey: ["apps"] }),
  ]);
}
