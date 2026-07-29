import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import * as apiModule from "../../lib/api";
import { backend } from "../../lib/api";
import type {
  Application,
  ApplicationEnvironment,
  DeploymentImpact,
} from "../../lib/types";
import { PublishPage } from "./PublishPage";

describe("PublishPage", () => {
  it("shows three environments and deploys dev after impact confirmation", async () => {
    vi.spyOn(backend, "environments").mockResolvedValue(environments);
    vi.spyOn(backend, "versions").mockResolvedValue([
      {
        id: "v1",
        branch_id: "main",
        branch_name: "main",
        version_number: 1,
        change_summary: "创建应用",
        created_by: "u1",
        created_at: "2026-07-29T00:00:00Z",
        is_published: false,
        is_current: true,
        is_branch_head: true,
        parent_version_ids: [],
        dsl: {} as never,
      },
    ]);
    vi.spyOn(apiModule, "api").mockResolvedValue([]);
    vi.spyOn(backend, "environmentImpact").mockResolvedValue(impact);
    vi.spyOn(backend, "deployEnvironment").mockResolvedValue({
      deployment: {
        id: "d1",
        environment_id: "env-dev",
        version_id: "v1",
        version_number: 1,
        requested_by: "u1",
        requester_name: "管理员",
        approved_by: null,
        approver_name: null,
        approval_status: "NOT_REQUIRED",
        status: "ACTIVE",
        action: "DEPLOY",
        access_type: "INTERNAL",
        source_deployment_id: null,
        knowledge_snapshot_id: "snapshot-1",
        created_at: "2026-07-29T00:00:00Z",
        approved_at: null,
        deployed_at: "2026-07-29T00:00:00Z",
      },
      environment: {
        ...environments[0],
        current_version_id: "v1",
        current_version_number: 1,
      },
      impact_report: impact.impact_report,
      running_old_instances: impact.running_old_instances,
    });
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
    });

    render(
      <QueryClientProvider client={client}>
        <PublishPage application={application} onBack={vi.fn()} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("开发环境")).toBeTruthy();
    expect(screen.getByText("预发布环境")).toBeTruthy();
    expect(screen.getByText("生产环境")).toBeTruthy();

    fireEvent.click(screen.getByTestId("publish-app"));
    expect(await screen.findByText("确定性影响报告")).toBeTruthy();
    fireEvent.click(screen.getByTestId("confirm-publish"));

    expect(
      await screen.findByText("应用页面与 API 已就绪"),
    ).toBeTruthy();
    expect(backend.deployEnvironment).toHaveBeenCalledWith(
      "app-1",
      "env-dev",
      "v1",
      "INTERNAL",
      true,
    );
  });
});

const application: Application = {
  id: "app-1",
  workspace_id: "ws-1",
  project_id: "p-1",
  name: "采购治理",
  description: "",
  app_type: "BUSINESS_PROCESS",
  status: "DRAFT",
  current_version_id: "v1",
  current_branch_id: "main",
  created_at: "2026-07-29T00:00:00Z",
  updated_at: "2026-07-29T00:00:00Z",
};

const environments: ApplicationEnvironment[] = [
  environment("env-dev", "dev", "开发环境", "WORKSPACE"),
  environment("env-staging", "staging", "预发布环境", "WORKSPACE"),
  environment("env-prod", "prod", "生产环境", "WORKSPACE"),
];

function environment(
  id: string,
  name: ApplicationEnvironment["name"],
  displayName: string,
  mode: ApplicationEnvironment["model_provider_mode"],
): ApplicationEnvironment {
  return {
    id,
    application_id: "app-1",
    name,
    display_name: displayName,
    slug: `purchase-${name}`,
    status: "ACTIVE",
    access_type: "INTERNAL",
    model_provider_mode: mode,
    model_provider_id: null,
    variables: {},
    current_version_id: null,
    current_version_number: null,
    publisher_name: null,
    published_at: null,
    url: `/published/purchase-${name}`,
    api_url: `/api/public/apps/purchase-${name}/runs`,
    deployments: [],
  };
}

const impact: DeploymentImpact = {
  environment: {
    id: "env-dev",
    name: "dev",
    display_name: "开发环境",
  },
  from_version_id: null,
  from_version_number: null,
  to_version_id: "v1",
  to_version_number: 1,
  running_old_instances: {
    count: 0,
    message: "当前有 0 个运行中实例绑定旧版本，将继续按旧版本执行完毕",
  },
  impact_report: {
    report_id: "impact-1",
    changed_nodes: [],
    changed_edges: [],
    affected_nodes: [],
    references: [],
    environments: [],
    tests: [],
    graph_findings: { introduced_cycles: [] },
    risk: {
      level: "LOW",
      affected_node_count: 0,
      approval_involved: false,
      reasons: [],
    },
    diff_counts: {},
    summary: "无高风险影响",
  },
};
