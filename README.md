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

## M1 联调

`STORY_ID=tidepost` 启动时默认选择《潮门末班邮》。`GET /api/stories` 列出可用剧本，开档时可以在 `POST /api/session/start` 指定 `story_id`。

设置 `AIDND_DEBUG_TOKEN` 后，调试请求通过 `X-Debug-Token` 鉴权。`GET/POST /api/dev/models` 按服务端 `preset_id` 读取或更新当前浏览器会话的角色路由。`POST /api/models/probe` 接收 `{"preset_id":"ollama_gemma4_e2b"}`。远端推理服务在 AIDND 后端设置 `AIDND_OLLAMA_BASE_URL` 或 `AIDND_VLLM_BASE_URL`，填入含 `/v1` 的完整地址。对应密钥可设 `AIDND_OLLAMA_API_KEY` 或 `AIDND_VLLM_API_KEY`。

`GET /api/dev/models` 的 `profiles` 列出分角色预设，`roles` 返回当前生效的模型。向同一路径提交 `{"profile_id":"ollama_gemma_hybrid"}`，当前浏览器即可同时采用导演 `gemma3:27b` 和 NPC `gemma4:26b`。旁白按浏览器的设置运行。将同一对象放入 `POST /api/turn/replay` 的 `override_config` 可仅对这次回放应用预设。

普通回合的 `complete` 返回最终条目和玩家可见变更。快捷行动使用 `world_view.action_options` 给出的 `action_id`，并提交 `session_id`、`expected_turn` 和 `request_id`。

授权调试者通过 `GET /api/dev/sessions/{session_id}/turns/{turn_counter}/trace` 查看当前存档的回合透视。`GET /api/session/traces` 默认省略原始 NPC 回复和私有记忆，设置 `AIDND_TRACE_DETAILS=1` 后，授权调试者可查看这些字段。受控的 `POST /api/turn/replay` 从目标回合的前置快照重跑，返回临时条目和透视。旧存档可继续游玩，开始记录快照后的回合可重放。

## 验证

```sh
uv run --project backend --group dev pytest backend/tests
npm --prefix frontend run lint
npm --prefix frontend run build
```

[产品目标与首局试玩标准](docs/product-goal.md)

## 第二个剧本与通用规则

《潮门末班邮》中，末船只有一个大件舱位。玩家可以查验货签、请人推车、改走石堤，也可以接受只能送到一件货的后果。两个剧本使用同一个玩家入口和存档格式。用 `STORY_ID=tidepost PORT=5091` 启动独立剧本。[接入剧本与复核回合](docs/scenario-framework.md)
