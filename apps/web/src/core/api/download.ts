import { withAttachmentDownload } from "./jobs";

export function saveArtifact(url: string, filename: string) {
  const signed = new URL(url, window.location.origin);
  if (signed.username || signed.password) throw new Error("Unexpected download credentials");
  const local = signed.origin === window.location.origin && signed.pathname.startsWith("/api/storage/signed/");
  const objectStore =
    ["https:", "http:"].includes(signed.protocol) &&
    !!signed.searchParams.get("X-Amz-Signature");
  if (!local && !objectStore) {
    throw new Error("Unexpected download origin");
  }
  const a = document.createElement("a");
  // S3 signs the exact query string. Only CEDAR's local endpoint accepts an extra flag.
  a.href = local ? withAttachmentDownload(signed.href) : url;
  if (!local) a.target = "_blank";
  a.download = filename;
  a.rel = "noreferrer";
  document.body.appendChild(a);
  a.click();
  a.remove();
}
