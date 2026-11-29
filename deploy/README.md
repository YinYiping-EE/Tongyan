# 同研静态站部署

线上地址：https://47.117.170.115/tongyan/

使用现有服务器 HTTPS 子路径独立发布，不运行 Node 或数据库。遵循工作区 SERVER_DEPLOYMENT.md 的方式 B。

## 发布

本文的发布命令沿用公开静态原型。带真实后端的发行包使用独立的 `/tongyan-pilot/`，操作见 [试用部署与验收](../docs/W6-试用部署与验收.md)。

在前端根目录执行 `python scripts/publish.py`。依赖 Python 3 标准库和系统 ssh/scp，使用已配置的 `aliyun-ubuntu` SSH 别名。脚本先打包、校验 SHA256，再解压到独立 release，备份配置、切换链接、检查 Nginx 和新旧站点。失败时恢复旧链接及配置。

- 静态产物：`dist/tongyan-static.zip`，仅白名单页面、脚本、样式及图片进入 site。
- 服务器：`/opt/websites/tongyan/releases/<版本>/public/tongyan/`
- 当前链接：`/opt/websites/tongyan/current`
- 路由：`/etc/nginx/calculator-sites.d/tongyan.conf`
- 配置备份：每个 release 中的 `backup/`；previous.txt 记录旧版本。
- 本机 `fullstack-web/deploy/nginx.conf` 与服务器主站须保留 `include /etc/nginx/calculator-sites.d/*.conf;`。

## 回退

后续发布需要回退时，将 current 通过临时软链接和 `mv -Tf` 指向该 release 的 previous.txt 记录的旧目录。若同时修改路由，应恢复该 release 的 backup 内配置，然后 `nginx -t && systemctl reload nginx`。首次发布没有旧版本时，移除同研路由并重新加载；保留发布目录供排查。

## 验收

检查首页内问答、projects.html、profile.html、apply.html、workspace.html、publish.html、team.html、clubs.html 和 library.html，以及中英文、筛选、申请和任务状态、文章、手机布局。缺失资源须返回 404。现有 `/`、`/scriptchisel/`、`/api/health` 均应正常。所有连接验证 TLS，不使用跳过证书校验。

项目与 AI 问答仍为本地演示，不提交真实申请、不调用真实 AI 服务。现有页面保留演示标识。以后接入 AI 时由独立后端保管密钥。

## 发布记录

2026-10-19 首次上线，版本：20261019T083836Z。此前无同研 release；首次回退应移除同研路由后校验并 reload Nginx。主站原配置备份位于 /opt/websites/tongyan/releases/20261019T083836Z/backup/calculator。

2026-10-24 更新项目库、个人资料、申请、工作台、发布招募及团队协作；版本：20261024T131526Z，前一版本：20261019T083836Z。当前页面共 9 个 HTML 入口，AI 问答并入首页。
