import { Button, Drawer, Select, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Eye } from "lucide-react";
import { useState } from "react";

import { systemApi } from "../../api";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { TimeText } from "../../components/TimeText";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import type { AuditLogItem } from "../../types";

export default function AuditLogsPage() {
  const { getString, getNumber, updateParams, clearParams } = useDirectoryParams();
  const page = getNumber("page", 1) ?? 1;
  const size = getNumber("size", 20) ?? 20;
  const resourceType = getString("resource_type") || undefined;
  const [selected, setSelected] = useState<AuditLogItem | null>(null);

  const query = useResourceQuery(
    (signal) => systemApi.listAuditLogs({ page, size, resource_type: resourceType }, signal),
    [page, size, resourceType],
  );

  const columns: ColumnsType<AuditLogItem> = [
    {
      title: "操作时间",
      dataIndex: "create_time",
      width: 155,
      render: (val: string | null) => <TimeText value={val} mode="full" />,
    },
    { title: "操作人", dataIndex: "operator_name", width: 120, render: (val: string | null) => val || "系统" },
    { title: "动作", dataIndex: "action", width: 160, render: (val: string) => <Tag>{val}</Tag> },
    {
      title: "目标资源",
      key: "res",
      width: 155,
      render: (_, row) => (
        <span className="ej-code-pill">
          {row.resource_type}:{row.resource_id}
        </span>
      ),
    },
    { title: "摘要", dataIndex: "summary" },
    {
      title: "操作",
      key: "detail",
      width: 110,
      render: (_, row) => (
        <Button size="small" icon={<Eye size={12} />} onClick={() => setSelected(row)}>
          查看详情
        </Button>
      ),
    },
  ];

  const items = query.data?.records ?? [];
  const total = query.data?.total ?? 0;

  return (
    <div className="resource-page">
      <PageHeader title="审计日志" subtitle="全链路追踪任务、凭据、告警与权限变更操作及脱敏变更详情" />

      <ResourceToolbar
        total={total}
        refreshing={query.refreshing}
        onRefresh={query.reload}
        filters={
          <Select
            allowClear
            className="ej-filter-select-wide"
            placeholder="资源类型"
            value={resourceType}
            options={[
              { label: "任务 (job)", value: "job" },
              { label: "执行实例 (run)", value: "run" },
              { label: "项目 (project)", value: "project" },
              { label: "凭据 (credential)", value: "credential" },
              { label: "告警渠道 (alert_channel)", value: "alert_channel" },
              { label: "告警规则 (alert_rule)", value: "alert_rule" },
              { label: "用户 (user)", value: "user" },
            ]}
            onChange={(val) => updateParams({ resource_type: val }, { resetPage: true })}
            aria-label="按资源类型筛选审计日志"
          />
        }
      />

      <ResourceCollection
        items={items}
        rowKey={(item) => item.id}
        columns={columns}
        initialLoading={query.initialLoading}
        refreshing={query.refreshing}
        error={query.error}
        lastSyncedAt={query.lastSyncedAt}
        onRetry={query.reload}
        hasFilters={Boolean(resourceType)}
        emptyTitle="暂无操作审计日志"
        onClearFilters={() => clearParams(["resource_type"])}
        page={page}
        pageSize={size}
        total={total}
        onPageChange={(nextPage, nextSize) => updateParams({ page: nextPage, size: nextSize })}
        renderCard={(item) => (
          <article className="resource-card">
            <div className="resource-card-head">
              <h3 className="resource-card-title">{item.summary}</h3>
              <Tag>{item.action}</Tag>
            </div>
            <div className="resource-card-meta">
              <span>操作人：{item.operator_name || "系统"}</span>
              <TimeText value={item.create_time} mode="full" />
            </div>
            <div className="resource-card-actions">
              <Button size="small" icon={<Eye size={12} />} onClick={() => setSelected(item)}>
                查看详情
              </Button>
            </div>
          </article>
        )}
      />

      <Drawer
        title={selected ? `审计详情：${selected.action}` : "审计详情"}
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        width="min(100vw, var(--ej-detail-width))"
      >
        {selected ? (
          <div className="ej-drawer-section">
            <div className="ej-inspector-meta-grid">
              <div className="ej-inspector-kv">
                <span className="ej-inspector-k">请求 ID</span>
                <span className="ej-inspector-v ej-mono">{selected.request_id || "未知"}</span>
              </div>
              <div className="ej-inspector-kv">
                <span className="ej-inspector-k">客户端 IP</span>
                <span className="ej-inspector-v ej-mono">{selected.client_ip || "未知"}</span>
              </div>
              <div className="ej-inspector-kv">
                <span className="ej-inspector-k">目标资源</span>
                <span className="ej-inspector-v ej-mono">
                  {selected.resource_type}:{selected.resource_id}
                </span>
              </div>
              <div className="ej-inspector-kv">
                <span className="ej-inspector-k">操作人</span>
                <span className="ej-inspector-v">{selected.operator_name || "系统"}</span>
              </div>
            </div>
            <pre className="resource-json-pre">{JSON.stringify(selected.detail, null, 2)}</pre>
          </div>
        ) : null}
      </Drawer>
    </div>
  );
}
