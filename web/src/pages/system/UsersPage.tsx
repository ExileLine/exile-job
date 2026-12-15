import { App as AntdApp, Button, Form, Input, Modal, Select, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Pencil, Plus, Search } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, systemApi } from "../../api";
import { createClientId } from "../../browser-compat";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { StatusPill } from "../../components/StatusPill";
import { EnabledStatus, TimeText } from "../../components/TimeText";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import type { UserProfile } from "../../types";

export default function UsersPage() {
  const { message } = AntdApp.useApp();
  const { getString, getNumber, updateParams, clearParams } = useDirectoryParams();
  const page = getNumber("page", 1) ?? 1;
  const size = getNumber("size", 20) ?? 20;
  const keyword = getString("keyword");
  const role = getString("role") || undefined;

  const [searchInput, setSearchInput] = useState(keyword);
  const debouncedSearch = useDebouncedValue(searchInput, 300);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<UserProfile | null>(null);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();

  useEffect(() => {
    setSearchInput(keyword);
  }, [keyword]);

  useEffect(() => {
    const trimmed = debouncedSearch.trim();
    if (trimmed !== keyword) {
      updateParams({ keyword: trimmed }, { resetPage: true });
    }
  }, [debouncedSearch, keyword, updateParams]);

  const query = useResourceQuery(
    (signal) => systemApi.listUsers({ page, size, keyword: keyword || undefined, role }, signal),
    [page, size, keyword, role],
  );

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ role: "member", login_type: "single" });
    setModalOpen(true);
  };

  const openEdit = (item: UserProfile) => {
    setEditing(item);
    form.setFieldsValue({
      username: item.username,
      nickname: item.nickname ?? "",
      mail: item.mail ?? "",
      role: item.role,
      login_type: item.login_type ?? "single",
      status: item.status ?? 1,
      password: "",
    });
    setModalOpen(true);
  };

  const handleSave = async () => {
    const values = await form.validateFields();
    setSaving(true);
    try {
      const reqId = createClientId();
      if (editing) {
        await systemApi.updateUser(
          editing.id,
          {
            nickname: values.nickname || null,
            mail: values.mail || null,
            role: values.role,
            login_type: values.login_type,
            status: values.status,
            ...(values.password ? { password: values.password } : {}),
          },
          reqId,
        );
        message.success("用户信息已更新");
      } else {
        await systemApi.createUser(
          {
            username: values.username,
            password: values.password,
            nickname: values.nickname || null,
            mail: values.mail || null,
            role: values.role,
            login_type: values.login_type,
          },
          reqId,
        );
        message.success("用户已创建");
      }
      setModalOpen(false);
      query.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "保存用户失败");
    } finally {
      setSaving(false);
    }
  };

  const columns: ColumnsType<UserProfile> = [
    {
      title: "用户",
      key: "user",
      render: (_, row) => (
        <div className="ej-cell-stack">
          <span className="ej-cell-title">{row.nickname || row.username}</span>
          <span className="ej-code-pill">
            {row.username} (#{row.id})
          </span>
        </div>
      ),
    },
    {
      title: "系统角色",
      dataIndex: "role",
      width: 140,
      render: (val: string) => (
        <StatusPill tone={val === "super_admin" ? "processing" : "default"} label={val === "super_admin" ? "系统管理员" : "普通成员"} />
      ),
    },
    { title: "登录策略", dataIndex: "login_type", width: 110, render: (val: string | null) => <Tag>{val ?? "single"}</Tag> },
    { title: "状态", dataIndex: "status", width: 100, render: (val: number | null) => <EnabledStatus enabled={val === 1} /> },
    { title: "最近登录", dataIndex: "last_login_time", width: 140, render: (val: string | null) => <TimeText value={val} /> },
    {
      title: "操作",
      key: "actions",
      width: 100,
      render: (_, row) => (
        <Button size="small" icon={<Pencil size={12} />} onClick={() => openEdit(row)}>
          编辑
        </Button>
      ),
    },
  ];

  const items = query.data?.records ?? [];
  const total = query.data?.total ?? 0;

  return (
    <div className="resource-page">
      <PageHeader
        title="用户管理"
        subtitle="管理系统账号、全局管理员角色与账号启停状态（禁用或重置密码会立即吊销活跃会话）"
        actions={
          <Button type="primary" icon={<Plus size={15} />} onClick={openCreate}>
            新建用户
          </Button>
        }
      />

      <ResourceToolbar
        total={total}
        refreshing={query.refreshing}
        onRefresh={query.reload}
        filters={
          <>
            <Input
              allowClear
              prefix={<Search size={14} aria-hidden="true" />}
              className="ej-filter-search"
              placeholder="搜索用户名或昵称"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              aria-label="搜索用户"
            />
            <Select
              allowClear
              className="ej-filter-select-wide"
              placeholder="系统角色"
              value={role}
              options={[
                { label: "系统管理员 (super_admin)", value: "super_admin" },
                { label: "普通成员 (member)", value: "member" },
              ]}
              onChange={(val) => updateParams({ role: val }, { resetPage: true })}
              aria-label="按角色筛选用户"
            />
          </>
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
        hasFilters={Boolean(keyword || role)}
        emptyTitle="暂无系统用户"
        onClearFilters={() => {
          setSearchInput("");
          clearParams(["keyword", "role"]);
        }}
        page={page}
        pageSize={size}
        total={total}
        onPageChange={(nextPage, nextSize) => updateParams({ page: nextPage, size: nextSize })}
        renderCard={(item) => (
          <article className="resource-card">
            <div className="resource-card-head">
              <h3 className="resource-card-title">{item.nickname || item.username}</h3>
              <EnabledStatus enabled={item.status === 1} />
            </div>
            <div className="resource-card-meta">
              <span className="ej-code-pill">
                {item.username} (#{item.id})
              </span>
              <span>角色：{item.role}</span>
            </div>
            <div className="resource-card-actions">
              <Button size="small" icon={<Pencil size={12} />} onClick={() => openEdit(item)}>
                编辑
              </Button>
            </div>
          </article>
        )}
      />

      <Modal
        title={editing ? `编辑用户：${editing.username}` : "新建系统用户"}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleSave()}
        confirmLoading={saving}
        okText={editing ? "保存更改" : "创建用户"}
        destroyOnClose
      >
        <Form form={form} layout="vertical" className="resource-modal-form">
          <Form.Item label="用户名" name="username" rules={[{ required: true, message: "请输入用户名" }]}>
            <Input disabled={Boolean(editing)} maxLength={128} />
          </Form.Item>
          <Form.Item
            label={editing ? "重置密码（留空则不修改）" : "初始密码（至少 8 位）"}
            name="password"
            rules={
              editing
                ? [{ min: 8, message: "密码至少 8 位" }]
                : [
                    { required: true, message: "请输入初始密码" },
                    { min: 8, message: "密码至少 8 位" },
                  ]
            }
          >
            <Input.Password maxLength={128} autoComplete="new-password" />
          </Form.Item>
          <div className="resource-form-grid-2">
            <Form.Item label="昵称" name="nickname">
              <Input maxLength={128} />
            </Form.Item>
            <Form.Item label="邮箱" name="mail">
              <Input maxLength={191} />
            </Form.Item>
          </div>
          <div className="resource-form-grid-2">
            <Form.Item label="系统角色" name="role" rules={[{ required: true }]}>
              <Select
                options={[
                  { label: "普通成员 (member)", value: "member" },
                  { label: "系统管理员 (super_admin)", value: "super_admin" },
                ]}
              />
            </Form.Item>
            <Form.Item label="登录并发模式" name="login_type" rules={[{ required: true }]}>
              <Select
                options={[
                  { label: "单端登录（互踢）", value: "single" },
                  { label: "多端并存", value: "many" },
                ]}
              />
            </Form.Item>
          </div>
          {editing ? (
            <Form.Item label="账号状态" name="status" rules={[{ required: true }]}>
              <Select
                options={[
                  { label: "启用", value: 1 },
                  { label: "禁用", value: 0 },
                ]}
              />
            </Form.Item>
          ) : null}
        </Form>
      </Modal>
    </div>
  );
}
