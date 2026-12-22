# CEDAR Web 客户端

前端采用 React、TypeScript 和 Vite。[页面入口](src/main.tsx)显示 API 连接状态，支持英文与简体中文切换，并保存语言偏好。

通过首页导航进入 `/cli` 可下载命令行客户端并查看命令参考。开发服务器与生产构建均从仓库的 CLI 源文件生成下载内容。

[OAuth 授权页](src/features/auth/ConsentPage.tsx)由内置签发方同源加载。先构建 Web，再按[本机授权流程](../../harness/architecture/oauth.md)启动 API，从客户端发起连接。直接在 Vite 地址打开页面无法获得请求绑定。

用户从侧栏「已授权应用」进入[授权管理页](src/features/auth/GrantsPage.tsx)。该入口只在启用内置签发方时显示。按账号、应用名、授权编号与授权时间核对记录，确认撤销后，其他连接不变。

## 本地开发

先按 [API 说明](../api/README.md)在本机 8000 端口启动后端，再从仓库根目录执行：

```sh
npm --prefix apps/web ci
./dev/start.sh web
```

打开 Vite 输出的地址。后端运行时，页面应显示 API 已连接。浏览器的 `/api` 请求由 [Vite 代理](vite.config.ts)转发到 `http://127.0.0.1:8000`。

## 检查并构建

运行 `npm --prefix apps/web run build`。TypeScript 类型检查通过后，前端产物生成到 `apps/web/dist/`。
