"use client";

import {
  Activity,
  Boxes,
  ChevronDown,
  CircleHelp,
  LogOut,
  Moon,
  PanelLeftClose,
  Settings,
  Sun,
  UserCheck,
  Workflow,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Badge, Button, cn } from "../../components/ui";
import type { Application } from "../../lib/types";
import { useAuthStore } from "../../store/auth";
import { ApprovalsPage } from "../approvals/ApprovalsPage";
import { LoginPage } from "../auth/LoginPage";
import { WorkflowEditor } from "../editor/WorkflowEditor";
import { KnowledgePage } from "../knowledge/KnowledgePage";
import { PublishPage } from "../publish/PublishPage";
import { RunDebugPage } from "../runs/RunDebugPage";
import { ModelSettingsPage } from "../settings/ModelSettingsPage";
import { VersionsPage } from "../versions/VersionsPage";
import { Workbench } from "../workspace/Workbench";

type View =
  | "workbench"
  | "editor"
  | "runs"
  | "versions"
  | "publish"
  | "knowledge"
  | "models"
  | "approvals";

export function YenzApp() {
  const [authenticated, setAuthenticated] = useState(false);
  const [ready, setReady] = useState(false);
  const [view, setView] = useState<View>("workbench");
  const [application, setApplication] = useState<Application | null>(null);
  const [runId, setRunId] = useState<string | undefined>();
  const [collapsed, setCollapsed] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const user = useAuthStore((state) => state.user);
  const hydrate = useAuthStore((state) => state.hydrate);
  const logout = useAuthStore((state) => state.logout);

  useEffect(() => {
    // Client storage is unavailable during SSR, so authentication hydrates after mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setAuthenticated(hydrate());
    const storedTheme = localStorage.getItem("yenz_theme");
    const nextTheme = storedTheme === "dark" ? "dark" : "light";
    setTheme(nextTheme);
    document.documentElement.dataset.theme = nextTheme;
    setReady(true);
  }, [hydrate]);

  function toggleTheme() {
    const next = theme === "light" ? "dark" : "light";
    setTheme(next);
    localStorage.setItem("yenz_theme", next);
    document.documentElement.dataset.theme = next;
  }

  function openRun(target?: string) {
    setRunId(target);
    setView("runs");
  }

  if (!ready) return <div className="app-boot"><span className="spinner" /> 正在启动 Yenz Studio</div>;
  if (!authenticated) {
    return <LoginPage onSuccess={() => setAuthenticated(true)} />;
  }
  if (view === "editor" && application) {
    return (
      <WorkflowEditor
        application={application}
        onBack={() => setView("workbench")}
        onVersions={() => setView("versions")}
        onPublish={() => setView("publish")}
        onManageKnowledge={() => setView("knowledge")}
        onRunDebug={openRun}
      />
    );
  }

  return (
    <div className={cn("app-shell", collapsed && "sidebar-collapsed")}>
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark"><Workflow size={20} /></div>
          <div><strong>Yenz Studio</strong><span>企业流程治理平台</span></div>
        </div>
        <div className="workspace-switcher">
          <div className="workspace-avatar">YS</div>
          <div><strong>Yenz 演示空间</strong><span>企业工作区</span></div>
          <ChevronDown size={14} />
        </div>
        <nav className="sidebar-nav" aria-label="主导航">
          <NavButton active={view === "workbench"} icon={<Boxes size={17} />} label="工作台" onClick={() => setView("workbench")} />
          <NavButton active={view === "runs"} icon={<Activity size={17} />} label="运行调试" onClick={() => openRun()} />
          <NavButton active={view === "approvals"} icon={<UserCheck size={17} />} label="审批中心" onClick={() => setView("approvals")} />
          <div className="nav-divider"><span>配置</span></div>
          <NavButton active={view === "models"} icon={<Settings size={17} />} label="模型与工具" onClick={() => setView("models")} />
        </nav>
        <div className="sidebar-foot">
          <div className="mode-indicator">
            <span className="status-dot succeeded" />
            <div><strong>DeepSeek 模式</strong><span>真实模型已连接</span></div>
          </div>
          <Button variant="ghost" className="sidebar-help"><CircleHelp size={16} /> 帮助与文档</Button>
          <button className="user-profile" onClick={() => {
            logout();
            setAuthenticated(false);
          }}>
            <div className="user-avatar">{user?.name.slice(0, 1) ?? "Y"}</div>
            <div><strong>{user?.name ?? "Yenz Demo"}</strong><span>{user?.email}</span></div>
            <LogOut size={15} />
          </button>
        </div>
      </aside>
      <main className="shell-content">
        <div className="shell-toolbar">
          <Button variant="ghost" size="sm" onClick={() => setCollapsed((value) => !value)} aria-label="折叠侧栏">
            <PanelLeftClose size={17} />
          </Button>
          <div className="toolbar-right">
            <Badge tone="success">DeepSeek 已连接</Badge>
            <Button variant="ghost" size="sm" onClick={toggleTheme} aria-label="切换主题">
              {theme === "light" ? <Moon size={16} /> : <Sun size={16} />}
            </Button>
          </div>
        </div>
        {view === "workbench" ? (
          <Workbench
            onOpenApp={(app) => {
              setApplication(app);
              setView("editor");
            }}
            onOpenRuns={() => openRun()}
            onOpenApprovals={() => setView("approvals")}
          />
        ) : null}
        {view === "runs" ? <RunDebugPage initialRunId={runId} onBack={() => setView("workbench")} /> : null}
        {view === "approvals" ? <ApprovalsPage onOpenRun={(id) => openRun(id)} /> : null}
        {view === "models" ? <ModelSettingsPage /> : null}
        {view === "versions" && application ? <VersionsPage application={application} onBack={() => setView("editor")} /> : null}
        {view === "publish" && application ? <PublishPage application={application} onBack={() => setView("editor")} /> : null}
        {view === "knowledge" && application ? <KnowledgePage application={application} onBack={() => setView("editor")} /> : null}
      </main>
    </div>
  );
}

function NavButton({
  active,
  icon,
  label,
  onClick,
}: {
  active: boolean;
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
}) {
  return (
    <button className={cn("nav-button", active && "active")} onClick={onClick}>
      {icon}<span>{label}</span>
    </button>
  );
}
