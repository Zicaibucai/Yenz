import { z } from "zod";

export const nodeTypeSchema = z.enum([
  "START",
  "END",
  "LLM",
  "PROMPT_TEMPLATE",
  "CONDITION",
  "TRANSFORM",
  "HTTP_REQUEST",
  "KNOWLEDGE_SEARCH",
  "FILE_PARSER",
  "DATA_QUALITY",
  "HUMAN_APPROVAL",
  "REPORT_GENERATOR",
  "NOTIFICATION",
  "LOOP",
  "SUBWORKFLOW",
]);

export type NodeType = z.infer<typeof nodeTypeSchema>;

const portSchema = z.object({
  name: z.string(),
  data_type: z.string().default("any"),
  required: z.boolean().default(false),
  description: z.string().default(""),
});

export const sourceReferenceSchema = z.object({
  document_name: z.string(),
  page: z.number().nullable().optional(),
  paragraph: z.number(),
  excerpt: z.string(),
});

export type SourceReference = z.infer<typeof sourceReferenceSchema>;

export const workflowNodeSchema = z.object({
  id: z.string(),
  type: nodeTypeSchema,
  name: z.string(),
  description: z.string().default(""),
  position: z.object({ x: z.number(), y: z.number() }),
  inputs: z.array(portSchema).default([]),
  outputs: z.array(portSchema).default([]),
  config: z.record(z.string(), z.unknown()).default({}),
  retry: z.number().default(0),
  timeout_seconds: z.number().default(60),
  disabled: z.boolean().default(false),
  source: sourceReferenceSchema.nullable().optional(),
  confidence: z.enum(["high", "low"]).nullable().optional(),
});

export const workflowEdgeSchema = z.object({
  id: z.string(),
  source: z.string(),
  target: z.string(),
  source_port: z.string().nullable().optional(),
  target_port: z.string().nullable().optional(),
  condition: z.string().nullable().optional(),
  label: z.string().nullable().optional(),
  source_ref: sourceReferenceSchema.nullable().optional(),
  confidence: z.enum(["high", "low"]).nullable().optional(),
});

export const applicationDslSchema = z.object({
  schema_version: z.string(),
  application: z.object({
    name: z.string(),
    description: z.string().default(""),
    icon: z.string().default("workflow"),
    status: z.enum(["DRAFT", "PUBLISHED", "ARCHIVED"]),
    app_type: z.enum(["AI_WORKFLOW", "DATA_APP", "BUSINESS_PROCESS"]),
  }),
  workflow: z.object({
    nodes: z.array(workflowNodeSchema),
    edges: z.array(workflowEdgeSchema),
    entry: z.string(),
    exits: z.array(z.string()),
  }),
  variables: z.array(z.record(z.string(), z.unknown())).default([]),
  page_schema: z.object({
    title: z.string(),
    description: z.string().default(""),
    layout: z.enum(["single", "two-column"]),
    components: z.array(
      z.object({
        id: z.string(),
        type: z.string(),
        props: z.record(z.string(), z.unknown()).default({}),
        children: z.array(z.string()).default([]),
      }),
    ),
  }),
  permissions: z.object({
    run: z.array(z.string()),
    edit: z.array(z.string()),
    approve: z.array(z.string()),
  }),
  tests: z.array(z.record(z.string(), z.unknown())).default([]),
  metadata: z.object({
    created_at: z.string(),
    updated_at: z.string(),
    created_by: z.string(),
    version: z.number(),
    change_summary: z.string(),
  }),
});

export type ApplicationDSL = z.infer<typeof applicationDslSchema>;
export type WorkflowNode = z.infer<typeof workflowNodeSchema>;
export type WorkflowEdge = z.infer<typeof workflowEdgeSchema>;
export type PageComponent = ApplicationDSL["page_schema"]["components"][number];

export type PatchOperation = {
  op: "add_node" | "add_edge" | "delete_node" | "delete_edge" | "update_node" | "update_edge";
  node?: WorkflowNode;
  edge?: WorkflowEdge;
  node_id?: string;
  edge_id?: string;
  changes?: Record<string, unknown>;
};

export type WorkflowPatch = {
  operations: PatchOperation[];
  summary: string;
  warnings: string[];
};

export type ModelingEntity = {
  id: string;
  category: "role" | "threshold" | "system" | "document_type";
  name: string;
  value: string;
  confidence: "high" | "low";
  source: SourceReference;
};

export type ModelingStep = {
  id: string;
  name: string;
  action: string;
  actor_entity_id: string | null;
  node_type: NodeType;
  confidence: "high" | "low";
  source: SourceReference;
};

