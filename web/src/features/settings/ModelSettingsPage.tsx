"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CheckCircle2,
  Gauge,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  PlugZap,
  Save,
  Server,
  ShieldCheck,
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

export function ModelSettingsPage() {
  const queryClient = useQueryClient();
  const provider = useQuery({
    queryKey: ["models"],
    queryFn: () => api<Provider[]>("/api/models"),
  });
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
      setBaseUrl(item.base_url);
      setModel(item.model);
      setFastModel(item.fast_model);
    }
  }, [provider.data]);

  const save = useMutation({
    mutationFn: () =>
      api<Provider>("/api/models", {
        method: "POST",
        body: JSON.stringify({
          display_name: "DeepSeek",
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
      }>("/api/model-providers/deepseek/test", { method: "POST" }),
    onSuccess: setTestResult,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  if (provider.isLoading) return <LoadingBlock label="正在读取模型配置" />;
  const current = provider.data?.[0];

  return (
    <div className="page settings-page">
      <header className="page-heading">
        <div>
          <span className="eyebrow">MODEL PROVIDER CONTROL PLANE</span>
          <h1>模型与工具设置</h1>
          <p>统一配置 OpenAI 兼容模型、HTTP 工具与安全变量。</p>
        </div>
        <Badge tone="success">DeepSeek 模式</Badge>
      </header>
      <section className="settings-layout">
        <Card className="provider-list">
          <div className="section-head compact">
            <div><h2>模型提供商</h2><p>业务代码只依赖统一 ModelProvider 接口</p></div>
            <PlugZap size={19} />
          </div>
          <button className="provider-row selected">
            <div className="provider-logo"><Bot size={20} /></div>
            <div><strong>DeepSeek</strong><span>{current?.model ?? model}</span></div>
            <Badge tone="success">已配置</Badge>
          </button>
          <div className="provider-row disabled">
            <div className="provider-logo"><ShieldCheck size={20} /></div>
            <div><strong>真实调用强制启用</strong><span>缺少密钥时服务拒绝启动</span></div>
            <Badge tone="success">无降级</Badge>
          </div>
        </Card>
        <form onSubmit={submit}>
          <Card className="provider-config">
            <div className="section-head compact">
              <div><h2>DeepSeek 配置</h2><p>密钥加密保存，查询接口只返回掩码。</p></div>
              <Server size={19} />
            </div>
            {provider.error ? <ErrorNotice message={provider.error.message} /> : null}
            {save.error ? <ErrorNotice message={save.error.message} /> : null}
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
              hint={current?.api_key_masked ? `当前密钥：${current.api_key_masked}。留空表示不修改。` : "必须配置真实 DeepSeek API 密钥。"}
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
                  <span>{testResult.model} · {testResult.latency_ms} ms</span>
                </div>
              </div>
            ) : null}
          </Card>
          <Card className="security-card settings-security">
            <LockKeyhole size={18} />
            <div>
              <strong>密钥安全边界</strong>
              <p>前端不会获得 DEEPSEEK_API_KEY；日志、审计和错误返回会自动掩码。</p>
            </div>
          </Card>
        </form>
      </section>
      <AboutLicenseCard />
    </div>
  );
}
