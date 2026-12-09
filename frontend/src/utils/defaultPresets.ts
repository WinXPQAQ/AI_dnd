import type { ModelConfigResponse, ModelPreset, ModelRoleKey } from '../types';

export const DEFAULT_MODEL_PRESETS: ModelPreset[] = [
  {
    id: 'ollama_gemma3_27b',
    label: '本地 Ollama · Gemma 3 27B (4090 48G 推荐)',
    base_url: 'http://127.0.0.1:11434/v1',
    model: 'gemma3:27b',
    note: '本地直连免 Key，中文对话与逻辑均衡',
  },
  {
    id: 'ollama_gemma3_12b',
    label: '本地 Ollama · Gemma 3 12B (极速)',
    base_url: 'http://127.0.0.1:11434/v1',
    model: 'gemma3:12b',
    note: '低延迟快速响应，适合快节奏试玩',
  },
  {
    id: 'vllm_gemma3_27b',
    label: '本地 vLLM · Gemma 3 27B',
    base_url: 'http://127.0.0.1:8000/v1',
    model: 'google/gemma-3-27b-it',
    note: '高吞吐并发，多 NPC 独立窗口同步推理',
  },
  {
    id: 'deepseek_chat',
    label: 'DeepSeek API (对比基准)',
    base_url: 'https://api.deepseek.com',
    model: 'deepseek-chat',
    note: '云端对照组，便于回合重放盲测对比',
  },
];

export const ROLE_META: Record<
  ModelRoleKey,
  { title: string; subtitle: string; defaultTemp: number; defaultMaxTokens: number }
> = {
  dm: {
    title: 'DM 导演',
    subtitle: '低温结构化推理：解析意图、调度节拍与生成 DirectorCue',
    defaultTemp: 0.15,
    defaultMaxTokens: 512,
  },
  narrator: {
    title: '旁白说书人',
    subtitle: '仅读已落账事实：将世界变动润色为克制中文舞台描写',
    defaultTemp: 0.55,
    defaultMaxTokens: 220,
  },
  npc: {
    title: 'NPC 独立窗口',
    subtitle: '角色隔离上下文：按各自私有记忆与人设自主应答',
    defaultTemp: 0.7,
    defaultMaxTokens: 240,
  },
};

export function createFallbackModelConfig(): ModelConfigResponse {
  return {
    narrator_mode: 'llm',
    roles: {
      dm: {
        provider: 'openai_compat',
        base_url: 'http://127.0.0.1:11434/v1',
        model: 'gemma3:27b',
        temperature: 0.15,
        max_tokens: 512,
        has_api_key: false,
      },
      narrator: {
        provider: 'openai_compat',
        base_url: 'http://127.0.0.1:11434/v1',
        model: 'gemma3:27b',
        temperature: 0.55,
        max_tokens: 220,
        has_api_key: false,
      },
      npc: {
        provider: 'openai_compat',
        base_url: 'http://127.0.0.1:11434/v1',
        model: 'gemma3:27b',
        temperature: 0.7,
        max_tokens: 240,
        has_api_key: false,
      },
    },
    presets: DEFAULT_MODEL_PRESETS,
  };
}
