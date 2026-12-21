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
