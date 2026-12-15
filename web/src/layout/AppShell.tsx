import { Drawer, Dropdown, Tooltip, type MenuProps } from "antd";
import {
  ChevronsUpDown,
  LogOut,
  Menu,
  Monitor,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sun,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth-context";
import { BrandLogo } from "../components/BrandLogo";
import { CommandPalette } from "../components/CommandPalette";
import { useMediaMatch } from "../hooks/useMediaMatch";
import { useTheme } from "../ThemeProvider";
import { APP_ROUTES, matchRouteMeta, NAV_GROUPS } from "./app-routes";

const SIDEBAR_STORAGE_KEY = "ej.sidebar_collapsed";

function readInitialCollapsed(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const { preference, resolvedTheme, setPreference, toggleTheme } = useTheme();
  const isMobile = useMediaMatch("(max-width: 767px)");
  const [collapsed, setCollapsed] = useState<boolean>(() => readInitialCollapsed());
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const isAdmin = user?.role === "super_admin";
  const currentMeta = matchRouteMeta(location.pathname);
  const activeNavPath = currentMeta?.parentPath ?? currentMeta?.path ?? location.pathname;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCmdOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? "1" : "0");
      } catch {
        // 忽略受限存储写入失败。
      }
      return next;
    });
  };

  const visibleGroups = useMemo(
    () =>
      NAV_GROUPS.filter((group) => !group.adminOnly || isAdmin).map((group) => ({
        ...group,
        items: APP_ROUTES.filter((route) => route.group === group.key && !route.hideInNav && (!route.adminOnly || isAdmin)),
      })),
    [isAdmin],
  );

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const accountMenuItems: MenuProps["items"] = [
    {
      key: "role",
      label: `角色：${isAdmin ? "系统管理员" : "普通成员"}`,
      disabled: true,
    },
    { type: "divider" },
    {
      key: "theme-system",
      label: preference === "system" ? "主题：跟随系统（当前）" : "主题：跟随系统",
      icon: <Monitor size={14} />,
      onClick: () => setPreference("system"),
    },
    {
      key: "theme-light",
      label: preference === "light" ? "主题：浅色模式（当前）" : "主题：浅色模式",
      icon: <Sun size={14} />,
      onClick: () => setPreference("light"),
    },
    {
      key: "theme-dark",
      label: preference === "dark" ? "主题：深色模式（当前）" : "主题：深色模式",
      icon: <Moon size={14} />,
      onClick: () => setPreference("dark"),
    },
    { type: "divider" },
    {
      key: "logout",
      label: "退出登录",
      icon: <LogOut size={14} />,
      danger: true,
      onClick: () => void handleLogout(),
    },
  ];

  const displayName = user?.nickname || user?.username || "用户";
  const avatarText = displayName.slice(0, 1).toUpperCase();

  const renderNavLinks = (isCollapsedView: boolean, onNavigate?: () => void) => (
    <nav className="ej-sidebar-nav" aria-label="主导航">
      {visibleGroups.map((group, idx) => (
        <div key={group.key} className="ej-nav-group">
          {!isCollapsedView ? (
            <div className="ej-nav-group-label">{group.label}</div>
          ) : idx > 0 ? (
            <div className="ej-nav-divider" />
          ) : null}
          {group.items.map((item) => {
            const Icon = item.icon;
            const isActive = activeNavPath === item.path;
            const link = (
              <Link
                key={item.path}
                to={item.path}
                className={isActive ? "ej-nav-item is-active" : "ej-nav-item"}
                aria-current={isActive ? "page" : undefined}
                aria-label={isCollapsedView ? item.navLabel : undefined}
                onClick={onNavigate}
              >
                {Icon ? <Icon size={16} aria-hidden="true" /> : null}
                {!isCollapsedView ? <span>{item.navLabel}</span> : null}
              </Link>
            );
            return isCollapsedView ? (
              <Tooltip key={item.path} title={item.navLabel} placement="right">
                {link}
              </Tooltip>
            ) : (
              link
            );
          })}
        </div>
      ))}
    </nav>
  );

  return (
    <div className="ej-app-shell">
      <a className="skip-link" href="#main-content">
        跳到主内容
      </a>

      {!isMobile ? (
        <aside className={collapsed ? "ej-sidebar is-collapsed" : "ej-sidebar"}>
          <Tooltip title={collapsed ? "展开侧边栏" : "收起侧边栏"} placement="right">
            <button
              type="button"
              className="ej-sidebar-edge-toggle"
              aria-label={collapsed ? "展开侧边导航" : "收起侧边导航"}
              onClick={toggleCollapsed}
            >
              {collapsed ? <PanelLeftOpen size={13} aria-hidden="true" /> : <PanelLeftClose size={13} aria-hidden="true" />}
            </button>
          </Tooltip>

          <div className="ej-sidebar-header">
            <Link to="/dashboard" className="ej-brand" aria-label="返回调度总览">
              <BrandLogo showWordmark={!collapsed} />
            </Link>
          </div>

          <div className="ej-sidebar-cmd-wrap">
            <Tooltip title={collapsed ? "快速跳转 (⌘K)" : undefined} placement="right">
              <button
                type="button"
                className={collapsed ? "ej-sidebar-cmd-btn is-collapsed" : "ej-sidebar-cmd-btn"}
                aria-label="快速跳转"
                onClick={() => setCmdOpen(true)}
              >
                <span className="ej-sidebar-cmd-left">
                  <Search size={14} aria-hidden="true" />
                  {!collapsed ? <span>快速跳转</span> : null}
                </span>
                {!collapsed ? <span className="ej-cmd-kbd">⌘K</span> : null}
              </button>
            </Tooltip>
          </div>

          {renderNavLinks(collapsed)}

          <div className="ej-sidebar-footer">
            <Dropdown menu={{ items: accountMenuItems }} trigger={["click"]} placement="topLeft">
              <button type="button" className="ej-sidebar-user-btn" aria-label="账户菜单">
                <span className="ej-user-avatar" aria-hidden="true">
                  {avatarText}
                </span>
                {!collapsed ? (
                  <>
                    <div className="ej-sidebar-user-text">
                      <div className="ej-sidebar-user-name">{displayName}</div>
                      <div className="ej-sidebar-user-handle">@{user?.username || "admin"}</div>
                    </div>
                    <ChevronsUpDown size={14} className="ej-sidebar-user-caret" aria-hidden="true" />
                  </>
                ) : null}
              </button>
            </Dropdown>

            <Tooltip title={resolvedTheme === "dark" ? "切换到浅色主题" : "切换到深色主题"} placement="right">
              <button
                type="button"
                className="ej-icon-btn"
                aria-label="切换浅色或深色主题"
                onClick={toggleTheme}
              >
                {resolvedTheme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
              </button>
            </Tooltip>
          </div>
        </aside>
      ) : (
        <Drawer
          placement="left"
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          width="min(100vw, var(--ej-mobile-nav-width))"
          title={<BrandLogo />}
        >
          <div className="ej-drawer-nav-wrap">
            {renderNavLinks(false, () => setDrawerOpen(false))}
            <div className="ej-drawer-footer">
              <Dropdown menu={{ items: accountMenuItems }} trigger={["click"]} placement="topLeft">
                <button type="button" className="ej-sidebar-user-btn" aria-label="账户菜单">
                  <span className="ej-user-avatar" aria-hidden="true">
                    {avatarText}
                  </span>
                  <div className="ej-sidebar-user-text">
                    <div className="ej-sidebar-user-name">{displayName}</div>
                    <div className="ej-sidebar-user-handle">@{user?.username || "admin"}</div>
                  </div>
                  <ChevronsUpDown size={14} className="ej-sidebar-user-caret" aria-hidden="true" />
                </button>
              </Dropdown>
              <button
                type="button"
                className="ej-icon-btn"
                aria-label="切换浅色或深色主题"
                onClick={toggleTheme}
              >
                {resolvedTheme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
              </button>
            </div>
          </div>
        </Drawer>
      )}

      <main id="main-content" className="ej-main-area">
        {isMobile ? (
          <header className="ej-mobile-topbar">
            <div className="ej-mobile-topbar-left">
              <button
                type="button"
                className="ej-icon-btn"
                aria-label="打开导航菜单"
                onClick={() => setDrawerOpen(true)}
              >
                <Menu size={18} aria-hidden="true" />
              </button>
              <Link to="/dashboard" className="ej-brand">
                <BrandLogo size={22} />
              </Link>
            </div>
            <div className="ej-mobile-topbar-right">
              <button
                type="button"
                className="ej-icon-btn"
                aria-label="快速跳转"
                onClick={() => setCmdOpen(true)}
              >
                <Search size={16} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="ej-icon-btn"
                aria-label="切换浅色或深色主题"
                onClick={toggleTheme}
              >
                {resolvedTheme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
              </button>
            </div>
          </header>
        ) : null}

        <div className="ej-page-scroll">
          <div className="ej-page-container">{children}</div>
        </div>
      </main>

      <CommandPalette open={cmdOpen} onClose={() => setCmdOpen(false)} />
    </div>
  );
}
