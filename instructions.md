# 项目阅读说明

## 核心模块
- `game_engine.GameEngine` 是主协调器，构造时会读取 `stories/<story_id>/story_seed.json`、`pc_*.json` 玩家卡牌，并基于 `WorldState.from_seed` 初始化所有地点、NPC 档案与玩家列表。
- `WorldState` 负责维护可序列化的世界真相：时间/天气、地点及连接、NPC 档案、玩家列表、最近事件与当前场景。`DialoguePlatform` 基于它管理活跃 NPC 列表、台词记录、记忆同步与 NPC 状态的延迟加载。
- `LLMClient` 对 Sopnhet API 做最薄封装，所有 Agent（DM/Narrator/NPC）都通过它请求推断，并且必须在环境变量 `SOPHNET_API_KEY` 设置后才能正常运行。

## 回合处理流程（`GameEngine.process_turn`）
1. 记录玩家输入到 `WorldState.recent_events` 与 `DialoguePlatform`，抽取最近 6 条事件、活跃 NPC 摘要、世界元信息等，拼出 DM Agent 的 user payload。
2. `DMAgent` 只输出 JSON 指令（旁白需求、NPC 控制、推理模式建议、world_notes）。响应会被记录至 `logs/dm/main/<timestamp>.json`。
3. 若 `narration_request.need_narration == true`，`NarratorAgent` 会读取世界元信息、当前地点块、recent_events 与玩家输入生成一段旁白，同时写入 DM 日志目录。
4. `npc_control.actions` 会依序驱动 `_handle_npc_requests`：
   - `create`：必要时通过 `NPCBuilderAgent` 生成描述并放入 `WorldState`。
   - `enter/exit`：更新 `DialoguePlatform.active_npcs` 并在退出时持久化 NPC 状态到 `conversation/<session>/npcs/<npc_id>.json`。
   - `speak`：`NPCSpeakAgent` 在角色专属系统提示下输出 `{"utterance","memory_updates","stage_directive"}`，对白会写回世界日志与 NPC 记忆。
5. `world_notes` 逐条写入 `WorldState.recent_events`，`turn_counter` 自增，返回旁白文本、NPC 发言数组、world_notes、debug_events 与最新 `world_view`（含当前地点详情和活跃 NPC 快照）。

## 旁白与日志
- `play_opening_scene` 优先使用内置 `FIXED_OPENING_TEXT`；否则切分 `world_meta.opening_text`，逐段调用 `NarratorAgent.narrate_opening`，把生成的文本合并为开场旁白。
- 所有 Agent 的系统提示、用户 payload 与原始响应都会写入 `logs/dm/...` 或 `logs/npc/<npc_id>/...`，方便离线排查。
- `_log_world_event` 会把事件同时推入 `WorldState.recent_events` 与 `_transcript_cache`，`get_transcript_entries` 负责把它们整理成 Web 前端消费的结构。

## Web 入口（`web_server.py`）
- 轻量级 Flask 应用，静态目录是 `web_client`。通过 `_engine_lock` 序列化对全局 `_engine` 的访问。
- `/api/session/start` & `/api/reset` 会重建 `GameEngine`（可选 `dialogue_id`），立即播放开场并返回 `world_view`、`session_id`、`turn_counter` 和玩家名。
- `/api/turn` 校验 `player_text` 后调用 `_engine.process_turn` 并回传结果；异常会被捕捉并返回 500。
- `/api/session`、`/api/session/history` 分别提供当前状态与转录历史；所有 API 统一在 `after_request` 中追加 CORS 头。

