# 灰烬灯节前夜

一场单人中文文字冒险。你是星辉学院的奥术师赛伦。抵达余烬村时天还没全黑，明晚点灯用的钢却已经丢了。用自己的话行动、调查、施法或与人交涉，玩到次晚的点灯仪式。

## 在本机游玩

需要 Python、[uv](https://docs.astral.sh/uv/) 和 Node.js 22。启动后端的终端需要有 `DEEPSEEK_API_KEY`。

在仓库根目录执行以下命令。

```sh
npm --prefix frontend ci
npm --prefix frontend run build
uv run --project backend python backend/app/main.py
```

打开 [http://127.0.0.1:5087](http://127.0.0.1:5087)。后端同时提供网页和回合接口。模型默认使用官方 `deepseek-flash`，可用 `DEEPSEEK_MODEL` 更改模型。开发界面可另开终端运行 `npm --prefix frontend run dev`。

每次行动结束后自动存档。从首页可以载入一局，结尾可以另开新局。存档保存在 `backend/data/stories/emberlight_demo_v1/` 的分局子目录。运行独立试玩时可把剧本目录下的两个 JSON 文件复制到空目录，在服务进程设置 `STORY_PATH` 指向该目录、`PORT` 指定另一端口。

## 验证

```sh
uv run --project backend --group dev pytest backend/tests
npm --prefix frontend run lint
npm --prefix frontend run build
```

[产品目标与首局试玩标准](docs/product-goal.md)

## 第二个剧本与通用规则

《潮门末班邮》中，末船只有一个大件舱位。玩家可以查验货签、请人推车、改走石堤，也可以接受只能送到一件货的后果。两个剧本使用同一个玩家入口和存档格式。用 `STORY_ID=tidepost PORT=5091` 启动独立剧本。[接入剧本与复核回合](docs/scenario-framework.md)
