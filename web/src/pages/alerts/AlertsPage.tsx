import { App as AntdApp, Button, Form, Input, InputNumber, Modal, Popconfirm, Select, Switch, Tabs, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Pencil, Plus, Send, Trash2 } from "lucide-react";
import { useState } from "react";

import { alertsApi, ApiError } from "../../api";
import { createClientId } from "../../browser-compat";
import { DeliveryStatusTag } from "../../components/AlertStatusTag";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { EnabledStatus, TimeText } from "../../components/TimeText";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import { useProjects } from "../../projects-context";
import type { AlertChannelItem, AlertChannelType, AlertDeliveryItem, AlertEventType, AlertRuleItem } from "../../types";

const CHANNEL_TYPE_OPTIONS: { label: string; value: AlertChannelType }[] = [
  { label: "飞书机器人 (feishu)", value: "feishu" },
  { label: "钉钉机器人 (dingtalk)", value: "dingtalk" },
  { label: "企业微信 (wecom)", value: "wecom" },
  { label: "通用 Webhook", value: "webhook" },
];

const EVENT_TYPE_OPTIONS: { label: string; value: AlertEventType }[] = [
  { label: "执行失败 (run_failed)", value: "run_failed" },
  { label: "执行超时 (run_timed_out)", value: "run_timed_out" },
  { label: "失败后恢复 (run_recovered)", value: "run_recovered" },
  { label: "调度跳过 (run_skipped)", value: "run_skipped" },
];

