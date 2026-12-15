import { Button, Dropdown, Input, Tooltip, type MenuProps } from "antd";
import { Code2, KeyRound, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import type { CredentialItem } from "../types";

export interface KeyValueEntry {
  key: string;
  value: string;
}

/** 将后端对象转换为可视化键值对列表。 */
export function recordToKeyValueEntries(record: unknown): KeyValueEntry[] {
  if (!record || typeof record !== "object" || Array.isArray(record)) {
    return [];
  }
  return Object.entries(record as Record<string, unknown>).map(([k, v]) => ({
    key: k,
    value: typeof v === "string" ? v : JSON.stringify(v),
  }));
}

/** 将可视化键值对列表转换为提交给后端的对象。 */
export function keyValueEntriesToRecord(entries?: KeyValueEntry[]): Record<string, string> {
  const result: Record<string, string> = {};
  for (const item of entries ?? []) {
    const trimmedKey = (item.key || "").trim();
    if (!trimmedKey) {
      continue;
    }
    result[trimmedKey] = item.value ?? "";
  }
  return result;
}

interface KeyValueEditorProps {
  value?: KeyValueEntry[];
  onChange?: (next: KeyValueEntry[]) => void;
  addLabel: string;
  keyPlaceholder: string;
  valuePlaceholder: string;
  hint?: string;
  credentials?: CredentialItem[];
}

/**
 * 键值对可视化编辑器：
 * - 默认提供逐行 Key/Value 输入与一键插入项目凭据 `{{secret.xxx}}`；
 * - 支持按需切换至原始 JSON 文本模式，满足批量粘贴与高级场景。
 */
export function KeyValueEditor({
  value = [],
  onChange,
  addLabel,
  keyPlaceholder,
  valuePlaceholder,
  hint,
  credentials = [],
}: KeyValueEditorProps) {
  const [jsonMode, setJsonMode] = useState(false);
  const [jsonText, setJsonText] = useState("");
  const [jsonError, setJsonError] = useState<string | null>(null);

  const emit = (next: KeyValueEntry[]) => {
    onChange?.(next);
  };

  const handleToggleMode = () => {
    if (!jsonMode) {
      const obj = keyValueEntriesToRecord(value);
      setJsonText(Object.keys(obj).length > 0 ? JSON.stringify(obj, null, 2) : "{}");
      setJsonError(null);
      setJsonMode(true);
      return;
    }
    if (!jsonText.trim()) {
      emit([]);
      setJsonError(null);
      setJsonMode(false);
      return;
    }
    try {
      const parsed = JSON.parse(jsonText) as unknown;
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setJsonError("必须为合法 JSON 对象，例如 {\"KEY\": \"VALUE\"}");
        return;
      }
      emit(recordToKeyValueEntries(parsed));
      setJsonError(null);
      setJsonMode(false);
    } catch (err) {
      setJsonError(err instanceof Error ? `JSON 格式无效：${err.message}` : "JSON 格式无效");
    }
  };

  const handleJsonChange = (raw: string) => {
    setJsonText(raw);
    if (!raw.trim()) {
      setJsonError(null);
      emit([]);
      return;
    }
    try {
      const parsed = JSON.parse(raw) as unknown;
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setJsonError("必须为合法 JSON 对象");
        return;
      }
      setJsonError(null);
      emit(recordToKeyValueEntries(parsed));
    } catch {
      setJsonError("JSON 语法尚未完整，补全后将自动同步");
    }
  };

  const handleAddRow = () => {
    emit([...value, { key: "", value: "" }]);
  };

  const handleUpdateRow = (index: number, patch: Partial<KeyValueEntry>) => {
    const next = value.map((row, idx) => (idx === index ? { ...row, ...patch } : row));
    emit(next);
  };

  const handleRemoveRow = (index: number) => {
    emit(value.filter((_, idx) => idx !== index));
  };

  const buildSecretMenu = (rowIndex: number): MenuProps["items"] =>
    credentials.map((cred) => ({
      key: cred.key,
      label: `${cred.name} (${cred.placeholder})`,
      onClick: () => {
        const currentVal = value[rowIndex]?.value ?? "";
        const nextVal = currentVal ? `${currentVal}${cred.placeholder}` : cred.placeholder;
        handleUpdateRow(rowIndex, { value: nextVal });
      },
    }));

  return (
    <div className="ej-kv-editor">
      <div className="ej-kv-toolbar">
        <span className="ej-kv-hint">{hint || "支持使用 {{secret.key}} 引用项目凭据，运行期自动注入并脱敏"}</span>
        <div className="ej-table-actions">
          {!jsonMode ? (
            <Button size="small" icon={<Plus size={13} />} onClick={handleAddRow}>
              {addLabel}
            </Button>
          ) : null}
          <Button size="small" icon={<Code2 size={13} />} onClick={handleToggleMode}>
            {jsonMode ? "切回表单编辑" : "JSON 编辑"}
          </Button>
        </div>
      </div>

      {jsonMode ? (
        <>
          <Input.TextArea
            className="ej-mono"
            rows={4}
            value={jsonText}
            onChange={(e) => handleJsonChange(e.target.value)}
            placeholder='{"KEY": "VALUE"}'
          />
          {jsonError ? <div className="ej-kv-json-error">{jsonError}</div> : null}
        </>
      ) : value.length === 0 ? (
        <div className="ej-kv-hint">暂未配置项，点击“{addLabel}”按需添加（非必填）</div>
      ) : (
        <div className="ej-kv-rows">
          {value.map((row, index) => (
            <div key={index} className="ej-kv-row">
              <Input
                className="ej-mono"
                value={row.key}
                placeholder={keyPlaceholder}
                aria-label={`第 ${index + 1} 项键名`}
                onChange={(e) => handleUpdateRow(index, { key: e.target.value })}
              />
              <Input
                className="ej-mono"
                value={row.value}
                placeholder={valuePlaceholder}
                aria-label={`第 ${index + 1} 项值`}
                onChange={(e) => handleUpdateRow(index, { value: e.target.value })}
              />
              <div className="ej-kv-row-actions">
                {credentials.length > 0 ? (
                  <Dropdown menu={{ items: buildSecretMenu(index) }} trigger={["click"]} placement="bottomRight">
                    <Button size="small" icon={<KeyRound size={12} />}>
                      插入凭据
                    </Button>
                  </Dropdown>
                ) : (
                  <Tooltip title="当前项目尚未配置凭据，可直接在左侧“凭据管理”中按需创建（非必需）">
                    <Button size="small" disabled icon={<KeyRound size={12} />}>
                      凭据
                    </Button>
                  </Tooltip>
                )}
                <Button
                  size="small"
                  danger
                  icon={<Trash2 size={12} />}
                  aria-label={`删除第 ${index + 1} 项`}
                  onClick={() => handleRemoveRow(index)}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
