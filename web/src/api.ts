/* 统一 HTTP 请求封装、401 刷新重试、SSE 流式日志读取及各领域接口。 */

import { createClientId } from "./browser-compat";
import type {
  AlertChannelItem,
  AlertDeliveryItem,
  AlertRuleItem,
  ApiEnvelope,
  AuditLogItem,
  BuiltinHandlerItem,
  ClusterNodeItem,
  CredentialItem,
  DashboardSummary,
  JobItem,
  PaginatedResult,
  ProjectItem,
  ProjectMemberItem,
  RunItem,
  RunLogItem,
  RunLogsPayload,
  SchedulePreviewResult,
  TokenPayload,
  UserProfile,
} from "./types";

export class ApiError extends Error {
  status: number;
  code: number;
  data: unknown;

  constructor(message: string, status: number, code: number, data?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

let inMemoryAccessToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;
let refreshInFlight: Promise<TokenPayload | null> | null = null;
let lastRefreshAt = 0;
let lastRefreshResult: TokenPayload | null = null;

const GET_COALESCE_MS = 350;
const REFRESH_COALESCE_MS = 400;
const inFlightGets = new Map<string, Promise<unknown>>();
const recentGetCache = new Map<string, { expiresAt: number; data: unknown }>();

/** 清空短时 GET 合并缓存，用于显式刷新、写操作后或登录态切换。 */
export function clearGetCache(): void {
  recentGetCache.clear();
}

function clearRefreshCache(): void {
  lastRefreshAt = 0;
  lastRefreshResult = null;
}

/** 更新保存在内存中的访问令牌（不写入浏览器本地存储）。 */
export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
  clearGetCache();
  if (token === null) {
    clearRefreshCache();
  }
}

/** 读取当前内存中的访问令牌。 */
export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

/** 注册会话失效回调，由 AuthProvider 接入。 */
export function registerUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  query?: Record<string, string | number | boolean | null | undefined>;
  body?: unknown;
  signal?: AbortSignal;
  skipAuthRefresh?: boolean;
  bypassCache?: boolean;
  requestId?: string;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  if (!query) {
    return path;
  }
  const params = new URLSearchParams();
  const sortedKeys = Object.keys(query).sort();
  for (const key of sortedKeys) {
    const value = query[key];
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

function createAbortError(): DOMException {
  return new DOMException("The operation was aborted.", "AbortError");
}

/** 在不中断共享底层请求的前提下响应单个调用方的 AbortSignal。 */
function raceWithSignal<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) {
    return promise;
  }
  if (signal.aborted) {
    return Promise.reject(createAbortError());
  }
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => {
      reject(createAbortError());
    };
    signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener("abort", onAbort);
        resolve(value);
      },
      (err: unknown) => {
        signal.removeEventListener("abort", onAbort);
        reject(err);
      },
    );
  });
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  try {
    const payload = (await response.json()) as ApiEnvelope<unknown>;
    const msg = payload.message || `请求失败（HTTP ${response.status}）`;
    return new ApiError(msg, response.status, payload.code ?? response.status, payload.data);
  } catch {
    return new ApiError(`服务响应异常（HTTP ${response.status}），请稍后重试`, response.status, response.status);
  }
}

