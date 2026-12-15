import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST_DIR = path.resolve(__dirname, "../dist");

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
};

function startStaticServer() {
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const reqPath = (req.url || "/").split("?")[0];
      let filePath = path.join(DIST_DIR, reqPath === "/" ? "index.html" : reqPath);
      if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
        filePath = path.join(DIST_DIR, "index.html");
      }
      const ext = path.extname(filePath);
      res.writeHead(200, { "Content-Type": MIME_TYPES[ext] || "application/octet-stream" });
      fs.createReadStream(filePath).pipe(res);
    });
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, baseUrl: `http://127.0.0.1:${addr.port}` });
    });
  });
}

function envelope(data, code = 200, message = "操作成功") {
  return JSON.stringify({ code, message, data });
}

const MOCK_USER = {
  id: 1,
  username: "admin",
  nickname: "超级管理员",
  mail: "admin@example.com",
  phone: null,
  role: "super_admin",
  login_type: "many",
  status: 1,
  last_login_time: "2026-12-15 23:00:00",
  create_time: "2026-12-15 10:00:00",
};

const MOCK_JOB = {
  id: 10,
  project_id: 1,
  job_key: "daily-report-sync",
  name: "每日报表同步",
  description: "每日凌晨同步业务统计报表",
  tags: ["core"],
  enabled: true,
  trigger_type: "cron",
  trigger_config: { expression: "*/5 * * * *" },
  timezone: "Asia/Shanghai",
  executor_type: "http",
  executor_config: { url: "https://api.example.com/sync", method: "POST", headers: { Authorization: "***" } },
  concurrency_policy: "forbid",
  misfire_policy: "fire_once",
  timeout_seconds: 60,
  max_retries: 2,
  retry_interval_seconds: 30,
  retry_backoff: "exponential",
  next_run_time: "2026-12-15 23:45:00",
  last_run_time: "2026-12-15 23:40:00",
  last_run_status: "succeeded",
  version: 2,
  creator: "admin",
  modifier: "admin",
  create_time: "2026-12-15 10:00:00",
  update_time: "2026-12-15 23:40:00",
};

const MOCK_RUN = {
  id: 101,
  run_id: "run-demo-101",
  project_id: 1,
  job_id: 10,
  job_key_snapshot: "daily-report-sync",
  job_name_snapshot: "每日报表同步",
  job_version: 2,
  schedule_key: "10:1765813200",
  trigger_source: "scheduled",
  executor_type: "http",
  executor_config_snapshot: { url: "https://api.example.com/sync", method: "POST", headers: { Authorization: "***" } },
  run_status: "failed",
  attempt: 1,
  max_retries: 2,
  parent_run_id: null,
  scheduled_time: "2026-12-15 23:40:00",
  retry_at: null,
  started_time: "2026-12-15 23:40:01",
  finished_time: "2026-12-15 23:40:02",
  duration_ms: 1120,
  worker_node: "worker-01:9001",
  http_status: 502,
  exit_code: null,
  result_summary: "HTTP 502: bad gateway",
  error_message: "HTTP 状态码 502 不在预期列表 [200] 中",
  triggered_by: null,
  request_id: "req-101",
  create_time: "2026-12-15 23:40:00",
};

async function launchBrowser() {
  const systemChrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
  try {
    return await chromium.launch({ headless: true });
  } catch (err) {
    if (fs.existsSync(systemChrome)) {
      return await chromium.launch({ headless: true, executablePath: systemChrome });
    }
    throw err;
  }
}

async function assertNoHorizontalOverflow(page, label) {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  if (overflow.scrollWidth > overflow.innerWidth + 1) {
    throw new Error(`[${label}] 检测到整页横向溢出: scrollWidth=${overflow.scrollWidth}, innerWidth=${overflow.innerWidth}`);
  }
}

function countApi(apiLog, method, pathname) {
  return apiLog.filter((item) => item.method === method && item.pathname === pathname).length;
}

function assertEqual(actual, expected, label) {
  if (actual !== expected) {
    throw new Error(`[${label}] 期望 ${expected}，实际 ${actual}`);
  }
}