export type ModelingRelation = {
  id: string;
  source_step_id: string;
  target_step_id: string;
  label: string | null;
  condition: string | null;
  confidence: "high" | "low";
  source: SourceReference;
};

export type DocumentModelingSession = {
  id: string;
  project_id: string;
  application_name: string;
  domain: "procurement" | "reimbursement";
  document_name: string;
  document_sha256: string;
  status: string;
  entities: { domain: string; items: ModelingEntity[] } | null;
  confirmed_entities: ModelingEntity[] | null;
  relationships: {
    steps: ModelingStep[];
    relations: ModelingRelation[];
  } | null;
  confirmed_relationships: {
    steps: ModelingStep[];
    relations: ModelingRelation[];
  } | null;
  patch: WorkflowPatch | null;
  patch_items: Array<{
    id: string;
    operation: string;
    label: string;
    confidence: "high" | "low";
    source: SourceReference | null;
    selected_default: boolean;
  }>;
  preview_dsl: ApplicationDSL | null;
  validation: { valid: boolean; errors: string[]; warnings: string[] } | null;
  last_error: {
    pass: string;
    category: string;
    message: string;
    source_segment: {
      page: number | null;
      paragraph: number;
      text: string;
    } | null;
    retryable: boolean;
  } | null;
  application_id: string | null;
  created_at: string;
  updated_at: string;
};

export type User = { id: string; email: string; name: string };

export type LoginResponse = {
  access_token: string;
  token_type: string;
  user: User;
  workspace_id: string;
};

export type Project = {
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  color: string;
  created_at: string;
  updated_at: string;
};

export type Application = {
  id: string;
  workspace_id: string;
  project_id: string;
  name: string;
  description: string;
  app_type: string;
  status: string;
  current_version_id: string | null;
  current_branch_id: string | null;
  created_at: string;
  updated_at: string;
};

export type WorkflowVersion = {
  id: string;
  branch_id: string | null;
  branch_name: string | null;
  version_number: number;
  change_summary: string;
  created_by: string;
  created_at: string;
  is_published: boolean;
  is_current: boolean;
  is_branch_head: boolean;
  parent_version_ids: string[];
  dsl: ApplicationDSL;
};

export type WorkflowBranch = {
  id: string;
  application_id: string;
  name: string;
  base_version_id: string | null;
  head_version_id: string | null;
  head_version_number: number | null;
  status: string;
  created_by: string;
  created_at: string;
  is_current: boolean;
};

export type Deployment = {
  id: string;
  environment_id: string;
  version_id: string;
  version_number: number | null;
  requested_by: string;
  requester_name: string;
  approved_by: string | null;
  approver_name: string | null;
  approval_status: "NOT_REQUIRED" | "PENDING" | "APPROVED" | "REJECTED";
  status: "PENDING_APPROVAL" | "ACTIVE" | "SUPERSEDED" | "REJECTED";
  action: "DEPLOY" | "PROMOTE" | "ROLLBACK";
  access_type: "INTERNAL" | "PUBLIC";
  source_deployment_id: string | null;
  knowledge_snapshot_id: string | null;
  created_at: string;
  approved_at: string | null;
  deployed_at: string | null;
};

export type ApplicationEnvironment = {
  id: string;
  application_id: string;
  name: "dev" | "staging" | "prod";
  display_name: string;
  slug: string;
  status: string;
  access_type: "INTERNAL" | "PUBLIC";
  model_provider_mode: "WORKSPACE" | "CUSTOM";
  model_provider_id: string | null;
  variables: Record<string, unknown>;
  current_version_id: string | null;
  current_version_number: number | null;
  publisher_name: string | null;
  published_at: string | null;
  url: string;
  api_url: string;
  deployments: Deployment[];
};

export type DeploymentImpact = {
  environment: { id: string; name: string; display_name: string };
  from_version_id: string | null;
  from_version_number: number | null;
  to_version_id: string;
  to_version_number: number;
  running_old_instances: { count: number; message: string };
  impact_report: ImpactReport;
};

export type FieldChange = {
  field: string;
  before: unknown;
  after: unknown;
};

export type EntityDiff = {
  added: Array<Record<string, unknown> & { id: string }>;
  removed: Array<Record<string, unknown> & { id: string }>;
  modified: Array<{ id: string; name: string; changes: FieldChange[] }>;
};

export type StructuredDiff = {
  nodes: EntityDiff;
  edges: EntityDiff;
  workflow_changes: FieldChange[];
  document_changes: FieldChange[];
  counts: Record<string, number>;
  empty: boolean;
};

