import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, clearGetCache } from "../api";

export interface ResourceQueryOptions {
  enabled?: boolean;
}

export interface ResourceQueryState<T> {
  data: T | null;
  initialLoading: boolean;
  refreshing: boolean;
  error: ApiError | null;
  lastSyncedAt: Date | null;
  reload: () => void;
}

/**
 * 目录与详情通用读取 Hook：
 * - 使用递增请求序号 + AbortController 丢弃迟到响应，防止竞态覆盖；
 * - 支持 enabled 条件按需触发，避免隐藏标签页或未选择上下文时盲目发请求；
 * - 显式 reload() 先清空短时合并缓存，确保手动刷新实时触达服务端；
 * - 遇到 401/403 时立即清除已显示的敏感数据。
 */
export function useResourceQuery<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[],
  options: ResourceQueryOptions = {},
): ResourceQueryState<T> {
  const { enabled = true } = options;
  const [data, setData] = useState<T | null>(null);
  const [initialLoading, setInitialLoading] = useState(enabled);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const seqRef = useRef(0);
  const hasLoadedRef = useRef(false);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const reload = useCallback(() => {
    clearGetCache();
    setReloadTick((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!enabled) {
      setInitialLoading(false);
      setRefreshing(false);
      return;
    }

    const reqSeq = ++seqRef.current;
    const controller = new AbortController();

    if (hasLoadedRef.current) {
      setRefreshing(true);
    } else {
      setInitialLoading(true);
    }

    const execute = async () => {
      try {
        const result = await fetcherRef.current(controller.signal);
        if (seqRef.current !== reqSeq || controller.signal.aborted) {
          return;
        }
        hasLoadedRef.current = true;
        setData(result);
        setError(null);
        setLastSyncedAt(new Date());
      } catch (err) {
        if (seqRef.current !== reqSeq || controller.signal.aborted) {
          return;
        }
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        const apiErr = err instanceof ApiError ? err : new ApiError("数据加载失败，请稍后重试", 0, 0);
        if (apiErr.status === 401 || apiErr.status === 403) {
          // 权限失效时先清空已展示的数据，再展示错误反馈。
          setData(null);
          hasLoadedRef.current = false;
        }
        setError(apiErr);
      } finally {
        if (seqRef.current === reqSeq) {
          setInitialLoading(false);
          setRefreshing(false);
        }
      }
    };

    void execute();
    return () => {
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled, reloadTick]);

  return {
    data,
    initialLoading,
    refreshing,
    error,
    lastSyncedAt,
    reload,
  };
}
