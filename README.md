# 同研 Tongyan

## [点击进入同研 Beta 试用站 →](https://47.117.170.115/tongyan-pilot/)

[English demo](https://47.117.170.115/tongyan-pilot/?lang=en) · [试用指南](https://47.117.170.115/tongyan-pilot/guide.html) · [Beta 阶段总结](https://bbs.csdn.net/topics/620645500) · [反馈问题](https://github.com/YinYiping-EE/Tongyan/issues)

同研帮助学生为校园科研、竞赛和课程项目寻找队友。学生可以按兴趣、技能和每周投入时间选择岗位，负责人可以发布招募、邀请成员入队，并在任务看板验收成果。

## 快速体验

**老师、助教和同学可直接用手机或电脑浏览器访问，无需安装。** 未登录也能浏览公开项目、经验文章和竞赛信息。

| 想体验的功能 | 操作建议 |
| --- | --- |
| [找项目](https://47.117.170.115/tongyan-pilot/) | 输入“每周最多 4 小时，想做数据标注”，查看推荐理由，再到[项目库](https://47.117.170.115/tongyan-pilot/projects.html)核对技能、每周投入、余量和截止时间。 |
| [了解项目能学什么](https://47.117.170.115/tongyan-pilot/index.html?lang=zh&mode=knowledge&about=16) | 在智能灌溉项目中问“硬件岗位能学到什么，需要先学什么？”，将答复与岗位职责对照。 |
| [查经验](https://47.117.170.115/tongyan-pilot/library.html) | 打开一篇公开文章。登录后针对文章提问，展开引文核对原文和版本。 |
| [找竞赛](https://47.117.170.115/tongyan-pilot/competitions.html) | 按月份和方向筛选，打开详情核对报名日期和信息来源，再返回原列表。 |
| [比较岗位](https://47.117.170.115/tongyan-pilot/workspace.html) | 登录并收藏项目，从收藏中选择 2–3 个岗位。可以比较同一项目的不同岗位，也可以结合个人资料查看适配情况。 |

完整组队演示请使用专门的试用项目和两个独立账号。新用户注册需要组织者提供的邀请码。

1. **负责人**发布招募。**申请者**选择岗位，填写每周可投入时间和申请说明。
2. **负责人**审核申请并发出邀请。**申请者**在邀请到期和招募截止中较早的时间前确认。确认入队后再核对名额和成员名单。
3. **负责人**分配任务并写明验收标准。**成员**提交成果后，若发现链接有误，可在任务截止前更正待验收的提交。负责人需核对最新版本后再验收。

## 版本与本地运行

| 版本 | 代码与用途 |
| --- | --- |
| [Beta 全栈版](https://github.com/YinYiping-EE/Tongyan/tree/6c8371e5997bd4dd6adc2e3a2ab2064ceecfb03d) | 2026 年 12 月 13 日核对的公网前端和 API 均为 [`6c8371e`](https://github.com/YinYiping-EE/Tongyan/commit/6c8371e5997bd4dd6adc2e3a2ab2064ceecfb03d)。使用 FastAPI 和 PostgreSQL，支持账号、招募、问答和团队协作。 |
| [静态原型](https://47.117.170.115/tongyan/) | 默认分支 `main` 提供本地示例数据和模拟申请，适合浏览界面与交互。 |

### 运行 Beta 全栈版

准备 Python 3.11 或 3.12、Node.js 22.12 及以上版本和独立的空 PostgreSQL 数据库。以下命令将全栈代码下载到单独目录，并检出上表对应的版本。

```bash
git clone --branch improvement/beta-role-fit https://github.com/YinYiping-EE/Tongyan.git Tongyan-Beta
cd Tongyan-Beta
git switch --detach 6c8371e5997bd4dd6adc2e3a2ab2064ceecfb03d
```

按照[全栈版启动说明](https://github.com/YinYiping-EE/Tongyan/blob/6c8371e5997bd4dd6adc2e3a2ab2064ceecfb03d/integration/live-catalog/README.md#本地运行)设置本地 `DATABASE_URL` 和 `JWT_SECRET`，安装依赖、执行迁移、生成邀请码并启动服务。请勿将密钥或邀请码提交至仓库。

[试用部署与验收](https://github.com/YinYiping-EE/Tongyan/blob/6c8371e5997bd4dd6adc2e3a2ab2064ceecfb03d/docs/W6-试用部署与验收.md) · [AI 对照评测](https://github.com/YinYiping-EE/Tongyan/blob/6c8371e5997bd4dd6adc2e3a2ab2064ceecfb03d/docs/W7-AI对照评测.md) · [邀请确认截止规则](docs/组队邀请确认截止.md)

### 运行静态原型

在 `main` 分支根目录打开 [index.html](index.html)，或运行以下命令后访问 `http://127.0.0.1:8876/`。

```bash
python -m http.server 8876 --bind 127.0.0.1
```

- 首页支持“找项目”和“问经验”两种模式。使用 `?view=knowledge` 进入问答，使用 `?capture=1` 固定粒子位置以便截图。
- 右上角可切换中文与英文，也可用 `?lang=zh` 或 `?lang=en` 指定语言。切换时保留筛选、收藏与手动输入。翻译集中在 [i18n.js](i18n.js)。
- [社团页](clubs.html)支持方向筛选与搜索，[经验库](library.html)支持检索与全文阅读。共享示例数据位于 [data.js](data.js)，目录页交互位于 [pages.js](pages.js)。
- 合作单位[福州大学 206 智能车队](https://fzu-206.netlify.app/)使用原始 Logo，介绍依据其官网整理，独立于本地示例社团展示。
- 静态原型使用 Nginx 托管。发布步骤见[静态部署说明](deploy/README.md)。

## Beta 课程博客

[2601_FZU-MU_SE 软件工程](https://bbs.csdn.net/forums/2601_MU_SE_FZU) · [Teamwork — Beta Sprint](https://bbs.csdn.net/topics/620628430)

| 阶段 | 文章 |
| --- | --- |
| 冲刺准备 | [Alpha 问题总结](https://bbs.csdn.net/topics/620636907) · [Beta 事前准备](https://bbs.csdn.net/topics/620635427) · [团队编码规范](https://bbs.csdn.net/topics/620635346) |
| 日志 1 | [匹配基线与问题复测](https://bbs.csdn.net/topics/620637301) |
| 日志 2 | [邀请确认与候选版回归](https://bbs.csdn.net/topics/620638926) |
| 日志 3 | [前端改版、部署与验收](https://bbs.csdn.net/topics/620641005) |
| 日志 4 | [入队、AI 评测与项目配图](https://bbs.csdn.net/topics/620644200) |
| 日志 5 | [成果链接更正与反馈改进](https://bbs.csdn.net/topics/620643669) |
| 调查与复盘 | [用户使用调查报告](https://bbs.csdn.net/topics/620642960) · [Beta 阶段总结](https://bbs.csdn.net/topics/620645500) |
