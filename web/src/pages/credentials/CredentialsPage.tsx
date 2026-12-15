import { App as AntdApp, Button, Form, Input, Modal, Popconfirm, Select, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Copy, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError, credentialsApi } from "../../api";
import { copyText, createClientId, formatNumber } from "../../browser-compat";
import { PageHeader, ResourceCollection, ResourceToolbar } from "../../components/ResourcePage";
import { TimeText } from "../../components/TimeText";
import { useDebouncedValue } from "../../hooks/useDebouncedValue";
import { useDirectoryParams } from "../../hooks/useDirectoryParams";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import { useProjects } from "../../projects-context";
import type { CredentialItem, CredentialType } from "../../types";

const SECRET_TYPE_OPTIONS: { label: string; value: CredentialType }[] = [
  { label: "API Token", value: "api_token" },
  { label: "Basic Auth", value: "basic_auth" },
  { label: "Webhook Secret", value: "webhook_secret" },
  { label: "通用密钥", value: "generic" },
];

export default function CredentialsPage() {
  const { message } = AntdApp.useApp();
  const { projects, projectMap } = useProjects();
  const { getString, getNumber, updateParams, clearParams } = useDirectoryParams();
  const page = getNumber("page", 1) ?? 1;
  const size = getNumber("size", 20) ?? 20;
  const projectId = getNumber("project_id");
  const keyword = getString("keyword");
  const secretType = getString("secret_type") || undefined;

  const [searchInput, setSearchInput] = useState(keyword);
  const debouncedSearch = useDebouncedValue(searchInput, 300);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<CredentialItem | null>(null);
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

  const credsQuery = useResourceQuery(
    (signal) =>
      credentialsApi.list(
        {
          page,
          size,
          project_id: projectId,
          keyword: keyword || undefined,
          secret_type: secretType,
        },
        signal,
      ),
    [page, size, projectId, keyword, secretType],
  );

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({
      secret_type: "api_token",
      project_id: projectId ?? projects[0]?.id,
    });
    setModalOpen(true);
  };

  const openEdit = (item: CredentialItem) => {
    setEditing(item);
    form.setFieldsValue({
      project_id: item.project_id,
      key: item.key,
      name: item.name,
      secret_type: item.secret_type,
      description: item.description ?? "",
      value: "",
    });
    setModalOpen(true);
  };

  const handleSave = async () => {
    const values = await form.validateFields();
    setSaving(true);
    try {
      const reqId = createClientId();
      if (editing) {
        await credentialsApi.update(
          editing.id,
          {
            name: values.name,
            secret_type: values.secret_type,
            description: values.description || null,
            ...(values.value ? { value: values.value } : {}),
          },
          reqId,
        );
        message.success(values.value ? "凭据已安全轮换并更新" : "凭据信息已更新");
      } else {
        await credentialsApi.create(
          {
            project_id: values.project_id,
            key: values.key,
            name: values.name,
            secret_type: values.secret_type,
            value: values.value,
            description: values.description || null,
          },
          reqId,
        );
        message.success("凭据已加密保存");
      }
      setModalOpen(false);
      credsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "保存凭据失败，请检查表单后重试");
    } finally {
      setSaving(false);
    }
  };

  const handleCopyPlaceholder = async (placeholder: string) => {
    const ok = await copyText(placeholder);
    if (ok) {
      message.success(`已复制占位符 ${placeholder}`);
    } else {
      message.warning("浏览器禁止自动复制，请手动选择复制");
    }
  };

  const handleDelete = async (item: CredentialItem) => {
    try {
      await credentialsApi.remove(item.id, createClientId());
      message.success(`已删除凭据 ${item.key}`);
      credsQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "删除凭据失败");
    }
  };

  const columns: ColumnsType<CredentialItem> = [
    {
      title: "凭据名称",
      dataIndex: "name",
      render: (_, item) => {
        const project = projectMap.get(item.project_id);
        return (
          <div className="ej-cell-stack">
            <span className="ej-cell-title">{item.name}</span>
            <div className="ej-table-actions">
              <span className="ej-code-pill">{item.placeholder}</span>
              {project ? <span className="ej-cell-muted">{project.name}</span> : null}
            </div>
          </div>
        );
      },
    },
    {
      title: "类型",
      dataIndex: "secret_type",
      width: 130,
      render: (val: string) => <Tag>{val}</Tag>,
    },
    {
      title: "脱敏预览",
      dataIndex: "masked_preview",
      width: 130,
      render: (val: string) => <span className="ej-mono">{val}</span>,
    },
    {
      title: "引用任务",
      dataIndex: "reference_count",
      width: 96,
      render: (val: number) => <span className="ej-tabular">{formatNumber(val)}</span>,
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
      width: 260,
      render: (_, item) => (
        <div className="ej-table-actions">
          <Button size="small" icon={<Copy size={12} />} onClick={() => void handleCopyPlaceholder(item.placeholder)}>
            复制占位符
          </Button>
          <Button size="small" icon={<Pencil size={12} />} onClick={() => openEdit(item)}>
            轮换/编辑
          </Button>
          <Popconfirm
            title={`确认删除凭据“${item.key}”？`}
            description="若仍有任务引用该凭据，服务端会拒绝删除。"
            okText="删除凭据"
            okButtonProps={{ danger: true }}
            onConfirm={() => void handleDelete(item)}
          >
            <Button size="small" danger icon={<Trash2 size={12} />} aria-label={`删除凭据 ${item.key}`}>
              删除
            </Button>
          </Popconfirm>
        </div>
      ),
    },
  ];

  const items = credsQuery.data?.records ?? [];
  const total = credsQuery.data?.total ?? 0;

  return (
    <div className="resource-page">
      <PageHeader
        title="凭据管理"
        subtitle="可选安全保险箱：明文加密落库永不回显，任务中使用 {{secret.<key>}} 引用并在运行期自动注入与脱敏"
        actions={
          <Button type="primary" icon={<Plus size={15} />} onClick={openCreate}>
            新建凭据
          </Button>
        }
      />

      <ResourceToolbar
        total={total}
        refreshing={credsQuery.refreshing}
        onRefresh={credsQuery.reload}
        filters={
          <>
            <Input
              allowClear
              prefix={<Search size={14} aria-hidden="true" />}
              className="ej-filter-search"
              placeholder="搜索凭据键或名称"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              aria-label="搜索凭据"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="所属项目"
              value={projectId}
              options={projects.map((p) => ({ label: p.name, value: p.id }))}
              onChange={(val) => updateParams({ project_id: val }, { resetPage: true })}
              aria-label="按项目筛选凭据"
            />
            <Select
              allowClear
              className="ej-filter-select"
              placeholder="凭据类型"
              value={secretType}
              options={SECRET_TYPE_OPTIONS}
              onChange={(val) => updateParams({ secret_type: val }, { resetPage: true })}
              aria-label="按类型筛选凭据"
            />
          </>
        }
      />

      <ResourceCollection
        items={items}
        rowKey={(item) => item.id}
        columns={columns}
        initialLoading={credsQuery.initialLoading}
        refreshing={credsQuery.refreshing}
        error={credsQuery.error}
        lastSyncedAt={credsQuery.lastSyncedAt}
        onRetry={credsQuery.reload}
        hasFilters={Boolean(projectId || keyword || secretType)}
        emptyTitle="当前项目下还没有创建凭据"
        emptyAction={
          <Button type="primary" onClick={openCreate}>
            新建凭据
          </Button>
        }
        onClearFilters={() => {
          setSearchInput("");
          clearParams(["project_id", "keyword", "secret_type"]);
        }}
        page={page}
        pageSize={size}
        total={total}
        onPageChange={(nextPage, nextSize) => updateParams({ page: nextPage, size: nextSize })}
        renderCard={(item) => (
          <article className="resource-card">
            <div className="resource-card-head">
              <h3 className="resource-card-title">{item.name}</h3>
              <Tag>{item.secret_type}</Tag>
            </div>
            <div className="resource-card-meta">
              <span className="ej-code-pill">{item.placeholder}</span>
              <span>
                预览：<span className="ej-mono">{item.masked_preview}</span> · 引用任务 {formatNumber(item.reference_count)} 个
              </span>
            </div>
            <div className="resource-card-actions">
              <Button size="small" icon={<Copy size={12} />} onClick={() => void handleCopyPlaceholder(item.placeholder)}>
                复制占位符
              </Button>
              <Button size="small" icon={<Pencil size={12} />} onClick={() => openEdit(item)}>
                轮换/编辑
              </Button>
            </div>
          </article>
        )}
      />

      <Modal
        title={editing ? `轮换或编辑凭据：${editing.key}` : "新建项目凭据"}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleSave()}
        confirmLoading={saving}
        okText={editing ? "保存更改" : "加密保存"}
        destroyOnClose
      >
        <Form form={form} layout="vertical" className="resource-modal-form">
          <Form.Item label="所属项目" name="project_id" rules={[{ required: true, message: "请选择所属项目" }]}>
            <Select
              disabled={Boolean(editing)}
              placeholder="请选择所属项目"
              options={projects.map((p) => ({ label: p.name, value: p.id }))}
            />
          </Form.Item>
          <Form.Item
            label="凭据引用键 (key)"
            name="key"
            rules={[
              { required: true, message: "请输入凭据引用键" },
              { pattern: /^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/, message: "仅支持字母、数字、点、下划线和短横线" },
            ]}
          >
            <Input className="ej-mono" disabled={Boolean(editing)} maxLength={64} placeholder="例如 erp_api_token" />
          </Form.Item>
          <Form.Item label="显示名称" name="name" rules={[{ required: true, message: "请输入凭据名称" }]}>
            <Input maxLength={128} placeholder="例如 ERP 接口访问令牌" />
          </Form.Item>
          <Form.Item label="凭据类型" name="secret_type" rules={[{ required: true }]}>
            <Select options={SECRET_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item
            label={editing ? "新凭据明文值（留空则不轮换原值）" : "凭据明文值（提交后不可再次查看）"}
            name="value"
            rules={editing ? [] : [{ required: true, message: "请输入凭据明文值" }]}
          >
            <Input.Password maxLength={8192} placeholder="请输入密钥或令牌明文" autoComplete="new-password" />
          </Form.Item>
          <Form.Item label="用途说明" name="description">
            <Input.TextArea rows={2} maxLength={500} placeholder="说明该凭据的使用场景与轮换周期" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
