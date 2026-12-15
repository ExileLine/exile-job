import { StatusPill, type StatusTone } from "./StatusPill";

const RUN_STATUS_META: Record<string, { tone: StatusTone; label: string }> = {
  succeeded: { tone: "success", label: "成功" },
  running: { tone: "processing", label: "运行中" },
  queued: { tone: "processing", label: "排队中" },
  skipped: { tone: "warning", label: "已跳过" },
  failed: { tone: "error", label: "失败" },
  timed_out: { tone: "error", label: "超时" },
  cancelled: { tone: "default", label: "已取消" },
};

/** 独立 Run 状态胶囊：严格遵守 5 种语义色，未知状态原样显示为 default。 */
export function RunStatusTag({ status }: { status: string | null | undefined }) {
  if (!status) {
    return <StatusPill tone="default" label="未运行" />;
  }
  const meta = RUN_STATUS_META[status];
  if (!meta) {
    return <StatusPill tone="default" label={status} />;
  }
  return <StatusPill tone={meta.tone} label={meta.label} />;
}
