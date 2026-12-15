import { Tag } from "antd";
import type { ColumnsType } from "antd/es/table";

import { systemApi } from "../../api";
import { NodeHealthTag } from "../../components/AlertStatusTag";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { StatusPill } from "../../components/StatusPill";
import { TimeText } from "../../components/TimeText";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import type { ClusterNodeItem } from "../../types";

function calcLoadPct(active: number, max: number): number {
  if (max <= 0) {
    return 0;
  }
  return Math.min(100, Math.round((active / max) * 100));
}

export default function NodesPage() {
  const query = useResourceQuery((signal) => systemApi.listNodes(signal), []);
  const items = query.data ?? [];
  const onlineCount = items.filter((item) => item.health_status === "online").length;

  const columns: ColumnsType<ClusterNodeItem> = [
    {
      title: "节点标识",
      dataIndex: "node_id",
      render: (_, row) => (
        <div className="ej-table-actions">
          <span className="ej-mono ej-cell-title">{row.node_id}</span>
          {row.is_leader ? <StatusPill tone="processing" label="Leader" /> : null}
        </div>
      ),
    },
    {
      title: "主机名 / PID",
      key: "host",
      render: (_, row) => (
        <span className="ej-mono ej-cell-muted">
          {row.hostname} ({row.pid})
        </span>
      ),
    },
    { title: "角色", dataIndex: "role", width: 110, render: (val: string) => <Tag>{val}</Tag> },
    { title: "健康状态", dataIndex: "health_status", width: 110, render: (val: string) => <NodeHealthTag status={val} /> },
    {
      title: "并发负载",
      key: "load",
      width: 150,
      render: (_, row) => {
        const pct = calcLoadPct(row.active_runs, row.max_concurrency);
        const cls = pct >= 85 ? "ej-kpi-progress is-error" : pct >= 60 ? "ej-kpi-progress is-warning" : "ej-kpi-progress is-success";
        return (
          <div className="ej-node-load">
            <span className="ej-tabular ej-cell-muted">
              {row.active_runs} / {row.max_concurrency}
            </span>
            <progress className={cls} value={pct} max={100} aria-label={`节点 ${row.node_id} 并发占用 ${pct}%`} />
          </div>
        );
      },
    },
    {
      title: "最近心跳",
      dataIndex: "last_heartbeat_at",
      width: 160,
      render: (val: string | null) => <TimeText value={val} mode="full" />,
    },
  ];

  return (
    <div className="resource-page">
      <PageHeader
        title="节点监控"
        subtitle="观测调度主节点（Leader）租约状态、活跃执行并发与心跳健康度"
        meta={items.length > 0 ? <StatusPill tone={onlineCount > 0 ? "success" : "warning"} label={`在线 ${onlineCount}/${items.length}`} /> : null}
      />
      <ResourceToolbar total={items.length} refreshing={query.refreshing} onRefresh={query.reload} />
      <ResourceCollection
        items={items}
        rowKey={(item) => item.node_id}
        columns={columns}
        initialLoading={query.initialLoading}
        refreshing={query.refreshing}
        error={query.error}
        lastSyncedAt={query.lastSyncedAt}
        onRetry={query.reload}
        hasFilters={false}
        emptyTitle="当前没有上报心跳的调度节点（请确认 SCHEDULER_ENABLED=True 或已启动独立 scheduler_worker）"
        renderCard={(item) => {
          const pct = calcLoadPct(item.active_runs, item.max_concurrency);
          return (
            <article className="resource-card">
              <div className="resource-card-head">
                <h3 className="resource-card-title ej-mono">{item.node_id}</h3>
                <NodeHealthTag status={item.health_status} />
              </div>
              <div className="resource-card-meta">
                <span>
                  角色：{item.role} {item.is_leader ? "· 主节点 Leader" : ""}
                </span>
                <span>
                  并发：{item.active_runs} / {item.max_concurrency}
                </span>
                <progress className="ej-kpi-progress" value={pct} max={100} aria-label={`节点 ${item.node_id} 并发负载`} />
                <span>
                  心跳：<TimeText value={item.last_heartbeat_at} mode="full" />
                </span>
              </div>
            </article>
          );
        }}
      />
    </div>
  );
}
