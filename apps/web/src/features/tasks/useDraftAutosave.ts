import { useEffect, useRef, useState } from "react";

type SaveResult = { version: number; updated_at: string };
type Save = (expectedVersion: number, requestId: string) => Promise<SaveResult>;

interface Session {
  version: number;
  edits: number;
  saved: number;
  pending: Promise<boolean> | null;
  request?: { edit: number; id: string; send: Save };
}

function session(version: number): Session {
  return { version, edits: 0, saved: 0, pending: null };
}

export function useDraftAutosave(save: Save, confirmDiscard: string) {
  const current = useRef(session(0));
  const sender = useRef(save);
  sender.current = save;
  const [change, setChange] = useState(0);
  const [status, setStatus] = useState<"idle" | "dirty" | "saving" | "saved" | "error">("idle");
  const [savedAt, setSavedAt] = useState("");
  const [failure, setFailure] = useState("");

  function reset(version: number, updatedAt?: string) {
    current.current = session(version);
    setStatus(updatedAt ? "saved" : "idle");
    setSavedAt(updatedAt ?? "");
    setFailure("");
  }

  useEffect(() => () => { current.current = session(0); }, []);

  function edited() {
    current.current.edits++;
    setStatus("dirty");
    setChange(n => n + 1);
  }

  async function flush(): Promise<boolean> {
    const state = current.current;
    if (state.pending) {
      if (!(await state.pending) || current.current !== state) return false;
      return flush();
    }
    if (state.saved === state.edits) return true;
    // Retry the original snapshot and key if an acknowledgement was lost.
    const request = state.request ?? { edit: state.edits, id: crypto.randomUUID?.() ?? `draft-${Date.now()}-${Math.random().toString(36).slice(2)}`, send: sender.current };
    state.request = request;
    setStatus("saving");
    state.pending = (async () => {
      try {
        const result = await request.send(state.version, request.id);
        if (current.current !== state) return false;
        state.version = result.version;
        state.saved = request.edit;
        state.request = undefined;
        setSavedAt(result.updated_at);
        setFailure("");
        setStatus(state.saved === state.edits ? "saved" : "dirty");
        return true;
      } catch (error) {
        if (current.current === state) {
          // Validation and API rejections are definitive; transport failures are ambiguous.
          if (!(error instanceof TypeError)) state.request = undefined;
          setFailure(error instanceof Error ? error.message : String(error));
          setStatus("error");
        }
        return false;
      } finally {
        state.pending = null;
      }
    })();
    return await state.pending && current.current === state && (state.edits === state.saved || await flush());
  }

  useEffect(() => {
    if (current.current.edits === current.current.saved) return;
    const timer = window.setTimeout(() => { void flush(); }, 900);
    return () => window.clearTimeout(timer);
  }, [change]);

  function canLeave() {
    const s = current.current;
    return s.edits === s.saved || window.confirm(confirmDiscard);
  }
  useEffect(() => {
    function unload(e: BeforeUnloadEvent) {
      const s = current.current;
      if (s.edits !== s.saved) { e.preventDefault(); e.returnValue = ""; }
    }
    function navigate(e: Event) { if (!canLeave()) e.preventDefault(); }
    window.addEventListener("beforeunload", unload);
    window.addEventListener("cedar:before-navigate", navigate);
    return () => {
      window.removeEventListener("beforeunload", unload);
      window.removeEventListener("cedar:before-navigate", navigate);
    };
  }, [confirmDiscard]);
  return { reset, edited, flush, canLeave, version: () => current.current.version, status, failure, savedAt };
}
