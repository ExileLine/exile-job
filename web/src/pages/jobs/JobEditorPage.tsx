import { Alert, App as AntdApp, Button, Form, Input, InputNumber, Segmented, Select, Skeleton, Switch, Tag } from "antd";
import { ArrowLeft, CalendarClock, Cpu, Globe, Play, Save, Sparkles, Terminal } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ApiError, credentialsApi, jobsApi } from "../../api";
import { createClientId } from "../../browser-compat";
import {
  KeyValueEditor,
  keyValueEntriesToRecord,
  recordToKeyValueEntries,
  type KeyValueEntry,
} from "../../components/KeyValueEditor";
import { PageHeader } from "../../components/ResourcePage";
import { EnabledStatus } from "../../components/TimeText";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import { useProjects } from "../../projects-context";
import type { ConcurrencyPolicy, ExecutorType, JobItem, MisfirePolicy, RetryBackoff, TriggerType } from "../../types";
import "../../styles/job-editor.css";

interface JobFormValues {
  project_id: number;
  job_key: string;
  name: string;
  description?: string;
  tags?: string[];
  enabled: boolean;
  trigger_type: TriggerType;
  timezone: string;
  cron_expression?: string;
  interval_days?: number;
  interval_hours?: number;
  interval_minutes?: number;
  interval_seconds?: number;
  date_run_at?: string;
  executor_type: ExecutorType;
  http_url?: string;
  http_method?: string;
  http_headers_entries?: KeyValueEntry[];
  http_body_json?: string;
  http_response_contains?: string;
  builtin_handler_name?: string;
  builtin_kwargs_json?: string;
  cmd_command?: string;
  cmd_cwd?: string;
  cmd_env_entries?: KeyValueEntry[];
  cmd_expected_exit_codes?: string;
  concurrency_policy: ConcurrencyPolicy;
  misfire_policy: MisfirePolicy;
  timeout_seconds: number;
  max_retries: number;
  retry_interval_seconds: number;
  retry_backoff: RetryBackoff;
}

const CRON_PRESETS: { label: string; expr: string }[] = [
  { label: "每分钟", expr: "* * * * *" },
  { label: "每 5 分钟", expr: "*/5 * * * *" },
  { label: "每 10 分钟", expr: "*/10 * * * *" },
  { label: "每小时整点", expr: "0 * * * *" },
  { label: "每天 08:30", expr: "30 8 * * *" },
  { label: "工作日 09:00", expr: "0 9 * * 1-5" },
];

const EXECUTOR_CARDS: { value: ExecutorType; title: string; desc: string; icon: typeof Terminal }[] = [
  {
    value: "command",
    title: "命令 / 脚本",
    desc: "执行本机 Python / Shell 脚本，实时采集日志与退出码",
    icon: Terminal,
  },
  {
    value: "http",
    title: "HTTP / Webhook",
    desc: "调用内部或外部 HTTP 接口，支持状态与关键字断言",
    icon: Globe,
  },
  {
    value: "builtin",
    title: "内置函数",
    desc: "调用平台预置的白名单诊断与维护异步任务",
    icon: Cpu,
  },
];

function safeJsonParse(raw: string | undefined, label: string): Record<string, unknown> {
  if (!raw || !raw.trim()) {
    return {};
  }
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error(`${label}必须为 JSON 对象`);
    }
    return parsed as Record<string, unknown>;
  } catch (err) {
    throw new Error(err instanceof Error ? `${label} JSON 格式无效：${err.message}` : `${label} JSON 格式无效`);
  }
}

