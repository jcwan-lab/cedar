import { useEffect, useId, type ReactNode } from "react";
import { Button } from "@heroui/react";
import { X } from "lucide-react";

interface ModalDialogProps {
  open: boolean;
  title: string;
  subtitle?: string;
  maxWidthClass?: string;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}

/** Crisp HeroUI-styled modal overlay with backdrop blur, Escape close, ARIA dialog semantics, and scrollable body. */
export function ModalDialog({
  open,
  title,
  subtitle,
  maxWidthClass = "max-w-lg",
  onClose,
  footer,
  children,
}: ModalDialogProps) {
  const titleId = useId();

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-cedar-ink/40 backdrop-blur-xs p-4"
      onMouseDown={e => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={`w-full ${maxWidthClass} max-h-[88vh] flex flex-col rounded-2xl border border-cedar-border bg-cedar-surface shadow-[0_24px_60px_rgba(30,27,46,0.18)] overflow-hidden`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-cedar-separator px-6 py-4 bg-cedar-surface-subtle">
          <div className="min-w-0">
            <h3 id={titleId} className="text-base font-semibold text-cedar-ink">
              {title}
            </h3>
            {subtitle && <p className="mt-0.5 text-xs text-cedar-muted">{subtitle}</p>}
          </div>
          <Button isIconOnly size="sm" variant="ghost" onPress={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-4">{children}</div>
        {footer && (
          <div className="flex items-center justify-end gap-2 border-t border-cedar-separator bg-cedar-surface-subtle px-6 py-3.5">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
