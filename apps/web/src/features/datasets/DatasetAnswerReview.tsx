import { useState } from "react";
import { Button } from "@heroui/react";
import { StructuredFields } from "../../components/StructuredDataDisplay";
import { reviewDatasetDraft } from "../../core/api/datasets";
import type { Locale } from "../../core/enums";
import type { DatasetItemDetail } from "../../core/types/datasets";

interface Props {
  item: DatasetItemDetail;
  workspaceId: string;
  datasetId: string;
  locale: Locale;
  onDecision: (message: string) => Promise<void>;
}

export function DatasetAnswerReview({ item, workspaceId, datasetId, locale, onDecision }: Props) {
  const zh = locale === "zh-CN";
  const review = item.review;
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!review) return null;

  async function decide(approved: boolean) {
    if (!review || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await reviewDatasetDraft(workspaceId, datasetId, item.source_item_id,
        review.draft_version_id, approved, approved ? "" : reason.trim());
      if (!res.ok) throw new Error(res.error?.message ?? (zh ? "验收失败" : "Review failed"));
      await onDecision(approved ? (zh ? "该答案已通过验收。" : "This answer has been accepted.")
        : (zh ? "已退回，草稿已保留。" : "Returned for revision. The draft has been kept."));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return <section className="space-y-3 rounded-xl border border-cedar-border p-4">
    <h2 className="font-semibold">{review.return_reason ? (zh ? "已退回返工" : "Returned for revision")
      : (zh ? "等待独立验收" : "Awaiting independent acceptance")}</h2>
    {review.return_reason && <p>{review.return_reason}</p>}
    <div className="grid gap-4 sm:grid-cols-2">
      <div><h3>{zh ? "原验收答案" : "Accepted answer"}</h3><StructuredFields data={review.accepted_payload} locale={locale} /></div>
      <div><h3>{zh ? "待验收草稿" : "Saved candidate"} v{item.draft_version}</h3><StructuredFields data={item.annotation_payload} locale={locale} /></div>
    </div>
    {review.can_review && <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="primary" isDisabled={busy} onPress={() => void decide(true)}>{zh ? "验收通过" : "Accept saved answer"}</Button>
      <input className="rounded border p-2" aria-label={zh ? "退回原因" : "Return reason"}
        placeholder={zh ? "退回原因" : "Reason for return"} maxLength={2000} value={reason} onChange={e => setReason(e.target.value)} />
      <Button size="sm" isDisabled={busy || !reason.trim()} onPress={() => void decide(false)}>{zh ? "退回返工" : "Return for revision"}</Button>
    </div>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