/** 通过 HttpOnly Cookie 单飞刷新会话令牌（附带短时防重窗口避免 StrictMode 双发）。 */
export async function refreshSessionToken(): Promise<TokenPayload | null> {
  if (refreshInFlight) {
    return refreshInFlight;
  }
  if (lastRefreshAt > 0 && Date.now() - lastRefreshAt < REFRESH_COALESCE_MS) {
    return lastRefreshResult;
  }
  refreshInFlight = (async () => {
    try {
      const response = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-Request-Id": createClientId(),
        },
        body: JSON.stringify({}),
      });
      if (!response.ok) {
        lastRefreshResult = null;
        lastRefreshAt = Date.now();
        return null;
      }
      const envelope = (await response.json()) as ApiEnvelope<TokenPayload>;
      if (!envelope.data?.access_token) {
        lastRefreshResult = null;
        lastRefreshAt = Date.now();
        return null;
      }
      setAccessToken(envelope.data.access_token);
      lastRefreshResult = envelope.data;
      lastRefreshAt = Date.now();
      return envelope.data;
    } catch {
      lastRefreshResult = null;
      lastRefreshAt = Date.now();
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

/** 平台唯一 HTTP 请求出口：统一鉴权头、单飞 GET 去重、401 刷新重试与错误归一化。 */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", query, body, signal, skipAuthRefresh = false, bypassCache = false, requestId } = options;
  const url = buildUrl(path, query);

  const runFetch = async (fetchSignal?: AbortSignal): Promise<T> => {
    const execute = async (): Promise<Response> => {
      const headers: Record<string, string> = {
        "X-Request-Id": requestId || createClientId(),
      };
      if (body !== undefined) {
        headers["Content-Type"] = "application/json";
      }
      if (inMemoryAccessToken) {
        headers.Authorization = `Bearer ${inMemoryAccessToken}`;
      }
      return fetch(url, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        credentials: "include",
        signal: fetchSignal,
      });
    };

    let response: Response;
    try {
      response = await execute();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        throw err;
      }
      throw new ApiError("网络连接中断或服务暂不可达，请检查网络后重试", 0, 0);
    }

    if (response.status === 401 && !skipAuthRefresh && !path.startsWith("/api/v1/auth/login") && !path.startsWith("/api/v1/auth/refresh")) {
      const refreshed = await refreshSessionToken();
      if (refreshed) {
        response = await execute();
      } else {
        setAccessToken(null);
        unauthorizedHandler?.();
        throw await parseErrorResponse(response);
      }
    }

    if (!response.ok) {
      const apiErr = await parseErrorResponse(response);
      if (response.status === 401 && !skipAuthRefresh) {
        setAccessToken(null);
        unauthorizedHandler?.();
      }
      throw apiErr;
    }

    const envelope = (await response.json()) as ApiEnvelope<T>;
    return envelope.data as T;
  };

  if (method === "GET" && !bypassCache) {
    if (signal?.aborted) {
      throw createAbortError();
    }
    const cacheKey = `${url}::${inMemoryAccessToken ?? ""}`;
    const cached = recentGetCache.get(cacheKey);
    if (cached && cached.expiresAt > Date.now()) {
      return cached.data as T;
    }
    const existing = inFlightGets.get(cacheKey);
    if (existing) {
      return raceWithSignal(existing as Promise<T>, signal);
    }

    // 共享 GET 不绑定单个调用方的 AbortSignal，避免 StrictMode 模拟卸载中断同源请求。
    const sharedPromise = runFetch(undefined)
      .then((data) => {
        recentGetCache.set(cacheKey, { expiresAt: Date.now() + GET_COALESCE_MS, data });
        return data;
      })
      .finally(() => {
        inFlightGets.delete(cacheKey);
      });

    inFlightGets.set(cacheKey, sharedPromise);
    return raceWithSignal(sharedPromise, signal);
  }

  try {
    return await runFetch(signal);
  } finally {
    if (method !== "GET") {
      clearGetCache();
      if (path.startsWith("/api/v1/auth/login") || path.startsWith("/api/v1/auth/logout")) {
        clearRefreshCache();
      }
    }
  }
}

/** 基于 Fetch ReadableStream 订阅执行日志 SSE，避免将访问令牌写入 URL。 */
export async function streamRunLogs(
  runId: string,
  afterSeq: number,
  handlers: {
    onLog: (item: RunLogItem) => void;
    onStatus: (status: { run_status: string; is_terminal: boolean; next_seq: number }) => void;
  },
  signal?: AbortSignal,
): Promise<void> {
  const headers: Record<string, string> = {
    Accept: "text/event-stream",
    "X-Request-Id": createClientId(),
  };
  if (inMemoryAccessToken) {
    headers.Authorization = `Bearer ${inMemoryAccessToken}`;
  }
  const response = await fetch(`/api/v1/runs/${encodeURIComponent(runId)}/logs/stream?after_seq=${afterSeq}`, {
    method: "GET",
    headers,
    credentials: "include",
    signal,
  });
  if (!response.ok || !response.body) {
    throw await parseErrorResponse(response);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      const lines = frame.split("\n");
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length === 0) {
        continue;
      }
      try {
        const parsed = JSON.parse(dataLines.join("\n")) as unknown;
        if (eventName === "log" && parsed && typeof parsed === "object") {
          handlers.onLog(parsed as RunLogItem);
        } else if (eventName === "status" && parsed && typeof parsed === "object") {
          handlers.onStatus(parsed as { run_status: string; is_terminal: boolean; next_seq: number });
        }
      } catch {
        // 忽略格式异常的心跳帧。
      }
    }
  }
}

/* ==================== 领域 API 聚合 ==================== */

