import { StatusPill, type StatusTone } from "./StatusPill";

const DELIVERY_META: Record<string, { tone: StatusTone; label: string }> = {
  sent: { tone: "success", label: "已发送" },
  pending: { tone: "processing", label: "发送中" },
  suppressed: { tone: "warning", label: "冷却抑制" },
  failed: { tone: "error", label: "发送失败" },
};

const NODE_HEALTH_META: Record<string, { tone: StatusTone; label: string }> = {
  online: { tone: "success", label: "在线" },
  degraded: { tone: "warning", label: "亚健康" },
  offline: { tone: "error", label: "离线" },
};

/** 告警投递状态胶囊。 */
export function DeliveryStatusTag({ status }: { status: string | null | undefined }) {
  if (!status) {
    return <StatusPill tone="default" label="未知" />;
  }
  const meta = DELIVERY_META[status];
  return <StatusPill tone={meta?.tone ?? "default"} label={meta?.label ?? status} />;
}

/** 集群节点健康状态胶囊。 */
export function NodeHealthTag({ status }: { status: string | null | undefined }) {
  if (!status) {
    return <StatusPill tone="default" label="未知" />;
  }
  const meta = NODE_HEALTH_META[status];
  return <StatusPill tone={meta?.tone ?? "default"} label={meta?.label ?? status} />;
}
