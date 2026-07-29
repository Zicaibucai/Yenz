import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { backend } from "../../lib/api";
import type { Application, KnowledgeDocument } from "../../lib/types";
import { KnowledgePage } from "./KnowledgePage";

describe("KnowledgePage", () => {
  it("lists documents and shows scored citation hits", async () => {
    vi.spyOn(backend, "knowledgeDocuments").mockResolvedValue([document]);
    vi.spyOn(backend, "knowledgeSnapshots").mockResolvedValue([]);
    vi.spyOn(backend, "searchKnowledge").mockResolvedValue({
      question: "100万元采购由谁审批",
      filters: {},
      snapshot_id: null,
      results: [
        {
          rank: 1,
          chunk_id: "chunk-1",
          document_id: "doc-1",
          document_name: "采购制度.md",
          ordinal: 0,
          heading_path: ["审批权限"],
          content: "超过100万元的采购项目由财务总监审批。",
          score: 0.812345,
          source_date: "2026-01-01",
          tags: ["采购", "制度"],
          citation: {
            label: "[1]",
            document_name: "采购制度.md",
            location: "审批权限",
          },
          snapshot_id: null,
        },
      ],
    });
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
    });

    render(
      <QueryClientProvider client={client}>
        <KnowledgePage application={application} onBack={vi.fn()} />
      </QueryClientProvider>,
    );

    expect((await screen.findAllByText("采购制度.md")).length).toBeGreaterThan(0);
    expect(screen.getByText("Markdown 标题 · 2 个分块")).toBeTruthy();
    fireEvent.click(screen.getByTestId("knowledge-search"));
    expect(
      await screen.findByText("超过100万元的采购项目由财务总监审批。"),
    ).toBeTruthy();
    expect(screen.getByText("得分 0.8123")).toBeTruthy();
    expect(screen.getByText("[1]")).toBeTruthy();
  });
});

const application: Application = {
  id: "app-1",
  workspace_id: "ws-1",
  project_id: "project-1",
  name: "采购知识治理",
  description: "",
  app_type: "AI_WORKFLOW",
  status: "DRAFT",
  current_version_id: "v1",
  current_branch_id: "branch-main",
  created_at: "2026-07-29T00:00:00Z",
  updated_at: "2026-07-29T00:00:00Z",
};

const document: KnowledgeDocument = {
  id: "doc-1",
  application_id: "app-1",
  original_name: "采购制度.md",
  content_type: "text/markdown",
  sha256: "a".repeat(64),
  tags: ["采购", "制度"],
  source_date: "2026-01-01",
  split_strategy: "MARKDOWN_HEADING",
  chunk_size: 800,
  overlap: 100,
  status: "READY",
  chunk_count: 2,
  indexed_at: "2026-07-29T00:00:00Z",
  created_at: "2026-07-29T00:00:00Z",
};
