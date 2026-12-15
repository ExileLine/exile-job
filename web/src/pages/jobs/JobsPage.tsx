import { App as AntdApp, Button, Drawer, Empty, Input, Popconfirm, Segmented, Select, Spin, Switch, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Clock, Eye, History, Pencil, Play, Plus, Search, Terminal, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError, jobsApi, runsApi } from "../../api";
import { createClientId, formatDuration } from "../../browser-compat";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { RunInspectorDrawer } from "../../components/RunInspectorDrawer";
import { RunStatusTag } from "../../components/RunStatusTag";
import { StatusPill } from "../../components/StatusPill";
import { TimeText } from "../../components/TimeText";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import { useProjects } from "../../projects-context";
import type { JobItem, RunItem } from "../../types";

const EXECUTOR_LABELS: Record<string, string> = {
  command: "命令脚本",
  http: "HTTP 回调",
  builtin: "内置函数",
};

function formatTriggerSummary(job: JobItem): string {
  const cfg = job.trigger_config || {};
  if (job.trigger_type === "cron") {
    return `Cron · ${String(cfg.expression ?? "")}`;
  }
  if (job.trigger_type === "interval") {
    const parts = ["weeks", "days", "hours", "minutes", "seconds"]
      .filter((key) => Number(cfg[key] ?? 0) > 0)
      .map((key) => `${cfg[key]}${key[0]}`);
    return parts.length > 0 ? `每 ${parts.join(" ")}` : "固定间隔";
  }
  if (job.trigger_type === "date") {
    return `单次 · ${String(cfg.run_at ?? "")}`;
  }
  return "仅手动触发";
}

function formatExecutorTarget(job: JobItem): { primary: string; secondary?: string } {
  const cfg = job.executor_config || {};
  if (job.executor_type === "command") {
    const cmd = typeof cfg.command === "string" ? cfg.command : "未配置命令";
    const cwd = typeof cfg.cwd === "string" && cfg.cwd ? `cwd: ${cfg.cwd}` : undefined;
    return { primary: cmd, secondary: cwd };
  }
  if (job.executor_type === "http") {
    const method = typeof cfg.method === "string" ? cfg.method.toUpperCase() : "POST";
    const url = typeof cfg.url === "string" ? cfg.url : "未配置 URL";
    return { primary: `${method} ${url}` };
  }
  const handler = typeof cfg.handler_name === "string" ? cfg.handler_name : "builtin";
  return { primary: `builtin://${handler}` };
}

