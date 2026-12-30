import { useEffect, useRef, useState, type PointerEvent } from "react";

interface Sizes {
  width?: number;
  wide?: boolean;
  height?: number;
  input?: number;
  full?: boolean;
}
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, Math.round(value)));
function restore(key: string): Sizes {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? "{}");
    return {
      width: Number.isFinite(saved.width) ? saved.width : undefined,
      wide: saved.wide === true,
      height: Number.isFinite(saved.height) ? saved.height : undefined,
      input: Number.isFinite(saved.input) ? saved.input : undefined,
      full: saved.full === true,
    };
  } catch {
    return {};
  }
}
function measureViewport() {
  const visible = window.visualViewport;
  const h = visible?.height ?? window.innerHeight;
  // Mobile keyboards can shrink and pan the visual viewport without moving a fixed footer.
  const bottom = Math.max(0, window.innerHeight - h - (visible?.offsetTop ?? 0));
  return { w: window.innerWidth, h, bottom };
}
export function usePanelSize(user: string, zh: boolean) {
  const key = "cedar.navigator.size." + user;
  const [sizes, set] = useState<Sizes>(() => restore(key));
  const [viewport, resize] = useState(measureViewport);
  const drag = useRef<{ id: number; start: number; origin: number; saved: Sizes } | null>(null);
  useEffect(() => {
    const update = () => resize(measureViewport());
    window.addEventListener("resize", update);
    window.visualViewport?.addEventListener("resize", update);
    window.visualViewport?.addEventListener("scroll", update);
    return () => {
      window.removeEventListener("resize", update);
      window.visualViewport?.removeEventListener("resize", update);
      window.visualViewport?.removeEventListener("scroll", update);
    };
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(sizes));
    } catch {
      /* optional */
    }
  }, [key, sizes]);
  const compact = viewport.w < 640 || viewport.h <= 360;
  const canResizeWidth = viewport.w >= 640;
  const widthMax = viewport.w < 900 ? viewport.w - 48 : Math.floor(viewport.w * 0.55);
  const width = !canResizeWidth ? viewport.w
    : sizes.wide ? widthMax : clamp(sizes.width ?? 400, 360, widthMax);
  const wide = width === widthMax;
  const height =
    compact || sizes.full ? viewport.h : clamp(sizes.height ?? viewport.h * 0.75, 360, viewport.h);
  const inputMax = Math.max(44, Math.floor((height - 160) * 0.4));
  const input = clamp(sizes.input ?? 64, 44, inputMax);
  function cancel() {
    if (!drag.current) return false;
    set(drag.current.saved);
    drag.current = null;
    return true;
  }
  const toggleWidth = () => set((old) => ({
    ...old,
    width: wide && (old.width ?? 400) >= widthMax ? undefined : old.width,
    wide: !wide,
  }));
  function handle(field: "width" | "height" | "input") {
    const horizontal = field === "width";
    const panel = field === "height";
    if ((panel && compact) || (horizontal && !canResizeWidth)) return null;
    const min = field === "input" ? 44 : 360,
      max = horizontal ? widthMax : panel ? Math.floor(viewport.h) : inputMax;
    const value = horizontal ? width : panel ? Math.round(height) : input;
    const label = horizontal ? (zh ? "面板宽度" : "Panel width")
      : panel ? (zh ? "面板高度" : "Panel height") : zh ? "输入区高度" : "Input height";
    function change(v: number) {
      const next = clamp(v, min, max);
      const beforeDrag = drag.current?.saved;
      set((old) => {
        if (horizontal) {
          return next === max
            ? { ...old, width: (beforeDrag ?? old).width, wide: true }
            : { ...old, width: next, wide: false };
        }
        return { ...old, [field]: next, full: panel ? false : old.full };
      });
    }
    function down(e: PointerEvent<HTMLDivElement>) {
      if (e.button !== 0 || drag.current) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = { id: e.pointerId, start: horizontal ? e.clientX : e.clientY, origin: value, saved: sizes };
    }
    return (
      <div
        className={horizontal ? "nav-grip nav-width-grip" : "nav-grip"}
        role="separator"
        aria-orientation={horizontal ? "vertical" : "horizontal"}
        tabIndex={0}
        aria-label={label}
        title={label}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={value}
        onDoubleClick={() => {
          if (horizontal) toggleWidth();
          else if (panel) set((old) => ({ ...old, full: !old.full }));
          else change(64);
        }}
        onKeyDown={(e) => {
          const actions: Record<string, number> = {
            [horizontal ? "ArrowLeft" : "ArrowUp"]: value + 16,
            [horizontal ? "ArrowRight" : "ArrowDown"]: value - 16,
            Home: min,
            End: max,
          };
          if (Object.hasOwn(actions, e.key)) {
            e.preventDefault();
            change(actions[e.key]);
          }
        }}
        onPointerDown={down}
        onPointerMove={(e) => {
          const d = drag.current;
          if (d?.id === e.pointerId) change(d.origin + d.start - (horizontal ? e.clientX : e.clientY));
        }}
        onPointerUp={(e) => {
          if (drag.current?.id === e.pointerId) drag.current = null;
        }}
        onLostPointerCapture={(e) => {
          if (drag.current?.id === e.pointerId) drag.current = null;
        }}
        onPointerCancel={(e) => {
          if (drag.current?.id === e.pointerId) cancel();
        }}
      />
    );
  }
  return {
    height,
    bottom: viewport.bottom,
    input,
    canResizeWidth,
    width,
    wide,
    toggleWidth,
    handle,
    cancel,
    reset: () => set({}),
  };
}
