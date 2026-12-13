import type { Locale, ModuleKey } from "../enums";

export interface AppMessages {
  description: string;
  language: string;
  checking: string;
  online: string;
  offline: string;
  signInTitle: string;
  username: string;
  password: string;
  signIn: string;
  signingIn: string;
  signOut: string;
  workspace: string;
  noWorkspace: string;
  platformAdmin: string;
  workspaceAdmin: string;
  enabledModules: string;
  noModules: string;
  loginFailed: string;
  rateLimited: string;
  sessionExpired: string;
  moduleLabels: Record<ModuleKey, string>;
}

export const messages: Record<Locale, AppMessages> = {
  en: {
    description: "Data curation, dataset versioning and model evaluation",
    language: "Language",
    checking: "Connecting to API…",
    online: "API connected",
    offline: "API unavailable",
    signInTitle: "Sign in to CEDAR",
    username: "Username",
    password: "Password",
    signIn: "Sign in",
    signingIn: "Signing in…",
    signOut: "Sign out",
    workspace: "Workspace",
    noWorkspace: "No workspace assigned yet",
    platformAdmin: "Platform Admin",
    workspaceAdmin: "Workspace Admin",
    enabledModules: "Enabled modules in this workspace",
    noModules: "No modules enabled yet. Contact your workspace admin.",
    loginFailed: "Sign-in failed. Check your username and password.",
    rateLimited: "Too many failed attempts. Please try again later.",
    sessionExpired: "Your session has expired. Please sign in again.",
    moduleLabels: {
      projects: "Projects",
      templates: "Templates",
      datasets: "Datasets",
      exports: "Exports",
      runners: "Runners",
      evaluations: "Evaluations",
    },
  },
  "zh-CN": {
    description: "数据整理、数据集版本管理与模型评估",
    language: "语言",
    checking: "正在连接 API…",
    online: "API 已连接",
    offline: "API 无法连接",
    signInTitle: "登录 CEDAR",
    username: "用户名",
    password: "密码",
    signIn: "登录",
    signingIn: "正在登录…",
    signOut: "退出登录",
    workspace: "工作区",
    noWorkspace: "尚未加入任何工作区",
    platformAdmin: "平台管理员",
    workspaceAdmin: "工作区管理员",
    enabledModules: "当前工作区已开启的模块",
    noModules: "暂未开启任何业务模块，请联系工作区管理员授权。",
    loginFailed: "登录失败，请检查用户名和密码。",
    rateLimited: "登录失败次数过多，请稍后再试。",
    sessionExpired: "会话已失效，请重新登录。",
    moduleLabels: {
      projects: "项目标注",
      templates: "标注模板",
      datasets: "数据集",
      exports: "训练导出",
      runners: "评估 Runner",
      evaluations: "模型评估",
    },
  },
};
