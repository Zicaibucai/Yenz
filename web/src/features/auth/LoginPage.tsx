"use client";

import { useMutation } from "@tanstack/react-query";
import { ArrowRight, Boxes, CheckCircle2, LockKeyhole, Workflow } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button, ErrorNotice, Field, Input } from "../../components/ui";
import { backend } from "../../lib/api";
import { useAuthStore } from "../../store/auth";

export function LoginPage({ onSuccess }: { onSuccess: () => void }) {
  const [email, setEmail] = useState("demo@yenz.ai");
  const [password, setPassword] = useState("Yenz123!");
  const setSession = useAuthStore((state) => state.setSession);
  const setProfile = useAuthStore((state) => state.setProfile);
  const login = useMutation({
    mutationFn: () => backend.login(email, password),
    onSuccess: async (result) => {
      setSession(result.access_token, result.workspace_id, result.user);
      const profile = await backend.me();
      setProfile(profile.role);
      onSuccess();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    login.mutate();
  }

  return (
    <main className="login-page">
      <section className="login-brand">
        <div className="brand-mark large">
          <Workflow size={28} />
        </div>
        <div className="login-copy">
          <span className="eyebrow">VERSION CONTROL FOR ENTERPRISE PROCESSES</span>
          <h1>程序员改代码有 Git<br />企业改流程也应该有</h1>
          <p>
            Yenz Studio 用 AI 从制度文档起草流程，并用分支、影响分析、模拟、审批和
            多环境发布治理每一次流程变更。
          </p>
        </div>
        <div className="login-features">
          <div><Boxes size={18} /><span>流程版本 DAG 与分支合并</span></div>
          <div><CheckCircle2 size={18} /><span>确定性影响分析与干跑</span></div>
          <div><LockKeyhole size={18} /><span>审批门禁与多环境发布</span></div>
        </div>
        <div className="login-grid-motif" aria-hidden="true" />
      </section>
      <section className="login-panel">
        <form className="login-card" onSubmit={submit}>
          <div className="login-logo">
            <div className="brand-mark"><Workflow size={20} /></div>
            <div>
              <strong>Yenz Studio</strong>
              <span>企业流程版本治理</span>
            </div>
          </div>
          <div>
            <h2>欢迎回来</h2>
            <p>登录工作区，继续治理企业流程版本。</p>
          </div>
          {login.error ? <ErrorNotice message={login.error.message} /> : null}
          <Field label="邮箱">
            <Input
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              type="email"
              autoComplete="username"
              required
              data-testid="login-email"
            />
          </Field>
          <Field label="密码">
            <Input
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              type="password"
              autoComplete="current-password"
              required
              data-testid="login-password"
            />
          </Field>
          <Button
            type="submit"
            disabled={login.isPending}
            className="login-submit"
            data-testid="login-submit"
          >
            {login.isPending ? "正在登录…" : "登录工作区"}
            <ArrowRight size={16} />
          </Button>
          <div className="demo-credentials">
            <strong>Demo 账号</strong>
            <span>demo@yenz.ai</span>
            <span>Yenz123!</span>
          </div>
          <p className="security-note">
            <LockKeyhole size={14} /> 模型密钥只在后端加密保存，不会发送到浏览器。
          </p>
        </form>
      </section>
    </main>
  );
}
