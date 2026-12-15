import {
  Activity,
  Bell,
  Clock,
  FolderKanban,
  KeyRound,
  LayoutDashboard,
  ScrollText,
  Server,
  Users,
  type LucideIcon,
} from "lucide-react";
import { lazy, type ComponentType, type LazyExoticComponent } from "react";

export type NavGroupKey = "overview" | "resources" | "observability" | "admin";

export interface AppRouteMeta {
  path: string;
  title: string;
  group?: NavGroupKey;
  navLabel?: string;
  icon?: LucideIcon;
  parentPath?: string;
  adminOnly?: boolean;
  hideInNav?: boolean;
  component: LazyExoticComponent<ComponentType>;
}

export const NAV_GROUPS: { key: NavGroupKey; label: string; adminOnly?: boolean }[] = [
  { key: "overview", label: "工作区" },
  { key: "resources", label: "调度与凭据" },
  { key: "observability", label: "观测与告警" },
  { key: "admin", label: "系统管理", adminOnly: true },
];

export const APP_ROUTES: AppRouteMeta[] = [
  {
    path: "/dashboard",
    title: "调度总览",
    group: "overview",
    navLabel: "调度总览",
    icon: LayoutDashboard,
    component: lazy(() => import("../pages/DashboardPage")),
  },
  {
    path: "/projects",
    title: "项目管理",
    group: "resources",
    navLabel: "项目管理",
    icon: FolderKanban,
    component: lazy(() => import("../pages/projects/ProjectsPage")),
  },
  {
    path: "/jobs",
    title: "任务目录",
    group: "resources",
    navLabel: "任务目录",
    icon: Clock,
    component: lazy(() => import("../pages/jobs/JobsPage")),
  },
  {
    path: "/jobs/new",
    title: "新建定时任务",
    parentPath: "/jobs",
    hideInNav: true,
    component: lazy(() => import("../pages/jobs/JobEditorPage")),
  },
  {
    path: "/jobs/:jobId/edit",
    title: "编辑定时任务",
    parentPath: "/jobs",
    hideInNav: true,
    component: lazy(() => import("../pages/jobs/JobEditorPage")),
  },
  {
    path: "/credentials",
    title: "凭据管理",
    group: "resources",
    navLabel: "凭据管理",
    icon: KeyRound,
    component: lazy(() => import("../pages/credentials/CredentialsPage")),
  },
  {
    path: "/runs",
    title: "执行记录",
    group: "observability",
    navLabel: "执行记录",
    icon: Activity,
    component: lazy(() => import("../pages/runs/RunsPage")),
  },
  {
    path: "/runs/:runId",
    title: "执行详情",
    parentPath: "/runs",
    hideInNav: true,
    component: lazy(() => import("../pages/runs/RunDetailPage")),
  },
  {
    path: "/alerts",
    title: "告警中心",
    group: "observability",
    navLabel: "告警中心",
    icon: Bell,
    component: lazy(() => import("../pages/alerts/AlertsPage")),
  },
  {
    path: "/system/nodes",
    title: "节点监控",
    group: "admin",
    navLabel: "节点监控",
    icon: Server,
    adminOnly: true,
    component: lazy(() => import("../pages/system/NodesPage")),
  },
  {
    path: "/system/users",
    title: "用户管理",
    group: "admin",
    navLabel: "用户管理",
    icon: Users,
    adminOnly: true,
    component: lazy(() => import("../pages/system/UsersPage")),
  },
  {
    path: "/system/audit-logs",
    title: "审计日志",
    group: "admin",
    navLabel: "审计日志",
    icon: ScrollText,
    adminOnly: true,
    component: lazy(() => import("../pages/system/AuditLogsPage")),
  },
];

/** 按路径前缀或动态段匹配路由元信息以生成面包屑和导航高亮。 */
export function matchRouteMeta(pathname: string): AppRouteMeta | undefined {
  const exact = APP_ROUTES.find((route) => route.path === pathname);
  if (exact) {
    return exact;
  }
  if (/^\/jobs\/\d+\/edit$/.test(pathname)) {
    return APP_ROUTES.find((route) => route.path === "/jobs/:jobId/edit");
  }
  if (/^\/runs\/[^/]+$/.test(pathname)) {
    return APP_ROUTES.find((route) => route.path === "/runs/:runId");
  }
  return APP_ROUTES.find((route) => route.path !== "/" && pathname.startsWith(`${route.path}/`));
}
