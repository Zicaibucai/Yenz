import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { backend } from "../../lib/api";
import type { DryRunReport } from "../../lib/types";
import { DryRunPanel } from "./DryRunPanel";

describe("DryRunPanel", () => {
  it("runs a labeled simulation and shows node predictions", async () => {
    vi.spyOn(backend, "dryRunContext").mockResolvedValue({
      version_id: "v1",
      version_number: 1,
      historical_runs: [],
      deletable_nodes: [
        { id: "check", name: "检查申请", type: "TRANSFORM" },
      ],
    });
    vi.spyOn(backend, "dryRun").mockResolvedValue(report);
    const onReport = vi.fn();
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
    });

    render(
      <QueryClientProvider client={client}>
        <Harness onReport={onReport} />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText("尚未生成模拟预测"),
    ).toBeTruthy();
    fireEvent.click(screen.getByTestId("start-dry-run"));

    expect(await screen.findByText("逐节点预测")).toBeTruthy();
    expect(screen.getByText("提交申请")).toBeTruthy();
    expect(screen.getAllByText("模拟数据 / SIMULATED DATA").length).toBeGreaterThan(0);
    expect(onReport).toHaveBeenCalledWith(report);
    expect(backend.dryRun).toHaveBeenCalledWith(
      "app-1",
      expect.objectContaining({ data_source: "SYNTHETIC" }),
    );
  });
});

function Harness({ onReport }: { onReport: (value: DryRunReport) => void }) {
  const [current, setCurrent] = useState<DryRunReport | null>(null);
  return (
    <DryRunPanel
      appId="app-1"
      report={current}
      onReport={(value) => {
        onReport(value);
        setCurrent(value);
      }}
    />
  );
}

const report: DryRunReport = {
  simulation_id: "sim-1",
  marker: "模拟数据 / SIMULATED DATA",
  is_simulation: true,
  external_calls_executed: false,
  generated_at: "2026-07-29T00:00:00Z",
  application_id: "app-1",
  application_name: "采购审批",
  version_id: "v1",
  version_number: 1,
  input_source: {
    type: "SYNTHETIC",
    label: "合成测试数据",
    historical_run_id: null,
  },
  simulated_input: { amount: 1_200_000 },
  validation: { valid: true, errors: [], warnings: [] },
  predicted_paths: [
    {
      path_id: "path-1",
      node_ids: ["start", "end"],
      edge_ids: ["e1"],
      status: "PREDICTED_SUCCESS",
      terminal_reason: "预计到达流程出口",
      branch_decisions: [],
    },
  ],
  traversed_node_ids: ["start", "end"],
  traversed_edge_ids: ["e1"],
  branch_evaluations: [],
  expected_approvals: [],
  node_predictions: [
    {
      node_id: "start",
      node_name: "提交申请",
      node_type: "START",
      sequence: 1,
      status: "PREDICTED",
      rationale: "使用模拟数据进入流程",
      estimated_duration_ms: 5,
      duration_source: "TYPE_BASELINE",
      historical_sample_count: 0,
      predicted_output_keys: [],
    },
  ],
  possible_failures: [],
  estimated_total_duration_ms: 10,
  summary: "模拟数据：预计 1 条路径。",
};
