"use client";

import {
  addEdge,
  applyEdgeChanges,
  applyNodeChanges,
  type Connection,
  type Edge,
  type EdgeChange,
  type Node,
  type NodeChange,
} from "@xyflow/react";
import { create } from "zustand";

import type {
  ApplicationDSL,
  NodeType,
  WorkflowNode,
  WorkflowPatch,
} from "../lib/types";

export type CanvasNodeData = {
  [key: string]: unknown;
  label: string;
  nodeType: NodeType;
  description: string;
  status?: string;
};

type EditorState = {
  dsl: ApplicationDSL | null;
  nodes: Node<CanvasNodeData>[];
  edges: Edge[];
  selectedNodeId: string | null;
  dirty: boolean;
  patch: WorkflowPatch | null;
  patchInstruction: string;
  setDsl: (dsl: ApplicationDSL) => void;
  setPatch: (patch: WorkflowPatch | null, instruction?: string) => void;
  selectNode: (id: string | null) => void;
  onNodesChange: (changes: NodeChange<Node<CanvasNodeData>>[]) => void;
  onEdgesChange: (changes: EdgeChange<Edge>[]) => void;
  onConnect: (connection: Connection) => void;
  addNode: (type: NodeType) => void;
  updateSelectedNode: (changes: Partial<WorkflowNode>) => void;
  markSaved: () => void;
};

function toCanvas(dsl: ApplicationDSL): {
  nodes: Node<CanvasNodeData>[];
  edges: Edge[];
} {
  return {
    nodes: dsl.workflow.nodes.map((node) => ({
      id: node.id,
      position: node.position,
      type: "yenzNode",
      data: {
        label: node.name,
        nodeType: node.type,
        description: node.description,
      },
    })),
    edges: dsl.workflow.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.label ?? edge.condition ?? undefined,
      animated: edge.condition != null,
    })),
  };
}

export const useEditorStore = create<EditorState>((set, get) => ({
  dsl: null,
  nodes: [],
  edges: [],
  selectedNodeId: null,
  dirty: false,
  patch: null,
  patchInstruction: "",
  setDsl: (dsl) => set({ dsl, ...toCanvas(dsl), dirty: false, patch: null }),
  setPatch: (patch, patchInstruction = "") => set({ patch, patchInstruction }),
  selectNode: (selectedNodeId) => set({ selectedNodeId }),
  onNodesChange: (changes) => {
    const nodes = applyNodeChanges(changes, get().nodes);
    const dsl = get().dsl;
    if (!dsl) return set({ nodes });
    const positionChanged = changes.some(
      (change) => change.type === "position" && change.position != null,
    );
    if (!positionChanged) return set({ nodes });
    const positions = new Map(nodes.map((node) => [node.id, node.position]));
    const nextDsl: ApplicationDSL = {
      ...dsl,
      workflow: {
        ...dsl.workflow,
        nodes: dsl.workflow.nodes.map((node) => ({
          ...node,
          position: positions.get(node.id) ?? node.position,
        })),
      },
    };
    set({ nodes, dsl: nextDsl, dirty: true });
  },
  onEdgesChange: (changes) => {
    const edges = applyEdgeChanges(changes, get().edges);
    const dsl = get().dsl;
    if (!dsl) return set({ edges });
    const topologyChanged = changes.some((change) => change.type === "remove");
    if (!topologyChanged) return set({ edges });
    const ids = new Set(edges.map((edge) => edge.id));
    set({
      edges,
      dsl: {
        ...dsl,
        workflow: {
          ...dsl.workflow,
          edges: dsl.workflow.edges.filter((edge) => ids.has(edge.id)),
        },
      },
      dirty: true,
    });
  },
  onConnect: (connection) => {
    if (!connection.source || !connection.target) return;
    const id = `e-${connection.source}-${connection.target}-${Date.now()}`;
    const edges = addEdge({ ...connection, id }, get().edges);
    const dsl = get().dsl;
    if (!dsl) return set({ edges });
    set({
      edges,
      dsl: {
        ...dsl,
        workflow: {
          ...dsl.workflow,
          edges: [
            ...dsl.workflow.edges,
            { id, source: connection.source, target: connection.target },
          ],
        },
      },
      dirty: true,
    });
  },
  addNode: (type) => {
    const dsl = get().dsl;
    if (!dsl || type === "START" || type === "END") return;
    const id = `${type.toLowerCase()}_${Date.now().toString(36)}`;
    const node: WorkflowNode = {
      id,
      type,
      name: NODE_LABELS[type],
      description: "",
      position: {
        x: 320 + (dsl.workflow.nodes.length % 4) * 220,
        y: 140 + Math.floor(dsl.workflow.nodes.length / 4) * 140,
      },
      inputs: [{ name: "state", data_type: "object", required: false, description: "" }],
      outputs: [{ name: "state", data_type: "object", required: false, description: "" }],
      config:
        type === "KNOWLEDGE_SEARCH"
          ? {
              knowledge: {
                split_strategy: "PARAGRAPH",
                chunk_size: 800,
                overlap: 100,
                top_k: 5,
                metadata_filters: {
                  file_names: [],
                  date_from: null,
                  date_to: null,
                  tags: [],
                },
              },
            }
          : {},
      retry: 0,
      timeout_seconds: 60,
      disabled: false,
    };
    const nextDsl = {
      ...dsl,
      workflow: { ...dsl.workflow, nodes: [...dsl.workflow.nodes, node] },
    };
    set({
      dsl: nextDsl,
      ...toCanvas(nextDsl),
      selectedNodeId: id,
      dirty: true,
    });
  },
  updateSelectedNode: (changes) => {
    const { dsl, selectedNodeId } = get();
    if (!dsl || !selectedNodeId) return;
    const nextDsl: ApplicationDSL = {
      ...dsl,
      workflow: {
        ...dsl.workflow,
        nodes: dsl.workflow.nodes.map((node) =>
          node.id === selectedNodeId ? { ...node, ...changes } : node,
        ),
      },
    };
    set({ dsl: nextDsl, ...toCanvas(nextDsl), dirty: true });
  },
  markSaved: () => set({ dirty: false }),
}));

export const NODE_LABELS: Record<NodeType, string> = {
  START: "开始",
  END: "结束",
  LLM: "大模型",
  PROMPT_TEMPLATE: "提示词模板",
  CONDITION: "条件判断",
  TRANSFORM: "数据转换",
  HTTP_REQUEST: "HTTP 请求",
  KNOWLEDGE_SEARCH: "知识检索",
  FILE_PARSER: "CSV/XLSX 解析",
  DATA_QUALITY: "数据质量检查",
  HUMAN_APPROVAL: "人工审批",
  REPORT_GENERATOR: "报告生成",
  NOTIFICATION: "站内通知",
  LOOP: "受限循环",
  SUBWORKFLOW: "子工作流",
};
