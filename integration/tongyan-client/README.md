# 同研前端 API 客户端

这是独立的接入模块。页面保留原有设计和导航，逐步把浏览器模拟状态换成服务端返回值。支持账号、画像、招募及版本、收藏、申请、队伍、看板、资料、规则推荐、社团、文章和反馈后台。

## 接入方式

- 静态 HTML / JavaScript 从构建产物导入 `client.js`，使用 `<script type="module">`。
- TypeScript 前端可导入 `client.ts` 源码，或使用编译后的 `client.js` 和同目录声明文件。
- 从仓库根目录运行 `node frontend/node_modules/typescript/bin/tsc -p integration/tongyan-client/tsconfig.json`，产物写入 `dist/tongyan-client/`。接入模块本身无运行时前端依赖。
- 已下载 ZIP 时，直接使用解压后的 `client.js` 和声明文件，源码位于 `source/`。从仓库重新打包用 `python scripts/package_client.py`。

正式同域 API 使用默认路径 `/tongyan/api/v1`。隔离试用路径用 `/tongyan-pilot/api/v1`。一份页面应用持有一个客户端实例，加载时恢复会话。浏览器管理登录 Cookie，客户端仅在内存保存写请求所需的 CSRF 值。

```js
import { createTongyanClient, TongyanApiError } from './tongyan-client/client.js'

const api = createTongyanClient()
const account = await api.auth.restoreSession() // 未登录返回 null
const result = await api.projects.list({
  direction: 'ai', beginners: true, max_hours: 4
})
renderProjectCards(result.items)
```

登录使用 `api.auth.login({ username, password })`。注册使用 `api.auth.register(credentials, inviteCode)`，成功后显式登录。调用 `api.auth.logout()` 结束会话。正式页面按 `account.is_admin` 显示管理入口，具体权限由接口检查。用户身份、状态和权限均来自接口。使用渲染框架默认转义，或通过 `textContent` 写入昵称、来源与提示等内容。

## 操作与页面对应

| 页面 | 客户端方法 |
| --- | --- |
| 首页、项目库和详情 | `projects.list`、`projects.details`、`matching.recommend` |
| 招募表单及负责人工作台 | `projects.mine`、`projects.create`、`projects.editDraft`、`projects.publish`、`projects.revise`、`projects.history`、`projects.copy`、`projects.status` |
| 画像、申请、收藏、邀请 | `profile`、`applications`、`favorites` |
| 团队工作区 | `teams`、`tasks`、`resources`、`matching.coverage` |
| 社团、经验库、投稿及管理 | `clubs`、`articles`、`feedback`、`admin` |

项目编号和岗位编号使用服务端 ID。详情、工作台、候选组合中出现的本地原型示例不能直接提交。已发布项目通过 `revise` 写入招募版本。学生确认邀请时调用 `applications.accept(invitationId, seenRevision)`。第二个参数是已向学生展示并由其确认的招募版本。若出现 `RECRUITMENT_CHANGED`，刷新项目详情，重新展示变化并等待用户确认。任务的写操作使用当前 `version`，发生 `VERSION_CONFLICT` 时刷新再让用户决定是否提交。

服务器错误以 `TongyanApiError` 返回，含 `status`、`code`、`message` 和 `requestId`。按 `code` 提供业务动作。401 时可引导登录，403 表示当前动作权限不足，404 表示该记录当前不可访问。HTTP 204 的方法返回 `undefined`。项目列表和规则推荐支持传入 `AbortSignal`。

## 验证

对隔离库运行 API，使用 `node integration/tongyan-client/check-routes.mjs http://127.0.0.1:8006`，可比对客户端和运行实例的业务接口路径及方法。准备两个单次邀请码，放入 `TONGYAN_CLIENT_OWNER_CODE` 与 `TONGYAN_CLIENT_STUDENT_CODE` 后运行 `node integration/tongyan-client/check-client.mjs http://127.0.0.1:8006`。该检查会创建两个账号、招募和组队记录，并走查任务验收和资料读取。测试只在隔离库生成数据。
