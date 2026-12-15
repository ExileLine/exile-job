import { Alert, Button, Empty, Pagination, Skeleton, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

import type { ApiError } from "../api";
import { formatClockTime, formatNumber } from "../browser-compat";
import { useMediaMatch } from "../hooks/useMediaMatch";
import "../styles/resources.css";

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  meta?: ReactNode;
  actions?: ReactNode;
}

/** 遵循 Y-Point Aether 的统一页头：标题、状态胶囊、用途说明与主操作区。 */
export function PageHeader({ title, subtitle, meta, actions }: PageHeaderProps) {
  return (
    <header className="ej-page-header">
      <div className="ej-page-header-main">
        <div className="ej-page-title-row">
          <h1 className="ej-page-title">{title}</h1>
          {meta}
        </div>
        {subtitle ? <p className="ej-page-subtitle">{subtitle}</p> : null}
      </div>
      {actions ? <div className="ej-page-header-actions">{actions}</div> : null}
    </header>
  );
}

interface ResourceToolbarProps {
  filters?: ReactNode;
  total?: number;
  refreshing?: boolean;
  onRefresh?: () => void;
  extra?: ReactNode;
}

/** 资源目录页统一工具栏：即时搜索/筛选、结果数与刷新按钮。 */
export function ResourceToolbar({ filters, total, refreshing, onRefresh, extra }: ResourceToolbarProps) {
  return (
    <div className="ej-filter-bar">
      <div className="ej-filter-controls">{filters}</div>
      <div className="ej-filter-meta">
        {total !== undefined ? <span className="ej-tabular">共 {formatNumber(total)} 条</span> : null}
        {extra}
        {onRefresh ? (
          <Button
            icon={<RefreshCw size={15} />}
            loading={refreshing}
            onClick={onRefresh}
            aria-label="刷新列表"
          >
            刷新
          </Button>
        ) : null}
      </div>
    </div>
  );
}

interface ResourceEmptyProps {
  hasFilters: boolean;
  emptyTitle: string;
  emptyAction?: ReactNode;
  onClearFilters?: () => void;
}

/** 严格区分“无资源”与“筛选无结果”的空状态组件。 */
export function ResourceEmpty({ hasFilters, emptyTitle, emptyAction, onClearFilters }: ResourceEmptyProps) {
  return (
    <div className="resource-empty">
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={hasFilters ? "当前筛选条件下没有匹配记录" : emptyTitle}>
        {hasFilters && onClearFilters ? (
          <Button onClick={onClearFilters}>清除筛选</Button>
        ) : (
          emptyAction ?? null
        )}
      </Empty>
    </div>
  );
}

interface ResourceCollectionProps<T extends object> {
  items: T[];
  rowKey: (item: T) => string | number;
  columns: ColumnsType<T>;
  renderCard: (item: T) => ReactNode;
  initialLoading: boolean;
  refreshing: boolean;
  error: ApiError | null;
  lastSyncedAt: Date | null;
  onRetry: () => void;
  hasFilters: boolean;
  emptyTitle: string;
  emptyAction?: ReactNode;
  onClearFilters?: () => void;
  page?: number;
  pageSize?: number;
  total?: number;
  onPageChange?: (page: number, size: number) => void;
  viewMode?: "table" | "card";
}

/**
 * 统一资源集合组件：
 * - 首次加载用 Skeleton（role="status"）；
 * - 后台刷新保留旧列表并标注 aria-busy；
 * - 错误时显示 Alert + 重试 + 上次同步时间，绝不伪装成空列表；
 * - 手机（< 768px）自动切换卡片视图；超过 20 条才显示分页。
 */
export function ResourceCollection<T extends object>({
  items,
  rowKey,
  columns,
  renderCard,
  initialLoading,
  refreshing,
  error,
  lastSyncedAt,
  onRetry,
  hasFilters,
  emptyTitle,
  emptyAction,
  onClearFilters,
  page = 1,
  pageSize = 20,
  total = items.length,
  onPageChange,
  viewMode = "table",
}: ResourceCollectionProps<T>) {
  const isMobile = useMediaMatch("(max-width: 767px)");
  const effectiveMode = isMobile ? "card" : viewMode;

  if (initialLoading) {
    return (
      <div className="resource-skeleton" role="status" aria-label="正在加载数据">
        <Skeleton active paragraph={{ rows: 5 }} />
      </div>
    );
  }

  const errorBanner = error ? (
    <Alert
      type="error"
      showIcon
      message={error.message}
      description={lastSyncedAt ? `当前展示为历史缓存，上次同步于 ${formatClockTime(lastSyncedAt)}` : "请检查服务连接或权限后重试"}
      action={
        <Button size="small" onClick={onRetry}>
          重试
        </Button>
      }
    />
  ) : null;

  if (error && items.length === 0) {
    return <div className="resource-page">{errorBanner}</div>;
  }

  if (items.length === 0) {
    return (
      <div className="resource-page">
        {errorBanner}
        <ResourceEmpty
          hasFilters={hasFilters}
          emptyTitle={emptyTitle}
          emptyAction={emptyAction}
          onClearFilters={onClearFilters}
        />
      </div>
    );
  }

  const showPagination = Boolean(onPageChange && total > 20);

  return (
    <div className="resource-page" aria-busy={refreshing}>
      {errorBanner}
      {effectiveMode === "card" ? (
        <>
          <div className="resource-card-list">
            {items.map((item) => (
              <div key={rowKey(item)}>{renderCard(item)}</div>
            ))}
          </div>
          {showPagination ? (
            <div className="resource-pagination">
              <Pagination
                current={page}
                pageSize={pageSize}
                total={total}
                showSizeChanger
                onChange={(nextPage, nextSize) => onPageChange?.(nextPage, nextSize)}
              />
            </div>
          ) : null}
        </>
      ) : (
        <div className="resource-surface">
          <div className="ej-table-scroll">
            <Table<T>
              rowKey={rowKey}
              columns={columns}
              dataSource={items}
              pagination={false}
              size="middle"
              loading={refreshing}
            />
          </div>
          {showPagination ? (
            <div className="resource-pagination">
              <Pagination
                current={page}
                pageSize={pageSize}
                total={total}
                showSizeChanger
                onChange={(nextPage, nextSize) => onPageChange?.(nextPage, nextSize)}
              />
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
