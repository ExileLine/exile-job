import { formatDateTime, formatShortDateTime, toIsoDateTime } from "../browser-compat";
import { StatusPill } from "./StatusPill";

/** 统一机器可读 <time> 组件，列表用简短时间、详情用完整时间。 */
export function TimeText({ value, mode = "short" }: { value: string | null | undefined; mode?: "short" | "full" }) {
  const iso = toIsoDateTime(value);
  const label = mode === "full" ? formatDateTime(value) : formatShortDateTime(value);
  if (!iso) {
    return <span className="ej-tabular">{label}</span>;
  }
  return (
    <time className="ej-tabular" dateTime={iso} title={formatDateTime(value)}>
      {label}
    </time>
  );
}

/** 独立表达任务/规则/渠道的启停状态，不与运行结果混用。 */
export function EnabledStatus({ enabled }: { enabled: boolean }) {
  return <StatusPill tone={enabled ? "success" : "default"} label={enabled ? "已启用" : "已停用"} />;
}