export default function JobsPage() {
  const navigate = useNavigate();
  const { message } = AntdApp.useApp();
  const { projects, projectMap } = useProjects();
  const { getString, getNumber, getBool, updateParams, clearParams } = useDirectoryParams();
  const page = getNumber("page", 1) ?? 1;
  const size = getNumber("size", 20) ?? 20;
  const projectId = getNumber("project_id");
  const keyword = getString("keyword");
  const enabled = getBool("enabled");
  const triggerType = getString("trigger_type") || undefined;
  const executorType = getString("executor_type") || undefined;

  const [searchInput, setSearchInput] = useState(keyword);
  const debouncedSearch = useDebouncedValue(searchInput, 300);
  const [viewMode, setViewMode] = useState<"card" | "table">("card");
  const [busyJobId, setBusyJobId] = useState<number | null>(null);

  const [historyJob, setHistoryJob] = useState<JobItem | null>(null);
  const [historyRuns, setHistoryRuns] = useState<RunItem[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [inspectRunId, setInspectRunId] = useState<string | null>(null);

  useEffect(() => {
    setSearchInput(keyword);
  }, [keyword]);

  useEffect(() => {
    const trimmed = debouncedSearch.trim();
    if (trimmed !== keyword) {
      updateParams({ keyword: trimmed }, { resetPage: true });
    }
  }, [debouncedSearch, keyword, updateParams]);

  const jobsQuery = useResourceQuery(
    (signal) =>
      jobsApi.list(
        {
          page,
          size,
          project_id: projectId,
          keyword: keyword || undefined,
          enabled,
          trigger_type: triggerType,
          executor_type: executorType,
        },
        signal,
      ),
    [page, size, projectId, keyword, enabled, triggerType, executorType],
  );

  const items = jobsQuery.data?.records ?? [];
  const total = jobsQuery.data?.total ?? 0;
  const enabledCount = items.filter((item) => item.enabled).length;
  const hasRunningJob = items.some((item) => item.last_run_status === "running" || item.last_run_status === "queued");

  useEffect(() => {
    if (!hasRunningJob) {
      return;
    }
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        jobsQuery.reload();
      }
    }, 5000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasRunningJob]);

  const openHistoryDrawer = async (job: JobItem) => {
    setHistoryJob(job);
    setHistoryLoading(true);
    try {
      const res = await runsApi.list({ job_id: job.id, page: 1, size: 20 });
      setHistoryRuns(res.records ?? []);
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "加载任务执行历史失败");
      setHistoryRuns([]);
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleToggleEnabled = async (job: JobItem) => {
    setBusyJobId(job.id);
    try {
      const reqId = createClientId();
      if (job.enabled) {
        await jobsApi.disable(job.id, reqId);
        message.success(`已停用任务「${job.name}」`);
      } else {
        await jobsApi.enable(job.id, reqId);
        message.success(`已启用任务「${job.name}」`);
      }
      jobsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "切换任务状态失败");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleTrigger = async (job: JobItem) => {
    setBusyJobId(job.id);
    try {
      const run = await jobsApi.trigger(job.id, {}, createClientId());
      message.success(`已触发任务「${job.name}」，Run ID: ${run.run_id}`);
      setInspectRunId(run.run_id);
      jobsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "触发任务失败");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleDelete = async (job: JobItem) => {
    setBusyJobId(job.id);
    try {
      await jobsApi.remove(job.id, createClientId());
      message.success(`已删除任务「${job.name}」`);
      jobsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "删除任务失败");
    } finally {
      setBusyJobId(null);
    }
  };

  const columns: ColumnsType<JobItem> = [
    {
      title: "任务名称",
      dataIndex: "name",
      render: (_, job) => {
        const project = projectMap.get(job.project_id);
        return (
          <div className="ej-cell-stack">
            <Link to={`/jobs/${job.id}/edit`} className="ej-cell-title">
              {job.name}
            </Link>
            <div className="ej-table-actions">
              <span className="ej-code-pill">{job.job_key}</span>
              {project ? <span className="ej-cell-muted">{project.name}</span> : null}
            </div>
          </div>
        );
      },
    },
    {
      title: "调度规则",
      key: "trigger",
      render: (_, job) => <span className="ej-meta-pill ej-mono">{formatTriggerSummary(job)}</span>,
    },
    {
      title: "执行器",
      dataIndex: "executor_type",
      width: 112,
      render: (val: string) => <Tag>{EXECUTOR_LABELS[val] ?? val}</Tag>,
    },
    {
      title: "启停",
      dataIndex: "enabled",
      width: 88,
      render: (_, job) => (
        <Switch
          size="small"
          checked={job.enabled}
          loading={busyJobId === job.id}
          aria-label={job.enabled ? `停用任务 ${job.name}` : `启用任务 ${job.name}`}
          onChange={() => void handleToggleEnabled(job)}
        />
      ),
    },
    {
      title: "最近结果",
      dataIndex: "last_run_status",
      width: 110,
      render: (val: string | null) => <RunStatusTag status={val} />,
    },
    {
      title: "下次执行",
      dataIndex: "next_run_time",
      width: 140,
      render: (val: string | null) => <TimeText value={val} />,
    },
    {
      title: "操作",
      key: "actions",
      width: 270,
      render: (_, job) => (
        <div className="ej-table-actions">
          <Button
            size="small"
            type="primary"
            ghost
            icon={<Play size={12} />}
            loading={busyJobId === job.id}
            onClick={() => void handleTrigger(job)}
          >
            运行
          </Button>
          <Button size="small" icon={<History size={12} />} onClick={() => void openHistoryDrawer(job)}>
            历史
          </Button>
          <Button size="small" icon={<Pencil size={12} />} onClick={() => navigate(`/jobs/${job.id}/edit`)}>
            编辑
          </Button>
          <Popconfirm
            title={`确认删除任务“${job.name}”？`}
            description="删除后将立即停止后续自动调度，历史执行记录保留可查。"
            okText="删除任务"
            okButtonProps={{ danger: true }}
            onConfirm={() => void handleDelete(job)}
          >
            <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`删除任务 ${job.name}`} />
          </Popconfirm>
        </div>
      ),
    },
  ];

  const hasFilters = Boolean(projectId || keyword || enabled !== undefined || triggerType || executorType);

  return (
    <div className="resource-page">
      <PageHeader
        title="任务目录"
        subtitle="集中管理脚本命令、HTTP 回调与内置定时任务，支持一键试跑与原地查看实时日志"
        meta={total > 0 ? <StatusPill tone="success" label={`当前页已启用 ${enabledCount}/${items.length}`} /> : null}
        actions={
          <Button
            type="primary"
            icon={<Plus size={15} />}
            onClick={() => navigate(projectId ? `/jobs/new?project_id=${projectId}` : "/jobs/new")}
          >
            新建任务
          </Button>
        }
      />

      <ResourceToolbar
        total={total}
        refreshing={jobsQuery.refreshing}
        onRefresh={jobsQuery.reload}
        extra={
          <Segmented
            value={viewMode}
            onChange={(val) => setViewMode(val as "card" | "table")}
            options={[
              { label: "卡片", value: "card" },
              { label: "表格", value: "table" },
            ]}
          />
        }
        filters={
          <>
            <Input
              allowClear
              prefix={<Search size={14} aria-hidden="true" />}
              className="ej-filter-search"
              placeholder="输入任务名或 job_key 即时搜索"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              aria-label="搜索任务"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="所属项目"
              value={projectId}
              options={projects.map((p) => ({ label: p.name, value: p.id }))}
              onChange={(val) => updateParams({ project_id: val }, { resetPage: true })}
              aria-label="按项目筛选任务"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="启停状态"
              value={enabled === undefined ? undefined : String(enabled)}
              options={[
                { label: "已启用", value: "true" },
                { label: "已停用", value: "false" },
              ]}
              onChange={(val) => updateParams({ enabled: val }, { resetPage: true })}
              aria-label="按启停筛选任务"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="触发类型"
              value={triggerType}
              options={[
                { label: "Cron 表达式", value: "cron" },
                { label: "固定间隔", value: "interval" },
                { label: "一次性定时", value: "date" },
                { label: "仅手动", value: "manual" },
              ]}
              onChange={(val) => updateParams({ trigger_type: val }, { resetPage: true })}
              aria-label="按触发类型筛选任务"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="执行器"
              value={executorType}
              options={[
                { label: "命令 / 脚本", value: "command" },
                { label: "HTTP / Webhook", value: "http" },
                { label: "内置函数", value: "builtin" },
              ]}
              onChange={(val) => updateParams({ executor_type: val }, { resetPage: true })}
              aria-label="按执行器筛选任务"
            />
          </>
        }
      />

      <ResourceCollection
        items={items}
        rowKey={(item) => item.id}
        columns={columns}
        viewMode={viewMode}
        initialLoading={jobsQuery.initialLoading}
        refreshing={jobsQuery.refreshing}
        error={jobsQuery.error}
        lastSyncedAt={jobsQuery.lastSyncedAt}
        onRetry={jobsQuery.reload}
        hasFilters={hasFilters}
        emptyTitle="还没有配置任何定时任务"
        emptyAction={
          <Button type="primary" icon={<Plus size={15} />} onClick={() => navigate("/jobs/new")}>
            新建第一个定时任务
          </Button>
        }
        onClearFilters={() => {
          setSearchInput("");
          clearParams(["project_id", "keyword", "enabled", "trigger_type", "executor_type"]);
        }}
        page={page}
        pageSize={size}
        total={total}
        onPageChange={(nextPage, nextSize) => updateParams({ page: nextPage, size: nextSize })}
        renderCard={(job) => {
          const project = projectMap.get(job.project_id);
          const target = formatExecutorTarget(job);
          return (
            <article className="ej-job-card">
              <div className="ej-job-card-head">
                <div className="ej-job-card-title-group">
                  <div className="ej-job-card-title-row">
                    <Link to={`/jobs/${job.id}/edit`} className="ej-job-card-title">
                      {job.name}
                    </Link>
                    <span className="ej-code-pill">{job.job_key}</span>
                    {project ? <span className="ej-meta-pill">{project.name}</span> : null}
                    <span className="ej-meta-pill is-brand">{EXECUTOR_LABELS[job.executor_type] ?? job.executor_type}</span>
                    <span className="ej-meta-pill ej-mono">
                      <Clock size={11} aria-hidden="true" />
                      {formatTriggerSummary(job)}
                    </span>
                    {job.tags?.map((tag) => (
                      <Tag key={tag}>{tag}</Tag>
                    ))}
                  </div>
                  {job.description ? <p className="ej-job-card-desc">{job.description}</p> : null}
                </div>

                <div className="ej-job-card-switch">
                  <Switch
                    checked={job.enabled}
                    loading={busyJobId === job.id}
                    checkedChildren="启用"
                    unCheckedChildren="停用"
                    aria-label={job.enabled ? `停用任务 ${job.name}` : `启用任务 ${job.name}`}
                    onChange={() => void handleToggleEnabled(job)}
                  />
                </div>
              </div>

              <div className="ej-code-preview">
                <Terminal size={13} aria-hidden="true" />
                <span className="ej-code-preview-main" title={target.primary}>
                  {target.primary}
                </span>
                {target.secondary ? <span className="ej-code-preview-cwd">{target.secondary}</span> : null}
              </div>

              <div className="ej-job-card-footer">
                <div className="ej-job-card-meta">
                  <span className="ej-job-card-meta-item">
                    <span>最近结果：</span>
                    <RunStatusTag status={job.last_run_status} />
                  </span>
                  <span className="ej-job-card-meta-item">
                    <span>下次执行：</span>
                    <TimeText value={job.next_run_time} />
                  </span>
                  <span className="ej-job-card-meta-item ej-tabular">
                    超时 {job.timeout_seconds}s · 重试 {job.max_retries} 次
                  </span>
                </div>

                <div className="ej-table-actions">
                  <Button
                    size="small"
                    type="primary"
                    ghost
                    icon={<Play size={12} />}
                    loading={busyJobId === job.id}
                    onClick={() => void handleTrigger(job)}
                  >
                    立即运行
                  </Button>
                  <Button size="small" icon={<History size={12} />} onClick={() => void openHistoryDrawer(job)}>
                    执行历史
                  </Button>
                  <Button size="small" icon={<Pencil size={12} />} onClick={() => navigate(`/jobs/${job.id}/edit`)}>
                    编辑
                  </Button>
                  <Popconfirm
                    title={`确认删除任务“${job.name}”？`}
                    description="删除后将立即停止后续自动调度，历史执行记录保留可查。"
                    okText="删除任务"
                    okButtonProps={{ danger: true }}
                    onConfirm={() => void handleDelete(job)}
                  >
                    <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`删除任务 ${job.name}`}>
                      删除
                    </Button>
                  </Popconfirm>
                </div>
              </div>
            </article>
          );
        }}
      />

      <Drawer
        title={historyJob ? `执行历史 · ${historyJob.name}` : "执行历史"}
        open={Boolean(historyJob)}
        width="min(100vw, var(--ej-detail-width))"
        onClose={() => setHistoryJob(null)}
        extra={
          historyJob ? (
            <Button
              size="small"
              type="primary"
              ghost
              icon={<Play size={12} />}
              onClick={() => void handleTrigger(historyJob)}
            >
              再跑一次
            </Button>
          ) : null
        }
      >
        {historyLoading ? (
          <div className="resource-spin-center">
            <Spin />
          </div>
        ) : historyRuns.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该定时任务暂无运行记录" />
        ) : (
          <div className="ej-drawer-section">
            {historyRuns.map((run) => (
              <div key={run.run_id} className="ej-drawer-run-card">
                <div className="ej-drawer-run-head">
                  <div className="ej-table-actions">
                    <RunStatusTag status={run.run_status} />
                    <span className="ej-code-pill">{run.run_id}</span>
                  </div>
                  <Button size="small" icon={<Eye size={12} />} onClick={() => setInspectRunId(run.run_id)}>
                    查看日志
                  </Button>
                </div>
                <div className="ej-drawer-run-meta ej-tabular">
                  <span>来源：{run.trigger_source}</span>
                  <span>耗时：{formatDuration(run.duration_ms)}</span>
                  <span>
                    计划时间：<TimeText value={run.scheduled_time} />
                  </span>
                  {run.exit_code !== null ? <span className="ej-mono">exit={run.exit_code}</span> : null}
                </div>
                {run.error_message ? (
                  <div className="ej-drawer-run-error">{run.error_message}</div>
                ) : run.result_summary ? (
                  <div className="ej-drawer-run-summary">{run.result_summary}</div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </Drawer>

      <RunInspectorDrawer
        runId={inspectRunId}
        onClose={() => setInspectRunId(null)}
        onSelectRun={(nextId) => setInspectRunId(nextId)}
        onChanged={jobsQuery.reload}
      />
    </div>
  );
}
