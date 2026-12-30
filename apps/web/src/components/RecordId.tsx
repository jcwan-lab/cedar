export function matchesDisplayId(id: number, query: string): boolean {
  return query === String(id) || query === "#" + id;
}

interface RecordIdProps {
  value: string;
  displayId: number;
}

export function RecordId({ value, displayId }: RecordIdProps) {
  return (
    <bdi
      dir="ltr"
      className="shrink-0 select-text whitespace-nowrap font-mono text-xs font-normal tabular-nums text-cedar-muted"
      title={"UUID " + value}
    >
      {displayId}
    </bdi>
  );
}