async function main() {
  if (!fs.existsSync(path.join(DIST_DIR, "index.html"))) {
    throw new Error("未找到 web/dist/index.html，请先执行 npm run build");
  }

  const { server, baseUrl } = await startStaticServer();
  const browser = await launchBrowser();
  const pageErrors = [];
  const consoleErrors = [];
  const apiLog = [];
  let loggedIn = false;
  let simulateJobErrorOnce = false;
  let simulateVersionConflictOnce = true;

  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();

    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });

    await page.route("**/api/v1/**", async (route) => {
      const url = new URL(route.request().url());
      const method = route.request().method();
      const pathname = url.pathname;
      apiLog.push({ method, pathname, search: url.search });

      if (pathname === "/api/v1/auth/refresh" && method === "POST") {
        if (!loggedIn) {
          return route.fulfill({ status: 401, contentType: "application/json", body: envelope(null, 401, "未登录") });
        }
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({
            access_token: "mock-access-token-refreshed",
            refresh_token: "mock-refresh-token-refreshed",
            token_type: "bearer",
            expires_in: 7200,
            user: MOCK_USER,
          }),
        });
      }
      if (pathname === "/api/v1/auth/login" && method === "POST") {
        loggedIn = true;
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({
            access_token: "mock-access-token",
            refresh_token: "mock-refresh-token",
            token_type: "bearer",
            expires_in: 7200,
            user: MOCK_USER,
          }),
        });
      }
      if (pathname === "/api/v1/dashboard/summary") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({
            project_count: 2,
            job_total: 8,
            job_enabled: 6,
            job_disabled: 2,
            today_runs_total: 120,
            today_succeeded: 117,
            today_failed: 2,
            today_timed_out: 1,
            today_running: 1,
            today_success_rate: 97.5,
            recent_failures: [MOCK_RUN],
            upcoming_jobs: [MOCK_JOB],
            node_summary: { online: 1, degraded: 0, offline: 0, leader_node_id: "worker-01:9001" },
          }),
        });
      }
      if (pathname === "/api/v1/projects" && method === "GET") {
        const keyword = url.searchParams.get("keyword") || "";
        const records =
          keyword === "notfound"
            ? []
            : [
                {
                  id: 1,
                  code: "default",
                  name: "默认项目",
                  description: "核心调度命名空间",
                  owner_id: 1,
                  creator: "admin",
                  create_time: "2026-12-15 10:00:00",
                  update_time: "2026-12-15 12:00:00",
                },
              ];
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records, now_page: 1, total: records.length }) });
      }
      if (pathname === "/api/v1/jobs" && method === "GET") {
        if (simulateJobErrorOnce) {
          simulateJobErrorOnce = false;
          return route.fulfill({ status: 500, contentType: "application/json", body: envelope(null, 500, "模拟服务端短暂异常") });
        }
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records: [MOCK_JOB], now_page: 1, total: 1 }) });
      }
      if (pathname === "/api/v1/jobs/10" && method === "GET") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope(MOCK_JOB) });
      }
      if (pathname === "/api/v1/jobs/10" && method === "PUT") {
        if (simulateVersionConflictOnce) {
          simulateVersionConflictOnce = false;
          return route.fulfill({
            status: 409,
            contentType: "application/json",
            body: JSON.stringify({
              code: 10008,
              message: "任务配置已被其他操作更新，请刷新获取最新版本后重试",
              data: { current_version: 3, submitted_version: 2 },
            }),
          });
        }
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ ...MOCK_JOB, version: 4 }) });
      }
      if (pathname === "/api/v1/jobs/10/trigger" && method === "POST") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope(MOCK_RUN) });
      }
      if (pathname === "/api/v1/jobs/preview-schedule" && method === "POST") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({ timezone: "Asia/Shanghai", fire_times: ["2026-12-15 23:45:00", "2026-12-15 23:50:00", "2026-12-15 23:55:00"] }),
        });
      }
      if (pathname === "/api/v1/jobs/builtin-handlers") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope([{ name: "echo_task", description: "诊断异步任务", is_async: true }]),
        });
      }
      if (pathname === "/api/v1/credentials" && method === "GET") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({
            records: [
              {
                id: 1,
                project_id: 1,
                key: "erp_token",
                placeholder: "{{secret.erp_token}}",
                name: "ERP 访问令牌",
                secret_type: "api_token",
                description: "同步接口鉴权",
                masked_preview: "sk****99",
                reference_count: 1,
                creator: "admin",
                modifier: "admin",
                create_time: "2026-12-15 10:00:00",
                update_time: "2026-12-15 10:00:00",
              },
            ],
            now_page: 1,
            total: 1,
          }),
        });
      }
      if (pathname === "/api/v1/runs" && method === "GET") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records: [MOCK_RUN], now_page: 1, total: 1 }) });
      }
      if (pathname === "/api/v1/runs/run-demo-101" && method === "GET") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope(MOCK_RUN) });
      }
      if (pathname === "/api/v1/runs/run-demo-101/logs" && method === "GET") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({
            run_id: "run-demo-101",
            run_status: "failed",
            is_terminal: true,
            next_seq: 2,
            items: [
              { seq: 1, stream: "system", content: "发起 HTTP 请求: POST https://api.example.com/sync headers={'Authorization': '***'}", logged_at: "2026-12-15 23:40:01" },
              { seq: 2, stream: "stderr", content: "HTTP 状态码 502 不在预期列表 [200] 中", logged_at: "2026-12-15 23:40:02" },
            ],
          }),
        });
      }
      if (pathname === "/api/v1/alert-channels") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records: [], now_page: 1, total: 0 }) });
      }
      if (pathname === "/api/v1/alert-rules") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records: [], now_page: 1, total: 0 }) });
      }
      if (pathname === "/api/v1/alert-deliveries") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records: [], now_page: 1, total: 0 }) });
      }
      if (pathname === "/api/v1/system/nodes") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope([
            {
              id: 1,
              node_id: "worker-01:9001",
              hostname: "worker-01",
              pid: 9001,
              role: "hybrid",
              is_leader: true,
              health_status: "online",
              active_runs: 1,
              max_concurrency: 20,
              last_heartbeat_at: "2026-12-15 23:40:00",
              meta: { env: "production" },
            },
          ]),
        });
      }
      if (pathname === "/api/v1/system/users") {
        return route.fulfill({ status: 200, contentType: "application/json", body: envelope({ records: [MOCK_USER], now_page: 1, total: 1 }) });
      }
      if (pathname === "/api/v1/system/audit-logs") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: envelope({
            records: [
              {
                id: 1,
                request_id: "req-1",
                operator_id: 1,
                operator_name: "admin",
                action: "job.create",
                resource_type: "job",
                resource_id: "10",
                project_id: 1,
                summary: "创建定时任务 daily-report-sync",
                detail: { job_key: "daily-report-sync" },
                client_ip: "127.0.0.1",
                create_time: "2026-12-15 23:00:00",
              },
            ],
            now_page: 1,
            total: 1,
          }),
        });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: envelope({}) });
    });

    // 1. 登录并进入调度总览，校验防重复请求断言
    await page.goto(`${baseUrl}/login`, { waitUntil: "networkidle" });
    await assertNoHorizontalOverflow(page, "1440-light-login");
    await page.getByPlaceholder("请输入账号用户名").fill("admin");
    await page.getByPlaceholder("请输入登录密码").fill("StrongPass123!");
    await page.getByRole("button", { name: "登录控制台" }).click();
    await page.waitForURL("**/dashboard");
    await page.getByRole("heading", { name: "调度总览" }).waitFor();
    await page.waitForTimeout(200);
    assertEqual(countApi(apiLog, "GET", "/api/v1/projects"), 1, "首次进入总览 /projects 仅调用 1 次");
    assertEqual(countApi(apiLog, "GET", "/api/v1/dashboard/summary"), 1, "首次进入总览 /dashboard/summary 仅调用 1 次");
    await assertNoHorizontalOverflow(page, "1440-light-dashboard");

    // 2. 验证全局 ⌘K 命令面板打开并跳转任务目录
    await page.getByRole("button", { name: "快速跳转" }).click();
    await page.getByPlaceholder("搜索页面、项目或快捷操作...").waitFor();
    await page.getByRole("option", { name: /任务目录/ }).click();
    await page.waitForURL("**/jobs");
    await page.getByRole("heading", { name: "任务目录" }).waitFor();
    await page.getByRole("link", { name: "每日报表同步" }).waitFor();

    // 验证任务目录卡片视图：执行历史抽屉 + 立即运行日志抽屉
    await page.getByRole("button", { name: "执行历史" }).click();
    await page.getByText("执行历史 · 每日报表同步").waitFor();
    await page.keyboard.press("Escape");
    await page.waitForTimeout(150);

    await page.getByRole("button", { name: "立即运行" }).click();
    await page.getByText("执行检查 · 每日报表同步").waitFor();
    await page.getByText("HTTP 状态码 502 不在预期列表 [200] 中").first().waitFor();
    await page.keyboard.press("Escape");
    await page.waitForTimeout(150);

    // 验证后台刷新错误态保留旧数据
    simulateJobErrorOnce = true;
    await page.getByRole("button", { name: "刷新列表" }).click();
    await page.getByText("模拟服务端短暂异常").waitFor();
    await page.getByText("上次同步于").waitFor();
    await page.getByRole("link", { name: "每日报表同步" }).waitFor();

    // 3. 验证任务编辑页 Cron 快捷预设 + 预览 + 409 版本冲突
    await page.getByRole("link", { name: "每日报表同步" }).click();
    await page.waitForURL("**/jobs/10/edit");
    await page.getByRole("heading", { name: /编辑任务/ }).waitFor();
    await page.getByRole("button", { name: /每 10 分钟/ }).click();
    await page.getByText("2026-12-15 23:45:00").waitFor();

    await page.getByRole("button", { name: "保存更改" }).click();
    await page.getByText("发生版本冲突").waitFor();

    // 验证新建任务：默认 command 执行器、不请求 builtin-handlers、可视化键值对 env 可新增行
    await page.getByRole("button", { name: "返回任务目录" }).click();
    await page.waitForURL("**/jobs");
    await page.getByRole("button", { name: "新建任务" }).click();
    await page.waitForURL("**/jobs/new");
    await page.getByPlaceholder("/opt/proj/.venv/bin/python -u metric_update.py").waitFor();
    await page.getByRole("button", { name: "添加环境变量" }).click();
    await page.getByLabel("第 1 项键名").fill("PYTHONPATH");
    await page.getByLabel("第 1 项值").fill("/opt/proj");
    assertEqual(countApi(apiLog, "GET", "/api/v1/jobs/builtin-handlers"), 0, "command 执行器不请求 builtin-handlers");
    await assertNoHorizontalOverflow(page, "1440-light-job-new-command");

    // 4. 验证凭据页、执行记录与详情页、告警中心（按需懒加载标签页）及系统管理页
    await page.getByRole("link", { name: "凭据管理" }).click();
    await page.waitForURL("**/credentials");
    await page.getByText("{{secret.erp_token}}").waitFor();

    await page.getByRole("link", { name: "执行记录" }).click();
    await page.waitForURL("**/runs");
    await page.getByRole("link", { name: "每日报表同步" }).first().click();
    await page.waitForURL("**/runs/run-demo-101");
    await page.getByText("HTTP 状态码 502 不在预期列表 [200] 中").first().waitFor();

    await page.getByRole("link", { name: "告警中心" }).click();
    await page.waitForURL("**/alerts");
    await page.getByRole("heading", { name: "告警中心" }).waitFor();
    await page.waitForTimeout(200);
    assertEqual(countApi(apiLog, "GET", "/api/v1/alert-channels"), 1, "告警中心默认仅拉取通知渠道 1 次");
    assertEqual(countApi(apiLog, "GET", "/api/v1/alert-rules"), 0, "未切至告警规则标签时不请求 alert-rules");
    assertEqual(countApi(apiLog, "GET", "/api/v1/alert-deliveries"), 0, "未切至投递历史标签时不请求 alert-deliveries");
    await page.getByRole("tab", { name: /告警规则/ }).click();
    await page.waitForTimeout(200);
    assertEqual(countApi(apiLog, "GET", "/api/v1/alert-rules"), 1, "切换至告警规则标签后按需请求 alert-rules 1 次");

    // 全程跨多页面导航，全局缓存的 /api/v1/projects 仍只调用过 1 次！
    assertEqual(countApi(apiLog, "GET", "/api/v1/projects"), 1, "全站跨页切换期间 /projects 仅调用 1 次");

    await page.getByRole("link", { name: "节点监控" }).click();
    await page.waitForURL("**/system/nodes");
    await page.getByText("worker-01:9001").waitFor();

    await page.getByRole("link", { name: "审计日志" }).click();
    await page.waitForURL("**/system/audit-logs");
    await page.getByText("创建定时任务 daily-report-sync").waitFor();

    // 5. 一键切换深色主题并在 1440 / 768 / 375 视口校验无横向溢出
    await page.getByRole("button", { name: "切换浅色或深色主题" }).click();
    const themeAttr = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
    if (themeAttr !== "dark") {
      throw new Error(`深色主题切换失败: data-theme=${themeAttr}`);
    }

    for (const vp of [
      { width: 1440, height: 900 },
      { width: 768, height: 1024 },
      { width: 375, height: 812 },
    ]) {
      await page.setViewportSize(vp);
      for (const routePath of ["/dashboard", "/jobs", "/runs/run-demo-101", "/credentials", "/alerts"]) {
        await page.goto(`${baseUrl}${routePath}`, { waitUntil: "networkidle" });
        await assertNoHorizontalOverflow(page, `${vp.width}x${vp.height}-dark-${routePath}`);
      }
    }

    if (pageErrors.length > 0) {
      throw new Error(`页面出现未捕获异常: ${pageErrors.join("; ")}`);
    }
    if (consoleErrors.length > 0) {
      const unexpected = consoleErrors.filter(
        (text) =>
          !text.includes("Failed to load resource") &&
          !text.includes("status of 401") &&
          !text.includes("status of 409") &&
          !text.includes("status of 500"),
      );
      if (unexpected.length > 0) {
        throw new Error(`控制台存在未预期错误: ${unexpected.join("; ")}`);
      }
    }

    process.stdout.write(
      "verify:core 全部断言通过（防重复请求、全局⌘K、任务卡片+历史/日志抽屉、Cron预设+KV环境变量+409冲突、告警懒加载、深浅主题及 1440/768/375 视口）\n",
    );
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch((err) => {
  process.stderr.write(`${err instanceof Error ? err.stack || err.message : String(err)}\n`);
  process.exit(1);
});