export type TextMergeConflict = {
  id: string;
  category: "TEXT";
  conflict_type: "FIELD" | "DELETE_MODIFY";
  entity_type: string;
  entity_id: string | null;
  node_id: string | null;
  field: string;
  base_value: unknown;
  ours_value: unknown;
  theirs_value: unknown;
  resolved: boolean;
};

export type SemanticMergeConflict = {
  id: string;
  category: "SEMANTIC";
  semantic_type: string;
  node_id: string | null;
  edge_id: string | null;
  field: string | null;
  message: string;
  details: Record<string, unknown>;
};

export type MergeResolution = {
  conflict_id: string;
  choice: "ours" | "theirs" | "custom";
  value?: unknown;
};

export type ImpactReport = {
  report_id: string;
  changed_nodes: Array<{
    id: string;
    name: string;
    type: string;
    change_type: "ADDED" | "DELETED" | "MODIFIED";
  }>;
  changed_edges: Array<{
    id: string;
    change_type: "ADDED" | "DELETED" | "MODIFIED";
    source: string | null;
    target: string | null;
    changed_fields: string[];
  }>;
  affected_nodes: Array<{
    id: string;
    name: string;
    type: string;
    distance: number;
    direct_change: boolean;
    change_type: string | null;
    reason: string;
  }>;
  references: Array<{
    owner_type: string;
    owner_id: string;
    owner_name: string;
    field: string;
    referenced_node_id: string;
    value: string;
    present_in: string[];
  }>;
  environments: Array<{
    id: string | null;
    name: string;
    version_id: string | null;
    access_type: string | null;
  }>;
  tests: Array<{
    id: string;
    name: string;
    referenced_node_ids: string[];
    fields: string[];
    present_in: string[];
  }>;
  graph_findings: {
    introduced_cycles: Array<{ nodes: string[]; edges: string[][] }>;
  };
  risk: {
    level: "LOW" | "MEDIUM" | "HIGH";
    affected_node_count: number;
    approval_involved: boolean;
    reasons: string[];
  };
  diff_counts: Record<string, number>;
  summary: string;
};

export type MergePreview = {
  source_branch: { id: string; name: string };
  target_branch: { id: string; name: string };
  base_version: { id: string; version_number: number };
  source_head: { id: string; version_number: number };
  target_head: { id: string; version_number: number };
  source_diff: StructuredDiff;
  target_diff: StructuredDiff;
  merged_dsl: ApplicationDSL;
  impact_report: ImpactReport;
  text_conflicts: TextMergeConflict[];
  semantic_conflicts: SemanticMergeConflict[];
  has_conflicts: boolean;
  all_text_conflicts_resolved: boolean;
};

export type NodeRun = {
  id: string;
  node_id: string;
  node_type: string;
  node_name: string;
  status: string;
  input: Record<string, unknown>;
  output: Record<string, unknown>;
  error: string | null;
  duration_ms: number | null;
  attempt: number;
};

export type Run = {
  id: string;
  application_id: string;
  version_id: string;
  environment_id?: string | null;
  knowledge_snapshot_id?: string | null;
  status: "PENDING" | "RUNNING" | "WAITING_APPROVAL" | "SUCCEEDED" | "FAILED" | "CANCELLED";
  mode: string;
  input_data: Record<string, unknown>;
  output_data: Record<string, unknown>;
  state_data: Record<string, unknown>;
  error: string | null;
  current_node_id: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  version_context?: {
    bound_version_id: string;
    bound_version_number: number | null;
    latest_version_number: number | null;
    has_newer_version: boolean;
  };
  node_runs: NodeRun[];
};

export type DryRunRequest = {
  data_source: "SYNTHETIC" | "HISTORICAL";
  input: Record<string, unknown>;
  historical_run_id?: string;
};

export type DryRunContext = {
  version_id: string;
  version_number: number;
  historical_runs: Array<{
    id: string;
    status: string;
    mode: string;
    version_id: string;
    version_number: number | null;
    created_at: string;
    input_preview: Record<string, unknown>;
  }>;
  deletable_nodes: Array<{
    id: string;
    name: string;
    type: string;
  }>;
};

