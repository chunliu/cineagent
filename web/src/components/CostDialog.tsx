import { useEffect, useRef } from "react";
import { useI18n } from "../lib/i18n";

interface CostDialogProps {
  open: boolean;
  title: string;
  description: string;
  busy?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function CostDialog({
  open,
  title,
  description,
  busy = false,
  onCancel,
  onConfirm,
}: CostDialogProps) {
  const { t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (open && !dialog.current?.open) {
      dialog.current?.showModal();
    } else if (!open && dialog.current?.open) {
      dialog.current?.close();
    }
  }, [open]);

  return (
    <dialog
      ref={dialog}
      className="cost-dialog"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <div className="dialog-icon" aria-hidden="true">
        ¥
      </div>
      <h2>{title}</h2>
      <p>{description}</p>
      <div className="dialog-actions">
        <button
          className="button ghost"
          disabled={busy}
          onClick={onCancel}
        >
          {t("取消")}
        </button>
        <button
          className="button primary"
          disabled={busy}
          onClick={onConfirm}
        >
          {busy ? t("提交中…") : t("确认并继续")}
        </button>
      </div>
    </dialog>
  );
}
