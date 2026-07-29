import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PatchPreview } from "./PatchPreview";

describe("PatchPreview", () => {
  it("shows structured operations, risk and applies only after confirmation", () => {
    const apply = vi.fn();
    render(
      <PatchPreview
        understanding="在报告后增加项目经理审批"
        patch={{
          operations: [
            {
              op: "update_node",
              node_id: "approval",
              changes: { name: "项目经理审批" },
            },
          ],
          summary: "增加审批",
          warnings: [],
        }}
        impactReport={{
          report_id: "impact-test",
          changed_nodes: [
            {
              id: "approval",
              name: "项目经理审批",
              type: "HUMAN_APPROVAL",
              change_type: "MODIFIED",
            },
          ],
          changed_edges: [],
          affected_nodes: [
            {
              id: "approval",
              name: "项目经理审批",
              type: "HUMAN_APPROVAL",
              distance: 0,
              direct_change: true,
              change_type: "MODIFIED",
              reason: "节点修改",
            },
          ],
          references: [],
          environments: [],
          tests: [],
          graph_findings: { introduced_cycles: [] },
          risk: {
            level: "HIGH",
            affected_node_count: 1,
            approval_involved: true,
            reasons: ["涉及审批节点"],
          },
          diff_counts: {},
          summary: "HIGH 风险",
        }}
        risks={["审批通过前不会执行后续节点"]}
        onCancel={vi.fn()}
        onApply={apply}
      />,
    );
    expect(screen.getByText("update_node")).toBeTruthy();
    expect(screen.getByText("确定性影响报告")).toBeTruthy();
    expect(screen.getByText("审批通过前不会执行后续节点")).toBeTruthy();
    expect(apply).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("apply-patch"));
    expect(apply).toHaveBeenCalledOnce();
  });
});
