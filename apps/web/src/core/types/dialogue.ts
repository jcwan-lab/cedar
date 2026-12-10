export type DialogueRole = "system" | "user" | "assistant" | "tool";
export type DialogueEdgeKind = "next" | "lateral";

export interface DialoguePosition {
  x: number;
  y: number;
}

export interface DialogueNode {
  id: string;
  role: DialogueRole;
  text?: string;
  position: DialoguePosition;
  ports: string[];
  weight?: number;
  tool_calls?: Array<Record<string, unknown>>;
  tool_call_id?: string;
}

export interface DialogueEdge {
  id: string;
  source: string;
  source_port: string;
  target: string;
  target_port: string;
  kind: DialogueEdgeKind;
  order: number;
}

export interface DialogueGraph {
  schema_version: number;
  template_id: string;
  template_version: string;
  roots: string[];
  nodes: DialogueNode[];
  edges: DialogueEdge[];
  extensions: Record<string, unknown>;
  tools?: Array<Record<string, unknown>>;
  parallel_tool_calls?: boolean;
}