## agents 包
- `DMAgent`: 构造系统提示 `DM_SYSTEM_PROMPT`，约束输出必须是单个 JSON 对象，字段包含 `narration_request`、`npc_control.actions`、`reasoning_recommendation` 和 `world_notes`。
- `NarratorAgent`: 提供 `narrate_opening` 与 `narrate_scene`，都会 JSON 化 user payload，且负责剥离模型可能返回的 ``` 包裹。
- `NPCBuilderAgent`: 根据 DM 需求生成 NPC 描述 JSON，字段包括 `name/first_impression/roleplay_notes/daily_routine/dm_instruction`。
- `NPCSpeakAgent`: 依据 NPC 档案渲染系统提示模板，输入包括共享场景、玩家输入、DM 指示、最近对话与私密记忆；要求输出 JSON，并允许用 `stage_directive` 提醒引擎退场。

## game_engine.py 主要类与方法
- `NPCProfile`: 存储单个 NPC 的全部档案信息，字段涵盖记忆、对话历史与当前对话；`to_dict()` 负责序列化。
- `DialogueLine`: 仅封装一次台词的角色名与文本。
- `LocationState`: 记录地点描述、连接、在场 NPC/玩家 id 列表。
- `WorldState`：
  - `from_seed(...)`：根据 story seed、NPC catalog、玩家卡牌推导出起始地点并生成初始世界状态。
  - `to_dict()` / `get_dm_data()`：深拷贝当前世界数据，`get_dm_data` 会去掉 NPC 档案里的 `roleplay_notes`、`key_information` 以提供精简视图。
  - `load_seed(path)`：负责读取并解析 JSON 种子；实例会长期保存 `world_meta`、地点模板等原始信息。
  - `get_npc_profile(...)`：按 id 获取 NPC；必要时依据 descriptor 新建并注册；缺失参数将触发 `ValueError`。
  - `get_catalog_preview()`：方便 DM prompt 使用的 NPC 摘要，默认取前 6 个。
  - `get_active_npcs_snapshot()`：基于 `active_npcs`（现也保存在 WorldState）返回最近记忆与对话片段。
  - `finalize_npc_dialogue()` / `append_memory()`：在退场时把临时对话写入历史，并向记忆数组追加信息。
  - `restore_profile_state()`：把磁盘上保存的 NPC JSON 读回实体（兼容旧格式 list/tuple）。
  - `get_current_location_id()` / `set_current_location()` / `get_location_detail()` / `get_time_and_weather()`：追踪场景、地点设定与时间天气描述。
- `DialoguePlatform`：基于 WorldState 提供高层操作。
  - 构造时接收可选的 `npc_loader`，按需延迟载入 NPC 保存状态。
  - `create_npc` / `enter_npc` / `exit_npc` / `ensure_profile`：管理 NPC 生命周期，并直接维护 `WorldState.active_npcs`。
  - `record_player_line` / `record_npc_line`: 记录台词并把文本写入活跃 NPC 的记忆。
  - `append_npc_memory` / `finalize_npc_dialogue`：向 WorldState 透传记忆与收尾逻辑。
  - `get_active_npcs_snapshot` / `get_catalog_preview` / `get_location_detail`: 直接复用 WorldState 的查询能力。
- `LLMClient`: 读取 `SOPHNET_API_KEY`，封装 POST 请求 `call(messages, model)`，若响应结构异常则抛 runtime error。
- `GameEngine`：
  - `__init__`: 验证剧本目录、载入剧本/玩家/NPC、创建 `WorldState` 与 `DialoguePlatform`，同时准备日志目录、LLM 客户端与各类 Agent。
  - 数据加载辅助：`_load_players()`、`_build_npc_catalog()`（WorldState 负责 seed 解析与起始场景判定）。
  - 状态视图：`player_display_name`、`current_location`、`active_npc_ids`、`get_world_view()`（调用 `WorldState.get_dm_data()` 并追加当前场景/活跃 NPC 信息）。
  - 日志相关：`_write_agent_log()` 将任意 Agent 调用的系统提示/输入/响应落盘；`_log_world_event()` 将事件写入 `WorldState.recent_events` 并维护上限。
  - 旁白流程：`play_opening_scene()`（可走固定文本或 NarratorAgent）、`_handle_narration_request()`（根据 DM 指示生成运行时旁白并记录日志）。
  - NPC 状态持久化：`_load_persisted_npc_state()` / `_persist_npc_profile()`。
  - 回合主逻辑：`process_turn(player_text)` 负责压入玩家事件、调用 `DMAgent`、按需触发旁白、分发 NPC 指令、记录 world notes、最终返回 `narration`/`npc_lines`/`world_view`。
  - NPC 生成与指令执行：`_generate_npc_descriptor()` 通过 `NPCBuilderAgent` 填补 descriptor；`_handle_npc_requests()` 逐条解释 DM 的 `npc_control.actions`（create/enter/exit/speak），并调用 `NPCSpeakAgent` 获取台词。
  - 工具方法：`_safe_parse_json()`（去除 ``` 包裹并解析 JSON）、`_apply_reasoning_recommendation()`（根据 DM 建议切换 `dm_model`）、`_resolve_npc_display_name()`、`get_transcript_entries()`（把 world_events 转成 Web 客户端消费的结构）、`run_cli()`（本地调试入口）。

## 近期结构调整要点
- story seed 读取下沉至 `WorldState.load_seed`，`GameEngine` 只在初始化时获取一次 JSON，随后所有世界数据都通过 `world_state` 间接访问。
- `WorldState` 新增 `world_meta`、`location_templates`、`active_npcs` 与 `get_time_and_weather()`，并对外提供 `get_location_detail()`、`get_active_npcs_snapshot()` 等方法，成为唯一的“事实档案”。
- `DialoguePlatform` 不再维护本地 `active_npcs`，而是直接操作 `WorldState.active_npcs`；地点查询同样透传到 `WorldState`，确保日志、旁白、Web 端共用一份数据。
- `_log_world_event` 的事件只写入 `WorldState.recent_events`（带上限），`get_world_view`/DM Agent prompt 与 `/api/session/history` 可获得一致的事件列表。
