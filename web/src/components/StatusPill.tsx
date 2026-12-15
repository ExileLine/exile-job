export type StatusTone = "success" | "processing" | "warning" | "error" | "default";

interface StatusPillProps {
  tone: StatusTone;
  label: string;
}

/** 遵循 Y-Point Aether 语义状态胶囊（微光圆点 + 文本），processing 自动带呼吸脉冲。 */
export function StatusPill({ tone, label }: StatusPillProps) {
  return (
    <span className={`ej-status-pill is-${tone}`}>
      <span className="ej-status-dot" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
