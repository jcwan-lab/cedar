import { useState } from "react";
import type { WorkspaceGroupRecord } from "../../core/api/acl";
import type { Participant, StepAssignment } from "../../core/api/workflow";

export const emptyAssignment = (): StepAssignment => ({ assigned_user_ids: [], assigned_group_ids: [] });

export function eligibleMembers(
  value: StepAssignment, members: Participant[], groups: WorkspaceGroupRecord[],
) {
  const ids = new Set(value.assigned_user_ids);
  for (const group of groups) {
    if (value.assigned_group_ids.includes(group.id)) group.member_user_ids.forEach(id => ids.add(id));
  }
  return members.filter(m => ids.has(m.user_id));
}

interface Props {
  title: string;
  isZh: boolean;
  members: Participant[];
  groups: WorkspaceGroupRecord[];
  value: StepAssignment;
  onChange: (value: StepAssignment) => void;
}

export function StepParticipants({ title, isZh, members, groups, value, onChange }: Props) {
  const [query, setQuery] = useState("");
  const count = eligibleMembers(value, members, groups).length;
  const options = [
    ...groups.map(g => ({ id: g.id, label: g.name, group: true })),
    ...members.map(m => ({ id: m.user_id, label: m.username, group: false })),
  ];
  const selected = (id: string, group: boolean) =>
    (group ? value.assigned_group_ids : value.assigned_user_ids).includes(id);
  function toggle(id: string, group: boolean) {
    const field = group ? "assigned_group_ids" : "assigned_user_ids";
    const ids = value[field];
    onChange({ ...value, [field]: ids.includes(id) ? ids.filter(v => v !== id) : [...ids, id] });
  }
  const filtered = options.filter(o => o.label.toLowerCase().includes(query.trim().toLowerCase()));
  const missing = value.assigned_user_ids.filter(id => !members.some(m => m.user_id === id));
  return (
    <details className="rounded-xl border border-cedar-border bg-cedar-surface p-3 text-xs">
      <summary className="cursor-pointer font-semibold text-cedar-ink">
        {title}
        <span className={count ? "ml-3 text-cedar-primary" : "ml-3 text-cedar-muted"}>
          {count ? (isZh ? `${count} 人` : `${count} assigned`) : (isZh ? "选择成员或人员组" : "Choose people or groups")}
        </span>
        <span className="ml-2 break-words font-normal text-cedar-muted">
          {options.filter(o => selected(o.id, o.group)).map(o => (o.group ? "@" : "") + o.label).join(", ")}
        </span>
      </summary>
      <input type="search" aria-label={title} value={query} onChange={e => setQuery(e.target.value)}
        className="my-2 w-full rounded-lg border border-cedar-border px-3 py-2"
        placeholder={isZh ? "搜索成员或人员组" : "Search people and groups"} />
      <div className="max-h-40 space-y-1 overflow-y-auto">
        {missing.map(id => <button key={id} type="button" className="block text-amber-700" onClick={() => toggle(id, false)}>
          {isZh ? "移除不可用成员" : "Remove unavailable member"} · {id.slice(0, 8)} ×
        </button>)}
        {filtered.map(o => (
          <label key={String(o.group) + o.id} className="flex cursor-pointer items-center gap-2 rounded-lg p-2 hover:bg-cedar-surface-muted">
            <input type="checkbox" checked={selected(o.id, o.group)} onChange={() => toggle(o.id, o.group)} />
            {o.label}
            {o.group && <span className="text-cedar-muted">{isZh ? "人员组" : "Group"}</span>}
          </label>
        ))}
        {!filtered.length && <p>{isZh ? "没有匹配的成员或人员组" : "No matching people or groups"}</p>}
      </div>
    </details>
  );
}
