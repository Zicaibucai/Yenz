import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PageSchemaRenderer } from "./PageSchemaRenderer";

describe("PageSchemaRenderer", () => {
  it("renders a DSL-defined file input instead of fixed application markup", () => {
    render(
      <PageSchemaRenderer
        section="input"
        components={[
          {
            id: "ledger",
            type: "FileUpload",
            props: { label: "自定义项目台账", accept: ".csv" },
            children: [],
          },
        ]}
        file={null}
        fields=""
        question=""
        run={null}
        approval={null}
        report=""
        onFile={vi.fn()}
        onFields={vi.fn()}
        onQuestion={vi.fn()}
        onDecision={vi.fn()}
        onDownload={vi.fn()}
      />,
    );
    expect(screen.getByText("自定义项目台账")).toBeTruthy();
    expect(document.querySelector('input[accept=".csv"]')).toBeTruthy();
  });
});
