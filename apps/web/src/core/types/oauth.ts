import type { ConsentDecision } from "../enums/oauth";

export interface ConsentDetails {
  request_id: string;
  grant_days: number;
  status: "pending";
  expires_at: string;
  client_id: string;
  client_name: string;
  redirect_uri: string;
  resource: string;
  scope: "cedar.read";
  user_id: string;
  username: string;
}

export interface ConsentSubmission {
  decision: ConsentDecision;
  user_id: string;
}

export interface ConsentResult {
  redirect_uri: string;
}

export interface GrantSummary {
  id: string;
  client_id: string;
  client_name: string;
  resource: string;
  scope: "cedar.read";
  created_at: string;
  expires_at: string;
  client_enabled: boolean;
}

export interface GrantList {
  user_id: string;
  items: GrantSummary[];
  next_offset: number | null;
}
