import { Button, Result, Skeleton } from "antd";
import { Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "./auth-context";
import { APP_ROUTES } from "./layout/app-routes";
import { AppShell } from "./layout/AppShell";
import LoginPage from "./pages/LoginPage";
import { ProjectsProvider } from "./projects-context";

function RouteFallback() {
  return (
    <div className="ej-page-loading" role="status" aria-label="正在加载页面">
      <Skeleton active paragraph={{ rows: 6 }} />
    </div>
  );
}

function ForbiddenView() {
  const navigate = useNavigate();
  return (
    <Result
      status="403"
      title="无权访问管理页面"
      subTitle="该页面仅限系统管理员操作，如需权限请联系平台维护者。"
      extra={
        <Button type="primary" onClick={() => navigate("/dashboard", { replace: true })}>
          返回调度总览
        </Button>
      }
    />
  );
}

function AuthenticatedApp() {
  const { user, initializing } = useAuth();
  const location = useLocation();

  if (initializing) {
    return (
      <div className="ej-content-wrap" role="status" aria-label="正在恢复登录状态">
        <Skeleton active paragraph={{ rows: 4 }} />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />;
  }

  return (
    <ProjectsProvider>
      <AppShell>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            {APP_ROUTES.map((route) => {
              const Page = route.component;
              const element = route.adminOnly && user.role !== "super_admin" ? <ForbiddenView /> : <Page />;
              return <Route key={route.path} path={route.path} element={element} />;
            })}
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </Suspense>
      </AppShell>
    </ProjectsProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/*" element={<AuthenticatedApp />} />
      </Routes>
    </BrowserRouter>
  );
}
