import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

/** 将目录页的筛选、分页、页签状态同步到 URL 查询参数，支持可分享与返回恢复。 */
export function useDirectoryParams() {
  const [searchParams, setSearchParams] = useSearchParams();

  const getString = useCallback((key: string, fallback = ""): string => searchParams.get(key) ?? fallback, [searchParams]);

  const getNumber = useCallback(
    (key: string, fallback?: number): number | undefined => {
      const raw = searchParams.get(key);
      if (!raw) {
        return fallback;
      }
      const parsed = Number(raw);
      return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
    },
    [searchParams],
  );

  const getBool = useCallback(
    (key: string): boolean | undefined => {
      const raw = searchParams.get(key);
      if (raw === "true") {
        return true;
      }
      if (raw === "false") {
        return false;
      }
      return undefined;
    },
    [searchParams],
  );

  const updateParams = useCallback(
    (patch: Record<string, string | number | boolean | null | undefined>, options?: { resetPage?: boolean }) => {
      const next = new URLSearchParams(searchParams);
      for (const [key, value] of Object.entries(patch)) {
        if (value === undefined || value === null || value === "") {
          next.delete(key);
        } else {
          next.set(key, String(value));
        }
      }
      if (options?.resetPage) {
        next.delete("page");
      }
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const clearParams = useCallback(
    (keys: string[]) => {
      const next = new URLSearchParams(searchParams);
      for (const key of keys) {
        next.delete(key);
      }
      next.delete("page");
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  return useMemo(
    () => ({
      searchParams,
      getString,
      getNumber,
      getBool,
      updateParams,
      clearParams,
    }),
    [searchParams, getString, getNumber, getBool, updateParams, clearParams],
  );
}
