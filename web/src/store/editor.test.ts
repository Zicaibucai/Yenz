import { describe, expect, it } from "vitest";

import { applicationDslSchema, type ApplicationDSL } from "../lib/types";
import { useEditorStore } from "./editor";

const dsl: ApplicationDSL = applicationDslSchema.parse({
  schema_version: "1.0",
  application: {
    name: "测试工作流",
    description: "",
    icon: "workflow",
    status: "DRAFT",
    app_type: "AI_WORKFLOW",
  },
  workflow: {
    entry: "start",
    exits: ["end"],
    nodes: [
      { id: "start", type: "START", name: "开始", position: { x: 0, y: 0 } },
      { id: "end", type: "END", name: "结束", position: { x: 300, y: 0 } },
    ],
    edges: [{ id: "e1", source: "start", target: "end" }],
  },
  variables: [],
  page_schema: { title: "测试", layout: "single", components: [] },
  permissions: { run: ["ADMIN"], edit: ["ADMIN"], approve: ["ADMIN"] },
  tests: [],
  metadata: {
    created_at: "2026-07-28T00:00:00Z",
    updated_at: "2026-07-28T00:00:00Z",
    created_by: "test",
    version: 1,
    change_summary: "test",
  },
});

describe("editor store", () => {
  it("keeps the canvas and DSL positions in one state", () => {
    useEditorStore.getState().setDsl(dsl);
    useEditorStore.getState().onNodesChange([
      {
        id: "end",
        type: "position",
        position: { x: 460, y: 120 },
        dragging: false,
      },
    ]);
    const state = useEditorStore.getState();
    expect(state.dirty).toBe(true);
    expect(state.nodes.find((node) => node.id === "end")?.position).toEqual({
      x: 460,
      y: 120,
    });
    expect(state.dsl?.workflow.nodes.find((node) => node.id === "end")?.position).toEqual({
      x: 460,
      y: 120,
    });
  });

  it("adds a typed node without allowing duplicate Start/End nodes", () => {
    useEditorStore.getState().setDsl(dsl);
    useEditorStore.getState().addNode("HUMAN_APPROVAL");
    expect(useEditorStore.getState().dsl?.workflow.nodes).toHaveLength(3);
    expect(useEditorStore.getState().selectedNodeId).toMatch(/^human_approval_/);
    useEditorStore.getState().addNode("START");
    expect(useEditorStore.getState().dsl?.workflow.nodes).toHaveLength(3);
  });
});
