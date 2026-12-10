export const LOCALES = {
  EN: "en",
  ZH_CN: "zh-CN",
} as const;

export type Locale = (typeof LOCALES)[keyof typeof LOCALES];

export const CONNECTION_STATES = {
  CHECKING: "checking",
  ONLINE: "online",
  OFFLINE: "offline",
} as const;

export type ConnectionState = (typeof CONNECTION_STATES)[keyof typeof CONNECTION_STATES];
