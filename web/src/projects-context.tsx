import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { clearGetCache, projectsApi } from "./api";
import type { ProjectItem } from "./types";

interface ProjectsContextValue {
  projects: ProjectItem[];
  projectMap: ReadonlyMap<number, ProjectItem>;
  loading: boolean;
  refreshProjects: () => Promise<void>;
}

const ProjectsContext = createContext<ProjectsContextValue | null>(null);

/**
 * 登录后全局共享的可见项目目录上下文：
 * - 单次登录会话仅拉取一次项目列表供总览、任务、凭据、执行记录、告警及命令面板复用；
 * - 项目增删改后通过 refreshProjects() 主动刷新缓存。
 */
export function ProjectsProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [loading, setLoading] = useState(true);

  const loadProjects = useCallback(async (forceRefresh = false, signal?: AbortSignal) => {
    if (forceRefresh) {
      clearGetCache();
    }
    setLoading(true);
    try {
      const res = await projectsApi.list({ page: 1, size: 100 }, signal);
      if (!signal?.aborted) {
        setProjects(res.records ?? []);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      // 保留已有缓存，避免偶发网络波动清空下拉选项。
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadProjects(false, controller.signal);
    return () => {
      controller.abort();
    };
  }, [loadProjects]);

  const refreshProjects = useCallback(async () => {
    await loadProjects(true);
  }, [loadProjects]);

  const projectMap = useMemo(() => {
    const map = new Map<number, ProjectItem>();
    for (const item of projects) {
      map.set(item.id, item);
    }
    return map;
  }, [projects]);

  const value = useMemo(
    () => ({
      projects,
      projectMap,
      loading,
      refreshProjects,
    }),
    [projects, projectMap, loading, refreshProjects],
  );

  return <ProjectsContext.Provider value={value}>{children}</ProjectsContext.Provider>;
}

/** 读取当前用户可见项目缓存与项目 ID -> 项目信息映射。 */
export function useProjects(): ProjectsContextValue {
  const ctx = useContext(ProjectsContext);
  if (!ctx) {
    throw new Error("useProjects 必须在 ProjectsProvider 内部使用");
  }
  return ctx;
}
