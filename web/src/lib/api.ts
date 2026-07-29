import type {
  Application,
  ApplicationEnvironment,
  ApplicationDSL,
  Approval,
  DocumentModelingSession,
  Deployment,
  DeploymentImpact,
  DryRunContext,
  DryRunReport,
  DryRunRequest,
  GovernanceComparison,
  ImpactReport,
  KnowledgeDocument,
  KnowledgeHit,
  KnowledgeSnapshot,
  LoginResponse,
  MergePreview,
  MergeResolution,
  Project,
  Run,
  StructuredDiff,
  SystemAbout,
  WorkflowBranch,
  WorkflowPatch,
  WorkflowVersion,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

type ApiErrorBody = {
  error?: { message?: string; details?: unknown };
  detail?: string;
};

export function authHeaders(): HeadersInit {
  if (typeof window === "undefined") return {};
  const token = sessionStorage.getItem("yenz_token");
  const workspaceId = sessionStorage.getItem("yenz_workspace");
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(workspaceId ? { "X-Workspace-Id": workspaceId } : {}),
  };
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(authHeaders());
  if (!(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  new Headers(init.headers).forEach((value, key) => headers.set(key, value));
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });
  if (!response.ok) {
    let body: ApiErrorBody = {};
    try {
      body = (await response.json()) as ApiErrorBody;
    } catch {
      body = {};
    }
    throw new Error(
      body.error?.message ?? body.detail ?? `请求失败 (${response.status})`,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const backend = {
  login: (email: string, password: string) =>
    api<LoginResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () =>
    api<{
      user: LoginResponse["user"];
      workspace_id: string;
      role: string;
    }>("/api/auth/me"),
  about: () => api<SystemAbout>("/api/system/about"),
  projects: () => api<Project[]>("/api/projects"),
  apps: () => api<Application[]>("/api/apps"),
  createApp: (payload: {
    project_id: string;
    name: string;
    description?: string;
    template?: string;
    prompt?: string;
  }) =>
    api<Application>("/api/apps", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createModelingSession: (
    projectId: string,
    applicationName: string,
    domain: "procurement" | "reimbursement",
    file: File,
  ) => {
    const form = new FormData();
    form.append("project_id", projectId);
    form.append("application_name", applicationName);
    form.append("domain", domain);
    form.append("upload", file);
    return api<DocumentModelingSession>("/api/apps/modeling/sessions", {
      method: "POST",
      body: form,
    });
  },
  modelingSessions: (projectId?: string) =>
    api<DocumentModelingSession[]>(
      `/api/apps/modeling/sessions?unfinished_only=true&limit=10${
        projectId ? `&project_id=${encodeURIComponent(projectId)}` : ""
      }`,
    ),
  modelingSession: (sessionId: string) =>
    api<DocumentModelingSession>(
      `/api/apps/modeling/sessions/${sessionId}`,
    ),
  confirmModelingEntities: (sessionId: string, selectedEntityIds: string[]) =>
    api<DocumentModelingSession>(
      `/api/apps/modeling/sessions/${sessionId}/entities/confirm`,
      {
        method: "POST",
        body: JSON.stringify({ selected_entity_ids: selectedEntityIds }),
      },
    ),
  confirmModelingRelationships: (
    sessionId: string,
    selectedStepIds: string[],
    selectedRelationIds: string[],
  ) =>
    api<DocumentModelingSession>(
      `/api/apps/modeling/sessions/${sessionId}/relationships/confirm`,
      {
        method: "POST",
        body: JSON.stringify({
          selected_step_ids: selectedStepIds,
          selected_relation_ids: selectedRelationIds,
        }),
      },
    ),
  confirmModelingPatch: (sessionId: string, selectedItemIds: string[]) =>
    api<{ application: Application; session: DocumentModelingSession }>(
      `/api/apps/modeling/sessions/${sessionId}/confirm`,
      {
        method: "POST",
        body: JSON.stringify({ selected_item_ids: selectedItemIds }),
      },
    ),
  retryModeling: (
    sessionId: string,
    passName?: "entities" | "relationships" | "patch",
  ) =>
    api<DocumentModelingSession>(
      `/api/apps/modeling/sessions/${sessionId}/retry`,
      {
        method: "POST",
        body: JSON.stringify(passName ? { pass_name: passName } : {}),
      },
    ),
  dsl: (appId: string) => api<ApplicationDSL>(`/api/apps/${appId}/dsl`),
  saveDsl: (appId: string, dsl: ApplicationDSL) =>
    api<{ version_id: string; version_number: number; dsl: ApplicationDSL }>(
      `/api/apps/${appId}/dsl`,
      { method: "PUT", body: JSON.stringify(dsl) },
    ),
  validateDsl: (appId: string, dsl: ApplicationDSL) =>
    api<{ valid: boolean; errors: string[]; warnings: string[] }>(
      `/api/apps/${appId}/validate`,
      { method: "POST", body: JSON.stringify(dsl) },
    ),
  vibePlan: (appId: string, instruction: string) =>
    api<{
      understanding: string;
      patch: WorkflowPatch;
      risks: string[];
      validation: { valid: boolean; errors: string[]; warnings: string[] };
      impact_report: ImpactReport;
      preview_dsl: ApplicationDSL;
    }>(`/api/apps/${appId}/vibe/plan`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),
  vibeApply: (appId: string, patch: WorkflowPatch, instruction: string) =>
    api<{ version_id: string; version_number: number; dsl: ApplicationDSL }>(
      `/api/apps/${appId}/vibe/apply`,
      {
        method: "POST",
        body: JSON.stringify({ patch, instruction }),
      },
    ),
  createRun: (appId: string, input: Record<string, unknown>, mode = "TEST") =>
    api<Run>(`/api/apps/${appId}/runs`, {
      method: "POST",
      body: JSON.stringify({ input, mode }),
    }),
  run: (runId: string) => api<Run>(`/api/runs/${runId}`),
  dryRunContext: (appId: string) =>
    api<DryRunContext>(`/api/apps/${appId}/dry-runs/context`),
  dryRun: (appId: string, payload: DryRunRequest) =>
    api<DryRunReport>(`/api/apps/${appId}/dry-runs`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  governanceDemo: (
    appId: string,
    payload: DryRunRequest & { delete_node_id?: string },
  ) =>
    api<GovernanceComparison>(
      `/api/apps/${appId}/dry-runs/governance-demo`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),
  exportDryRun: async (appId: string, payload: DryRunRequest) => {
    const headers = new Headers(authHeaders());
    headers.set("Content-Type", "application/json");
    const response = await fetch(
      `${API_BASE}/api/apps/${appId}/dry-runs/export`,
      {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      },
    );
    if (!response.ok) throw new Error(`模拟报告导出失败 (${response.status})`);
    return response.blob();
  },
  approvals: (
    scope: "all" | "pending" | "processed" | "overdue" = "all",
  ) => api<Approval[]>(`/api/approvals?scope=${scope}`),
  approve: (
    approvalId: string,
    comment = "审批通过",
    modification?: { enabled: boolean; value: unknown },
  ) =>
    api<{ success: boolean }>(`/api/approvals/${approvalId}/approve`, {
      method: "POST",
      body: JSON.stringify({
        comment,
        changes: {},
        ...(modification?.enabled
          ? { modified_output: modification.value }
          : {}),
      }),
    }),
  reject: (approvalId: string, comment: string) =>
    api<{ success: boolean }>(`/api/approvals/${approvalId}/reject`, {
      method: "POST",
      body: JSON.stringify({ comment, changes: {} }),
    }),
  downloadApprovalAudit: async () => {
    const response = await fetch(`${API_BASE}/api/approvals/export`, {
      headers: authHeaders(),
    });
    if (!response.ok) throw new Error(`审批留痕导出失败 (${response.status})`);
    return response.blob();
  },
  versions: (appId: string) =>
    api<WorkflowVersion[]>(`/api/apps/${appId}/versions`),
  versionDiff: (appId: string, fromVersionId: string, toVersionId: string) =>
    api<{ from_version_id: string; to_version_id: string; diff: StructuredDiff }>(
      `/api/apps/${appId}/versions/diff?from_version_id=${encodeURIComponent(fromVersionId)}&to_version_id=${encodeURIComponent(toVersionId)}`,
    ),
  branches: (appId: string) =>
    api<WorkflowBranch[]>(`/api/apps/${appId}/branches`),
  createBranch: (appId: string, name: string, fromVersionId: string) =>
    api<WorkflowBranch>(`/api/apps/${appId}/branches`, {
      method: "POST",
      body: JSON.stringify({ name, from_version_id: fromVersionId }),
    }),
  switchBranch: (appId: string, branchId: string) =>
    api<{ branch_id: string; branch_name: string; version_id: string }>(
      `/api/apps/${appId}/branches/${branchId}/switch`,
      { method: "POST" },
    ),
  mergePreview: (
    appId: string,
    sourceBranchId: string,
    targetBranchId: string,
    resolutions: MergeResolution[],
  ) =>
    api<MergePreview>(`/api/apps/${appId}/merge/preview`, {
      method: "POST",
      body: JSON.stringify({
        source_branch_id: sourceBranchId,
        target_branch_id: targetBranchId,
        resolutions,
      }),
    }),
  merge: (
    appId: string,
    sourceBranchId: string,
    targetBranchId: string,
    resolutions: MergeResolution[],
  ) =>
    api<{ version_id: string; version_number: number; branch_id: string; dsl: ApplicationDSL }>(
      `/api/apps/${appId}/merge`,
      {
        method: "POST",
        body: JSON.stringify({
          source_branch_id: sourceBranchId,
          target_branch_id: targetBranchId,
          resolutions,
          summary: "",
        }),
      },
    ),
  importDsl: (appId: string, dsl: Record<string, unknown>) =>
    api<{ version_id: string; version_number: number; dsl: ApplicationDSL }>(
      `/api/apps/${appId}/dsl/import`,
      { method: "POST", body: JSON.stringify(dsl) },
    ),
  downloadDsl: async (appId: string, versionId?: string) => {
    const suffix = versionId ? `?version_id=${encodeURIComponent(versionId)}` : "";
    const response = await fetch(`${API_BASE}/api/apps/${appId}/dsl/export${suffix}`, {
      headers: authHeaders(),
    });
    if (!response.ok) throw new Error(`导出失败 (${response.status})`);
    return response.blob();
  },
  restore: (appId: string, versionId: string) =>
    api<{ version_id: string; version_number: number; dsl: ApplicationDSL }>(
      `/api/apps/${appId}/versions/${versionId}/restore`,
      { method: "POST" },
    ),
  publish: (appId: string, accessType: "INTERNAL" | "PUBLIC") =>
    api<{
      id: string;
      slug: string;
      url: string;
      api_url: string;
      version_id: string;
      access_type: string;
    }>(`/api/apps/${appId}/publish?access_type=${accessType}`, {
      method: "POST",
    }),
  publishImpact: (appId: string) =>
    api<{
      from_version_id: string | null;
      from_version_number: number | null;
      to_version_id: string;
      to_version_number: number;
      running_old_instances: {
        count: number;
        version_numbers: number[];
        message: string;
      };
      impact_report: ImpactReport;
    }>(`/api/apps/${appId}/publish/impact`),
  environments: (appId: string) =>
    api<ApplicationEnvironment[]>(`/api/apps/${appId}/environments`),
  updateEnvironment: (
    appId: string,
    environmentId: string,
    payload: {
      access_type?: "INTERNAL" | "PUBLIC";
      model_provider_mode?: "WORKSPACE" | "CUSTOM";
      model_provider_id?: string | null;
      variables?: Record<string, unknown>;
    },
  ) =>
    api<ApplicationEnvironment>(
      `/api/apps/${appId}/environments/${environmentId}`,
      { method: "PATCH", body: JSON.stringify(payload) },
    ),
  environmentImpact: (
    appId: string,
    environmentId: string,
    versionId: string,
  ) =>
    api<DeploymentImpact>(
      `/api/apps/${appId}/environments/${environmentId}/publish/impact?version_id=${encodeURIComponent(versionId)}`,
    ),
  deployEnvironment: (
    appId: string,
    environmentId: string,
    versionId: string,
    accessType: "INTERNAL" | "PUBLIC",
    freezeKnowledge = false,
  ) =>
    api<{
      deployment: Deployment;
      environment: ApplicationEnvironment;
      impact_report: ImpactReport;
      running_old_instances: { count: number; message: string };
    }>(`/api/apps/${appId}/environments/${environmentId}/deploy`, {
      method: "POST",
      body: JSON.stringify({
        version_id: versionId,
        access_type: accessType,
        freeze_knowledge: freezeKnowledge,
      }),
    }),
  approveDeployment: (appId: string, deploymentId: string) =>
    api<{ deployment: Deployment; environment: ApplicationEnvironment }>(
      `/api/apps/${appId}/deployments/${deploymentId}/approve`,
      { method: "POST", body: JSON.stringify({ comment: "发布审批通过" }) },
    ),
  rejectDeployment: (appId: string, deploymentId: string, comment: string) =>
    api<Deployment>(`/api/apps/${appId}/deployments/${deploymentId}/reject`, {
      method: "POST",
      body: JSON.stringify({ comment }),
    }),
  promoteEnvironment: (
    appId: string,
    prodEnvironmentId: string,
    stagingEnvironmentId: string,
    accessType: "INTERNAL" | "PUBLIC",
    freezeKnowledge = false,
  ) =>
    api<{
      deployment: Deployment;
      environment: ApplicationEnvironment;
      impact: DeploymentImpact;
    }>(
      `/api/apps/${appId}/environments/${prodEnvironmentId}/promote`,
      {
        method: "POST",
        body: JSON.stringify({
          source_environment_id: stagingEnvironmentId,
          access_type: accessType,
          freeze_knowledge: freezeKnowledge,
        }),
      },
    ),
  rollbackEnvironment: (
    appId: string,
    environmentId: string,
    versionId: string,
    accessType: "INTERNAL" | "PUBLIC",
    freezeKnowledge = false,
  ) =>
    api<{
      deployment: Deployment;
      environment: ApplicationEnvironment;
      impact: DeploymentImpact;
    }>(`/api/apps/${appId}/environments/${environmentId}/rollback`, {
      method: "POST",
      body: JSON.stringify({
        version_id: versionId,
        access_type: accessType,
        freeze_knowledge: freezeKnowledge,
      }),
    }),
  knowledgeDocuments: (appId: string) =>
    api<KnowledgeDocument[]>(`/api/apps/${appId}/knowledge/documents`),
  uploadKnowledgeDocument: (
    appId: string,
    file: File,
    config: {
      tags: string;
      sourceDate: string;
      splitStrategy: KnowledgeDocument["split_strategy"];
      chunkSize: number;
      overlap: number;
    },
  ) => {
    const form = new FormData();
    form.append("upload", file);
    form.append("tags", config.tags);
    if (config.sourceDate) form.append("source_date", config.sourceDate);
    form.append("split_strategy", config.splitStrategy);
    form.append("chunk_size", String(config.chunkSize));
    form.append("overlap", String(config.overlap));
    return api<KnowledgeDocument>(
      `/api/apps/${appId}/knowledge/documents`,
      { method: "POST", body: form },
    );
  },
  rechunkKnowledgeDocument: (
    appId: string,
    documentId: string,
    config: {
      split_strategy: KnowledgeDocument["split_strategy"];
      chunk_size: number;
      overlap: number;
    },
  ) =>
    api<KnowledgeDocument>(
      `/api/apps/${appId}/knowledge/documents/${documentId}/rechunk`,
      { method: "POST", body: JSON.stringify(config) },
    ),
  deleteKnowledgeDocument: (appId: string, documentId: string) =>
    api<void>(`/api/apps/${appId}/knowledge/documents/${documentId}`, {
      method: "DELETE",
    }),
  searchKnowledge: (
    appId: string,
    payload: {
      question: string;
      top_k?: number;
      filters?: {
        file_names?: string[];
        date_from?: string | null;
        date_to?: string | null;
        tags?: string[];
      };
      snapshot_id?: string | null;
    },
  ) =>
    api<{
      question: string;
      filters: Record<string, unknown>;
      snapshot_id: string | null;
      results: KnowledgeHit[];
    }>(`/api/apps/${appId}/knowledge/search`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  knowledgeSnapshots: (appId: string) =>
    api<KnowledgeSnapshot[]>(`/api/apps/${appId}/knowledge/snapshots`),
  unpublish: (appId: string) =>
    api<{ success: boolean }>(`/api/apps/${appId}/unpublish`, {
      method: "POST",
    }),
  upload: async (file: File) => {
    const form = new FormData();
    form.append("upload", file);
    return api<{
      id: string;
      name: string;
      content_type: string;
      size_bytes: number;
    }>("/api/files", { method: "POST", body: form });
  },
};

export async function streamRun(
  runId: string,
  onEvent: (event: Record<string, unknown>) => void,
): Promise<void> {
  const response = await fetch(`${API_BASE}/api/runs/${runId}/events`, {
    headers: authHeaders(),
  });
  if (!response.ok || !response.body) {
    throw new Error("无法建立运行日志连接");
  }
  await readEventStream(response.body, onEvent);
}

export async function streamPublicRun(
  slug: string,
  runId: string,
  onEvent: (event: Record<string, unknown>) => void,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/api/public/apps/${slug}/runs/${runId}/events`,
  );
  if (!response.ok || !response.body) {
    throw new Error("无法建立公开运行日志连接");
  }
  await readEventStream(response.body, onEvent);
}

async function readEventStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: Record<string, unknown>) => void,
) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() ?? "";
    for (const chunk of chunks) {
      const dataLine = chunk
        .split("\n")
        .find((line) => line.startsWith("data: "));
      if (dataLine) {
        onEvent(JSON.parse(dataLine.slice(6)) as Record<string, unknown>);
      }
    }
  }
}
