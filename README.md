# 灰烬灯节前夜

一场单人中文文字冒险。你是星辉学院的奥术师赛伦。抵达余烬村时天还没全黑，明晚点灯用的钢却已经丢了。用自己的话行动、调查、施法或与人交涉，玩到次晚的点灯仪式。

## 在本机游玩

需要 Python、[uv](https://docs.astral.sh/uv/) 和 Node.js 22。默认的 DeepSeek 服务用 `DEEPSEEK_API_KEY` 配置，也可以接入本机模型。

在仓库根目录执行以下命令。

```sh
npm --prefix frontend ci
npm --prefix frontend run build
uv run --project backend python backend/app/main.py
```

打开 [http://127.0.0.1:5087](http://127.0.0.1:5087)。后端同时提供网页和回合接口。模型默认使用官方 `deepseek-flash`，可用 `DEEPSEEK_MODEL` 更改模型。开发界面可另开终端运行 `npm --prefix frontend run dev`。

每次行动结束后自动存档。从首页可以载入一局，结尾可以另开新局。存档保存在 `backend/data/stories/emberlight_demo_v1/` 的分局子目录。运行独立试玩时可把剧本目录下的两个 JSON 文件复制到空目录，在服务进程设置 `STORY_PATH` 指向该目录、`PORT` 指定另一端口。

## 按角色选择模型

DM 和 NPC 可以各自使用一个 OpenAI 兼容端点。角色配置在服务端设置，使用下列前缀。

| 角色 | 前缀 |
| --- | --- |
| DM | `DM` |
| NPC | `NPC_SPEAK` |
| 旁白 | `NARRATOR`（模型路由已注册，当前回合使用剧本旁白） |

每个前缀支持 `_BASE_URL`、`_MODEL_NAME`、`_API_KEY` 和 `_PROVIDER`。更换端点时，给该角色指定模型名和端点所需的密钥。本机回环地址可省略密钥。Provider 可设为 `openai`、`deepseek` 或 `ollama`。默认识别官方 DeepSeek 地址和本机 Ollama 默认端口。Ollama 请求默认关闭思考，以便直接输出回合裁定或台词。

在运行了 Ollama 并下载 `gemma4:e2b` 的机器上，可让 DM 继续走共用的 DeepSeek 配置，单独切换 NPC。

```sh
NPC_SPEAK_BASE_URL=http://127.0.0.1:11434/v1 \
NPC_SPEAK_MODEL_NAME=gemma4:e2b \
uv run --project backend python backend/app/main.py
```

也可以用 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL_DEFAULT` 和可选的 `LLM_PROVIDER` 设置共用模型端点。使用这组共用配置时，请使用未设置 `DEEPSEEK_API_KEY` 和 `DEEPSEEK_MODEL` 的启动环境。

## 验证

```sh
uv run --project backend --group dev pytest backend/tests
npm --prefix frontend run lint
npm --prefix frontend run build
```

[产品目标与首局试玩标准](docs/product-goal.md)

## 第二个剧本与通用规则

《潮门末班邮》中，末船只有一个大件舱位。玩家可以查验货签、请人推车、改走石堤，也可以接受只能送到一件货的后果。两个剧本使用同一个玩家入口和存档格式。用 `STORY_ID=tidepost PORT=5091` 启动独立剧本。[接入剧本与复核回合](docs/scenario-framework.md)
