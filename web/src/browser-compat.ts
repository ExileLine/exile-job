/* 浏览器兼容性工具、时间与数字格式化工具（zh-CN 24 小时制）。 */

const numberFormatter = new Intl.NumberFormat("zh-CN");

const fullDateTimeFormatter = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

const shortDateTimeFormatter = new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

const clockTimeFormatter = new Intl.DateTimeFormat("zh-CN", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

/** 生成用于请求幂等追踪的客户端唯一标识，兼容非 HTTPS 内网环境。 */
export function createClientId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const randomPart = Math.random().toString(36).slice(2, 12);
  return `req-${Date.now().toString(36)}-${randomPart}`;
}

/** 将文本复制到剪贴板，在非 HTTPS 内网环境自动回退到临时 textarea。 */
export async function copyText(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // 回退到 execCommand。
    }
  }
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "true");
    textarea.className = "ej-sr-copy-buffer";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

/** 将后端返回的上海时间字符串解析为 Date 对象。 */
export function parseBackendDate(value: string | null | undefined): Date | null {
  if (!value) {
    return null;
  }
  const normalized = value.includes("T") ? value : value.replace(" ", "T");
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return date;
}

/** 转为 ISO 机器可读时间字符串供 <time dateTime> 使用。 */
export function toIsoDateTime(value: string | null | undefined): string | undefined {
  const date = parseBackendDate(value);
  return date ? date.toISOString() : undefined;
}

/** 格式化详情页完整时间（YYYY/MM/DD HH:mm:ss，24 小时制）。 */
export function formatDateTime(value: string | null | undefined): string {
  const date = parseBackendDate(value);
  if (!date) {
    return "未知";
  }
  return fullDateTimeFormatter.format(date).replace(/\//g, "-");
}

/** 格式化列表页简短时间（MM-DD HH:mm，24 小时制）。 */
export function formatShortDateTime(value: string | null | undefined): string {
  const date = parseBackendDate(value);
  if (!date) {
    return "未知";
  }
  return shortDateTimeFormatter.format(date).replace(/\//g, "-");
}

/** 格式化同步时钟时间（HH:mm:ss）。 */
export function formatClockTime(date: Date): string {
  return clockTimeFormatter.format(date);
}

/** 格式化千分位整数；缺失值返回“未知”而非 0。 */
export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "未知";
  }
  return numberFormatter.format(value);
}

/** 格式化执行耗时（毫秒 -> ms / s / min）。 */
export function formatDuration(durationMs: number | null | undefined): string {
  if (durationMs === null || durationMs === undefined || Number.isNaN(durationMs)) {
    return "未知";
  }
  if (durationMs < 1000) {
    return `${durationMs} ms`;
  }
  const seconds = durationMs / 1000;
  if (seconds < 60) {
    return `${seconds.toFixed(2)} s`;
  }
  const minutes = Math.floor(seconds / 60);
  const remain = (seconds % 60).toFixed(1);
  return `${minutes}m ${remain}s`;
}
