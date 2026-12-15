import { App as AntdApp, Button, Popconfirm, Select, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Eye, RotateCcw, Square } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { ApiError, runsApi } from "../../api";
import { createClientId, formatDuration } from "../../browser-compat";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { RunInspectorDrawer } from "../../components/RunInspectorDrawer";
import { RunStatusTag } from "../../components/RunStatusTag";
import { TimeText } from "../../components/TimeText";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import { useProjects } from "../../projects-context";
import type { RunItem } from "../../types";

export default function RunsPage() {
  const location = useLocation();
  const { message } = AntdApp.useApp();
  const { projects, projectMap } = useProjects();
  const { getString, getNumber, updateParams, clearParams } = useDirectoryParams();
  const page = getNumber("page", 1) ?? 1;
  const size = getNumber("size", 20) ?? 20;
  const projectId = getNumber("project_id");
  const jobId = getNumber("job_id");
  const runStatus = getString("run_status") || undefined;
  const triggerSource = getString("trigger_source") || undefined;

  const [busyRunId, setBusyRunId] = useState<string | null>(null);
  const [inspectRunId, setInspectRunId] = useState<string | null>(null);

  const runsQuery = useResourceQuery(
    (signal) =>
      runsApi.list(
        {
          page,
          size,
          project_id: projectId,
          job_id: jobId,
          run_status: runStatus,
          trigger_source: triggerSource,
        },
        signal,
      ),
    [page, size, projectId, jobId, runStatus, triggerSource],
  );

  const handleCancel = async (run: RunItem) => {
    setBusyRunId(run.run_id);
    try {
      await runsApi.cancel(run.run_id, createClientId());
      message.success(`已发送取消信号：${run.run_id}`);
      runsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "取消执行失败");
    } finally {
      setBusyRunId(null);
    }
  };

  const handleRetry = async (run: RunItem) => {
    setBusyRunId(run.run_id);
    try {
      const nextRun = await runsApi.retry(run.run_id, createClientId());
      message.success(`已创建重试实例：${nextRun.run_id}`);
      setInspectRunId(nextRun.run_id);
      runsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "重试执行失败");
    } finally {
      setBusyRunId(null);
    }
  };

  const backState = { backTo: location.pathname + location.search, backLabel: "返回执行记录" };

  const columns: ColumnsType<RunItem> = [
    {
      title: "执行实例",
      dataIndex: "run_id",
      render: (_, run) => {
        const project = projectMap.get(run.project_id);
        return (
          <div className="ej-cell-stack">
            <Link to={`/runs/${run.run_id}`} state={backState} className="ej-cell-title">
              {run.job_name_snapshot}
            </Link>
            <div className="ej-table-actions">
              <span className="ej-code-pill">{run.run_id}</span>
              {project ? <span className="ej-cell-muted">{project.name}</span> : null}
            </div>
          </div>
        );
      },
    },
    {
      title: "状态",
      dataIndex: "run_status",
      width: 108,
      render: (val: string) => <RunStatusTag status={val} />,
    },
    {
      title: "来源 / 尝试",
      key: "source",
      width: 155,
      render: (_, run) => (
        <div className="ej-table-actions">
          <Tag>{run.trigger_source}</Tag>
          <span className="ej-tabular ej-cell-muted">
            {run.attempt}/{run.max_retries + 1}
          </span>
        </div>
      ),
    },
    {
      title: "耗时",
      dataIndex: "duration_ms",
      width: 96,
      render: (val: number | null) => <span className="ej-tabular">{formatDuration(val)}</span>,
    },
    {
      title: "计划时间",
      dataIndex: "scheduled_time",
      width: 140,
      render: (val: string | null) => <TimeText value={val} />,
    },
    {
      title: "结果摘要",
      key: "summary",
      render: (_, run) => (
        <span className={run.error_message ? "ej-drawer-run-error" : "ej-cell-muted"}>
          {run.error_message || run.result_summary || "—"}
        </span>
      ),
    },
    {
      title: "操作",
      key: "actions",
      width: 190,
      render: (_, run) => {
        const canCancel = run.run_status === "queued" || run.run_status === "running";
        return (
          <div className="ej-table-actions">
            <Button size="small" icon={<Eye size={12} />} onClick={() => setInspectRunId(run.run_id)}>
              查看日志
            </Button>
            {canCancel ? (
              <Popconfirm
                title="确认取消该执行实例？"
                okText="确认取消"
                okButtonProps={{ danger: true }}
                onConfirm={() => void handleCancel(run)}
              >
                <Button size="small" danger icon={<Square size={12} />} loading={busyRunId === run.run_id}>
                  取消
                </Button>
              </Popconfirm>
            ) : (
              <Button
                size="small"
                icon={<RotateCcw size={12} />}
                loading={busyRunId === run.run_id}
                onClick={() => void handleRetry(run)}
              >
                重试
              </Button>
            )}
          </div>
        );
      },
    },
  ];

  const items = runsQuery.data?.records ?? [];
  const total = runsQuery.data?.total ?? 0;

  return (
    <div className="resource-page">
      <PageHeader
        title="执行记录"
        subtitle="全量追踪定时触发、手动运行与失败重试的生命周期状态、耗时与实时日志"
      />

      <ResourceToolbar
        total={total}
        refreshing={runsQuery.refreshing}
        onRefresh={runsQuery.reload}
        filters={
          <>
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="所属项目"
              value={projectId}
              options={projects.map((p) => ({ label: p.name, value: p.id }))}
              onChange={(val) => updateParams({ project_id: val }, { resetPage: true })}
              aria-label="按项目筛选执行记录"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="执行状态"
              value={runStatus}
              options={[
                { label: "成功", value: "succeeded" },
                { label: "运行中", value: "running" },
                { label: "排队中", value: "queued" },
                { label: "失败", value: "failed" },
                { label: "超时", value: "timed_out" },
                { label: "已跳过", value: "skipped" },
                { label: "已取消", value: "cancelled" },
              ]}
              onChange={(val) => updateParams({ run_status: val }, { resetPage: true })}
              aria-label="按状态筛选执行记录"
            />
            <Select
              allowClear
              className="ej-filter-select-wide"
              placeholder="触发来源"
              value={triggerSource}
              options={[
                { label: "定时调度 (scheduled)", value: "scheduled" },
                { label: "手动触发 (manual)", value: "manual" },
                { label: "自动/手动重试 (retry)", value: "retry" },
                { label: "API 触发 (api)", value: "api" },
              ]}
              onChange={(val) => updateParams({ trigger_source: val }, { resetPage: true })}
              aria-label="按触发来源筛选执行记录"
            />
          </>
        }
      />

      <ResourceCollection
        items={items}
        rowKey={(item) => item.run_id}
        columns={columns}
        initialLoading={runsQuery.initialLoading}
        refreshing={runsQuery.refreshing}
        error={runsQuery.error}
        lastSyncedAt={runsQuery.lastSyncedAt}
        onRetry={runsQuery.reload}
        hasFilters={Boolean(projectId || jobId || runStatus || triggerSource)}
        emptyTitle="还没有任何任务执行记录"
        onClearFilters={() => clearParams(["project_id", "job_id", "run_status", "trigger_source"])}
        page={page}
        pageSize={size}
        total={total}
        onPageChange={(nextPage, nextSize) => updateParams({ page: nextPage, size: nextSize })}
        renderCard={(run) => (
          <article className="resource-card">
            <div className="resource-card-head">
              <h3 className="resource-card-title">
                <Link to={`/runs/${run.run_id}`} state={backState} className="ej-cell-title">
                  {run.job_name_snapshot}
                </Link>
              </h3>
              <RunStatusTag status={run.run_status} />
            </div>
            <div className="resource-card-meta">
              <span className="ej-code-pill">{run.run_id}</span>
              <span>
                来源：{run.trigger_source} · 耗时：{formatDuration(run.duration_ms)} · 计划时间：<TimeText value={run.scheduled_time} />
              </span>
              {run.error_message ? <span className="ej-drawer-run-error">{run.error_message}</span> : null}
            </div>
            <div className="resource-card-actions">
              <Button size="small" icon={<Eye size={12} />} onClick={() => setInspectRunId(run.run_id)}>
                查看日志
              </Button>
              <Button size="small" icon={<RotateCcw size={12} />} onClick={() => void handleRetry(run)}>
                重试
              </Button>
            </div>
          </article>
        )}
      />

      <RunInspectorDrawer
        runId={inspectRunId}
        onClose={() => setInspectRunId(null)}
        onSelectRun={(nextId) => setInspectRunId(nextId)}
        onChanged={runsQuery.reload}
      />
    </div>
  );
}
