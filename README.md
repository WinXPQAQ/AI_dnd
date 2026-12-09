# AIDND · 交互式多 Agent 中文叙事工作台

AI D&D 强世界状态约束的多 Agent 中文叙事引擎与工作台（内置《潮门末班邮》《灰烬灯节前夜》等剧本）。

## 在本机游玩

需要 Python、[uv](https://docs.astral.sh/uv/) 和 Node.js 22。

在仓库根目录执行以下命令：

```sh
npm --prefix frontend ci
npm --prefix frontend run build
uv run --project backend python backend/app/main.py
```

打开 [http://127.0.0.1:5087](http://127.0.0.1:5087)。后端同时提供网页和回合接口。开发界面可另开终端运行 `npm --prefix frontend run dev`。

每次行动结束后自动存档。从首页可以切换剧本开新局或载入历史存档。

## 验证

```sh
uv run --project backend --group dev pytest backend/tests
npm --prefix frontend run lint
npm --prefix frontend run build
```

- [产品目标与首局试玩标准](docs/product-goal.md)
- [接入剧本与复核回合](docs/scenario-framework.md)