export default function AlertsPage() {
  const { message } = AntdApp.useApp();
  const { projects, projectMap } = useProjects();
  const { getString, getNumber, updateParams } = useDirectoryParams();
  const activeTab = getString("tab", "channels") || "channels";
  const projectId = getNumber("project_id");

  const [channelModalOpen, setChannelModalOpen] = useState(false);
  const [editingChannel, setEditingChannel] = useState<AlertChannelItem | null>(null);
  const [channelForm] = Form.useForm();
  const [savingChannel, setSavingChannel] = useState(false);
  const [testingChannelId, setTestingChannelId] = useState<number | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);

  const [ruleModalOpen, setRuleModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<AlertRuleItem | null>(null);
  const [ruleForm] = Form.useForm();
  const [savingRule, setSavingRule] = useState(false);

  // 按当前激活标签页按需加载，避免进入告警中心时同时并发触发 3 个列表接口。
  const channelsQuery = useResourceQuery(
    (signal) => alertsApi.listChannels({ page: 1, size: 100, project_id: projectId }, signal),
    [projectId],
    { enabled: activeTab === "channels" || activeTab === "rules" || ruleModalOpen },
  );
  const rulesQuery = useResourceQuery(
    (signal) => alertsApi.listRules({ page: 1, size: 100, project_id: projectId }, signal),
    [projectId],
    { enabled: activeTab === "rules" },
  );
  const deliveriesQuery = useResourceQuery(
    (signal) => alertsApi.listDeliveries({ page: 1, size: 50, project_id: projectId }, signal),
    [projectId],
    { enabled: activeTab === "deliveries" },
  );

  const handleRefreshActiveTab = () => {
    if (activeTab === "rules") {
      rulesQuery.reload();
    } else if (activeTab === "deliveries") {
      deliveriesQuery.reload();
    } else {
      channelsQuery.reload();
    }
  };

  const openCreateChannel = () => {
    setEditingChannel(null);
    channelForm.resetFields();
    channelForm.setFieldsValue({ project_id: projectId, channel_type: "feishu", enabled: true });
    setChannelModalOpen(true);
  };

  const openEditChannel = (item: AlertChannelItem) => {
    setEditingChannel(item);
    channelForm.setFieldsValue({
      project_id: item.project_id,
      name: item.name,
      channel_type: item.channel_type,
      enabled: item.enabled,
      url: "",
      secret: "",
    });
    setChannelModalOpen(true);
  };

  const handleToggleChannel = async (item: AlertChannelItem) => {
    const key = `ch:${item.id}`;
    setTogglingId(key);
    try {
      await alertsApi.updateChannel(item.id, { enabled: !item.enabled }, createClientId());
      message.success(item.enabled ? `已停用渠道「${item.name}」` : `已启用渠道「${item.name}」`);
      channelsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "切换渠道状态失败");
    } finally {
      setTogglingId(null);
    }
  };

  const handleSaveChannel = async () => {
    const values = await channelForm.validateFields();
    setSavingChannel(true);
    try {
      const reqId = createClientId();
      const config = values.url ? { url: values.url.trim(), ...(values.secret ? { secret: values.secret.trim() } : {}) } : undefined;
      if (editingChannel) {
        await alertsApi.updateChannel(
          editingChannel.id,
          {
            name: values.name,
            channel_type: values.channel_type,
            enabled: values.enabled,
            ...(config ? { config } : {}),
          },
          reqId,
        );
        message.success("告警渠道已更新");
      } else {
        await alertsApi.createChannel(
          {
            project_id: values.project_id ?? null,
            name: values.name,
            channel_type: values.channel_type,
            config,
            enabled: values.enabled,
          },
          reqId,
        );
        message.success("告警渠道已创建");
      }
      setChannelModalOpen(false);
      channelsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "保存告警渠道失败");
    } finally {
      setSavingChannel(false);
    }
  };

  const handleTestChannel = async (item: AlertChannelItem) => {
    setTestingChannelId(item.id);
    try {
      const delivery = await alertsApi.testChannel(item.id, createClientId());
      if (delivery.delivery_status === "sent") {
        message.success(`测试告警发送成功（${delivery.response_summary || "HTTP 2xx"}）`);
      } else {
        message.warning(`测试发送未成功：${delivery.error_message || delivery.delivery_status}`);
      }
      if (activeTab === "deliveries") {
        deliveriesQuery.reload();
      }
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "测试发送失败");
    } finally {
      setTestingChannelId(null);
    }
  };

  const handleDeleteChannel = async (item: AlertChannelItem) => {
    try {
      await alertsApi.deleteChannel(item.id, createClientId());
      message.success(`已删除渠道「${item.name}」`);
      channelsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "删除渠道失败");
    }
  };

  const openCreateRule = () => {
    setEditingRule(null);
    ruleForm.resetFields();
    ruleForm.setFieldsValue({
      project_id: projectId ?? projects[0]?.id,
      events: ["run_failed", "run_timed_out"],
      consecutive_failures: 1,
      cooldown_seconds: 300,
      enabled: true,
    });
    setRuleModalOpen(true);
  };

  const openEditRule = (item: AlertRuleItem) => {
    setEditingRule(item);
    ruleForm.setFieldsValue({
      project_id: item.project_id,
      job_id: item.job_id,
      name: item.name,
      events: item.events,
      consecutive_failures: item.consecutive_failures,
      cooldown_seconds: item.cooldown_seconds,
      channel_ids: item.channel_ids,
      enabled: item.enabled,
    });
    setRuleModalOpen(true);
  };

  const handleToggleRule = async (item: AlertRuleItem) => {
    const key = `rule:${item.id}`;
    setTogglingId(key);
    try {
      await alertsApi.updateRule(item.id, { enabled: !item.enabled }, createClientId());
      message.success(item.enabled ? `已停用规则「${item.name}」` : `已启用规则「${item.name}」`);
      rulesQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "切换规则状态失败");
    } finally {
      setTogglingId(null);
    }
  };

  const handleSaveRule = async () => {
    const values = await ruleForm.validateFields();
    setSavingRule(true);
    try {
      const reqId = createClientId();
      if (editingRule) {
        await alertsApi.updateRule(
          editingRule.id,
          {
            job_id: values.job_id || null,
            name: values.name,
            events: values.events,
            consecutive_failures: values.consecutive_failures,
            cooldown_seconds: values.cooldown_seconds,
            channel_ids: values.channel_ids,
            enabled: values.enabled,
          },
          reqId,
        );
        message.success("告警规则已更新");
      } else {
        await alertsApi.createRule(
          {
            project_id: values.project_id,
            job_id: values.job_id || null,
            name: values.name,
            events: values.events,
            consecutive_failures: values.consecutive_failures,
            cooldown_seconds: values.cooldown_seconds,
            channel_ids: values.channel_ids,
            enabled: values.enabled,
          },
          reqId,
        );
        message.success("告警规则已创建");
      }
      setRuleModalOpen(false);
      rulesQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "保存告警规则失败");
    } finally {
      setSavingRule(false);
    }
  };

  const handleDeleteRule = async (item: AlertRuleItem) => {
    try {
      await alertsApi.deleteRule(item.id, createClientId());
      message.success(`已删除规则「${item.name}」`);
      rulesQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "删除规则失败");
    }
  };

  const channelColumns: ColumnsType<AlertChannelItem> = [
    {
      title: "渠道名称",
      dataIndex: "name",
      render: (_, row) => (
        <div className="ej-cell-stack">
          <span className="ej-cell-title">{row.name}</span>
          <span className="ej-code-pill">{String(row.config_preview?.url ?? "")}</span>
        </div>
      ),
    },
    { title: "渠道类型", dataIndex: "channel_type", width: 120, render: (val: string) => <Tag>{val}</Tag> },
    {
      title: "适用范围",
      dataIndex: "project_id",
      width: 130,
      render: (val: number | null) => (val ? projectMap.get(val)?.name ?? `项目 #${val}` : "全局可用"),
    },
    {
      title: "启用",
      dataIndex: "enabled",
      width: 84,
      render: (_, row) => (
        <Switch
          size="small"
          checked={row.enabled}
          loading={togglingId === `ch:${row.id}`}
          aria-label={`切换渠道 ${row.name} 状态`}
          onChange={() => void handleToggleChannel(row)}
        />
      ),
    },
    {
      title: "操作",
      key: "actions",
      width: 240,
      render: (_, row) => (
        <div className="ej-table-actions">
          <Button
            size="small"
            icon={<Send size={12} />}
            loading={testingChannelId === row.id}
            onClick={() => void handleTestChannel(row)}
          >
            测试发送
          </Button>
          <Button size="small" icon={<Pencil size={12} />} onClick={() => openEditChannel(row)}>
            编辑
          </Button>
          <Popconfirm
            title={`确认删除渠道“${row.name}”？`}
            okText="删除渠道"
            okButtonProps={{ danger: true }}
            onConfirm={() => void handleDeleteChannel(row)}
          >
            <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`删除渠道 ${row.name}`}>
              删除
            </Button>
          </Popconfirm>
        </div>
      ),
    },
  ];

  const ruleColumns: ColumnsType<AlertRuleItem> = [
    {
      title: "规则名称",
      dataIndex: "name",
      render: (_, row) => (
        <div className="ej-cell-stack">
          <span className="ej-cell-title">{row.name}</span>
          <span className="ej-cell-muted">{projectMap.get(row.project_id)?.name ?? `项目 #${row.project_id}`}</span>
        </div>
      ),
    },
    {
      title: "订阅事件",
      dataIndex: "events",
      render: (events: string[]) => (
        <div className="ej-table-actions">
          {events.map((evt) => (
            <Tag key={evt}>{evt}</Tag>
          ))}
        </div>
      ),
    },
    {
      title: "阈值 / 冷却",
      key: "policy",
      width: 175,
      render: (_, row) => (
        <span className="ej-tabular">
          连续 {row.consecutive_failures} 次 · 静默 {row.cooldown_seconds}s
        </span>
      ),
    },
    {
      title: "启用",
      dataIndex: "enabled",
      width: 84,
      render: (_, row) => (
        <Switch
          size="small"
          checked={row.enabled}
          loading={togglingId === `rule:${row.id}`}
          aria-label={`切换规则 ${row.name} 状态`}
          onChange={() => void handleToggleRule(row)}
        />
      ),
    },
    {
      title: "最近触发",
      dataIndex: "last_triggered_at",
      width: 140,
      render: (val: string | null) => <TimeText value={val} />,
    },
    {
      title: "操作",
      key: "actions",
      width: 150,
      render: (_, row) => (
        <div className="ej-table-actions">
          <Button size="small" icon={<Pencil size={12} />} onClick={() => openEditRule(row)}>
            编辑
          </Button>
          <Popconfirm
            title={`确认删除告警规则“${row.name}”？`}
            okText="删除规则"
            okButtonProps={{ danger: true }}
            onConfirm={() => void handleDeleteRule(row)}
          >
            <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`删除规则 ${row.name}`}>
              删除
            </Button>
          </Popconfirm>
        </div>
      ),
    },
  ];

  const deliveryColumns: ColumnsType<AlertDeliveryItem> = [
    { title: "事件", dataIndex: "event_type", width: 130, render: (val: string) => <Tag>{val}</Tag> },
    { title: "投递状态", dataIndex: "delivery_status", width: 118, render: (val: string) => <DeliveryStatusTag status={val} /> },
    { title: "摘要", dataIndex: "request_summary", render: (val: string | null) => val || "—" },
    { title: "上游回执 / 错误", key: "resp", render: (_, row) => row.error_message || row.response_summary || "—" },
    { title: "发送时间", dataIndex: "sent_at", width: 140, render: (val: string | null) => <TimeText value={val} /> },
  ];

  const activeRefreshing =
    activeTab === "rules"
      ? rulesQuery.refreshing
      : activeTab === "deliveries"
        ? deliveriesQuery.refreshing
        : channelsQuery.refreshing;

  return (
    <div className="resource-page">
      <PageHeader
        title="告警中心"
        subtitle="配置飞书、钉钉、企业微信与 Webhook 通知渠道，按连续失败阈值与冷却窗口防止告警风暴"
        actions={
          activeTab === "rules" ? (
            <Button type="primary" icon={<Plus size={15} />} onClick={openCreateRule}>
              新建规则
            </Button>
          ) : (
            <Button type="primary" icon={<Plus size={15} />} onClick={openCreateChannel}>
              新建渠道
            </Button>
          )
        }
      />

      <ResourceToolbar
        refreshing={activeRefreshing}
        onRefresh={handleRefreshActiveTab}
        filters={
          <Select
            allowClear
            className="ej-filter-select"
            placeholder="按项目筛选"
            value={projectId}
            options={projects.map((p) => ({ label: p.name, value: p.id }))}
            onChange={(val) => updateParams({ project_id: val })}
            aria-label="按项目筛选告警"
          />
        }
      />

      <Tabs
        activeKey={activeTab}
        onChange={(key) => updateParams({ tab: key })}
        items={[
          {
            key: "channels",
            label: channelsQuery.data ? `通知渠道 (${channelsQuery.data.total})` : "通知渠道",
            children: (
              <ResourceCollection
                items={channelsQuery.data?.records ?? []}
                rowKey={(item) => item.id}
                columns={channelColumns}
                initialLoading={channelsQuery.initialLoading}
                refreshing={channelsQuery.refreshing}
                error={channelsQuery.error}
                lastSyncedAt={channelsQuery.lastSyncedAt}
                onRetry={channelsQuery.reload}
                hasFilters={Boolean(projectId)}
                emptyTitle="还没有配置告警通知渠道"
                emptyAction={
                  <Button type="primary" onClick={openCreateChannel}>
                    新建渠道
                  </Button>
                }
                renderCard={(item) => (
                  <article className="resource-card">
                    <div className="resource-card-head">
                      <h3 className="resource-card-title">{item.name}</h3>
                      <EnabledStatus enabled={item.enabled} />
                    </div>
                    <div className="resource-card-meta">
                      <Tag>{item.channel_type}</Tag>
                      <span className="ej-code-pill">{String(item.config_preview?.url ?? "")}</span>
                    </div>
                    <div className="resource-card-actions">
                      <Button size="small" icon={<Send size={12} />} onClick={() => void handleTestChannel(item)}>
                        测试发送
                      </Button>
                      <Button size="small" onClick={() => openEditChannel(item)}>
                        编辑
                      </Button>
                    </div>
                  </article>
                )}
              />
            ),
          },
          {
            key: "rules",
            label: rulesQuery.data ? `告警规则 (${rulesQuery.data.total})` : "告警规则",
            children: (
              <ResourceCollection
                items={rulesQuery.data?.records ?? []}
                rowKey={(item) => item.id}
                columns={ruleColumns}
                initialLoading={rulesQuery.initialLoading}
                refreshing={rulesQuery.refreshing}
                error={rulesQuery.error}
                lastSyncedAt={rulesQuery.lastSyncedAt}
                onRetry={rulesQuery.reload}
                hasFilters={Boolean(projectId)}
                emptyTitle="还没有配置告警触发规则"
                emptyAction={
                  <Button type="primary" onClick={openCreateRule}>
                    新建规则
                  </Button>
                }
                renderCard={(item) => (
                  <article className="resource-card">
                    <div className="resource-card-head">
                      <h3 className="resource-card-title">{item.name}</h3>
                      <EnabledStatus enabled={item.enabled} />
                    </div>
                    <div className="resource-card-meta">
                      <span>连续失败 {item.consecutive_failures} 次 · 冷却 {item.cooldown_seconds}s</span>
                    </div>
                    <div className="resource-card-actions">
                      <Button size="small" onClick={() => openEditRule(item)}>
                        编辑
                      </Button>
                    </div>
                  </article>
                )}
              />
            ),
          },
          {
            key: "deliveries",
            label: deliveriesQuery.data ? `投递历史 (${deliveriesQuery.data.total})` : "投递历史",
            children: (
              <ResourceCollection
                items={deliveriesQuery.data?.records ?? []}
                rowKey={(item) => item.id}
                columns={deliveryColumns}
                initialLoading={deliveriesQuery.initialLoading}
                refreshing={deliveriesQuery.refreshing}
                error={deliveriesQuery.error}
                lastSyncedAt={deliveriesQuery.lastSyncedAt}
                onRetry={deliveriesQuery.reload}
                hasFilters={Boolean(projectId)}
                emptyTitle="暂无告警发送记录"
                renderCard={(item) => (
                  <article className="resource-card">
                    <div className="resource-card-head">
                      <h3 className="resource-card-title">{item.event_type}</h3>
                      <DeliveryStatusTag status={item.delivery_status} />
                    </div>
                    <div className="resource-card-meta">
                      <span>{item.request_summary || "—"}</span>
                      <TimeText value={item.sent_at} />
                    </div>
                  </article>
                )}
              />
            ),
          },
        ]}
      />

      <Modal
        title={editingChannel ? `编辑渠道：${editingChannel.name}` : "新建告警渠道"}
        open={channelModalOpen}
        onCancel={() => setChannelModalOpen(false)}
        onOk={() => void handleSaveChannel()}
        confirmLoading={savingChannel}
        okText={editingChannel ? "保存更改" : "创建渠道"}
        destroyOnClose
      >
        <Form form={channelForm} layout="vertical" className="resource-modal-form">
          <Form.Item label="所属项目（不选则创建全局渠道）" name="project_id">
            <Select
              allowClear
              disabled={Boolean(editingChannel)}
              placeholder="留空表示全局渠道"
              options={projects.map((p) => ({ label: p.name, value: p.id }))}
            />
          </Form.Item>
          <Form.Item label="渠道名称" name="name" rules={[{ required: true, message: "请输入渠道名称" }]}>
            <Input maxLength={128} placeholder="例如 核心任务值班飞书群" />
          </Form.Item>
          <Form.Item label="渠道类型" name="channel_type" rules={[{ required: true }]}>
            <Select options={CHANNEL_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item
            label={editingChannel ? "新 Webhook URL（留空保留原配置）" : "Webhook URL"}
            name="url"
            rules={editingChannel ? [] : [{ required: true, message: "请输入 Webhook URL" }]}
          >
            <Input className="ej-mono" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..." />
          </Form.Item>
          <Form.Item label="加签密钥 Secret（可选）" name="secret">
            <Input.Password placeholder="可选：机器人加签密钥" autoComplete="new-password" />
          </Form.Item>
          <Form.Item label="启用渠道" name="enabled" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingRule ? `编辑规则：${editingRule.name}` : "新建告警规则"}
        open={ruleModalOpen}
        onCancel={() => setRuleModalOpen(false)}
        onOk={() => void handleSaveRule()}
        confirmLoading={savingRule}
        okText={editingRule ? "保存更改" : "创建规则"}
        destroyOnClose
      >
        <Form form={ruleForm} layout="vertical" className="resource-modal-form">
          <Form.Item label="所属项目" name="project_id" rules={[{ required: true, message: "请选择所属项目" }]}>
            <Select
              disabled={Boolean(editingRule)}
              options={projects.map((p) => ({ label: p.name, value: p.id }))}
            />
          </Form.Item>
          <Form.Item label="规则名称" name="name" rules={[{ required: true, message: "请输入规则名称" }]}>
            <Input maxLength={128} placeholder="例如 连续失败 2 次告警" />
          </Form.Item>
          <Form.Item label="订阅事件" name="events" rules={[{ required: true, message: "请至少选择一个事件" }]}>
            <Select mode="multiple" options={EVENT_TYPE_OPTIONS} />
          </Form.Item>
          <div className="resource-form-grid-2">
            <Form.Item label="连续失败阈值" name="consecutive_failures" rules={[{ required: true }]}>
              <InputNumber min={1} max={20} className="ej-full-width" />
            </Form.Item>
            <Form.Item label="冷却静默秒数" name="cooldown_seconds" rules={[{ required: true }]}>
              <InputNumber min={0} max={86400} className="ej-full-width" />
            </Form.Item>
          </div>
          <Form.Item label="绑定通知渠道" name="channel_ids" rules={[{ required: true, message: "请选择至少一个通知渠道" }]}>
            <Select
              mode="multiple"
              options={(channelsQuery.data?.records ?? []).map((c) => ({ label: `${c.name} (${c.channel_type})`, value: c.id }))}
            />
          </Form.Item>
          <Form.Item label="启用规则" name="enabled" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
