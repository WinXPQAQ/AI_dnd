# 项目阅读说明

## 核心模块
- `game_engine.GameEngine` 是主协调器，构造时会读取 `stories/<story_id>/story_seed.json`、`pc_*.json` 玩家卡牌，并基于 `WorldState.from_seed` 初始化所有地点、NPC 档案与玩家列表。
- `WorldState` 负责维护可序列化的世界真相：时间/天气、地点及连接、NPC 档案、玩家列表、全局 `dialogue_log` 与当前场景。`DialoguePlatform` 基于它管理活跃 NPC 列表、台词记录、记忆同步与 NPC 状态的延迟加载。
- `LLMClient` 统一封装 OpenAI 兼容接口，实际的模型/服务商/API Key 由 `agent_conf.AgentLLMRegistry` 负责分发，可针对 DM、NPC willing、NPC speak、NPC create 配置不同的模型与密钥。

## 回合处理流程（`GameEngine.process_turn`）
1. 记录玩家输入到 `DialoguePlatform`（会自动写入 `WorldState.dialogue_log`），再收集活跃 NPC 摘要、世界元信息等，拼出 DM Agent 的 user payload。
2. `DMAgent` 返回一个 JSON 数组，数组中的每一项都包含 `action` / `npc_id` / `description`，这些动作会被记录到 `logs/dm/main/<timestamp>.json`。
3. `GameEngine` 逐条执行动作：`narration`/`enter`/`exit` 的 `description` 直接作为旁白输出给玩家；`enter`/`exit` 还会触发一次 NPC 自动发言。`create` 触发 `NPCBuilderAgent` 将自然语言 description 转成 NPC 档案。所有 DM 指令结束后，再根据 willing 结果调用 `NPCSpeakAgent` 生成其余发言。
4. 每次发言都会同步到 `WorldState.dialogue_log`、NPC 记忆以及 transcript；`exit` 在保存最新记忆与台词后持久化 NPC 状态。
5. 执行完全部动作后，把旁白片段合并、`npc_lines` 列表返回给前端，`world_notes` 暂时恒为 `[]`，`turn_counter` 自增并附带当前 `world_view`。

## 旁白与日志
- `play_opening_scene` 优先使用内置 `FIXED_OPENING_TEXT`；否则使用剧本 seed 中的 opening 文本拼接开场白，随后调用 `_initialize_scene` 将旁白落地并初始化 active_npcs。
- 所有 Agent 的系统提示、用户 payload 与原始响应都会写入 `logs/dm/...` 或 `logs/npc/<npc_id>/...`，方便离线排查。
- `_log_world_event` 仅用于写入 app.log 的诊断记录；真正的对话流由 `DialoguePlatform` 写入 `WorldState.dialogue_log`，供前端、DM prompt 与历史记录共用。

## Web 入口（`web_server.py`）
- 轻量级 Flask 应用，静态目录是 `web_client`。通过 `_engine_lock` 序列化对全局 `_engine` 的访问。
- `/api/session/start` & `/api/reset` 会重建 `GameEngine`（可选 `dialogue_id`），立即播放开场并返回 `world_view`、`session_id`、`turn_counter` 和玩家名。
- `/api/turn` 校验 `player_text` 后调用 `_engine.process_turn` 并回传结果；异常会被捕捉并返回 500。
- `/api/session`、`/api/session/history` 分别提供当前状态与转录历史；所有 API 统一在 `after_request` 中追加 CORS 头。

## agents 包
- `DMAgent`: 生成动作列表；每个元素都包含 `action`（narration/create/enter/exit）、`npc_id`（可空）以及描述用的 `description` / `roleplay_note` 字段，GameEngine 按顺序执行这些动作。
- `NPCBuilderAgent`: 接收一段自然语言 description 与上下文，输出标准化的 NPC JSON（`name/first_impression/roleplay_notes/daily_routine/dm_instruction`），供 `WorldState` 注册。
- `NPCSpeakAgent`: 依据 NPC 档案渲染系统提示模板，输入包括共享场景、玩家输入、description（充当 DM 指示）、roleplay_note、最近对话与私密记忆；返回纯文本台词。

