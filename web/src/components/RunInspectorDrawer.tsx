import { Alert, App as AntdApp, Button, Drawer, Popconfirm, Skeleton } from "antd";
import { Copy, ExternalLink, RefreshCw, RotateCcw, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ApiError, runsApi, streamRunLogs } from "../api";
import { copyText, createClientId, formatDuration } from "../browser-compat";
import { useResourceQuery } from "../hooks/useResourceQuery";
import type { RunLogItem } from "../types";
import { RunStatusTag } from "./RunStatusTag";
import { StatusPill } from "./StatusPill";
import { TimeText } from "./TimeText";

const TERMINAL_SET = new Set(["succeeded", "failed", "timed_out", "cancelled", "skipped"]);

interface RunInspectorDrawerProps {
  runId: string | null;
  onClose: () => void;
  onChanged?: () => void;
  onSelectRun?: (nextRunId: string) => void;
}

/**
 * 可复用侧滑执行日志抽屉：
 * - 在任务目录、执行记录或调度总览内原地查看元数据与实时 SSE 日志，避免频繁跳页丢失筛选上下文；
 * - SSE 建连使用 0ms 延迟定时并在卸载时清理，避免 React StrictMode 打开重复流。
 */
export function RunInspectorDrawer({ runId, onClose, onChanged, onSelectRun }: RunInspectorDrawerProps) {
  const navigate = useNavigate();
  const { message } = AntdApp.useApp();

  const detailQuery = useResourceQuery(
    (signal) => (runId ? runsApi.detail(runId, signal) : Promise.resolve(null)),
    [runId],
    { enabled: Boolean(runId) },
  );

  const [logs, setLogs] = useState<RunLogItem[]>([]);
  const [streamStatus, setStreamStatus] = useState<string | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [logError, setLogError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const terminalRef = useRef<HTMLDivElement | null>(null);
  const pinnedBottomRef = useRef(true);

  useEffect(() => {
    setLogs([]);
    setStreamStatus(null);
    setLogError(null);
    setStreaming(false);

    if (!runId) {
      return;
    }

    const controller = new AbortController();
    let sseTimer: number | undefined;

    const loadLogs = async () => {
      setStreaming(true);
      try {
        const initial = await runsApi.logs(runId, 0, 500, controller.signal);
        if (controller.signal.aborted) {
          return;
        }
        setLogs(initial.items);
        setStreamStatus(initial.run_status);
        if (initial.is_terminal) {
          setStreaming(false);
          return;
        }
        // 延迟 0ms 启动 SSE，StrictMode 模拟卸载会立即 clearTimeout 避免重复建连。
        sseTimer = window.setTimeout(() => {
          if (controller.signal.aborted) {
            return;
          }
          void streamRunLogs(
            runId,
            initial.next_seq,
            {
              onLog: (item) => {
                setLogs((prev) => (prev.some((existing) => existing.seq === item.seq) ? prev : [...prev, item]));
              },
              onStatus: (statusEvent) => {
                setStreamStatus(statusEvent.run_status);
                if (statusEvent.is_terminal) {
                  setStreaming(false);
                  detailQuery.reload();
                  onChanged?.();
                }
              },
            },
            controller.signal,
          )
            .catch((err) => {
              if (err instanceof DOMException && err.name === "AbortError") {
                return;
              }
              setLogError(err instanceof ApiError ? err.message : "实时日志流中断，可点击刷新重试");
            })
            .finally(() => {
              if (!controller.signal.aborted) {
                setStreaming(false);
              }
            });
        }, 0);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setStreaming(false);
        setLogError(err instanceof ApiError ? err.message : "日志加载失败，请稍后重试");
      }
    };

    void loadLogs();
    return () => {
      if (sseTimer !== undefined) {
        window.clearTimeout(sseTimer);
      }
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  useEffect(() => {
    const el = terminalRef.current;
    if (el && pinnedBottomRef.current) {
      el.scrollTop = el.scrollHeight;
    }
  }, [logs]);

  const handleScroll = () => {
    const el = terminalRef.current;
    if (!el) {
      return;
    }
    pinnedBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 36;
  };

  const run = detailQuery.data;
  const effectiveStatus = streamStatus ?? run?.run_status ?? "";
  const isTerminal = TERMINAL_SET.has(effectiveStatus);

  const handleCancel = async () => {
    if (!runId) {
      return;
    }
    setActionBusy(true);
    try {
      await runsApi.cancel(runId, createClientId());
      message.success("已发送取消信号");
      detailQuery.reload();
      onChanged?.();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "取消执行失败");
    } finally {
      setActionBusy(false);
    }
  };

  const handleRetry = async () => {
    if (!runId) {
      return;
    }
    setActionBusy(true);
    try {
      const next = await runsApi.retry(runId, createClientId());
      message.success(`已创建重试实例：${next.run_id}`);
      onChanged?.();
      if (onSelectRun) {
        onSelectRun(next.run_id);
      } else {
        onClose();
        navigate(`/runs/${next.run_id}`);
      }
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "重试失败");
    } finally {
      setActionBusy(false);
    }
  };

  const handleCopyRunId = async () => {
    if (!runId) {
      return;
    }
    const ok = await copyText(runId);
    if (ok) {
      message.success("已复制 Run ID");
    }
  };

  const handleCopyLogs = async () => {
    const text = logs.map((item) => `[#${item.seq}] ${item.logged_at ?? "--"} [${item.stream}] ${item.content}`).join("\n");
    const ok = await copyText(text);
    if (ok) {
      message.success("已复制全部日志内容");
    }
  };

  return (
    <Drawer
      title={run ? `执行检查 · ${run.job_name_snapshot}` : runId ? `执行检查 · ${runId}` : "执行检查"}
      open={Boolean(runId)}
      onClose={onClose}
      width="min(100vw, var(--ej-detail-width))"
      extra={
        runId ? (
          <div className="ej-table-actions">
            <Button
              size="small"
              icon={<RefreshCw size={13} />}
              loading={detailQuery.refreshing}
              onClick={detailQuery.reload}
            >
              刷新
            </Button>
            <Button
              size="small"
              icon={<ExternalLink size={13} />}
              onClick={() => {
                onClose();
                navigate(`/runs/${runId}`);
              }}
            >
              独立页面
            </Button>
          </div>
        ) : null
      }
    >
      {detailQuery.initialLoading ? (
        <Skeleton active paragraph={{ rows: 7 }} />
      ) : detailQuery.error ? (
        <Alert
          type="error"
          showIcon
          message={detailQuery.error.message}
          action={
            <Button size="small" onClick={detailQuery.reload}>
              重试
            </Button>
          }
        />
      ) : run ? (
        <div className="ej-drawer-section">
          <div className="ej-drawer-run-head">
            <div className="ej-table-actions">
              <RunStatusTag status={effectiveStatus} />
              <span className="ej-code-pill">{run.run_id}</span>
              <Button size="small" icon={<Copy size={12} />} onClick={() => void handleCopyRunId()}>
                复制 ID
              </Button>
            </div>
            <div className="ej-table-actions">
              {!isTerminal ? (
                <Popconfirm
                  title="确认中止该执行实例？"
                  okText="确认取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => void handleCancel()}
                >
                  <Button size="small" danger icon={<Square size={12} />} loading={actionBusy}>
                    取消执行
                  </Button>
                </Popconfirm>
              ) : (
                <Button size="small" type="primary" icon={<RotateCcw size={12} />} loading={actionBusy} onClick={() => void handleRetry()}>
                  再次重试
                </Button>
              )}
            </div>
          </div>

          <div className="ej-inspector-meta-grid">
            <div className="ej-inspector-kv">
              <span className="ej-inspector-k">触发来源 / 尝试</span>
              <span className="ej-inspector-v ej-tabular">
                {run.trigger_source} · 第 {run.attempt}/{run.max_retries + 1} 次
              </span>
            </div>
            <div className="ej-inspector-kv">
              <span className="ej-inspector-k">执行耗时</span>
              <span className="ej-inspector-v ej-tabular">{formatDuration(run.duration_ms)}</span>
            </div>
            <div className="ej-inspector-kv">
              <span className="ej-inspector-k">开始时间</span>
              <span className="ej-inspector-v">
                <TimeText value={run.started_time || run.scheduled_time} mode="full" />
              </span>
            </div>
            <div className="ej-inspector-kv">
              <span className="ej-inspector-k">执行节点</span>
              <span className="ej-inspector-v ej-mono">{run.worker_node || "未知"}</span>
            </div>
            {run.exit_code !== null ? (
              <div className="ej-inspector-kv">
                <span className="ej-inspector-k">进程退出码</span>
                <span className="ej-inspector-v ej-mono">{run.exit_code}</span>
              </div>
            ) : null}
            {run.http_status !== null ? (
              <div className="ej-inspector-kv">
                <span className="ej-inspector-k">HTTP 状态码</span>
                <span className="ej-inspector-v ej-mono">{run.http_status}</span>
              </div>
            ) : null}
          </div>

          {run.error_message ? <Alert type="error" showIcon message="执行错误" description={run.error_message} /> : null}
          {run.result_summary ? (
            <div>
              <div className="ej-inspector-k">结果摘要</div>
              <pre className="resource-json-pre">{run.result_summary}</pre>
            </div>
          ) : null}

          <div className="ej-terminal-box">
            <div className="ej-terminal-header">
              <div className="ej-terminal-title">
                <span>实时执行日志</span>
                <StatusPill tone={streaming ? "processing" : "default"} label={streaming ? "实时流连接中" : `共 ${logs.length} 段`} />
              </div>
              {logs.length > 0 ? (
                <Button size="small" icon={<Copy size={12} />} onClick={() => void handleCopyLogs()}>
                  复制日志
                </Button>
              ) : null}
            </div>
            {logError ? <Alert type="warning" showIcon message={logError} /> : null}
            <div ref={terminalRef} className="ej-terminal-body" onScroll={handleScroll} aria-live="polite">
              {logs.length === 0 ? (
                <div className="ej-terminal-empty">暂无输出日志</div>
              ) : (
                logs.map((item) => (
                  <div key={item.seq} className="ej-terminal-line">
                    <span className="ej-terminal-seq">#{item.seq}</span>
                    <span className="ej-terminal-time">{item.logged_at ?? "--"}</span>
                    <span className={`ej-terminal-stream-${item.stream}`}>[{item.stream}]</span>
                    <span className={`ej-terminal-stream-${item.stream}`}>{item.content}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}
