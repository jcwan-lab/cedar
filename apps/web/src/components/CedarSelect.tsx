import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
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
  required?: boolean;
  name?: string;
  ariaLabel?: string;
  wrapLabels?: boolean;
  reserveSpaceBelow?: boolean;
  size?: "sm" | "md";
  className?: string;
}

interface MenuPosition {
  left?: number;
  right?: number;
  minWidth: number;
  maxWidth: number;
  maxHeight: number;
  top?: number;
  bottom?: number;
}

const GAP_PX = 6;
const VIEWPORT_PADDING_PX = 12;
const PREFERRED_MAX_HEIGHT_PX = 260;

/** Render outside scrolling panels so the menu can flip above its trigger without clipping. */
export function CedarSelect({
  value,
  onChange,
  options,
  placeholder,
  disabled = false,
  required,
  name,
  ariaLabel,
  wrapLabels = false,
  reserveSpaceBelow = false,
  size = "md",
  className = "",
}: CedarSelectProps) {
  const [open, setOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const [position, setPosition] = useState<MenuPosition | null>(null);

  const listId = useId();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const allOptions = useMemo<CedarSelectOption[]>(() => {
    if (!placeholder || required) return options;
    const hasEmptyOption = options.some(o => o.value === "");
    if (hasEmptyOption) return options;
    return [{ value: "", label: placeholder }, ...options];
  }, [options, placeholder, required]);

  const selectedOption = useMemo(
    () => allOptions.find(opt => opt.value === value) ?? null,
    [allOptions, value],
  );

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const vw = document.documentElement.clientWidth;
    const vh = window.innerHeight;
    const available = Math.max(0, vw - VIEWPORT_PADDING_PX * 2);
    const minWidth = Math.min(rect.width, available);
    const maxWidth = Math.min(Math.max(rect.width, 280), available);
    const left = Math.max(VIEWPORT_PADDING_PX, Math.min(rect.left, vw - VIEWPORT_PADDING_PX - minWidth));
    const alignRight = left + maxWidth > vw - VIEWPORT_PADDING_PX;
    const right = Math.min(vw - left - minWidth, vw - VIEWPORT_PADDING_PX - maxWidth);
    const spaceBelow = vh - rect.bottom - GAP_PX - VIEWPORT_PADDING_PX;
    const spaceAbove = rect.top - GAP_PX - VIEWPORT_PADDING_PX;
    const openAbove = spaceBelow < 160 && spaceAbove > spaceBelow;
    const space = openAbove ? spaceAbove : spaceBelow;

    setPosition({
      minWidth,
      maxWidth,
      ...(alignRight ? { right } : { left }),
      ...(openAbove ? { bottom: vh - rect.top + GAP_PX } : { top: rect.bottom + GAP_PX }),
      maxHeight: Math.max(0, Math.min(PREFERRED_MAX_HEIGHT_PX, space)),
    });
  }, []);

  useLayoutEffect(() => {
    const trigger = triggerRef.current;
    if (!open || !trigger) return;
    updatePosition();
    const resize = new ResizeObserver(updatePosition);
    resize.observe(trigger);
    const visibility = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) setOpen(false);
    });
    visibility.observe(trigger);
    const handlePointerDown = (event: PointerEvent) => {
      if (
        event.target instanceof Node &&
        !trigger.contains(event.target) &&
        !menuRef.current?.contains(event.target)
      ) {
        setOpen(false);
      }
    };
    const handleScroll = (event: Event) => {
      if (event.target instanceof Node && event.target.contains(trigger)) updatePosition();
    };
    document.addEventListener("pointerdown", handlePointerDown, true);
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", handleScroll, true);
    return () => {
      resize.disconnect();
      visibility.disconnect();
      document.removeEventListener("pointerdown", handlePointerDown, true);
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", handleScroll, true);
    };
  }, [open, updatePosition]);

  useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  useLayoutEffect(() => {
    if (open && !allOptions[highlightedIndex]) {
      setHighlightedIndex(allOptions.findIndex(option => !option.disabled));
    }
  }, [open, allOptions, highlightedIndex]);

  useLayoutEffect(() => {
    if (open && position) {
      document.getElementById(listId + "-" + highlightedIndex)?.scrollIntoView({ block: "nearest" });
    }
  }, [open, highlightedIndex, listId, position]);

  // Stacked fields can leave room for the portal without moving the active trigger.
  const reserveSpace = reserveSpaceBelow && open && position?.top !== undefined;
  useLayoutEffect(() => {
    const trigger = triggerRef.current;
    const menu = menuRef.current;
    if (!reserveSpace || !menu || !trigger) return;
    const sync = () => {
      trigger.style.marginBottom = `${menu.offsetHeight + GAP_PX}px`;
    };
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(menu);
    return () => {
      observer.disconnect();
      trigger.style.removeProperty("margin-bottom");
    };
  }, [reserveSpace]);

  const handleOpenToggle = () => {
    if (disabled) return;
    if (!open) {
      const selected = allOptions.findIndex(o => o.value === value && !o.disabled);
      setHighlightedIndex(selected >= 0 ? selected : allOptions.findIndex(o => !o.disabled));
      triggerRef.current?.focus({ preventScroll: true });
    }
    setOpen(!open);
  };

  const handleSelect = (option: CedarSelectOption) => {
    if (option.disabled) return;
    onChange(option.value);
    setOpen(false);
    triggerRef.current?.focus({ preventScroll: true });
  };

  const handleTriggerKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (disabled) return;
    if (open && event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
    } else if (open && event.key === "Tab") {
      setOpen(false);
    } else if (event.key === "ArrowDown") {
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
        value={selectedOption?.value ?? ""}
        aria-required={required}
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-activedescendant={open && allOptions[highlightedIndex] ? listId + "-" + highlightedIndex : undefined}
        aria-haspopup="listbox"
        aria-label={ariaLabel}
        title={displayLabel}
        disabled={disabled}
        onBlur={() => setOpen(false)}
        onClick={handleOpenToggle}
        onKeyDown={handleTriggerKeyDown}
        className={`inline-flex min-w-0 items-center justify-between gap-2 rounded-xl border bg-cedar-surface text-left outline-none transition-colors ${sizeClasses} ${
          open
            ? "border-cedar-primary ring-[3px] ring-cedar-primary/15"
            : "border-cedar-field-border hover:border-cedar-field-border-hover focus:border-cedar-primary focus:ring-[3px] focus:ring-cedar-primary/15"
        } ${disabled ? "cursor-not-allowed bg-cedar-bg text-cedar-subtle opacity-70" : "cursor-pointer"} ${className}`}
      >
        <span className={`${labelClass} ${isPlaceholder ? "text-cedar-subtle" : "text-cedar-ink"}`}>
          {displayLabel}
        </span>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-cedar-muted transition-transform duration-150 ${open ? "rotate-180" : ""}`}
        />
      </button>

      {name && <input type="hidden" name={name} disabled={disabled} value={selectedOption?.value ?? ""} />}

      {open &&
        position &&
        createPortal(
          <div
            ref={menuRef}
            id={listId}
            role="listbox"
            aria-label={ariaLabel}
            onMouseDown={event => event.preventDefault()}
            style={{ position: "fixed", ...position }}
            className="z-[100] w-max overflow-y-auto overscroll-contain rounded-xl border border-cedar-border bg-cedar-surface p-1 shadow-[0_12px_32px_rgba(30,27,46,0.14)]"
          >
            {allOptions.length === 0 ? (
              <div className="px-3 py-2 text-xs text-cedar-subtle">
                {document.documentElement.lang.startsWith("zh") ? "暂无可选项" : "No options"}
              </div>
            ) : (
              allOptions.map((opt, idx) => {
                const isSelected = opt.value === value;
                const isHighlighted = idx === highlightedIndex;
                return (
                  <button
                    key={`${opt.value}-${idx}`}
                    type="button"
                    role="option"
                    id={listId + "-" + idx}
                    value={opt.value}
                    tabIndex={-1}
                    aria-selected={isSelected}
                    disabled={opt.disabled}
                    onMouseMove={() => !opt.disabled && setHighlightedIndex(idx)}
                    onClick={() => handleSelect(opt)}
                    className={`flex w-full items-center justify-between gap-2 rounded-lg text-left transition-colors ${optionSizeClasses} ${
                      opt.disabled
                        ? "cursor-not-allowed text-cedar-subtle"
                        : isSelected
                          ? "bg-cedar-primary-soft font-medium text-cedar-primary-hover"
                          : isHighlighted
                            ? "bg-cedar-surface-muted text-cedar-ink"
                            : "text-cedar-ink hover:bg-cedar-surface-muted"
                    }`}
                  >
                    <span className="min-w-0 whitespace-normal [overflow-wrap:anywhere]">{opt.label}</span>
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