## world_state.py & dialogue_platform.py
- `NPCProfile` / `DialogueLine` / `WorldState`：负责存储 NPC 档案、地点模板与全局 `dialogue_log`，支持种子加载、NPC 延迟恢复、active_npc 快照等能力。
- `DialoguePlatform`：基于 `WorldState` 管理 NPC 生命周期与对话分发；`record_player_line` / `record_npc_line` / `record_narration_line` 会把台词写入所有活跃 NPC 的 `current_dialogue`，同时写入 `WorldState.dialogue_log`，从而保证 DM 与 NPC 共用一份对话流。

## game_engine.py 主要逻辑
- `LLMClient` & `AgentLLMRegistry`: `LLMClient` 负责与 OpenAI 兼容接口通信；`AgentLLMRegistry` 维护“模型组”配置，每个 agent（dm/npc_willing/npc_speak/npc_create）都可以绑定到不同的服务商、模型和 API Key 环境变量。
- `GameEngine`：
  - `__init__`: 验证剧本目录、载入剧本/玩家/NPC、创建 `WorldState` 与 `DialoguePlatform`，同时准备日志目录、LLM 客户端与各类 Agent。
  - 数据加载辅助：`_load_players()`、`_build_npc_catalog()`（WorldState 负责 seed 解析与起始场景判定）。
  - 状态视图：`player_display_name`、`current_location`、`active_npc_ids`、`get_world_view()`（直接返回 `world_profile` 与 `current_scene` 的结构化快照）。
  - 日志相关：`_write_agent_log()` 将任意 Agent 调用的系统提示/输入/响应落盘；`DialoguePlatform` 统一写入 `WorldState.dialogue_log`，`_log_world_event()` 只负责写 app.log 诊断。
  - 旁白流程：`_initialize_scene(...)` 将开场旁白/active_npcs 初始化；回合内的 `narration`/`enter`/`exit` 直接把 description 写给玩家并记入日志。
  - NPC 状态持久化：`_load_persisted_npc_state()` / `_persist_npc_profile()`。
  - 回合主逻辑：`process_turn(player_text)` 调用 `DMAgent` 获取动作列表，并交由 `_execute_dm_instructions()` 顺序执行，期间会调用 `NPCSpeakAgent`、`NPCBuilderAgent` 等模块。
  - NPC 生成与指令执行：`_generate_npc_descriptor()` 将自然语言 description 交给 `NPCBuilderAgent` 生成结构化档案，`_handle_create_instruction` / `_npc_speak_line` 等辅助函数协助完成 create/enter/speak/exit 行为（enter/exit 会附带一次自动发言）。
  - 工具方法：`_safe_parse_json()`（去除 ``` 包裹并解析 JSON）、`_resolve_npc_display_name()`、`get_transcript_entries()`（把 world_events 转成 Web 客户端消费的结构）、`run_cli()`（本地调试入口）。

## 近期结构调整要点
- story seed 读取下沉至 `WorldState.load_seed`，`GameEngine` 只在初始化时获取一次 JSON，随后所有世界数据都通过 `world_state` 间接访问。
- `WorldState` 拆成 `world_profile`（世界档案：玩家背景、地点模板、NPC 档案等）、`current_scene`（time/weather/location/location_npcs/active_npcs/dialogue_log）与 `players` 三块数据，通过 `build_world_profile`/`build_current_scene`/`build_players` 重建，运行期所有状态更新都集中在 `current_scene`。
- `DialoguePlatform` 不再维护本地 `active_npcs`，而是直接操作 `WorldState.active_npcs`；地点查询同样透传到 `WorldState`，确保日志、旁白、Web 端共用一份数据。
- `DialoguePlatform` 直接把所有对话事件写入 `WorldState.dialogue_log`，`get_world_view`/DM Agent prompt 与 `/api/session/history` 读取同一份对话流。