export const authApi = {
  login: (username: string, password: string) =>
    request<TokenPayload>("/api/v1/auth/login", {
      method: "POST",
      body: { username, password },
      skipAuthRefresh: true,
    }),
  logout: () => request<void>("/api/v1/auth/logout", { method: "POST" }),
  me: (signal?: AbortSignal) => request<UserProfile>("/api/v1/auth/me", { signal }),
};

export const dashboardApi = {
  summary: (projectId?: number | null, signal?: AbortSignal) =>
    request<DashboardSummary>("/api/v1/dashboard/summary", {
      query: { project_id: projectId ?? undefined },
      signal,
    }),
};

export const projectsApi = {
  list: (query: { page?: number; size?: number; keyword?: string }, signal?: AbortSignal) =>
    request<PaginatedResult<ProjectItem>>("/api/v1/projects", { query, signal }),
  create: (body: { code: string; name: string; description?: string | null; remark?: string | null }, requestId?: string) =>
    request<ProjectItem>("/api/v1/projects", { method: "POST", body, requestId }),
  update: (id: number, body: { name?: string; description?: string | null; remark?: string | null }, requestId?: string) =>
    request<ProjectItem>(`/api/v1/projects/${id}`, { method: "PUT", body, requestId }),
  remove: (id: number, requestId?: string) =>
    request<void>(`/api/v1/projects/${id}`, { method: "DELETE", requestId }),
  listMembers: (projectId: number, signal?: AbortSignal) =>
    request<ProjectMemberItem[]>(`/api/v1/projects/${projectId}/members`, { signal }),
  addMember: (projectId: number, body: { user_id: number; role: string }, requestId?: string) =>
    request<ProjectMemberItem>(`/api/v1/projects/${projectId}/members`, { method: "POST", body, requestId }),
  updateMember: (projectId: number, userId: number, body: { role: string }, requestId?: string) =>
    request<ProjectMemberItem>(`/api/v1/projects/${projectId}/members/${userId}`, { method: "PUT", body, requestId }),
  removeMember: (projectId: number, userId: number, requestId?: string) =>
    request<void>(`/api/v1/projects/${projectId}/members/${userId}`, { method: "DELETE", requestId }),
};

export const jobsApi = {
  list: (
    query: {
      page?: number;
      size?: number;
      project_id?: number;
      keyword?: string;
      enabled?: boolean;
      trigger_type?: string;
      executor_type?: string;
      tag?: string;
    },
    signal?: AbortSignal,
  ) => request<PaginatedResult<JobItem>>("/api/v1/jobs", { query, signal }),
  detail: (jobId: number, signal?: AbortSignal) => request<JobItem>(`/api/v1/jobs/${jobId}`, { signal }),
  create: (body: Record<string, unknown>, requestId?: string) =>
    request<JobItem>("/api/v1/jobs", { method: "POST", body, requestId }),
  update: (jobId: number, body: Record<string, unknown>, requestId?: string) =>
    request<JobItem>(`/api/v1/jobs/${jobId}`, { method: "PUT", body, requestId }),
  remove: (jobId: number, requestId?: string) =>
    request<void>(`/api/v1/jobs/${jobId}`, { method: "DELETE", requestId }),
  enable: (jobId: number, requestId?: string) =>
    request<JobItem>(`/api/v1/jobs/${jobId}/enable`, { method: "POST", requestId }),
  disable: (jobId: number, requestId?: string) =>
    request<JobItem>(`/api/v1/jobs/${jobId}/disable`, { method: "POST", requestId }),
  trigger: (jobId: number, body?: { ignore_concurrency?: boolean; executor_config_override?: Record<string, unknown> }, requestId?: string) =>
    request<RunItem>(`/api/v1/jobs/${jobId}/trigger`, { method: "POST", body: body ?? {}, requestId }),
  previewSchedule: (body: { trigger_type: string; trigger_config: Record<string, unknown>; timezone: string; count?: number }) =>
    request<SchedulePreviewResult>("/api/v1/jobs/preview-schedule", { method: "POST", body }),
  builtinHandlers: (signal?: AbortSignal) => request<BuiltinHandlerItem[]>("/api/v1/jobs/builtin-handlers", { signal }),
};

