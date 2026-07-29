"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  Cloud,
  Cpu,
  Gauge,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  PlugZap,
  Save,
  Server,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import {
  Badge,
  Button,
  Card,
  ErrorNotice,
  Field,
  Input,
  LoadingBlock,
} from "../../components/ui";
import { api } from "../../lib/api";
import { AboutLicenseCard } from "./AboutLicenseCard";

type Provider = {
  id: string;
  provider: string;
  display_name: string;
  base_url: string;
  model: string;
  fast_model: string;
  api_key_masked: string;
  mode: string;
  last_test_success: boolean | null;
  last_latency_ms: number | null;
};

type ProviderTemplate = {
  provider: string;
  display_name: string;
  base_url: string;
  model: string;
  fast_model: string;
};

const PROVIDER_ICONS: Record<string, typeof Bot> = {
  deepseek: Bot,
  openai: Sparkles,
  qwen: Cloud,
  ollama: Cpu,
  custom: Server,
};

export function ModelSettingsPage() {
  const queryClient = useQueryClient();
  const provider = useQuery({
    queryKey: ["models"],
    queryFn: () => api<Provider[]>("/api/models"),
  });
  const templates = useQuery({
    queryKey: ["provider-templates"],
    queryFn: () => api<ProviderTemplate[]>("/api/model-providers/templates"),
  });
  const [kind, setKind] = useState("deepseek");
  const [displayName, setDisplayName] = useState("DeepSeek");
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com");
  const [model, setModel] = useState("deepseek-v4-pro");
  const [fastModel, setFastModel] = useState("deepseek-v4-flash");
  const [apiKey, setApiKey] = useState("");
  const [testResult, setTestResult] = useState<{
    success: boolean;
    provider: string;
    model: string;
    latency_ms: number;
    message: string;
  } | null>(null);

  useEffect(() => {
    const item = provider.data?.[0];
    if (item) {
      // The query is authoritative; hydrate editable fields after it resolves.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setKind(item.provider);
      setDisplayName(item.display_name);
      setBaseUrl(item.base_url);
      setModel(item.model);
      setFastModel(item.fast_model);
    }
  }, [provider.data]);

  function applyTemplate(template: ProviderTemplate) {
    setKind(template.provider);
    setDisplayName(template.display_name);
    setBaseUrl(template.base_url);
    setModel(template.model);
    setFastModel(template.fast_model);
    setTestResult(null);
  }

  const save = useMutation({
    mutationFn: () =>
      api<Provider>("/api/models", {
        method: "POST",
        body: JSON.stringify({
          provider: kind,
          display_name: displayName,
          base_url: baseUrl,
          model,
          fast_model: fastModel,
          api_key: apiKey || undefined,
        }),
      }),
    onSuccess: async () => {
      setApiKey("");
      await queryClient.invalidateQueries({ queryKey: ["models"] });
    },
  });
  const test = useMutation({
    mutationFn: () =>
      api<{
        success: boolean;
        provider: string;
        model: string;
        latency_ms: number;
        message: string;
      }>("/api/model-providers/test", { method: "POST" }),
    onSuccess: setTestResult,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  if (provider.isLoading) return <LoadingBlock label="正在读取模型配置" />;
  const current = provider.data?.[0];
  const CurrentIcon = PROVIDER_ICONS[kind] ?? Server;

  return (
    <div className="page settings-page">
      <header className="page-heading">
        <div>
          <span className="eyebrow">MODEL PROVIDER CONTROL PLANE</span>
          <h1>模型与工具设置</h1>
          <p>统一配置 OpenAI 兼容模型端点（DeepSeek / OpenAI / Qwen / Ollama）、HTTP 工具与安全变量。</p>
        </div>
        <Badge tone="success">{current?.display_name ?? "多模型"} 模式</Badge>
      </header>
      <section className="settings-layout">
        <Card className="provider-list">
          <div className="section-head compact">
            <div><h2>模型提供商</h2><p>选择模板快速填入端点，业务代码只依赖统一 ModelProvider 接口</p></div>
            <PlugZap size={19} />
          </div>
          {(templates.data ?? []).map((template) => {
            const Icon = PROVIDER_ICONS[template.provider] ?? Server;
            const active = kind === template.provider;
            return (
              <button
                key={template.provider}
                type="button"
                className={`provider-row ${active ? "selected" : ""}`}
                onClick={() => applyTemplate(template)}
              >
                <div className="provider-logo"><Icon size={20} /></div>
                <div>
                  <strong>{template.display_name}</strong>
                  <span>{template.model}</span>
                </div>
                {active ? <Badge tone="success">已选择</Badge> : null}
              </button>
            );
          })}
          <div className="provider-row disabled">
            <div className="provider-logo"><ShieldCheck size={20} /></div>
            <div><strong>真实调用强制启用</strong><span>缺少密钥时服务拒绝启动</span></div>
            <Badge tone="success">无降级</Badge>
          </div>
        </Card>
        <form onSubmit={submit}>
          <Card className="provider-config">
            <div className="section-head compact">
              <div><h2>{displayName || "Provider"} 配置</h2><p>密钥加密保存，查询接口只返回掩码。</p></div>
              <CurrentIcon size={19} />
            </div>
            {provider.error ? <ErrorNotice message={provider.error.message} /> : null}
            {save.error ? <ErrorNotice message={save.error.message} /> : null}
            <Field label="显示名称">
              <Input value={displayName} onChange={(event) => setDisplayName(event.target.value)} />
            </Field>
            <Field label="BASE URL">
              <Input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} />
            </Field>
            <div className="field-row">
              <Field label="复杂任务模型">
                <Input value={model} onChange={(event) => setModel(event.target.value)} />
              </Field>
              <Field label="快速任务模型">
                <Input value={fastModel} onChange={(event) => setFastModel(event.target.value)} />
              </Field>
            </div>
            <Field
              label="API 密钥"
              hint={
                kind === "ollama"
                  ? "Ollama 本地端点通常无需密钥，可留空。"
                  : current?.api_key_masked
                    ? `当前密钥：${current.api_key_masked}。留空表示不修改。`
                    : "必须配置真实 API 密钥。"
              }
            >
              <div className="secret-input">
                <KeyRound size={16} />
                <Input
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  placeholder="输入新密钥（不会回显）"
                  autoComplete="new-password"
                />
              </div>
            </Field>
            <div className="provider-actions">
              <Button
                variant="secondary"
                onClick={() => test.mutate()}
                disabled={test.isPending}
                data-testid="test-model"
              >
                {test.isPending ? <LoaderCircle className="spin" size={15} /> : <Gauge size={15} />}
                测试连接
              </Button>
              <Button type="submit" disabled={save.isPending}>
                <Save size={15} /> {save.isPending ? "正在保存…" : "保存配置"}
              </Button>
            </div>
            {testResult ? (
              <div className={`connection-result ${testResult.success ? "success" : "failed"}`}>
                {testResult.success ? <CheckCircle2 size={18} /> : <XCircle size={18} />}
                <div>
                  <strong>{testResult.message}</strong>
                  <span>{testResult.provider} · {testResult.model} · {testResult.latency_ms} ms</span>
                </div>
              </div>
            ) : null}
          </Card>
          <Card className="security-card settings-security">
            <LockKeyhole size={18} />
            <div>
              <strong>密钥安全边界</strong>
              <p>前端不会获得 LLM_API_KEY；日志、审计和错误返回会自动掩码。环境可按 CUSTOM 模式绑定独立 Provider。</p>
            </div>
          </Card>
        </form>
      </section>
      <AboutLicenseCard />
    </div>
  );
}
