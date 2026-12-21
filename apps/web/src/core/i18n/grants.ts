export const grantMessages = {
  en: {
    title: "Connected apps",
    description: "Each connection grants read access within your CEDAR permissions. Revoking one leaves your other connections and sign-in intact.",
    account: "Signed in as", loading: "Loading connections…", refresh: "Refresh",
    empty: "No active connections", disabled: "App disabled", read: "Read only",
    reference: "Grant ID", since: "Authorized", until: "Expires", more: "Show more", revoke: "Revoke",
    question: "Revoke this connection?", warning: "The app will need your permission again. Its current access and refresh tokens will stop working.",
    cancel: "Cancel", confirm: "Revoke access", busy: "Revoking…", success: "Access revoked.",
    failure: "Could not verify your connections. Reload this page to check the current account and permissions.",
  },
  "zh-CN": {
    title: "已授权应用",
    description: "每条记录对应一次只读授权，范围受你的 CEDAR 权限限制。撤销这一条不会影响其他授权或当前登录。",
    account: "当前账号", loading: "正在加载授权…", refresh: "刷新",
    empty: "暂无有效授权", disabled: "应用已停用", read: "只读",
    reference: "授权编号", since: "授权时间", until: "到期时间", more: "加载更多", revoke: "撤销",
    question: "撤销这次授权吗？", warning: "对应的访问令牌和刷新令牌将立即失效。应用需要重新获得你的授权。",
    cancel: "取消", confirm: "确认撤销", busy: "正在撤销…", success: "已撤销授权。",
    failure: "无法确认当前授权状态。请重新加载页面，核对登录账号和权限。",
  },
};
