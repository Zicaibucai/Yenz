"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarClock, RefreshCw, ShieldCheck } from "lucide-react";

import { Badge, Button, Card, ErrorNotice, LoadingBlock } from "../../components/ui";
import { backend } from "../../lib/api";
import type { SystemAbout } from "../../lib/types";

function licenseTone(
  status: SystemAbout["license"]["status"],
): "success" | "warning" | "danger" {
  if (status === "PERPETUAL" || status === "VALID") return "success";
  if (status === "EXPIRING") return "warning";
  return "danger";
}

function formatBuildTime(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(parsed);
}

export function AboutLicenseCard() {
  const about = useQuery({
    queryKey: ["system-about"],
    queryFn: backend.about,
  });

  return (
    <Card className="about-license-card">
      <div className="section-head compact">
        <div>
          <h2>关于 / 授权</h2>
          <p>只读构建信息，由服务端环境变量控制。</p>
        </div>
        <ShieldCheck size={19} />
      </div>

      {about.isLoading ? <LoadingBlock label="正在读取版本与授权信息" /> : null}
      {about.error ? (
        <ErrorNotice
          message={about.error.message}
          onRetry={() => void about.refetch()}
        />
      ) : null}
      {about.data ? (
        <>
          <div className="about-facts" data-testid="about-license">
            <div>
              <span>平台版本</span>
              <strong>v{about.data.version}</strong>
            </div>
            <div>
              <span>构建时间</span>
              <strong>{formatBuildTime(about.data.build_time)}</strong>
            </div>
            <div>
              <span>授权主体</span>
              <strong>{about.data.license.licensee}</strong>
            </div>
          </div>
          <div className={`license-status ${licenseTone(about.data.license.status)}`}>
            <CalendarClock size={18} />
            <div>
              <strong>{about.data.license.message}</strong>
              <span>
                {about.data.license.permanent
                  ? "无需续期"
                  : about.data.license.expires_at
                    ? `到期时间：${formatBuildTime(about.data.license.expires_at)}`
                    : "请联系部署管理员检查授权配置"}
              </span>
            </div>
            <Badge tone={licenseTone(about.data.license.status)}>
              {about.data.license.status}
            </Badge>
          </div>
        </>
      ) : null}
      <Button
        variant="ghost"
        size="sm"
        onClick={() => void about.refetch()}
        disabled={about.isFetching}
      >
        <RefreshCw size={14} className={about.isFetching ? "spin" : undefined} />
        刷新状态
      </Button>
    </Card>
  );
}
