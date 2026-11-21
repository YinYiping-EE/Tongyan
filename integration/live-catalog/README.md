# 同研项目库接口联调

此版本沿用项目库的页头、语言切换与卡片样式。项目数据来自 PostgreSQL。项目库使用项目名称或目标、方向、可投入时长及新手岗位条件查询，可分页。项目详情展示全部岗位及其所需基础、职责、技能、每周投入和剩余名额。

## 本地运行

先按 [W2 本地启动说明](../../docs/W2-运行与验收.md) 准备后端虚拟环境、已迁移的独立开发数据库、`DATABASE_URL` 和 `JWT_SECRET`。在仓库根目录安装前端编译依赖并打包。

```powershell
npm --prefix frontend ci
.\backend\.venv\Scripts\python scripts/package.py --live-catalog
.\backend\.venv\Scripts\python scripts/serve_live_catalog.py
```

打开 [本地项目库](http://127.0.0.1:8877/tongyan/projects.html)。本地联调脚本只监听回环地址，将静态页面和 API 放在同一来源。若编译器已安装在另一个工作树，可用 `--tsc` 指定其 `typescript/bin/tsc` 路径。

带 `--live-catalog` 的打包命令生成 `dist/tongyan-live-catalog.zip`。默认命令仍生成 `dist/tongyan-static.zip`。联调包替换项目库的数据读取，并增加项目详情。站点其他入口仍是原型演示，页头用“演示工作台”提示该入口的用途。

## 验收记录

在独立数据库生成 45 个项目、90 个岗位。Chrome 桌面和 360 像素视口均可浏览项目库、打开详情。核对了以下行为。

- 翻页按 20、20、5 条返回，最后一页可返回上一页。
- 关键词、方向、每周最多 4 小时和接收新手条件共同筛选。列表只展示符合条件的岗位，详情保留该项目的全部岗位。
- 从详情返回后保留筛选条件，切换语言保留未提交的筛选输入。
- 零结果、失效详情链接和服务短暂不可用分别显示相应页面状态，服务恢复后可以重试。
