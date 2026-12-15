import { App as AntdApp, ConfigProvider, theme as antdTheme } from "antd";
import zhCN from "antd/locale/zh_CN";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { useMediaMatch } from "./hooks/useMediaMatch";

export type ThemePreference = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

const THEME_STORAGE_KEY = "ej.theme";

interface ThemeContextValue {
  preference: ThemePreference;
  resolvedTheme: ResolvedTheme;
  setPreference: (next: ThemePreference) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function readStoredPreference(): ThemePreference {
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark" || raw === "system") {
      return raw;
    }
  } catch {
    // 忽略无痕模式或受限环境下的 localStorage 访问错误。
  }
  return "system";
}

function readCssToken(name: string, fallback: string): string {
  if (typeof window === "undefined") {
    return fallback;
  }
  const value = window.getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreferenceState] = useState<ThemePreference>(() => readStoredPreference());
  const prefersDark = useMediaMatch("(prefers-color-scheme: dark)");
  const isMobile = useMediaMatch("(max-width: 767px)");
  const prefersReducedMotion = useMediaMatch("(prefers-reduced-motion: reduce)");

  const resolvedTheme: ResolvedTheme = preference === "system" ? (prefersDark ? "dark" : "light") : preference;

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", resolvedTheme);
  }, [resolvedTheme]);

  const setPreference = useCallback((next: ThemePreference) => {
    setPreferenceState(next);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // 忽略受限存储写入失败。
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setPreference(resolvedTheme === "dark" ? "light" : "dark");
  }, [resolvedTheme, setPreference]);

  const antdConfig = useMemo(() => {
    // 切换主题后同步读取 design-tokens.css 中的单一真源映射至 Ant Design 5 主题。
    document.documentElement.setAttribute("data-theme", resolvedTheme);
    const isDark = resolvedTheme === "dark";
    const controlHeight = isMobile ? 40 : 34;
    const fontSize = isMobile ? 15 : 14;

    const brand = readCssToken("--ej-color-brand", isDark ? "#6e94ff" : "#2f5bff");
    const surface = readCssToken("--ej-color-surface", isDark ? "#1d1f24" : "#ffffff");
    const surfaceSubtle = readCssToken("--ej-color-surface-subtle", isDark ? "#22252b" : "#f4f6f9");
    const pageBg = readCssToken("--ej-color-page", isDark ? "#151619" : "#ffffff");
    const text = readCssToken("--ej-color-text", isDark ? "#f4f5f7" : "#111318");
    const textSecondary = readCssToken("--ej-color-text-secondary", isDark ? "#b4bbc6" : "#4b5565");
    const textMuted = readCssToken("--ej-color-text-muted", isDark ? "#7c8492" : "#7a8496");
    const border = readCssToken("--ej-color-border", isDark ? "rgba(255, 255, 255, 0.075)" : "rgba(15, 23, 42, 0.085)");
    const borderSubtle = readCssToken("--ej-color-border-subtle", isDark ? "rgba(255, 255, 255, 0.045)" : "rgba(15, 23, 42, 0.05)");

    return {
      algorithm: isDark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
      token: {
        colorPrimary: brand,
        colorInfo: readCssToken("--ej-color-info", brand),
        colorSuccess: readCssToken("--ej-color-success", "#10b981"),
        colorWarning: readCssToken("--ej-color-warning", "#f59e0b"),
        colorError: readCssToken("--ej-color-error", "#ef4444"),
        colorBgLayout: pageBg,
        colorBgContainer: surface,
        colorBgElevated: isDark ? surfaceSubtle : surface,
        colorText: text,
        colorTextSecondary: textSecondary,
        colorTextTertiary: textMuted,
        colorBorder: border,
        colorBorderSecondary: borderSubtle,
        fontFamily: readCssToken("--ej-font-family", "sans-serif"),
        fontFamilyCode: readCssToken("--ej-font-mono", "monospace"),
        fontSize,
        controlHeight,
        borderRadius: 10,
        borderRadiusLG: 14,
        borderRadiusSM: 6,
        motion: !prefersReducedMotion,
      },
      components: {
        Button: {
          primaryShadow: "none",
          defaultShadow: "none",
          dangerShadow: "none",
          fontWeight: 500,
          borderRadius: 10,
        },
        Table: {
          headerBg: readCssToken("--ej-color-table-header-bg", isDark ? "rgba(255, 255, 255, 0.025)" : "#f8f9fb"),
          headerColor: readCssToken("--ej-color-table-header-text", isDark ? "#8b93a2" : "#647082"),
          headerSplitColor: "transparent",
          rowHoverBg: readCssToken("--ej-color-table-row-hover", isDark ? "rgba(255, 255, 255, 0.03)" : "#f8fafc"),
          borderColor: borderSubtle,
          cellPaddingBlock: 13,
        },
        Modal: {
          borderRadiusLG: 18,
          contentBg: surface,
          headerBg: surface,
        },
        Drawer: {
          colorBgElevated: readCssToken("--ej-color-drawer-bg", surface),
        },
        Segmented: {
          trackBg: readCssToken("--ej-color-segmented-track", isDark ? "#1d1f24" : "#f1f3f7"),
          itemSelectedBg: readCssToken("--ej-color-segmented-selected", isDark ? "#2b2f38" : "#ffffff"),
          borderRadius: 10,
          borderRadiusSM: 8,
        },
        Input: {
          activeShadow: readCssToken("--ej-shadow-focus", "none"),
          borderRadius: 10,
        },
        Select: {
          optionSelectedBg: readCssToken("--ej-color-brand-soft", isDark ? "rgba(110, 148, 255, 0.13)" : "rgba(47, 91, 255, 0.08)"),
          borderRadius: 10,
        },
        Tabs: {
          inkBarColor: text,
          itemSelectedColor: text,
          itemHoverColor: text,
          itemColor: textMuted,
        },
        Tag: {
          borderRadiusSM: 999,
        },
      },
    };
  }, [resolvedTheme, isMobile, prefersReducedMotion]);

  const contextValue = useMemo(
    () => ({
      preference,
      resolvedTheme,
      setPreference,
      toggleTheme,
    }),
    [preference, resolvedTheme, setPreference, toggleTheme],
  );

  return (
    <ThemeContext.Provider value={contextValue}>
      <ConfigProvider locale={zhCN} theme={antdConfig}>
        <AntdApp>{children}</AntdApp>
      </ConfigProvider>
    </ThemeContext.Provider>
  );
}

/** 获取和切换当前浅色/深色/跟随系统主题偏好。 */
export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme 必须在 ThemeProvider 内部使用");
  }
  return ctx;
}
