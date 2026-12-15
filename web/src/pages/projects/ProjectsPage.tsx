import { App as AntdApp, Button, Drawer, Form, Input, Modal, Popconfirm, Select, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Pencil, Plus, Search, Trash2, Users } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, projectsApi } from "../../api";
import { createClientId } from "../../browser-compat";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { TimeText } from "../../components/TimeText";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import { useProjects } from "../../projects-context";
import type { ProjectItem, ProjectMemberItem, ProjectRole } from "../../types";

const PROJECT_ROLE_OPTIONS: { label: string; value: ProjectRole }[] = [
  { label: "维护者 (maintainer)", value: "maintainer" },
  { label: "操作员 (operator)", value: "operator" },
  { label: "只读成员 (viewer)", value: "viewer" },
];

export default function ProjectsPage() {
  const { message } = AntdApp.useApp();
  const { refreshProjects } = useProjects();
  const { getString, getNumber, updateParams, clearParams } = useDirectoryParams();
  const page = getNumber("page", 1) ?? 1;
  const size = getNumber("size", 20) ?? 20;
  const keyword = getString("keyword");

  const [searchInput, setSearchInput] = useState(keyword);
  const debouncedSearch = useDebouncedValue(searchInput, 300);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ProjectItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();

  const [memberDrawerProject, setMemberDrawerProject] = useState<ProjectItem | null>(null);
  const [memberForm] = Form.useForm();
  const [addingMember, setAddingMember] = useState(false);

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
    (signal) => projectsApi.list({ page, size, keyword: keyword || undefined }, signal),
    [page, size, keyword],
  );

  const membersQuery = useResourceQuery(
    (signal) => (memberDrawerProject ? projectsApi.listMembers(memberDrawerProject.id, signal) : Promise.resolve([])),
    [memberDrawerProject?.id],
    { enabled: Boolean(memberDrawerProject) },
  );

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  const openEdit = (item: ProjectItem) => {
    setEditing(item);
    form.setFieldsValue({
      code: item.code,
      name: item.name,
      description: item.description ?? "",
    });
    setModalOpen(true);
  };

  const handleSave = async () => {
    const values = await form.validateFields();
    setSaving(true);
    try {
      const reqId = createClientId();
      if (editing) {
        await projectsApi.update(editing.id, { name: values.name, description: values.description || null }, reqId);
        message.success("项目已更新");
      } else {
        await projectsApi.create({ code: values.code, name: values.name, description: values.description || null }, reqId);
        message.success("项目已创建");
      }
      setModalOpen(false);
      query.reload();
      void refreshProjects();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "保存项目失败，请检查表单输入后重试");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (item: ProjectItem) => {
    try {
      await projectsApi.remove(item.id, createClientId());
      message.success(`已删除项目「${item.name}」`);
      query.reload();
      void refreshProjects();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "删除项目失败，请确认项目下已无活跃任务");
    }
  };

  const handleAddMember = async () => {
    if (!memberDrawerProject) {
      return;
    }
    const values = await memberForm.validateFields();
    setAddingMember(true);
    try {
      await projectsApi.addMember(
        memberDrawerProject.id,
        { user_id: Number(values.user_id), role: values.role },
        createClientId(),
      );
      message.success("已添加项目成员");
      memberForm.resetFields();
      membersQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "添加成员失败，请核对用户 ID");
    } finally {
      setAddingMember(false);
    }
  };

  const handleUpdateMemberRole = async (member: ProjectMemberItem, role: ProjectRole) => {
    if (!memberDrawerProject) {
      return;
    }
    try {
      await projectsApi.updateMember(memberDrawerProject.id, member.user_id, { role }, createClientId());
      message.success("已更新成员角色");
      membersQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "更新角色失败");
    }
  };

  const handleRemoveMember = async (member: ProjectMemberItem) => {
    if (!memberDrawerProject) {
      return;
    }
    try {
      await projectsApi.removeMember(memberDrawerProject.id, member.user_id, createClientId());
      message.success("已移除项目成员");
      membersQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "移除成员失败");
    }
  };

  const columns: ColumnsType<ProjectItem> = [
    {
      title: "项目名称",
      dataIndex: "name",
      render: (_, record) => (
        <div className="ej-cell-stack">
          <span className="ej-cell-title">{record.name}</span>
          <span className="ej-code-pill">{record.code}</span>
        </div>
      ),
    },
    {
      title: "用途描述",
      dataIndex: "description",
      render: (val: string | null) => <span className="ej-cell-muted">{val || "暂无描述"}</span>,
    },
    {
      title: "创建人",
      dataIndex: "creator",
      width: 120,
      render: (val: string | null) => val || "未知",
    },
    {
      title: "更新时间",
      dataIndex: "update_time",
      width: 140,
      render: (val: string | null) => <TimeText value={val} />,
    },
    {
      title: "操作",
      key: "actions",
      width: 220,
      render: (_, record) => (
        <div className="ej-table-actions">
          <Button size="small" icon={<Users size={12} />} onClick={() => setMemberDrawerProject(record)}>
            成员
          </Button>
          <Button size="small" icon={<Pencil size={12} />} onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm
            title={`确认删除项目“${record.name}”？`}
            description="删除前请确保该项目下已无未删除任务，操作不可恢复。"
            okText="删除项目"
            okButtonProps={{ danger: true }}
            onConfirm={() => void handleDelete(record)}
          >
            <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`删除项目 ${record.name}`}>
              删除
            </Button>
          </Popconfirm>
        </div>
      ),
    },
  ];

  const memberColumns: ColumnsType<ProjectMemberItem> = [
    {
      title: "成员",
      key: "user",
      render: (_, row) => (
        <div className="ej-cell-stack">
          <span>{row.nickname || row.username || `用户 #${row.user_id}`}</span>
          <span className="ej-mono ej-cell-muted">ID: {row.user_id}</span>
        </div>
      ),
    },
    {
      title: "项目角色",
      dataIndex: "role",
      render: (role: ProjectRole, row) => (
        <Select
          size="small"
          value={role}
          options={PROJECT_ROLE_OPTIONS}
          onChange={(next) => void handleUpdateMemberRole(row, next)}
          aria-label={`调整成员 ${row.username ?? row.user_id} 角色`}
        />
      ),
    },
    {
      title: "操作",
      key: "remove",
      width: 72,
      render: (_, row) => (
        <Popconfirm title="确认移除该成员？" okText="移除" okButtonProps={{ danger: true }} onConfirm={() => void handleRemoveMember(row)}>
          <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`移除成员 ${row.username ?? row.user_id}`} />
        </Popconfirm>
      ),
    },
  ];

  const items = query.data?.records ?? [];
  const total = query.data?.total ?? 0;

  return (
    <div className="resource-page">
      <PageHeader
        title="项目管理"
        subtitle="以项目作为任务、凭据、告警与成员角色权限的隔离边界"
        actions={
          <Button type="primary" icon={<Plus size={15} />} onClick={openCreate}>
            新建项目
          </Button>
        }
      />

      <ResourceToolbar
        total={total}
        refreshing={query.refreshing}
        onRefresh={query.reload}
        filters={
          <Input
            allowClear
            prefix={<Search size={14} aria-hidden="true" />}
            className="ej-filter-search"
            placeholder="搜索项目编码或名称"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            aria-label="搜索项目"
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
        hasFilters={Boolean(keyword)}
        emptyTitle="还没有创建任何项目"
        emptyAction={
          <Button type="primary" onClick={openCreate}>
            新建项目
          </Button>
        }
        onClearFilters={() => {
          setSearchInput("");
          clearParams(["keyword"]);
        }}
        page={page}
        pageSize={size}
        total={total}
        onPageChange={(nextPage, nextSize) => updateParams({ page: nextPage, size: nextSize })}
        renderCard={(item) => (
          <article className="resource-card">
            <div className="resource-card-head">
              <h3 className="resource-card-title">{item.name}</h3>
              <Tag>{item.code}</Tag>
            </div>
            <div className="resource-card-meta">
              <span>{item.description || "暂无描述"}</span>
              <span>
                更新于 <TimeText value={item.update_time} />
              </span>
            </div>
            <div className="resource-card-actions">
              <Button size="small" icon={<Users size={12} />} onClick={() => setMemberDrawerProject(item)}>
                成员
              </Button>
              <Button size="small" icon={<Pencil size={12} />} onClick={() => openEdit(item)}>
                编辑
              </Button>
              <Popconfirm
                title={`确认删除项目“${item.name}”？`}
                description="删除前请确保项目下无未删除任务。"
                okText="删除项目"
                okButtonProps={{ danger: true }}
                onConfirm={() => void handleDelete(item)}
              >
                <Button size="small" danger icon={<Trash2 size={12} />}>
                  删除
                </Button>
              </Popconfirm>
            </div>
          </article>
        )}
      />

      <Modal
        title={editing ? `编辑项目：${editing.code}` : "新建项目"}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleSave()}
        confirmLoading={saving}
        okText={editing ? "保存更改" : "创建项目"}
        destroyOnClose
      >
        <Form form={form} layout="vertical" className="resource-modal-form">
          <Form.Item
            label="项目编码"
            name="code"
            rules={[
              { required: true, message: "请输入项目唯一编码" },
              { pattern: /^[a-z0-9][a-z0-9_-]*$/, message: "仅支持小写字母、数字、下划线和短横线" },
            ]}
          >
            <Input className="ej-mono" disabled={Boolean(editing)} maxLength={64} placeholder="例如 billing-jobs" />
          </Form.Item>
          <Form.Item label="项目名称" name="name" rules={[{ required: true, message: "请输入项目名称" }]}>
            <Input maxLength={128} placeholder="例如 账单中心任务" />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={3} maxLength={500} placeholder="说明该项目的业务职责范围" />
          </Form.Item>
        </Form>
      </Modal>

      <Drawer
        title={memberDrawerProject ? `项目成员：${memberDrawerProject.name}` : "项目成员"}
        open={Boolean(memberDrawerProject)}
        onClose={() => setMemberDrawerProject(null)}
        width="min(100vw, var(--ej-detail-width))"
      >
        <div className="ej-drawer-section">
          <Form form={memberForm} layout="vertical" onFinish={() => void handleAddMember()}>
            <div className="resource-form-grid-2">
              <Form.Item label="用户 ID" name="user_id" rules={[{ required: true, message: "请输入要添加的用户 ID" }]}>
                <Input type="number" min={1} placeholder="请输入目标用户 ID" />
              </Form.Item>
              <Form.Item label="授予角色" name="role" initialValue="viewer" rules={[{ required: true }]}>
                <Select options={PROJECT_ROLE_OPTIONS} />
              </Form.Item>
            </div>
            <Button type="primary" htmlType="submit" loading={addingMember}>
              添加成员
            </Button>
          </Form>

          <Table<ProjectMemberItem>
            rowKey="id"
            size="small"
            loading={membersQuery.initialLoading || membersQuery.refreshing}
            dataSource={membersQuery.data ?? []}
            columns={memberColumns}
            pagination={false}
          />
        </div>
      </Drawer>
    </div>
  );
}
