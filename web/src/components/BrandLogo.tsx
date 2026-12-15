interface BrandLogoProps {
  size?: number;
  showWordmark?: boolean;
}

/** exile-job 几何品牌标识：深色方圆徽章 + 蓝色调度脉冲弧。 */
export function BrandLogo({ size = 26, showWordmark = true }: BrandLogoProps) {
  return (
    <span className="ej-brand">
      <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
        <rect width="32" height="32" rx="9" fill="var(--ej-color-cta-bg)" />
        <circle cx="16" cy="16" r="8.5" stroke="var(--ej-color-cta-text)" strokeWidth="2" strokeOpacity="0.28" />
        <path d="M16 7.5A8.5 8.5 0 0 1 24.5 16" stroke="var(--ej-color-brand)" strokeWidth="2.4" strokeLinecap="round" />
        <path
          d="M16 11.2V16L19.4 18"
          stroke="var(--ej-color-cta-text)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="24.5" cy="16" r="2.2" fill="var(--ej-color-cyan)" />
      </svg>
      {showWordmark ? <span className="ej-brand-wordmark">exile-job</span> : null}
    </span>
  );
}
