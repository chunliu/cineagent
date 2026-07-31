import { useI18n } from "../lib/i18n";

const labels: Record<string, string> = {
  queued: "排队中",
  running: "处理中",
  succeeded: "已完成",
  failed: "失败",
  unknown: "待确认",
  pending: "待审核",
  partial: "部分审核",
  approved: "已批准",
  rejected: "已驳回",
};

export function StatusBadge({ value }: { value: string }) {
  const { t } = useI18n();
  return (
    <span className={`status-badge status-${value}`}>
      <span aria-hidden="true" />
      {labels[value] ? t(labels[value]) : value}
    </span>
  );
}