export default function JobEditorPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const [searchParams] = useSearchParams();
  const isEdit = Boolean(jobId);
  const numericJobId = jobId ? Number(jobId) : undefined;
  const navigate = useNavigate();
  const { message } = AntdApp.useApp();
  const { projects, projectMap } = useProjects();
  const [form] = Form.useForm<JobFormValues>();

  const [version, setVersion] = useState<number>(1);
  const [saving, setSaving] = useState(false);
  const [savingAndRunning, setSavingAndRunning] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewTimes, setPreviewTimes] = useState<string[]>([]);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [conflictInfo, setConflictInfo] = useState<{ currentVersion: number; submittedVersion: number } | null>(null);

  const selectedProjectId = Form.useWatch("project_id", form);
  const triggerType = Form.useWatch("trigger_type", form) ?? "cron";
  const cronWatch = Form.useWatch("cron_expression", form) ?? "";
  const executorType = Form.useWatch("executor_type", form) ?? "command";
  const enabledWatch = Form.useWatch("enabled", form) ?? true;
  const nameWatch = Form.useWatch("name", form) ?? "";
  const cmdWatch = Form.useWatch("cmd_command", form) ?? "";
  const httpMethodWatch = Form.useWatch("http_method", form) ?? "POST";
  const httpUrlWatch = Form.useWatch("http_url", form) ?? "";
  const builtinWatch = Form.useWatch("builtin_handler_name", form) ?? "echo_task";

  const detailQuery = useResourceQuery(
    (signal) => (numericJobId ? jobsApi.detail(numericJobId, signal) : Promise.resolve(null as JobItem | null)),
    [numericJobId],
    { enabled: isEdit && Boolean(numericJobId) },
  );

  // 仅当选择 builtin 执行器时按需拉取内置函数清单。
  const handlersQuery = useResourceQuery((signal) => jobsApi.builtinHandlers(signal), [], {
    enabled: executorType === "builtin",
  });

  // 仅当已选择项目且处于 command/http 执行器时加载该项目凭据，用于“插入凭据”快捷菜单。
  const credentialsQuery = useResourceQuery(
    (signal) => credentialsApi.list({ page: 1, size: 100, project_id: selectedProjectId }, signal),
    [selectedProjectId],
    { enabled: Boolean(selectedProjectId) && executorType !== "builtin" },
  );

  // 新建模式自动选中 URL 指定项目或第一个可见项目，减少遗漏报错。
  useEffect(() => {
    if (isEdit || projects.length === 0) {
      return;
    }
    const current = form.getFieldValue("project_id");
    if (current) {
      return;
    }
    const queryPid = Number(searchParams.get("project_id"));
    const matched = projects.find((item) => item.id === queryPid);
    form.setFieldValue("project_id", matched ? matched.id : projects[0].id);
  }, [isEdit, projects, form, searchParams]);

  useEffect(() => {
    const job = detailQuery.data;
    if (!job) {
      return;
    }
    setVersion(job.version);
    const tCfg = job.trigger_config || {};
    const eCfg = job.executor_config || {};
    form.setFieldsValue({
      project_id: job.project_id,
      job_key: job.job_key,
      name: job.name,
      description: job.description ?? "",
      tags: job.tags ?? [],
      enabled: job.enabled,
      trigger_type: job.trigger_type,
      timezone: job.timezone || "Asia/Shanghai",
      cron_expression: typeof tCfg.expression === "string" ? tCfg.expression : "*/5 * * * *",
      interval_days: typeof tCfg.days === "number" ? tCfg.days : undefined,
      interval_hours: typeof tCfg.hours === "number" ? tCfg.hours : undefined,
      interval_minutes: typeof tCfg.minutes === "number" ? tCfg.minutes : undefined,
      interval_seconds: typeof tCfg.seconds === "number" ? tCfg.seconds : 60,
      date_run_at: typeof tCfg.run_at === "string" ? tCfg.run_at : "",
      executor_type: job.executor_type,
      http_url: typeof eCfg.url === "string" ? eCfg.url : "",
      http_method: typeof eCfg.method === "string" ? eCfg.method : "POST",
      http_headers_entries: recordToKeyValueEntries(eCfg.headers),
      http_body_json: eCfg.body ? JSON.stringify(eCfg.body, null, 2) : "",
      http_response_contains: typeof eCfg.response_contains === "string" ? eCfg.response_contains : "",
      builtin_handler_name: typeof eCfg.handler_name === "string" ? eCfg.handler_name : "echo_task",
      builtin_kwargs_json: eCfg.kwargs ? JSON.stringify(eCfg.kwargs, null, 2) : "",
      cmd_command: typeof eCfg.command === "string" ? eCfg.command : "",
      cmd_cwd: typeof eCfg.cwd === "string" ? eCfg.cwd : "",
      cmd_env_entries: recordToKeyValueEntries(eCfg.env),
      cmd_expected_exit_codes: Array.isArray(eCfg.expected_exit_codes) ? eCfg.expected_exit_codes.join(",") : "0",
      concurrency_policy: job.concurrency_policy,
      misfire_policy: job.misfire_policy,
      timeout_seconds: job.timeout_seconds,
      max_retries: job.max_retries,
      retry_interval_seconds: job.retry_interval_seconds,
      retry_backoff: job.retry_backoff,
    });
  }, [detailQuery.data, form]);

  const buildTriggerConfig = (values: JobFormValues): Record<string, unknown> => {
    if (values.trigger_type === "cron") {
      return { expression: (values.cron_expression || "").trim() };
    }
    if (values.trigger_type === "interval") {
      const cfg: Record<string, unknown> = {};
      if (values.interval_days) cfg.days = values.interval_days;
      if (values.interval_hours) cfg.hours = values.interval_hours;
      if (values.interval_minutes) cfg.minutes = values.interval_minutes;
      if (values.interval_seconds) cfg.seconds = values.interval_seconds;
      return cfg;
    }
    if (values.trigger_type === "date") {
      return { run_at: (values.date_run_at || "").trim() };
    }
    return {};
  };

  const buildExecutorConfig = (values: JobFormValues): Record<string, unknown> => {
    if (values.executor_type === "command") {
      const env = keyValueEntriesToRecord(values.cmd_env_entries);
      const rawCodes = (values.cmd_expected_exit_codes || "0")
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean)
        .map((item) => Number(item));
      if (rawCodes.length === 0 || rawCodes.some((code) => !Number.isInteger(code))) {
        throw new Error("期望退出码必须为逗号分隔的整数列表，例如 0");
      }
      return {
        command: (values.cmd_command || "").trim(),
        ...(values.cmd_cwd?.trim() ? { cwd: values.cmd_cwd.trim() } : {}),
        ...(Object.keys(env).length > 0 ? { env } : {}),
        expected_exit_codes: rawCodes,
      };
    }
    if (values.executor_type === "http") {
      const headers = keyValueEntriesToRecord(values.http_headers_entries);
      const body = values.http_body_json?.trim() ? safeJsonParse(values.http_body_json, "HTTP Body") : undefined;
      return {
        url: (values.http_url || "").trim(),
        method: values.http_method || "POST",
        headers,
        ...(body !== undefined ? { body, body_type: "json" } : {}),
        ...(values.http_response_contains?.trim() ? { response_contains: values.http_response_contains.trim() } : {}),
      };
    }
    const kwargs = safeJsonParse(values.builtin_kwargs_json, "函数参数 kwargs");
    return {
      handler_name: values.builtin_handler_name || "echo_task",
      kwargs,
    };
  };

  const handlePreview = async (overrideExpr?: string) => {
    const values = form.getFieldsValue();
    const effectiveValues: JobFormValues =
      overrideExpr !== undefined ? { ...values, trigger_type: "cron", cron_expression: overrideExpr } : values;
    setPreviewLoading(true);
    setPreviewError(null);
    try {
      const res = await jobsApi.previewSchedule({
        trigger_type: effectiveValues.trigger_type,
        trigger_config: buildTriggerConfig(effectiveValues),
        timezone: effectiveValues.timezone || "Asia/Shanghai",
        count: 5,
      });
      setPreviewTimes(res.fire_times);
    } catch (err) {
      setPreviewTimes([]);
      setPreviewError(err instanceof ApiError ? err.message : "预览失败，请检查触发器参数");
    } finally {
      setPreviewLoading(false);
    }
  };

  const saveJob = async (values: JobFormValues, triggerAfterSave: boolean) => {
    let executorConfig: Record<string, unknown>;
    try {
      executorConfig = buildExecutorConfig(values);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "执行器参数格式有误");
      return;
    }

    const triggerConfig = buildTriggerConfig(values);
    if (triggerAfterSave) {
      setSavingAndRunning(true);
    } else {
      setSaving(true);
    }
    setConflictInfo(null);
    try {
      const reqId = createClientId();
      let savedJob: JobItem;
      if (isEdit && numericJobId) {
        savedJob = await jobsApi.update(
          numericJobId,
          {
            version,
            name: values.name,
            description: values.description || null,
            tags: values.tags ?? [],
            enabled: values.enabled,
            trigger_type: values.trigger_type,
            trigger_config: triggerConfig,
            timezone: values.timezone,
            executor_type: values.executor_type,
            executor_config: executorConfig,
            concurrency_policy: values.concurrency_policy,
            misfire_policy: values.misfire_policy,
            timeout_seconds: values.timeout_seconds,
            max_retries: values.max_retries,
            retry_interval_seconds: values.retry_interval_seconds,
            retry_backoff: values.retry_backoff,
          },
          reqId,
        );
        setVersion(savedJob.version);
        message.success(`任务已保存（当前版本 v${savedJob.version}）`);
      } else {
        savedJob = await jobsApi.create(
          {
            project_id: values.project_id,
            job_key: values.job_key,
            name: values.name,
            description: values.description || null,
            tags: values.tags ?? [],
            enabled: values.enabled,
            trigger_type: values.trigger_type,
            trigger_config: triggerConfig,
            timezone: values.timezone,
            executor_type: values.executor_type,
            executor_config: executorConfig,
            concurrency_policy: values.concurrency_policy,
            misfire_policy: values.misfire_policy,
            timeout_seconds: values.timeout_seconds,
            max_retries: values.max_retries,
            retry_interval_seconds: values.retry_interval_seconds,
            retry_backoff: values.retry_backoff,
          },
          reqId,
        );
        message.success("定时任务已创建");
      }

      if (triggerAfterSave) {
        const run = await jobsApi.trigger(savedJob.id, {}, createClientId());
        message.success(`已触发试跑，Run ID: ${run.run_id}`);
        navigate(`/runs/${run.run_id}`, { state: { backTo: `/jobs/${savedJob.id}/edit`, backLabel: "返回任务配置" } });
      } else if (!isEdit) {
        navigate(`/jobs/${savedJob.id}/edit`, { replace: true });
      }
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || err.code === 10008)) {
        const conflictData = err.data as { current_version?: number } | undefined;
        setConflictInfo({
          currentVersion: conflictData?.current_version ?? version + 1,
          submittedVersion: version,
        });
      } else {
        message.error(err instanceof ApiError ? err.message : "保存任务失败，请检查参数后重试");
      }
    } finally {
      setSaving(false);
      setSavingAndRunning(false);
    }
  };

  const handleSaveAndRun = async () => {
    try {
      const values = await form.validateFields();
      await saveJob(values, true);
    } catch {
      // 校验失败时 AntD Form 已高亮提示。
    }
  };

  const handleRefreshVersionKeepDraft = async () => {
    if (!numericJobId) {
      return;
    }
    try {
      const latest = await jobsApi.detail(numericJobId);
      setVersion(latest.version);
      setConflictInfo(null);
      message.info(`已同步最新版本号 v${latest.version}，当前表单输入已保留，核对后可再次保存`);
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "拉取最新版本失败");
    }
  };

  const handleGenerateKey = () => {
    const shortId = createClientId().replace(/-/g, "").slice(0, 8);
    form.setFieldValue("job_key", `job-${shortId}`);
  };

  if (isEdit && detailQuery.initialLoading) {
    return (
      <div className="resource-skeleton" role="status" aria-label="正在加载任务配置">
        <Skeleton active paragraph={{ rows: 8 }} />
      </div>
    );
  }

  const projectName = selectedProjectId ? projectMap.get(selectedProjectId)?.name : undefined;
  const targetPreview =
    executorType === "command"
      ? cmdWatch || "尚未填写执行命令"
      : executorType === "http"
        ? `${httpMethodWatch} ${httpUrlWatch || "尚未填写目标 URL"}`
        : `builtin://${builtinWatch}`;

  return (
    <div className="job-editor-page">
      <div className="job-editor-back-row">
        <button type="button" className="job-editor-back-btn" onClick={() => navigate("/jobs")}>
          <ArrowLeft size={14} aria-hidden="true" />
          <span>返回任务目录</span>
        </button>
      </div>

      <PageHeader
        title={isEdit ? `编辑任务：${detailQuery.data?.name ?? `#${jobId}`}` : "新建定时任务"}
        subtitle="配置触发计划、脚本命令或 HTTP 回调；凭据完全可选，按需使用 {{secret.key}} 引用"
        meta={isEdit ? <Tag className="ej-mono">v{version}</Tag> : null}
      />

      {conflictInfo ? (
        <Alert
          type="warning"
          showIcon
          message={`发生版本冲突（提交版本 v${conflictInfo.submittedVersion}，服务端最新版本 v${conflictInfo.currentVersion}）`}
          description="你的当前编辑内容已完整保留。可同步最新版本号后核对再提交，或重新加载服务端配置。"
          action={
            <div className="ej-table-actions">
              <Button size="small" type="primary" onClick={() => void handleRefreshVersionKeepDraft()}>
                同步版本号并保留输入
              </Button>
              <Button
                size="small"
                onClick={() => {
                  setConflictInfo(null);
                  detailQuery.reload();
                }}
              >
                放弃修改并重载
              </Button>
            </div>
          }
        />
      ) : null}

      <Form<JobFormValues>
        form={form}
        layout="vertical"
        initialValues={{
          enabled: true,
          trigger_type: "cron",
          timezone: "Asia/Shanghai",
          cron_expression: "*/5 * * * *",
          interval_minutes: 10,
          executor_type: "command",
          http_method: "POST",
          builtin_handler_name: "echo_task",
          cmd_expected_exit_codes: "0",
          cmd_env_entries: [],
          http_headers_entries: [],
          concurrency_policy: "forbid",
          misfire_policy: "fire_once",
          timeout_seconds: 60,
          max_retries: 0,
          retry_interval_seconds: 30,
          retry_backoff: "fixed",
        }}
        onFinish={(vals) => void saveJob(vals, false)}
        onFinishFailed={({ errorFields }) => {
          if (errorFields.length > 0) {
            form.scrollToField(errorFields[0].name);
          }
        }}
      >
        <div className="job-editor-layout">
          <div className="job-editor-main">
            <section className="job-editor-section">
              <div className="job-editor-section-head">
                <h2 className="job-editor-section-title">1. 基础信息</h2>
                <span className="job-editor-section-sub">定义任务归属项目与可读标识</span>
              </div>
              <div className="job-editor-grid-2">
                <Form.Item label="所属项目" name="project_id" rules={[{ required: true, message: "请选择所属项目" }]}>
                  <Select
                    disabled={isEdit}
                    placeholder="请选择所属项目"
                    options={projects.map((p) => ({
                      label: `${p.name} (${p.code})`,
                      value: p.id,
                    }))}
                  />
                </Form.Item>
                <Form.Item
                  label="任务唯一标识 (job_key)"
                  required
                  extra="同项目内唯一，创建后不可修改"
                >
                  <div className="job-editor-key-row">
                    <Form.Item
                      name="job_key"
                      noStyle
                      rules={[
                        { required: true, message: "请输入任务标识" },
                        { pattern: /^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/, message: "仅支持字母、数字、点、下划线与短横线" },
                      ]}
                    >
                      <Input className="ej-mono" disabled={isEdit} maxLength={64} placeholder="例如 metric-update" />
                    </Form.Item>
                    {!isEdit ? (
                      <Button icon={<Sparkles size={13} />} onClick={handleGenerateKey}>
                        生成
                      </Button>
                    ) : null}
                  </div>
                </Form.Item>
              </div>
              <Form.Item label="任务名称" name="name" rules={[{ required: true, message: "请输入任务名称" }]}>
                <Input maxLength={128} placeholder="例如 每 10 分钟采集主机指标并入库" />
              </Form.Item>
              <Form.Item label="用途说明（可选）" name="description">
                <Input.TextArea rows={2} maxLength={500} placeholder="简述脚本用途、上下游依赖或告警联系人" />
              </Form.Item>
              <div className="job-editor-grid-2">
                <Form.Item label="任务标签（可选）" name="tags">
                  <Select mode="tags" placeholder="输入标签后回车，例如 ops / daily" />
                </Form.Item>
                <Form.Item label="自动调度开关" name="enabled" valuePropName="checked">
                  <Switch checkedChildren="已启用" unCheckedChildren="已停用" />
                </Form.Item>
              </div>
            </section>

            <section className="job-editor-section">
              <div className="job-editor-section-head">
                <h2 className="job-editor-section-title">2. 触发策略与时间预览</h2>
                <span className="job-editor-section-sub">支持快捷预设并实时校验未来触发时间点</span>
              </div>

              <div className="job-editor-config-box">
                <div className="job-editor-grid-2">
                  <Form.Item label="触发方式" name="trigger_type" rules={[{ required: true }]}>
                    <Segmented
                      options={[
                        { label: "Cron 表达式", value: "cron" },
                        { label: "固定间隔", value: "interval" },
                        { label: "单次定时", value: "date" },
                        { label: "仅手动", value: "manual" },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item label="调度时区" name="timezone" rules={[{ required: true, message: "请选择时区" }]}>
                    <Select
                      options={[
                        { label: "Asia/Shanghai (UTC+8)", value: "Asia/Shanghai" },
                        { label: "UTC", value: "UTC" },
                        { label: "Asia/Tokyo (UTC+9)", value: "Asia/Tokyo" },
                        { label: "America/New_York", value: "America/New_York" },
                      ]}
                    />
                  </Form.Item>
                </div>

                {triggerType === "cron" ? (
                  <>
                    <div className="job-editor-preset-row" role="group" aria-label="常用 Cron 预设">
                      {CRON_PRESETS.map((preset) => (
                        <button
                          key={preset.expr}
                          type="button"
                          className={
                            cronWatch.trim() === preset.expr
                              ? "job-editor-preset-chip is-active"
                              : "job-editor-preset-chip"
                          }
                          onClick={() => {
                            form.setFieldValue("cron_expression", preset.expr);
                            void handlePreview(preset.expr);
                          }}
                        >
                          {preset.label}（<span className="ej-mono">{preset.expr}</span>）
                        </button>
                      ))}
                    </div>
                    <Form.Item
                      label="Cron 表达式（支持 5 位分时日月周 / 6 位秒分时日月周）"
                      name="cron_expression"
                      rules={[{ required: true, message: "请输入 5 位或 6 位 Cron 表达式" }]}
                    >
                      <Input className="ej-mono" placeholder="*/5 * * * *" />
                    </Form.Item>
                  </>
                ) : null}

                {triggerType === "interval" ? (
                  <div className="job-editor-interval-grid">
                    <Form.Item label="天" name="interval_days">
                      <InputNumber min={0} max={365} className="job-editor-full-width" />
                    </Form.Item>
                    <Form.Item label="时" name="interval_hours">
                      <InputNumber min={0} max={23} className="job-editor-full-width" />
                    </Form.Item>
                    <Form.Item label="分" name="interval_minutes">
                      <InputNumber min={0} max={59} className="job-editor-full-width" />
                    </Form.Item>
                    <Form.Item label="秒" name="interval_seconds">
                      <InputNumber min={0} max={86400} className="job-editor-full-width" />
                    </Form.Item>
                  </div>
                ) : null}

                {triggerType === "date" ? (
                  <Form.Item
                    label="执行时间 (YYYY-MM-DD HH:MM:SS)"
                    name="date_run_at"
                    rules={[{ required: true, message: "请输入执行时间" }]}
                  >
                    <Input className="ej-mono" placeholder="2026-12-31 23:59:00" />
                  </Form.Item>
                ) : null}

                {triggerType !== "manual" ? (
                  <div className="job-editor-preview-box">
                    <div className="job-editor-kv">
                      <span>未来 5 次计划执行时间预览</span>
                      <Button size="small" icon={<CalendarClock size={14} />} loading={previewLoading} onClick={() => void handlePreview()}>
                        预览时间
                      </Button>
                    </div>
                    {previewError ? <Alert type="error" showIcon message={previewError} /> : null}
                    {previewTimes.length > 0 ? (
                      <ol className="job-editor-preview-list">
                        {previewTimes.map((t) => (
                          <li key={t}>{t}</li>
                        ))}
                      </ol>
                    ) : (
                      <span className="ej-cell-muted">点击上方快捷预设或“预览时间”，即时校验表达式与触发点</span>
                    )}
                  </div>
                ) : null}
              </div>
            </section>

            <section className="job-editor-section">
              <div className="job-editor-section-head">
                <h2 className="job-editor-section-title">3. 执行器与参数</h2>
                <span className="job-editor-section-sub">支持本机脚本、HTTP 回调与内置白名单函数</span>
              </div>

              <Form.Item name="executor_type" hidden>
                <Input />
              </Form.Item>

              <div className="job-editor-executor-picker" role="radiogroup" aria-label="选择执行器类型">
                {EXECUTOR_CARDS.map((card) => {
                  const Icon = card.icon;
                  const selected = executorType === card.value;
                  return (
                    <button
                      key={card.value}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      className={selected ? "job-editor-executor-card is-selected" : "job-editor-executor-card"}
                      onClick={() => form.setFieldValue("executor_type", card.value)}
                    >
                      <span className="job-editor-executor-title">
                        <Icon size={15} aria-hidden="true" />
                        <span>{card.title}</span>
                      </span>
                      <span className="job-editor-executor-desc">{card.desc}</span>
                    </button>
                  );
                })}
              </div>

              {executorType === "command" ? (
                <>
                  <Form.Item
                    label="执行命令 (command)"
                    name="cmd_command"
                    rules={[{ required: true, message: "请输入要执行的命令或脚本路径" }]}
                    extra="推荐填写项目虚拟环境的 Python 绝对路径，例如 /opt/proj/.venv/bin/python -u metric_update.py"
                  >
                    <Input className="ej-mono" placeholder="/opt/proj/.venv/bin/python -u metric_update.py" />
                  </Form.Item>
                  <div className="job-editor-grid-2">
                    <Form.Item
                      label="工作目录 (cwd，可选)"
                      name="cmd_cwd"
                      extra="脚本内相对路径与项目导入将基于此目录解析"
                    >
                      <Input className="ej-mono" placeholder="/opt/proj/jobs/metric" />
                    </Form.Item>
                    <Form.Item label="期望退出码（逗号分隔）" name="cmd_expected_exit_codes">
                      <Input className="ej-mono" placeholder="0" />
                    </Form.Item>
                  </div>
                  <Form.Item label="附加环境变量 env（可选）" name="cmd_env_entries">
                    <KeyValueEditor
                      addLabel="添加环境变量"
                      keyPlaceholder="例如 PYTHONPATH 或 OMS_PASS"
                      valuePlaceholder="例如 /opt/proj 或 {{secret.oms_pass}}"
                      hint="平台默认注入 PYTHONUNBUFFERED=1 确保 print() 实时写入日志；按需插入项目凭据"
                      credentials={credentialsQuery.data?.records ?? []}
                    />
                  </Form.Item>
                </>
              ) : executorType === "http" ? (
                <>
                  <div className="job-editor-grid-2">
                    <Form.Item label="HTTP 方法" name="http_method" rules={[{ required: true }]}>
                      <Select
                        options={["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"].map((m) => ({ label: m, value: m }))}
                      />
                    </Form.Item>
                    <Form.Item label="响应内容断言（可选）" name="http_response_contains">
                      <Input placeholder="例如 ok 或 success" />
                    </Form.Item>
                  </div>
                  <Form.Item
                    label="目标 URL"
                    name="http_url"
                    rules={[{ required: true, message: "请输入 http/https 目标地址" }]}
                  >
                    <Input className="ej-mono" placeholder="https://api.example.com/jobs/sync" />
                  </Form.Item>
                  <Form.Item label="请求头 Headers（可选）" name="http_headers_entries">
                    <KeyValueEditor
                      addLabel="添加请求头"
                      keyPlaceholder="例如 Authorization"
                      valuePlaceholder="例如 Bearer {{secret.erp_token}}"
                      hint="支持一键插入项目凭据，日志与配置快照中自动脱敏"
                      credentials={credentialsQuery.data?.records ?? []}
                    />
                  </Form.Item>
                  <Form.Item label="请求体 Body（JSON 对象，可选）" name="http_body_json">
                    <Input.TextArea className="ej-mono" rows={3} placeholder='{"source": "exile-job"}' />
                  </Form.Item>
                </>
              ) : (
                <>
                  <Form.Item
                    label="内置白名单函数"
                    name="builtin_handler_name"
                    rules={[{ required: true, message: "请选择内置任务函数" }]}
                  >
                    <Select
                      loading={handlersQuery.initialLoading}
                      options={(handlersQuery.data ?? []).map((h) => ({
                        label: `${h.name} — ${h.description}`,
                        value: h.name,
                      }))}
                    />
                  </Form.Item>
                  <Form.Item label="关键字参数 kwargs（JSON 对象，可选）" name="builtin_kwargs_json">
                    <Input.TextArea className="ej-mono" rows={3} placeholder='{"message": "hello"}' />
                  </Form.Item>
                </>
              )}
            </section>

            <section className="job-editor-section">
              <div className="job-editor-section-head">
                <h2 className="job-editor-section-title">4. 并发、超时与重试策略</h2>
                <span className="job-editor-section-sub">控制重入冲突、脚本超时终止与失败自动补偿</span>
              </div>
              <div className="job-editor-grid-2">
                <Form.Item label="并发冲突策略" name="concurrency_policy" rules={[{ required: true }]}>
                  <Select
                    options={[
                      { label: "禁止并发（跳过本次）", value: "forbid" },
                      { label: "串行排队等待", value: "queue" },
                      { label: "替换取消旧实例", value: "replace" },
                      { label: "允许并发执行", value: "allow" },
                    ]}
                  />
                </Form.Item>
                <Form.Item label="错过调度策略 (Misfire)" name="misfire_policy" rules={[{ required: true }]}>
                  <Select
                    options={[
                      { label: "补偿触发一次 (fire_once)", value: "fire_once" },
                      { label: "忽略并跳至下次 (ignore)", value: "ignore" },
                    ]}
                  />
                </Form.Item>
                <Form.Item label="单次执行超时（秒）" name="timeout_seconds" rules={[{ required: true }]}>
                  <InputNumber min={1} max={3600} className="job-editor-full-width" />
                </Form.Item>
                <Form.Item label="失败最大重试次数" name="max_retries" rules={[{ required: true }]}>
                  <InputNumber min={0} max={10} className="job-editor-full-width" />
                </Form.Item>
                <Form.Item label="基础重试间隔（秒）" name="retry_interval_seconds" rules={[{ required: true }]}>
                  <InputNumber min={1} max={86400} className="job-editor-full-width" />
                </Form.Item>
                <Form.Item label="重试退避策略" name="retry_backoff" rules={[{ required: true }]}>
                  <Select
                    options={[
                      { label: "固定间隔 (fixed)", value: "fixed" },
                      { label: "指数退避 (exponential)", value: "exponential" },
                    ]}
                  />
                </Form.Item>
              </div>
            </section>
          </div>

          <aside className="job-editor-summary" aria-label="配置摘要">
            <h3 className="job-editor-summary-title">配置摘要</h3>
            <div className="job-editor-kv">
              <span>所属项目</span>
              <span>{projectName || "未选择"}</span>
            </div>
            <div className="job-editor-kv">
              <span>任务名称</span>
              <span>{nameWatch || "未命名"}</span>
            </div>
            <div className="job-editor-kv">
              <span>调度状态</span>
              <EnabledStatus enabled={enabledWatch} />
            </div>
            <div className="job-editor-kv">
              <span>触发类型</span>
              <span className="ej-meta-pill ej-mono">{triggerType === "cron" ? cronWatch || "cron" : triggerType}</span>
            </div>
            <div className="job-editor-kv">
              <span>执行器</span>
              <span className="ej-meta-pill is-brand">{executorType}</span>
            </div>
            {isEdit ? (
              <div className="job-editor-kv">
                <span>乐观锁版本</span>
                <span className="ej-mono">v{version}</span>
              </div>
            ) : null}
            <div className="job-editor-summary-target" title={targetPreview}>
              {targetPreview}
            </div>
            <div className="job-editor-summary-actions">
              <Button type="primary" icon={<Save size={15} />} loading={saving} disabled={savingAndRunning} onClick={() => form.submit()}>
                {isEdit ? "保存更改" : "创建任务"}
              </Button>
              <Button icon={<Play size={15} />} loading={savingAndRunning} disabled={saving} onClick={() => void handleSaveAndRun()}>
                保存并立即试跑
              </Button>
              <Button type="text" disabled={saving || savingAndRunning} onClick={() => navigate("/jobs")}>
                取消
              </Button>
            </div>
          </aside>
        </div>

        <div className="job-editor-mobile-bar" role="region" aria-label="任务提交操作栏">
          <Button disabled={saving || savingAndRunning} onClick={() => navigate("/jobs")}>
            取消
          </Button>
          <Button icon={<Play size={14} />} loading={savingAndRunning} disabled={saving} onClick={() => void handleSaveAndRun()}>
            保存并试跑
          </Button>
          <Button type="primary" icon={<Save size={14} />} loading={saving} disabled={savingAndRunning} onClick={() => form.submit()}>
            {isEdit ? "保存更改" : "创建任务"}
          </Button>
        </div>
      </Form>
    </div>
  );
}
