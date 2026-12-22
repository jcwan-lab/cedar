import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

export interface CedarSelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface CedarSelectProps {
  value: string;
  onChange: (value: string) => void;
  options: CedarSelectOption[];
  placeholder?: string;
  disabled?: boolean;
  ariaLabel?: string;
  wrapLabels?: boolean;
  size?: "sm" | "md";
  className?: string;
}

interface MenuPosition {
  left: number;
  minWidth: number;
  maxWidth: number;
  maxHeight: number;
  top?: number;
  bottom?: number;
}

const GAP_PX = 6;
const VIEWPORT_PADDING_PX = 12;
const PREFERRED_MAX_HEIGHT_PX = 260;

/**
 * Custom Portal-based select dropdown that always anchors strictly below
 * (or cleanly above when near the bottom viewport edge) its trigger input,
 * preventing macOS native <select> popups from covering inputs and labels.
 */
export function CedarSelect({
  value,
  onChange,
  options,
  placeholder,
  disabled = false,
  ariaLabel,
  wrapLabels = false,
  size = "md",
  className = "",
}: CedarSelectProps) {
  const [open, setOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const [position, setPosition] = useState<MenuPosition | null>(null);

  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const allOptions = useMemo<CedarSelectOption[]>(() => {
    if (!placeholder) return options;
    const hasEmptyOption = options.some(o => o.value === "");
    if (hasEmptyOption) return options;
    return [{ value: "", label: placeholder }, ...options];
  }, [options, placeholder]);

  const selectedOption = useMemo(
    () => allOptions.find(opt => opt.value === value) ?? null,
    [allOptions, value],
  );

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    const spaceBelow = vh - rect.bottom - GAP_PX - VIEWPORT_PADDING_PX;
    const spaceAbove = rect.top - GAP_PX - VIEWPORT_PADDING_PX;
    const openAbove = spaceBelow < 160 && spaceAbove > spaceBelow;

    const maxWidth = Math.min(Math.max(rect.width, 280), vw - VIEWPORT_PADDING_PX * 2);
    const left = Math.max(VIEWPORT_PADDING_PX, Math.min(rect.left, vw - VIEWPORT_PADDING_PX - rect.width));

    if (openAbove) {
      setPosition({
        left,
        minWidth: rect.width,
        maxWidth,
        bottom: vh - rect.top + GAP_PX,
        maxHeight: Math.min(PREFERRED_MAX_HEIGHT_PX, Math.max(120, spaceAbove)),
      });
    } else {
      setPosition({
        left,
        minWidth: rect.width,
        maxWidth,
        top: rect.bottom + GAP_PX,
        maxHeight: Math.min(PREFERRED_MAX_HEIGHT_PX, Math.max(120, spaceBelow)),
      });
    }
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      if (!target) return;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    const handleReposition = (event: Event) => {
      if (event.type === "scroll" && menuRef.current?.contains(event.target as Node | null)) {
        return;
      }
      updatePosition();
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("resize", handleReposition);
    window.addEventListener("scroll", handleReposition, true);

    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("resize", handleReposition);
      window.removeEventListener("scroll", handleReposition, true);
    };
  }, [open, updatePosition]);

  const handleOpenToggle = () => {
    if (disabled) return;
    setOpen(prev => {
      const next = !prev;
      if (next) {
        const currentIdx = allOptions.findIndex(o => o.value === value && !o.disabled);
        setHighlightedIndex(currentIdx >= 0 ? currentIdx : 0);
      }
      return next;
    });
  };

  const handleSelect = (option: CedarSelectOption) => {
    if (option.disabled) return;
    onChange(option.value);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const handleTriggerKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (disabled) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!open) {
        handleOpenToggle();
      } else {
        setHighlightedIndex(prev => {
          for (let i = 1; i <= allOptions.length; i++) {
            const idx = (prev + i) % allOptions.length;
            if (!allOptions[idx]?.disabled) return idx;
          }
          return prev;
        });
      }
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        handleOpenToggle();
      } else {
        setHighlightedIndex(prev => {
          for (let i = 1; i <= allOptions.length; i++) {
            const idx = (prev - i + allOptions.length) % allOptions.length;
            if (!allOptions[idx]?.disabled) return idx;
          }
          return prev;
        });
      }
    } else if ((event.key === "Enter" || event.key === " ") && open) {
      event.preventDefault();
      const target = allOptions[highlightedIndex];
      if (target && !target.disabled) {
        handleSelect(target);
      }
    }
  };

  const isPlaceholder = !selectedOption || (Boolean(placeholder) && selectedOption.value === "");
  const displayLabel = selectedOption ? selectedOption.label : (placeholder ?? "");

  const labelClass = wrapLabels ? "min-w-0 whitespace-normal [overflow-wrap:anywhere]" : "truncate";
  const sizeClasses =
    size === "sm"
      ? "px-2.5 py-1.5 text-xs leading-4"
      : "px-3 py-2 text-sm leading-5";

  const optionSizeClasses =
    size === "sm"
      ? "px-2.5 py-1.5 text-xs"
      : "px-3 py-2 text-sm";

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        role="combobox"
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-label={ariaLabel}
        disabled={disabled}
        onClick={handleOpenToggle}
        onKeyDown={handleTriggerKeyDown}
        className={`inline-flex items-center justify-between gap-2 rounded-xl border bg-white text-left transition-all ${sizeClasses} ${
          open
            ? "border-cedar-primary ring-[3px] ring-cedar-primary/15"
            : "border-cedar-field-border hover:border-cedar-field-border-hover focus:outline-none focus:border-cedar-primary focus:ring-[3px] focus:ring-cedar-primary/15"
        } ${disabled ? "cursor-not-allowed bg-cedar-bg text-cedar-subtle opacity-70" : "cursor-pointer"} ${className}`}
      >
        <span className={`${labelClass} ${isPlaceholder ? "text-cedar-subtle" : "text-cedar-ink"}`}>
          {displayLabel}
        </span>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-cedar-muted transition-transform duration-150 ${open ? "rotate-180" : ""}`}
        />
      </button>

      {open &&
        position &&
        createPortal(
          <div
            ref={menuRef}
            role="listbox"
            style={{
              position: "fixed",
              left: position.left,
              top: position.top,
              bottom: position.bottom,
              minWidth: position.minWidth,
              maxWidth: position.maxWidth,
              maxHeight: position.maxHeight,
            }}
            className="z-[100] overflow-y-auto rounded-xl border border-cedar-border bg-white p-1 shadow-[0_12px_32px_rgba(30,27,46,0.14)]"
          >
            {allOptions.length === 0 ? (
              <div className="px-3 py-2 text-xs text-cedar-subtle">No options</div>
            ) : (
              allOptions.map((opt, idx) => {
                const isSelected = opt.value === value;
                const isHighlighted = idx === highlightedIndex;
                return (
                  <button
                    key={`${opt.value}-${idx}`}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    disabled={opt.disabled}
                    onMouseEnter={() => setHighlightedIndex(idx)}
                    onClick={() => handleSelect(opt)}
                    className={`flex w-full items-center justify-between gap-2 rounded-lg text-left transition-colors ${optionSizeClasses} ${
                      opt.disabled
                        ? "cursor-not-allowed text-[#a5a1ba]"
                        : isSelected
                          ? "bg-cedar-primary-soft font-medium text-[#4338ca]"
                          : isHighlighted
                            ? "bg-cedar-surface-muted text-cedar-ink"
                            : "text-cedar-ink hover:bg-cedar-surface-muted"
                    }`}
                  >
                    <span className={labelClass}>{opt.label}</span>
                    {isSelected && <Check className="h-3.5 w-3.5 shrink-0 text-cedar-primary-hover" />}
                  </button>
                );
              })
            )}
          </div>,
          document.body,
        )}
    </>
  );
}
