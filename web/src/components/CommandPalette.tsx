import { Modal } from "antd";
import { AlertTriangle, FolderKanban, Moon, Plus, Search, Sun } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth-context";
import { APP_ROUTES } from "../layout/app-routes";
import { useProjects } from "../projects-context";
import { useTheme } from "../ThemeProvider";

interface CommandItem {
  id: string;
  group: "页面导航" | "快捷操作" | "按项目筛任务";
  label: string;
  hint: string;
  keywords: string;
  icon: ReactNode;
  run: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
}

/** 全局 ⌘K / Ctrl+K 命令面板：支持页面跳转、快捷新建、切换深浅主题与按缓存项目直达任务。 */
export function CommandPalette({ open, onClose }: CommandPaletteProps) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { projects } = useProjects();
  const { resolvedTheme, toggleTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const isAdmin = user?.role === "super_admin";

  const allItems = useMemo<CommandItem[]>(() => {
    const items: CommandItem[] = [];

    for (const route of APP_ROUTES) {
      if (route.hideInNav || (route.adminOnly && !isAdmin)) {
        continue;
      }
      const Icon = route.icon;
      items.push({
        id: `nav:${route.path}`,
        group: "页面导航",
        label: route.navLabel || route.title,
        hint: route.path,
        keywords: `${route.title} ${route.navLabel ?? ""} ${route.path}`,
        icon: Icon ? <Icon size={15} aria-hidden="true" /> : null,
        run: () => navigate(route.path),
      });
    }

    items.push(
      {
        id: "action:new-job",
        group: "快捷操作",
        label: "新建定时任务",
        hint: "/jobs/new",
        keywords: "新建 创建 任务 job cron command http",
        icon: <Plus size={15} aria-hidden="true" />,
        run: () => navigate("/jobs/new"),
      },
      {
        id: "action:failed-runs",
        group: "快捷操作",
        label: "查看失败执行记录",
        hint: "/runs?run_status=failed",
        keywords: "失败 错误 异常 failed runs 日志",
        icon: <AlertTriangle size={15} aria-hidden="true" />,
        run: () => navigate("/runs?run_status=failed"),
      },
      {
        id: "action:toggle-theme",
        group: "快捷操作",
        label: resolvedTheme === "dark" ? "切换到浅色主题" : "切换到深色主题",
        hint: "外观",
        keywords: "主题 深色 浅色 dark light theme",
        icon: resolvedTheme === "dark" ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />,
        run: () => toggleTheme(),
      },
    );

    for (const project of projects) {
      items.push({
        id: `project:${project.id}`,
        group: "按项目筛任务",
        label: `${project.name} (${project.code})`,
        hint: "查看任务",
        keywords: `项目 project ${project.name} ${project.code}`,
        icon: <FolderKanban size={15} aria-hidden="true" />,
        run: () => navigate(`/jobs?project_id=${project.id}`),
      });
    }

    return items;
  }, [isAdmin, navigate, projects, resolvedTheme, toggleTheme]);

  const filtered = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) {
      return allItems;
    }
    return allItems.filter(
      (item) =>
        item.label.toLowerCase().includes(trimmed) ||
        item.keywords.toLowerCase().includes(trimmed) ||
        item.hint.toLowerCase().includes(trimmed),
    );
  }, [allItems, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      window.setTimeout(() => {
        inputRef.current?.focus();
      }, 20);
    }
  }, [open]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  const executeItem = (item: CommandItem | undefined) => {
    if (!item) {
      return;
    }
    onClose();
    item.run();
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((prev) => (filtered.length === 0 ? 0 : (prev + 1) % filtered.length));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((prev) => (filtered.length === 0 ? 0 : (prev - 1 + filtered.length) % filtered.length));
    } else if (event.key === "Enter") {
      event.preventDefault();
      executeItem(filtered[activeIndex]);
    }
  };

  const grouped = useMemo(() => {
    const groups: { name: CommandItem["group"]; items: { item: CommandItem; flatIndex: number }[] }[] = [];
    const map = new Map<CommandItem["group"], { item: CommandItem; flatIndex: number }[]>();
    filtered.forEach((item, flatIndex) => {
      const list = map.get(item.group) ?? [];
      list.push({ item, flatIndex });
      map.set(item.group, list);
    });
    for (const [name, items] of map.entries()) {
      groups.push({ name, items });
    }
    return groups;
  }, [filtered]);

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      closable={false}
      width={540}
      className="ej-cmd-modal"
      destroyOnClose
    >
      <div className="ej-cmd-wrap">
        <div className="ej-cmd-input-row">
          <Search size={16} aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            className="ej-cmd-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="搜索页面、项目或快捷操作..."
            aria-label="全局命令搜索"
          />
          <span className="ej-cmd-kbd">ESC</span>
        </div>

        <div className="ej-cmd-list" role="listbox" aria-label="快捷跳转列表">
          {grouped.length === 0 ? (
            <div className="ej-cmd-empty">未找到匹配项，试试输入“任务”、“凭据”或“日志”</div>
          ) : (
            grouped.map((group) => (
              <div key={group.name}>
                <div className="ej-cmd-group-label">{group.name}</div>
                {group.items.map(({ item, flatIndex }) => (
                  <button
                    key={item.id}
                    type="button"
                    role="option"
                    aria-selected={flatIndex === activeIndex}
                    className={flatIndex === activeIndex ? "ej-cmd-item is-active" : "ej-cmd-item"}
                    onMouseEnter={() => setActiveIndex(flatIndex)}
                    onClick={() => executeItem(item)}
                  >
                    <span className="ej-cmd-item-left">
                      {item.icon}
                      <span>{item.label}</span>
                    </span>
                    <span className="ej-cmd-item-hint ej-mono">{item.hint}</span>
                  </button>
                ))}
              </div>
            ))
          )}
        </div>

        <div className="ej-cmd-footer">
          <span>↑ ↓ 选择 · Enter 跳转</span>
          <span className="ej-mono">⌘K / Ctrl+K</span>
        </div>
      </div>
    </Modal>
  );
}