export const credentialsApi = {
  list: (query: { page?: number; size?: number; project_id?: number; keyword?: string; secret_type?: string }, signal?: AbortSignal) =>
    request<PaginatedResult<CredentialItem>>("/api/v1/credentials", { query, signal }),
  create: (body: Record<string, unknown>, requestId?: string) =>
    request<CredentialItem>("/api/v1/credentials", { method: "POST", body, requestId }),
  update: (id: number, body: Record<string, unknown>, requestId?: string) =>
    request<CredentialItem>(`/api/v1/credentials/${id}`, { method: "PUT", body, requestId }),
  remove: (id: number, requestId?: string) =>
    request<void>(`/api/v1/credentials/${id}`, { method: "DELETE", requestId }),
};

export const runsApi = {
  list: (
    query: {
      page?: number;
      size?: number;
      project_id?: number;
      job_id?: number;
      run_status?: string;
      trigger_source?: string;
    },
    signal?: AbortSignal,
  ) => request<PaginatedResult<RunItem>>("/api/v1/runs", { query, signal }),
  detail: (runId: string, signal?: AbortSignal) => request<RunItem>(`/api/v1/runs/${encodeURIComponent(runId)}`, { signal }),
  cancel: (runId: string, requestId?: string) =>
    request<RunItem>(`/api/v1/runs/${encodeURIComponent(runId)}/cancel`, { method: "POST", requestId }),
  retry: (runId: string, requestId?: string) =>
    request<RunItem>(`/api/v1/runs/${encodeURIComponent(runId)}/retry`, { method: "POST", requestId }),
  logs: (runId: string, afterSeq = 0, limit = 200, signal?: AbortSignal) =>
    request<RunLogsPayload>(`/api/v1/runs/${encodeURIComponent(runId)}/logs`, {
      query: { after_seq: afterSeq, limit },
      signal,
    }),
};

export const alertsApi = {
  listChannels: (query: { page?: number; size?: number; project_id?: number; channel_type?: string }, signal?: AbortSignal) =>
    request<PaginatedResult<AlertChannelItem>>("/api/v1/alert-channels", { query, signal }),
  createChannel: (body: Record<string, unknown>, requestId?: string) =>
    request<AlertChannelItem>("/api/v1/alert-channels", { method: "POST", body, requestId }),
  updateChannel: (id: number, body: Record<string, unknown>, requestId?: string) =>
    request<AlertChannelItem>(`/api/v1/alert-channels/${id}`, { method: "PUT", body, requestId }),
  deleteChannel: (id: number, requestId?: string) =>
    request<void>(`/api/v1/alert-channels/${id}`, { method: "DELETE", requestId }),
  testChannel: (id: number, requestId?: string) =>
    request<AlertDeliveryItem>(`/api/v1/alert-channels/${id}/test`, { method: "POST", requestId }),
  listRules: (query: { page?: number; size?: number; project_id?: number; job_id?: number }, signal?: AbortSignal) =>
    request<PaginatedResult<AlertRuleItem>>("/api/v1/alert-rules", { query, signal }),
  createRule: (body: Record<string, unknown>, requestId?: string) =>
    request<AlertRuleItem>("/api/v1/alert-rules", { method: "POST", body, requestId }),
  updateRule: (id: number, body: Record<string, unknown>, requestId?: string) =>
    request<AlertRuleItem>(`/api/v1/alert-rules/${id}`, { method: "PUT", body, requestId }),
  deleteRule: (id: number, requestId?: string) =>
    request<void>(`/api/v1/alert-rules/${id}`, { method: "DELETE", requestId }),
  listDeliveries: (
    query: { page?: number; size?: number; project_id?: number; delivery_status?: string; run_id?: string },
    signal?: AbortSignal,
  ) => request<PaginatedResult<AlertDeliveryItem>>("/api/v1/alert-deliveries", { query, signal }),
};

export const systemApi = {
  listUsers: (query: { page?: number; size?: number; keyword?: string; role?: string; status?: number }, signal?: AbortSignal) =>
    request<PaginatedResult<UserProfile>>("/api/v1/system/users", { query, signal }),
  createUser: (body: Record<string, unknown>, requestId?: string) =>
    request<UserProfile>("/api/v1/system/users", { method: "POST", body, requestId }),
  updateUser: (id: number, body: Record<string, unknown>, requestId?: string) =>
    request<UserProfile>(`/api/v1/system/users/${id}`, { method: "PUT", body, requestId }),
  listNodes: (signal?: AbortSignal) => request<ClusterNodeItem[]>("/api/v1/system/nodes", { signal }),
  listAuditLogs: (
    query: { page?: number; size?: number; project_id?: number; resource_type?: string; action?: string },
    signal?: AbortSignal,
  ) => request<PaginatedResult<AuditLogItem>>("/api/v1/system/audit-logs", { query, signal }),
};
