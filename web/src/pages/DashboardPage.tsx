import { Alert, App as AntdApp, Button, Empty, Select, Skeleton } from "antd";
import { Activity, AlertTriangle, CheckCircle2, Clock, Eye, Play, Plus, RefreshCw, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError, dashboardApi, jobsApi, runsApi } from "../api";
import { createClientId, formatClockTime, formatDuration, formatNumber } from "../browser-compat";
import { PageHeader } from "../components/ResourcePage";
import { RunInspectorDrawer } from "../components/RunInspectorDrawer";
import { RunStatusTag } from "../components/RunStatusTag";
import { StatusPill } from "../components/StatusPill";
import { TimeText } from "../components/TimeText";
import { useDirectoryParams } from "../hooks/useDirectoryParams";
import { useResourceQuery } from "../hooks/useResourceQuery";
import { useProjects } from "../projects-context";
import "../styles/dashboard.css";

export default function DashboardPage() {
  const navigate = useNavigate();
  const { message } = AntdApp.useApp();
  const { getNumber, updateParams } = useDirectoryParams();
  const projectId = getNumber("project_id");

  const { projects } = useProjects();
  const summaryQuery = useResourceQuery((signal) => dashboardApi.summary(projectId, signal), [projectId]);

  const [inspectRunId, setInspectRunId] = useState<string | null>(null);
  const [busyJobId, setBusyJobId] = useState<number | null>(null);
  const [busyRunId, setBusyRunId] = useState<string | null>(null);

  const data = summaryQuery.data;

  const handleQuickTrigger = async (jobId: number, jobName: string) => {
    setBusyJobId(jobId);
    try {
      const run = await jobsApi.trigger(jobId, {}, createClientId());
      message.success(`已触发任务「${jobName}」`);
      setInspectRunId(run.run_id);
      summaryQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "触发任务失败");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleQuickRetry = async (runId: string) => {
    setBusyRunId(runId);
    try {
      const next = await runsApi.retry(runId, createClientId());
      message.success(`已创建重试实例：${next.run_id}`);
      setInspectRunId(next.run_id);
      summaryQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "重试执行失败");
    } finally {
      setBusyRunId(null);
    }
  };

  const enabledPct = data && data.job_total > 0 ? Math.round((data.job_enabled / data.job_total) * 100) : 0;
  const succeededPct = data && data.today_runs_total > 0 ? Math.round((data.today_succeeded / data.today_runs_total) * 100) : 0;
  const successRatePct = data?.today_success_rate !== null && data?.today_success_rate !== undefined ? Math.round(data.today_success_rate) : 0;
  const failTotal = data ? data.today_failed + data.today_timed_out : 0;
  const failPct = data && data.today_runs_total > 0 ? Math.min(100, Math.round((failTotal / data.today_runs_total) * 100)) : 0;
  const successRateClass =
    data?.today_success_rate === null || data?.today_success_rate === undefined
      ? "ej-kpi-progress"
      : data.today_success_rate >= 95
        ? "ej-kpi-progress is-success"
        : data.today_success_rate >= 80
          ? "ej-kpi-progress is-warning"
          : "ej-kpi-progress is-error";

  const nodeStatusPill = data ? (
    data.node_summary.online > 0 ? (
      <StatusPill
        tone="success"
        label={`调度节点在线 ${formatNumber(data.node_summary.online)} · ${data.node_summary.leader_node_id ?? "Leader"}`}
      />
    ) : (
      <StatusPill tone="warning" label="未检测到活跃调度节点" />
    )
  ) : null;

  return (
    <div className="dashboard-page">
      <PageHeader
        title="调度总览"
        subtitle="实时观测任务启停规模、今日执行健康度与即将触发的调度计划"
        meta={nodeStatusPill}
        actions={
          <>
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="全部可见项目"
              value={projectId}
              options={projects.map((item) => ({
                label: `${item.name} (${item.code})`,
                value: item.id,
              }))}
              onChange={(val) => updateParams({ project_id: val })}
              aria-label="按项目筛选总览"
            />
            <Button
              icon={<RefreshCw size={15} />}
              loading={summaryQuery.refreshing}
              onClick={summaryQuery.reload}
            >
              刷新
            </Button>
            <Button
              type="primary"
              icon={<Plus size={15} />}
              onClick={() => navigate(projectId ? `/jobs/new?project_id=${projectId}` : "/jobs/new")}
            >
              新建任务
            </Button>
          </>
        }
      />

      {summaryQuery.error ? (
        <Alert
          type="error"
          showIcon
          message={summaryQuery.error.message}
          description={
            summaryQuery.lastSyncedAt
              ? `当前展示为历史快照，上次同步于 ${formatClockTime(summaryQuery.lastSyncedAt)}`
              : "无法读取总览统计数据，请稍后重试"
          }
          action={
            <Button size="small" onClick={summaryQuery.reload}>
              重试
            </Button>
          }
        />
      ) : null}

      {summaryQuery.initialLoading ? (
        <div className="resource-skeleton" role="status" aria-label="正在加载调度总览">
          <Skeleton active paragraph={{ rows: 6 }} />
        </div>
      ) : data ? (
        <div className="dashboard-page" aria-busy={summaryQuery.refreshing}>
          <section className="ej-kpi-grid" aria-label="核心运行指标">
            <div className="ej-kpi-card">
              <div className="ej-kpi-label">
                <span>活跃定时任务</span>
                <Clock size={15} aria-hidden="true" />
              </div>
              <div className="ej-kpi-value">
                <span>{formatNumber(data.job_enabled)}</span>
                <span className="ej-cell-muted">/ {formatNumber(data.job_total)}</span>
              </div>
              <progress className="ej-kpi-progress" value={enabledPct} max={100} aria-label="活跃任务占比" />
              <div className="ej-kpi-sub">
                <span>已停用 {formatNumber(data.job_disabled)} 个</span>
                <span>{formatNumber(data.project_count)} 个项目</span>
              </div>
            </div>

            <div className="ej-kpi-card">
              <div className="ej-kpi-label">
                <span>今日执行次数</span>
                <Activity size={15} aria-hidden="true" />
              </div>
              <div className="ej-kpi-value">
                <span>{formatNumber(data.today_runs_total)}</span>
                {data.today_running > 0 ? <StatusPill tone="processing" label={`运行中 ${data.today_running}`} /> : null}
              </div>
              <progress className="ej-kpi-progress is-success" value={succeededPct} max={100} aria-label="今日成功执行占比" />
              <div className="ej-kpi-sub">
                <span>成功 {formatNumber(data.today_succeeded)} 次</span>
                <span>排队/运行 {formatNumber(data.today_running)}</span>
              </div>
            </div>

            <div className="ej-kpi-card">
              <div className="ej-kpi-label">
                <span>今日成功率</span>
                <CheckCircle2 size={15} aria-hidden="true" />
              </div>
              <div className="ej-kpi-value">
                {data.today_success_rate === null ? "暂无终态" : `${data.today_success_rate.toFixed(1)}%`}
              </div>
              <progress className={successRateClass} value={successRatePct} max={100} aria-label="今日成功率" />
              <div className="ej-kpi-sub">
                <span>{data.today_success_rate === null ? "今日暂无终态执行实例" : "基于今日终态执行实例统计"}</span>
              </div>
            </div>

            <div className="ej-kpi-card">
              <div className="ej-kpi-label">
                <span>今日失败与超时</span>
                <AlertTriangle size={15} aria-hidden="true" />
              </div>
              <div className={failTotal > 0 ? "ej-kpi-value is-error" : "ej-kpi-value"}>
                {formatNumber(failTotal)}
              </div>
              <progress className="ej-kpi-progress is-error" value={failPct} max={100} aria-label="失败与超时占比" />
              <div className="ej-kpi-sub">
                <span>失败 {formatNumber(data.today_failed)}</span>
                <span>超时 {formatNumber(data.today_timed_out)}</span>
              </div>
            </div>
          </section>

          <section className="dashboard-split-grid">
            <div className="dashboard-panel">
              <div className="dashboard-panel-header">
                <h2 className="dashboard-panel-title">近期失败与超时</h2>
                <Link to="/runs?run_status=failed" className="dashboard-panel-link">
                  查看全部
                </Link>
              </div>
              {data.recent_failures.length === 0 ? (
                <div className="dashboard-panel-empty">
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无失败或超时执行记录" />
                </div>
              ) : (
                <div className="dashboard-list">
                  {data.recent_failures.map((run) => (
                    <div key={run.run_id} className="dashboard-list-row">
                      <div className="dashboard-row-main">
                        <div className="dashboard-row-title-row">
                          <Link
                            to={`/runs/${run.run_id}`}
                            state={{ backTo: "/dashboard", backLabel: "返回调度总览" }}
                            className="dashboard-row-title"
                          >
                            {run.job_name_snapshot}
                          </Link>
                          <RunStatusTag status={run.run_status} />
                        </div>
                        <div className="dashboard-row-meta">
                          <span className="ej-mono">{run.run_id}</span> · 耗时 {formatDuration(run.duration_ms)} ·{" "}
                          <TimeText value={run.finished_time || run.create_time} />
                        </div>
                        {run.error_message ? <div className="dashboard-row-error">{run.error_message}</div> : null}
                      </div>
                      <div className="dashboard-row-actions">
                        <Button size="small" icon={<Eye size={12} />} onClick={() => setInspectRunId(run.run_id)}>
                          日志
                        </Button>
                        <Button
                          size="small"
                          icon={<RotateCcw size={12} />}
                          loading={busyRunId === run.run_id}
                          onClick={() => void handleQuickRetry(run.run_id)}
                        >
                          重试
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="dashboard-panel">
              <div className="dashboard-panel-header">
                <h2 className="dashboard-panel-title">即将触发的任务</h2>
                <Link to="/jobs?enabled=true" className="dashboard-panel-link">
                  管理任务
                </Link>
              </div>
              {data.upcoming_jobs.length === 0 ? (
                <div className="dashboard-panel-empty">
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无已启用的定时调度任务">
                    <Button type="primary" onClick={() => navigate("/jobs/new")}>
                      新建任务
                    </Button>
                  </Empty>
                </div>
              ) : (
                <div className="dashboard-list">
                  {data.upcoming_jobs.map((job) => (
                    <div key={job.id} className="dashboard-list-row">
                      <div className="dashboard-row-main">
                        <div className="dashboard-row-title-row">
                          <Link to={`/jobs/${job.id}/edit`} className="dashboard-row-title">
                            {job.name}
                          </Link>
                          <span className="ej-meta-pill">{job.executor_type}</span>
                          <span className="ej-code-pill">{job.job_key}</span>
                        </div>
                        <div className="dashboard-row-meta">
                          下次执行：<TimeText value={job.next_run_time} /> · 触发：{job.trigger_type}
                        </div>
                      </div>
                      <div className="dashboard-row-actions">
                        <Button
                          size="small"
                          type="primary"
                          ghost
                          icon={<Play size={12} />}
                          loading={busyJobId === job.id}
                          onClick={() => void handleQuickTrigger(job.id, job.name)}
                        >
                          立即运行
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>
      ) : null}

      <RunInspectorDrawer
        runId={inspectRunId}
        onClose={() => setInspectRunId(null)}
        onSelectRun={(nextId) => setInspectRunId(nextId)}
        onChanged={summaryQuery.reload}
      />
    </div>
  );
}
