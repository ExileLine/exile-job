import { Alert, App as AntdApp, Button, Form, Input } from "antd";
import { ArrowRight, Bell, Clock, Moon, ShieldCheck, Sun, Terminal } from "lucide-react";
import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { ApiError } from "../api";
import { useAuth } from "../auth-context";
import { BrandLogo } from "../components/BrandLogo";
import { StatusPill } from "../components/StatusPill";
import { useTheme } from "../ThemeProvider";
import "../styles/login.css";

interface LoginFormValues {
  username: string;
  password: string;
}

export default function LoginPage() {
  const { user, login } = useAuth();
  const { resolvedTheme, toggleTheme } = useTheme();
  const { message } = AntdApp.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const [submitting, setSubmitting] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);

  if (user) {
    return <Navigate to="/dashboard" replace />;
  }

  const fromPath = (location.state as { from?: string } | null)?.from || "/dashboard";

  const handleSubmit = async (values: LoginFormValues) => {
    setSubmitting(true);
    setErrorText(null);
    try {
      await login(values.username.trim(), values.password);
      message.success("登录成功");
      navigate(fromPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorText(`${err.message}，请核对账号与密码后重试`);
      } else {
        setErrorText("登录请求未能完成，请检查后端服务状态后重试");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="ej-login-split">
      <a className="skip-link" href="#login-form">
        跳到登录表单
      </a>

      <section className="ej-login-stage" aria-label="平台运行预览">
        <div className="ej-login-stage-top">
          <BrandLogo />
          <span className="ej-login-version ej-mono">Scheduler · v1</span>
        </div>

        <div className="ej-login-stage-main">
          <h1 className="ej-login-hero-title">可靠的定时任务与脚本调度中枢</h1>
          <p className="ej-login-hero-desc">
            统一托管本机 Python / Shell 脚本与 HTTP 回调任务，提供 Cron / 间隔触发、实时 SSE 日志采集、凭据自动脱敏与多渠道失败告警。
          </p>

          <div className="ej-login-preview">
            <div className="ej-login-preview-bar">
              <span className="ej-login-preview-title">metric-update · 指标采集与入库</span>
              <StatusPill tone="processing" label="实时调度中" />
            </div>

            <div className="ej-login-preview-trace ej-mono">
              <span>Cron · */10 * * * *</span>
              <span>→</span>
              <span>command · python -u metric_update.py</span>
            </div>

            <div className="ej-login-timeline">
              <div className="ej-login-step">
                <span className="ej-login-step-icon is-brand" aria-hidden="true">
                  <Clock size={14} />
                </span>
                <div className="ej-login-step-body">
                  <div className="ej-login-step-head">
                    <span>主调度节点精准派发</span>
                    <span className="ej-login-step-meta ej-mono">幂等键去重 · 防并发重叠</span>
                  </div>
                  <div className="ej-login-step-desc">数据库乐观锁推进计划时间，支持错过补偿（Misfire）与串行排队策略。</div>
                </div>
              </div>

              <div className="ej-login-step">
                <span className="ej-login-step-icon is-cyan" aria-hidden="true">
                  <Terminal size={14} />
                </span>
                <div className="ej-login-step-body">
                  <div className="ej-login-step-head">
                    <span>子进程执行与 SSE 日志流</span>
                    <span className="ej-login-step-meta ej-mono">exit_code=0 · 1.24s</span>
                  </div>
                  <div className="ej-login-step-desc">自动注入 PYTHONUNBUFFERED=1 实时采集 stdout/stderr，凭据明文全程自动打码。</div>
                </div>
              </div>

              <div className="ej-login-step">
                <span className="ej-login-step-icon is-success" aria-hidden="true">
                  <Bell size={14} />
                </span>
                <div className="ej-login-step-body">
                  <div className="ej-login-step-head">
                    <span>自动重试与群机器人告警</span>
                    <span className="ej-login-step-meta ej-mono">飞书 / 钉钉 / 企微</span>
                  </div>
                  <div className="ej-login-step-desc">支持连续失败阈值、冷却防风暴与故障恢复通知，告别黑盒脚本失联。</div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="ej-login-stage-foot">
          <div className="ej-login-caps">
            <span className="ej-meta-pill">Cron / Interval / Date</span>
            <span className="ej-meta-pill">Subprocess 实时日志</span>
            <span className="ej-meta-pill">Fernet 凭据加密</span>
            <span className="ej-meta-pill">Webhook 告警联动</span>
          </div>
          <div className="ej-login-stage-note">
            <ShieldCheck size={14} aria-hidden="true" />
            <span>单 Worker 零额外中间件开箱即用，原生预留多节点分布式锁扩展能力</span>
          </div>
        </div>
      </section>

      <section className="ej-login-auth">
        <div className="ej-login-auth-top">
          <span className="ej-login-mobile-brand">
            <BrandLogo size={24} />
          </span>
          <button
            type="button"
            className="ej-login-theme-btn"
            aria-label="切换浅色或深色主题"
            onClick={toggleTheme}
          >
            {resolvedTheme === "dark" ? <Sun size={14} aria-hidden="true" /> : <Moon size={14} aria-hidden="true" />}
            <span>{resolvedTheme === "dark" ? "浅色模式" : "深色模式"}</span>
          </button>
        </div>

        <main id="login-form" className="ej-login-form-wrap">
          <div className="ej-login-form-head">
            <h2 className="ej-login-form-title">欢迎回来</h2>
            <p className="ej-login-form-sub">登录 exile-job 控制台以管理定时任务与执行日志</p>
          </div>

          {errorText ? <Alert type="error" showIcon message={errorText} /> : null}

          <Form<LoginFormValues> layout="vertical" onFinish={(vals) => void handleSubmit(vals)} requiredMark={false}>
            <Form.Item
              label="用户名"
              name="username"
              rules={[{ required: true, message: "请输入用户名" }]}
            >
              <Input size="large" autoComplete="username" placeholder="请输入账号用户名" maxLength={128} />
            </Form.Item>
            <Form.Item
              label="密码"
              name="password"
              rules={[{ required: true, message: "请输入密码" }]}
            >
              <Input.Password size="large" autoComplete="current-password" placeholder="请输入登录密码" maxLength={128} />
            </Form.Item>
            <Form.Item>
              <Button type="primary" htmlType="submit" loading={submitting} className="ej-login-submit-btn">
                <span>登录控制台</span>
                <ArrowRight size={15} aria-hidden="true" />
              </Button>
            </Form.Item>
          </Form>
        </main>
      </section>
    </div>
  );
}
