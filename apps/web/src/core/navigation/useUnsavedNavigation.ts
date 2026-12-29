import { useEffect } from "react";
import type { Locale } from "../enums";

export function useUnsavedNavigation(dirty: boolean, locale: Locale) {
  useEffect(() => {
    if (!dirty) return;
    const guard = (event: Event) => {
      if (event.defaultPrevented) return;
      if (!window.confirm(locale === "zh-CN" ? "有修改尚未保存。放弃修改并离开？" : "Discard unsaved changes and leave?"))
        event.preventDefault();
    };
    const unload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("cedar:before-navigate", guard);
    window.addEventListener("beforeunload", unload);
    return () => {
      window.removeEventListener("cedar:before-navigate", guard);
      window.removeEventListener("beforeunload", unload);
    };
  }, [dirty, locale]);
}
