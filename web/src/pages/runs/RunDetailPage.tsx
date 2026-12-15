import { Alert, App as AntdApp, Button, Popconfirm, Skeleton, Tag } from "antd";
import { ArrowLeft, Copy, RefreshCw, RotateCcw, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { ApiError, runsApi, streamRunLogs } from "../../api";
import { copyText, createClientId, formatDuration } from "../../browser-compat";
import { PageHeader } from "../../components/ResourcePage";
import { RunStatusTag } from "../../components/RunStatusTag";
import { StatusPill } from "../../components/StatusPill";
import { TimeText } from "../../components/TimeText";
import { useResourceQuery } from "../../hooks/useResourceQuery";
import type { RunLogItem } from "../../types";
import "../../styles/run-detail.css";

const TERMINAL_SET = new Set(["succeeded", "failed", "timed_out", "cancelled", "skipped"]);

export default function RunDetailPage() {
  const { runId = "" } = useParams<{ runId: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const { message } = AntdApp.useApp();

  const routeState = location.state as { backTo?: string; backLabel?: string } | null;
  const backTo = routeState?.backTo || "/runs";
  const backLabel = routeState?.backLabel || "返回执行记录";

  const detailQuery = useResourceQuery((signal) => runsApi.detail(runId, signal), [runId], { enabled: Boolean(runId) });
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
                }
              },
            },
            controller.signal,
          )
            .catch((err) => {
              if (err instanceof DOMException && err.name === "AbortError") {
                return;
              }
              setLogError(err instanceof ApiError ? err.message : "实时日志流读取中断，可点击刷新重试");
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

  const handleCancel = async () => {
    setActionBusy(true);
    try {
      await runsApi.cancel(runId, createClientId());
      message.success("已发送取消信号");
      detailQuery.reload();
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "取消失败");
    } finally {
      setActionBusy(false);
    }
  };

  const handleRetry = async () => {
    setActionBusy(true);
    try {
      const next = await runsApi.retry(runId, createClientId());
      message.success(`已发起重试，新 Run ID: ${next.run_id}`);
      navigate(`/runs/${next.run_id}`, { state: { backTo, backLabel } });
    } catch (err) {
      message.error(err instanceof ApiError ? err.message : "重试失败");
    } finally {
      setActionBusy(false);
    }
  };

  const handleCopyRunId = async () => {
    if (await copyText(runId)) {
      message.success("已复制 Run ID");
    }
  };

  const handleCopyLogs = async () => {
    const text = logs.map((item) => `[#${item.seq}] ${item.logged_at ?? "--"} [${item.stream}] ${item.content}`).join("\n");
    if (await copyText(text)) {
      message.success("已复制全部日志内容");
    }
  };

  if (detailQuery.initialLoading) {
    return (
      <div className="resource-skeleton" role="status" aria-label="正在加载执行详情">
        <Skeleton active paragraph={{ rows: 8 }} />
      </div>
    );
  }

  const run = detailQuery.data;
  const effectiveStatus = streamStatus ?? run?.run_status ?? "";
  const isTerminal = TERMINAL_SET.has(effectiveStatus);

  return (
    <div className="run-detail-page">
      <PageHeader
        title={run ? `执行检查：${run.job_name_snapshot}` : `执行检查：${runId}`}
        subtitle="核对执行快照、重试链路与实时脱敏分段日志"
        meta={
          <>
            <RunStatusTag status={effectiveStatus} />
            <span className="ej-code-pill">{runId}</span>
            <Button size="small" icon={<Copy size={12} />} onClick={() => void handleCopyRunId()}>
              复制 ID
            </Button>
          </>
        }
        actions={
          <>
            <Button icon={<ArrowLeft size={15} />} onClick={() => navigate(backTo)}>
              {backLabel}
            </Button>
            <Button icon={<RefreshCw size={15} />} loading={detailQuery.refreshing} onClick={detailQuery.reload}>
              刷新
            </Button>
            {run && !isTerminal ? (
              <Popconfirm
                title="确认中止该执行实例？"
                okText="确认取消"
                okButtonProps={{ danger: true }}
                onConfirm={() => void handleCancel()}
              >
                <Button danger icon={<Square size={15} />} loading={actionBusy}>
                  取消执行
                </Button>
              </Popconfirm>
            ) : run ? (
              <Button type="primary" icon={<RotateCcw size={15} />} loading={actionBusy} onClick={() => void handleRetry()}>
                再次重试
              </Button>
            ) : null}
          </>
        }
      />

      {detailQuery.error ? (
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
      ) : null}

      {run ? (
        <div className="run-detail-layout">
          <aside className="run-detail-panel" aria-label="执行元数据">
            <div>
              <h2 className="run-detail-section-title">运行信息</h2>
              <div className="run-detail-kv-list">
                <div className="run-detail-kv">
                  <span className="run-detail-k">任务标识</span>
                  <span className="run-detail-v ej-mono">
                    <Link to={`/jobs/${run.job_id}/edit`}>{run.job_key_snapshot}</Link> (v{run.job_version})
                  </span>
                </div>
                <div className="run-detail-kv">
                  <span className="run-detail-k">触发来源</span>
                  <span className="run-detail-v">
                    <Tag>{run.trigger_source}</Tag>
                  </span>
                </div>
                <div className="run-detail-kv">
                  <span className="run-detail-k">尝试次数</span>
                  <span className="run-detail-v ej-tabular">
                    第 {run.attempt} / {run.max_retries + 1} 次
                  </span>
                </div>
                {run.parent_run_id ? (
                  <div className="run-detail-kv">
                    <span className="run-detail-k">前序实例</span>
                    <span className="run-detail-v ej-mono">
                      <Link to={`/runs/${run.parent_run_id}`} state={{ backTo, backLabel }}>
                        {run.parent_run_id}
                      </Link>
                    </span>
                  </div>
                ) : null}
                <div className="run-detail-kv">
                  <span className="run-detail-k">计划时间</span>
                  <span className="run-detail-v">
                    <TimeText value={run.scheduled_time} mode="full" />
                  </span>
                </div>
                <div className="run-detail-kv">
                  <span className="run-detail-k">开始时间</span>
                  <span className="run-detail-v">
                    <TimeText value={run.started_time} mode="full" />
                  </span>
                </div>
                <div className="run-detail-kv">
                  <span className="run-detail-k">结束时间</span>
                  <span className="run-detail-v">
                    <TimeText value={run.finished_time} mode="full" />
                  </span>
                </div>
                <div className="run-detail-kv">
                  <span className="run-detail-k">耗时</span>
                  <span className="run-detail-v ej-tabular">{formatDuration(run.duration_ms)}</span>
                </div>
                <div className="run-detail-kv">
                  <span className="run-detail-k">执行节点</span>
                  <span className="run-detail-v ej-mono">{run.worker_node || "未知"}</span>
                </div>
                {run.http_status !== null ? (
                  <div className="run-detail-kv">
                    <span className="run-detail-k">HTTP 状态码</span>
                    <span className="run-detail-v ej-mono">{run.http_status}</span>
                  </div>
                ) : null}
                {run.exit_code !== null ? (
                  <div className="run-detail-kv">
                    <span className="run-detail-k">进程退出码</span>
                    <span className="run-detail-v ej-mono">{run.exit_code}</span>
                  </div>
                ) : null}
                {run.triggered_by ? (
                  <div className="run-detail-kv">
                    <span className="run-detail-k">触发操作人</span>
                    <span className="run-detail-v">{run.triggered_by}</span>
                  </div>
                ) : null}
              </div>
            </div>

            {run.error_message ? <Alert type="error" showIcon message="执行错误" description={run.error_message} /> : null}
            {run.result_summary ? (
              <div>
                <h3 className="run-detail-section-title">结果摘要</h3>
                <pre className="resource-json-pre">{run.result_summary}</pre>
              </div>
            ) : null}

            <div>
              <h3 className="run-detail-section-title">脱敏执行配置快照</h3>
              <pre className="resource-json-pre">{JSON.stringify(run.executor_config_snapshot, null, 2)}</pre>
            </div>
          </aside>

          <section className="ej-terminal-box" aria-label="执行日志终端">
            <div className="ej-terminal-header">
              <div className="ej-terminal-title">
                <span>执行日志</span>
                <StatusPill tone={streaming ? "processing" : "default"} label={streaming ? "实时流连接中" : `已同步 · 共 ${logs.length} 段`} />
              </div>
              {logs.length > 0 ? (
                <Button size="small" icon={<Copy size={12} />} onClick={() => void handleCopyLogs()}>
                  复制日志
                </Button>
              ) : null}
            </div>
            {logError ? <Alert type="warning" showIcon message={logError} /> : null}
            <div ref={terminalRef} className="ej-terminal-body run-detail-terminal-tall" onScroll={handleScroll} aria-live="polite">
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
          </section>
        </div>
      ) : null}
    </div>
  );
}
