import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { backend } from "../../lib/api";
import { AboutLicenseCard } from "./AboutLicenseCard";

function renderCard() {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={client}>
      <AboutLicenseCard />
    </QueryClientProvider>,
  );
}

describe("AboutLicenseCard", () => {
  it("shows version, build time and the default perpetual license", async () => {
    vi.spyOn(backend, "about").mockResolvedValue({
      version: "0.8.0",
      build_time: "2026-07-29T08:30:00Z",
      license: {
        licensee: "测试企业",
        status: "PERPETUAL",
        permanent: true,
        expires_at: null,
        days_remaining: null,
        message: "永久有效",
      },
    });

    renderCard();

    expect(await screen.findByText("v0.8.0")).toBeTruthy();
    expect(screen.getByText("测试企业")).toBeTruthy();
    expect(screen.getByText("永久有效")).toBeTruthy();
    expect(screen.getByText("无需续期")).toBeTruthy();
  });

  it("renders an understandable error and supports retry", async () => {
    const request = vi
      .spyOn(backend, "about")
      .mockRejectedValueOnce(new Error("授权接口不可用"))
      .mockResolvedValueOnce({
        version: "0.8.0",
        build_time: "local-development",
        license: {
          licensee: "Yenz Studio Community",
          status: "EXPIRING",
          permanent: false,
          expires_at: "2026-08-01T00:00:00Z",
          days_remaining: 3,
          message: "License 将在 3 天内到期",
        },
      });

    renderCard();
    expect(await screen.findByText("授权接口不可用")).toBeTruthy();
    fireEvent.click(screen.getByText("重试"));
    expect(await screen.findByText("License 将在 3 天内到期")).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(2);
  });
});
