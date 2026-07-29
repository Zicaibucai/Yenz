import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { backend } from "../../lib/api";
import type { DocumentModelingSession } from "../../lib/types";
import { DocumentModelingWizard } from "./DocumentModelingWizard";

describe("DocumentModelingWizard", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows evidence and leaves low-confidence entities unchecked", async () => {
    const source = {
      document_name: "公开制度.txt",
      page: null,
      paragraph: 2,
      excerpt: "采购部门负责审核采购申请。",
    };
    const session = {
      id: "session-1",
      project_id: "project-1",
      application_name: "采购流程",
      domain: "procurement",
      document_name: "公开制度.txt",
      document_sha256: "a".repeat(64),
      status: "ENTITIES_READY",
      entities: {
        domain: "procurement",
        items: [
          {
            id: "role_1",
            category: "role",
            name: "采购部门",
            value: "采购部门",
            confidence: "high",
            source,
          },
          {
            id: "role_2",
            category: "role",
            name: "法务部门（推测）",
            value: "法务部门",
            confidence: "low",
            source,
          },
        ],
      },
      confirmed_entities: null,
      relationships: null,
      confirmed_relationships: null,
      patch: null,
      patch_items: [],
      preview_dsl: null,
      validation: null,
      last_error: null,
      application_id: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    } satisfies DocumentModelingSession;
    vi.spyOn(backend, "modelingSessions").mockResolvedValue([]);
    vi.spyOn(backend, "createModelingSession").mockResolvedValue(session);
    const client = new QueryClient({
      defaultOptions: { mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <DocumentModelingWizard
          projectId="project-1"
          applicationName="采购流程"
          onComplete={vi.fn()}
        />
      </QueryClientProvider>,
    );

    const fileInput = document.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    fireEvent.change(fileInput, {
      target: { files: [new File(["制度"], "公开制度.txt")] },
    });
    fireEvent.click(screen.getByText("第一趟：抽取实体"));

    expect(await screen.findByText("采购部门")).toBeTruthy();
    const boxes = screen.getAllByRole("checkbox") as HTMLInputElement[];
    expect(boxes[0].checked).toBe(true);
    expect(boxes[1].checked).toBe(false);
    fireEvent.click(screen.getAllByText("查看 AI 依据")[0]);
    expect(
      screen.getAllByText("采购部门负责审核采购申请。").length,
    ).toBeGreaterThan(0);
  });

  it("restores an unfinished server-side modeling draft", async () => {
    const session = {
      id: "recoverable-session",
      project_id: "project-1",
      application_name: "集团采购审批治理",
      domain: "procurement",
      document_name: "采购管理办法.txt",
      document_sha256: "c".repeat(64),
      status: "ENTITIES_READY",
      entities: {
        domain: "procurement",
        items: [
          {
            id: "role_1",
            category: "role",
            name: "采购部门",
            value: "采购部门",
            confidence: "high",
            source: {
              document_name: "采购管理办法.txt",
              page: null,
              paragraph: 1,
              excerpt: "采购部门负责审核采购申请。",
            },
          },
        ],
      },
      confirmed_entities: null,
      relationships: null,
      confirmed_relationships: null,
      patch: null,
      patch_items: [],
      preview_dsl: null,
      validation: null,
      last_error: null,
      application_id: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    } satisfies DocumentModelingSession;
    vi.spyOn(backend, "modelingSessions").mockResolvedValue([session]);
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <DocumentModelingWizard
          projectId="project-1"
          applicationName="新的企业 AI 应用"
          onComplete={vi.fn()}
        />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("继续未完成的 AI 建模")).toBeTruthy();
    fireEvent.click(screen.getByText("继续"));
    expect(await screen.findByText("第一趟 · 确认实体")).toBeTruthy();
    expect(screen.getByText("采购部门")).toBeTruthy();
  });
});
