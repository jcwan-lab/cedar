export const CONSENT_DECISIONS = {
  ALLOW: "allow",
  DENY: "deny",
} as const;

export type ConsentDecision = (typeof CONSENT_DECISIONS)[keyof typeof CONSENT_DECISIONS];
