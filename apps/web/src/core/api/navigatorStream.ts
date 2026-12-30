import { apiResponse } from "./client";
import { NavigatorError } from "./navigator";
import { NAV_RUN_STATES } from "../enums/navigator";
import type { Locale } from "../enums";
import type { Run } from "../types/navigator";

type Update = { type: "stage"; stage: string } | { type: "delta"; text: string; language: Locale };

function isRun(value: unknown, requestId: string): value is Run {
  if (!value || typeof value !== "object" || !("request_id" in value) || value.request_id !== requestId)
    return false;
  return (
    "state" in value &&
    NAV_RUN_STATES.some((state) => state === value.state) &&
    "stage" in value &&
    typeof value.stage === "string" &&
    "answer" in value &&
    (value.answer === null ||
      (typeof value.answer === "object" && "text" in value.answer && typeof value.answer.text === "string"))
  );
}

export async function streamNavigator(
  workspace: string,
  conversation: string,
  body: { request_id: string },
  signal: AbortSignal,
  update: (event: Update) => void,
): Promise<Run> {
  const path = `/api/workspaces/${workspace}/navigator/conversations/${conversation}/messages`;
  const response = await apiResponse(path, { method: "POST", body, signal }, "text/event-stream");
  if (!response.ok) throw new NavigatorError(response.status);
  const mime = response.headers.get("content-type")?.split(";")[0].trim();
  if (mime === "application/json") {
    const value: unknown = await response.json();
    if (isRun(value, body.request_id)) return value;
  }
  if (mime !== "text/event-stream" || !response.body) throw new NavigatorError(502);
  const reader = response.body.pipeThrough(new TextDecoderStream("utf-8", { fatal: true })).getReader();
  let buffer = "";
  let length = 0;
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) throw new NavigatorError(502);
      buffer += chunk.value;
      if (buffer.length > 2_000_000) throw new NavigatorError(502);
      // UTF-8, CRLF delimiters and JSON may all span network reads.
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        const data = frame
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        if (!data) continue;
        const event: unknown = JSON.parse(data);
        if (!event || typeof event !== "object" || !("type" in event)) throw new NavigatorError(502);
        if (event.type === "result" && "run" in event && isRun(event.run, body.request_id)) return event.run;
        if (event.type === "error" && "status" in event && typeof event.status === "number")
          throw new NavigatorError(event.status);
        if (event.type === "stage" && "stage" in event && typeof event.stage === "string") {
          update({ type: "stage", stage: event.stage });
        } else if (
          event.type === "delta" &&
          "text" in event &&
          typeof event.text === "string" &&
          "language" in event &&
          (event.language === "zh-CN" || event.language === "en")
        ) {
          length += event.text.length;
          if (length > 8000) throw new NavigatorError(502);
          update({ type: "delta", text: event.text, language: event.language });
        } else throw new NavigatorError(502);
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
