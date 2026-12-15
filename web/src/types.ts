/* 与后端 /api/v1 契约严格一致的 TypeScript 类型定义（snake_case，零 any）。 */

export type SystemRole = "super_admin" | "member";
export type ProjectRole = "maintainer" | "operator" | "viewer";
export type LoginType = "single" | "many";
export type TriggerType = "cron" | "interval" | "date" | "manual";
export type ExecutorType = "http" | "builtin" | "command";
export type ConcurrencyPolicy = "allow" | "forbid" | "queue" | "replace";
export type MisfirePolicy = "ignore" | "fire_once";
export type RetryBackoff = "fixed" | "exponential";
export type CredentialType = "api_token" | "basic_auth" | "webhook_secret" | "generic";
export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "timed_out" | "cancelled" | "skipped";
export type TriggerSource = "scheduled" | "manual" | "retry" | "api";
export type LogStreamType = "stdout" | "stderr" | "system";
export type AlertChannelType = "webhook" | "feishu" | "dingtalk" | "wecom";
export type AlertEventType = "run_failed" | "run_timed_out" | "run_recovered" | "run_skipped";
export type AlertDeliveryStatus = "pending" | "sent" | "failed" | "suppressed";
export type NodeRole = "scheduler" | "api_worker" | "hybrid";
export type NodeHealthStatus = "online" | "degraded" | "offline";

export interface ApiEnvelope<T> {
  code: number;
  message: string | null;
  data?: T;
  request_id?: string;
}

export interface PaginatedResult<T> {
  records: T[];
  now_page: number;
  total: number;
}

export interface UserProfile {
  id: number;
  username: string | null;
  nickname: string | null;
  mail: string | null;
  phone: string | null;
  role: SystemRole;
  login_type: LoginType | null;
  status: number | null;
  last_login_time: string | null;
  remark?: string | null;
  create_time: string | null;
}

export interface TokenPayload {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface ProjectItem {
  id: number;
  code: string;
  name: string;
  description: string | null;
  owner_id: number | null;
  creator: string | null;
  create_time: string | null;
  update_time: string | null;
}

export interface ProjectMemberItem {
  id: number;
  project_id: number;
  user_id: number;
  username: string | null;
  nickname: string | null;
  role: ProjectRole;
  create_time: string | null;
}

export interface JobItem {
  id: number;
  project_id: number;
  job_key: string;
  name: string;
  description: string | null;
  tags: string[];
  enabled: boolean;
  trigger_type: TriggerType;
  trigger_config: Record<string, unknown>;
  timezone: string;
  executor_type: ExecutorType;
  executor_config: Record<string, unknown>;
  concurrency_policy: ConcurrencyPolicy;
  misfire_policy: MisfirePolicy;
  timeout_seconds: number;
  max_retries: number;
  retry_interval_seconds: number;
  retry_backoff: RetryBackoff;
  next_run_time: string | null;
  last_run_time: string | null;
  last_run_status: string | null;
  version: number;
  creator: string | null;
  modifier: string | null;
  create_time: string | null;
  update_time: string | null;
}

export interface BuiltinHandlerItem {
  name: string;
  description: string;
  is_async: boolean;
}

export interface SchedulePreviewResult {
  timezone: string;
  fire_times: string[];
}

export interface CredentialItem {
  id: number;
  project_id: number;
  key: string;
  placeholder: string;
  name: string;
  secret_type: CredentialType;
  description: string | null;
  masked_preview: string;
  reference_count: number;
  creator: string | null;
  modifier: string | null;
  create_time: string | null;
  update_time: string | null;
}

export interface RunItem {
  id: number;
  run_id: string;
  project_id: number;
  job_id: number;
  job_key_snapshot: string;
  job_name_snapshot: string;
  job_version: number;
  schedule_key: string | null;
  trigger_source: TriggerSource;
  executor_type: ExecutorType;
  executor_config_snapshot: Record<string, unknown>;
  run_status: RunStatus | string;
  attempt: number;
  max_retries: number;
  parent_run_id: string | null;
  scheduled_time: string | null;
  retry_at: string | null;
  started_time: string | null;
  finished_time: string | null;
  duration_ms: number | null;
  worker_node: string | null;
  http_status: number | null;
  exit_code: number | null;
  result_summary: string | null;
  error_message: string | null;
  triggered_by: string | null;
  request_id: string | null;
  create_time: string | null;
}

export interface RunLogItem {
  seq: number;
  stream: LogStreamType | string;
  content: string;
  logged_at: string | null;
}

export interface RunLogsPayload {
  run_id: string;
  run_status: RunStatus | string;
  is_terminal: boolean;
  next_seq: number;
  items: RunLogItem[];
}

export interface AlertChannelItem {
  id: number;
  project_id: number | null;
  name: string;
  channel_type: AlertChannelType;
  config_preview: Record<string, unknown>;
  enabled: boolean;
  creator: string | null;
  create_time: string | null;
  update_time: string | null;
}

export interface AlertRuleItem {
  id: number;
  project_id: number;
  job_id: number | null;
  name: string;
  events: AlertEventType[];
  consecutive_failures: number;
  cooldown_seconds: number;
  channel_ids: number[];
  enabled: boolean;
  last_triggered_at: string | null;
  creator: string | null;
  create_time: string | null;
  update_time: string | null;
}

export interface AlertDeliveryItem {
  id: number;
  project_id: number | null;
  rule_id: number | null;
  channel_id: number;
  job_id: number | null;
  run_id: string | null;
  event_type: string;
  delivery_status: AlertDeliveryStatus | string;
  request_summary: string | null;
  response_summary: string | null;
  error_message: string | null;
  sent_at: string | null;
}

export interface ClusterNodeItem {
  id: number;
  node_id: string;
  hostname: string;
  pid: number;
  role: NodeRole | string;
  is_leader: boolean;
  health_status: NodeHealthStatus | string;
  active_runs: number;
  max_concurrency: number;
  last_heartbeat_at: string | null;
  meta: Record<string, unknown>;
}

export interface AuditLogItem {
  id: number;
  request_id: string | null;
  operator_id: number | null;
  operator_name: string | null;
  action: string;
  resource_type: string;
  resource_id: string;
  project_id: number | null;
  summary: string;
  detail: Record<string, unknown>;
  client_ip: string | null;
  create_time: string | null;
}

export interface DashboardSummary {
  project_count: number;
  job_total: number;
  job_enabled: number;
  job_disabled: number;
  today_runs_total: number;
  today_succeeded: number;
  today_failed: number;
  today_timed_out: number;
  today_running: number;
  today_success_rate: number | null;
  recent_failures: RunItem[];
  upcoming_jobs: JobItem[];
  node_summary: {
    online: number;
    degraded: number;
    offline: number;
    leader_node_id: string | null;
  };
}