export type DryRunReport = {
  simulation_id: string;
  marker: string;
  is_simulation: true;
  external_calls_executed: false;
  generated_at: string;
  application_id: string;
  application_name: string;
  version_id: string;
  version_number: number;
  input_source: {
    type: "SYNTHETIC" | "HISTORICAL";
    label: string;
    historical_run_id: string | null;
    historical_run_status?: string;
  };
  simulated_input: Record<string, unknown>;
  validation: {
    valid: boolean;
    errors: string[];
    warnings: string[];
  };
  predicted_paths: Array<{
    path_id: string;
    node_ids: string[];
    edge_ids: string[];
    status: string;
    terminal_reason: string;
    branch_decisions: Array<{
      edge_id: string;
      target_node_id: string;
      condition: string | null;
      matched: boolean;
      rationale: string;
    }>;
  }>;
  traversed_node_ids: string[];
  traversed_edge_ids: string[];
  branch_evaluations: Array<{
    node_id: string;
    node_name: string;
    selected_edge_ids: string[];
    evaluations: Array<{
      edge_id: string;
      target_node_id: string;
      condition: string | null;
      matched: boolean;
      rationale: string;
    }>;
  }>;
  expected_approvals: Array<{
    node_id: string;
    node_name: string;
    assignment_type: string;
    expected_user_id: string | null;
    expected_user_name: string | null;
    expected_role: string | null;
    timeout_hours: number;
    waiting: boolean;
    rationale: string;
  }>;
  node_predictions: Array<{
    node_id: string;
    node_name: string;
    node_type: string;
    sequence: number;
    status: string;
    rationale: string;
    estimated_duration_ms: number;
    duration_source: "HISTORICAL_AVERAGE" | "TYPE_BASELINE";
    historical_sample_count: number;
    predicted_output_keys: string[];
  }>;
  possible_failures: Array<{
    node_id: string | null;
    node_name: string;
    category: string;
    severity: "HIGH" | "MEDIUM" | "LOW";
    reason: string;
    recommendation: string;
  }>;
  estimated_total_duration_ms: number;
  summary: string;
};

export type GovernanceComparison = {
  marker: string;
  is_simulation: true;
  same_change: {
    operation: "delete_node";
    node_id: string;
    node_name: string;
    patch: WorkflowPatch;
  };
  direct_change: {
    title: string;
    isolated: true;
    formal_version_modified: false;
    actual_failed_run_recorded: boolean;
    run_id: string | null;
    run_mode: "DIRECT_FORMAL_DEMO";
    external_calls_executed: false;
    status: "FAILED";
    trace: Array<{
      node_id: string | null;
      status: string;
      message: string;
    }>;
    failure: {
      node_id: string | null;
      node_name: string;
      reason: string;
    };
    explanation: string;
  };
  governed_change: {
    title: string;
    virtual_branch: string;
    impact_report: ImpactReport;
    dry_run: DryRunReport;
    status: "BLOCKED_BEFORE_RELEASE" | "READY_FOR_REVIEW";
    prevented_formal_failure: boolean;
  };
};

export type Approval = {
  id: string;
  run_id: string;
  node_id: string;
  status: string;
  title: string;
  context: Record<string, unknown>;
  risk_summary: string;
  output_key: string | null;
  original_output: unknown;
  modified_output: unknown;
  assignment_type: "FIXED_USER" | "ROLE" | "REQUESTER_SELECT";
  assigned_user_id: string | null;
  assigned_role: string | null;
  timeout_hours: number;
  due_at: string | null;
  overdue_at: string | null;
  reminder_sent_at: string | null;
  overdue_marked_at: string | null;
  is_overdue: boolean;
  decision_comment: string | null;
  decided_by: string | null;
  created_at: string;
  decided_at: string | null;
};

export type KnowledgeDocument = {
  id: string;
  application_id: string;
  original_name: string;
  content_type: string;
  sha256: string;
  tags: string[];
  source_date: string | null;
  split_strategy: "PARAGRAPH" | "FIXED" | "MARKDOWN_HEADING";
  chunk_size: number;
  overlap: number;
  status: string;
  chunk_count: number;
  indexed_at: string | null;
  created_at: string;
};

export type KnowledgeHit = {
  rank: number;
  chunk_id: string;
  document_id: string;
  document_name: string;
  ordinal: number;
  heading_path: string[];
  content: string;
  score: number;
  source_date: string | null;
  tags: string[];
  citation: {
    label: string;
    document_name: string;
    location: string;
  };
  snapshot_id: string | null;
};

export type KnowledgeSnapshot = {
  id: string;
  version_id: string;
  sha256: string;
  document_count: number;
  chunk_count: number;
  created_at: string;
};

export type SystemAbout = {
  version: string;
  build_time: string;
  license: {
    licensee: string;
    status: "PERPETUAL" | "VALID" | "EXPIRING" | "EXPIRED" | "CONFIG_ERROR";
    permanent: boolean;
    expires_at: string | null;
    days_remaining: number | null;
    message: string;
  };
};
