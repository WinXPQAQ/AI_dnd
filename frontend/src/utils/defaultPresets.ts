import type { ModelRoleKey, TurnTraceV1 } from '../types';

export const ROLE_META: Record<
  ModelRoleKey,
  { title: string; subtitle: string; badge: string }
> = {
  dm: {
    title: 'DM 导演',
    subtitle: '结构化裁定、动作提案与导演提示编排（由服务端路由托管）',
    badge: 'DM',
  },
  npc: {
    title: 'NPC 独立窗口',
    subtitle: '角色隔离上下文：仅注入 allowed_fact_ids 与私有记忆，物理防串台',
    badge: 'NPC',
  },
  narrator: {
    title: '旁白说书人',
    subtitle: '默认确定性模板直出；启用 LLM 润色时仅读已落账公开事件',
    badge: 'NARRATOR',
  },
};

export function createSampleV1Trace(sessionId: string | null, turnCounter: number): TurnTraceV1 {
  return {
    session_id: sessionId || '20261209_202500_demo',
    turn_counter: turnCounter > 0 ? turnCounter : 4,
    request_id: 'ef783732-36ae-4d44-9bc1-2e91f38d7ad2',
    events: [
      {
        kind: 'speaker_authorized',
        actor_id: 'npc_xiaoyu',
      },
      {
        kind: 'fact_relayed',
        actor_id: 'npc_qiaojie',
        fact_id: 'fact_seal_tag_mismatch',
      },
    ],
    cues: [
      {
        npc_id: 'npc_xiaoyu',
        decision: 'accepted',
        pacing: 'direct',
        focus_fact_ids: ['fact_tide_gate_1700'],
      },
      {
        npc_id: 'npc_qiaojie',
        decision: 'rejected',
        reason: 'fact_unavailable',
        pacing: 'ask_first',
        focus_fact_ids: ['fact_backroom_ledger_tampered'],
      },
    ],
    model_calls: [
      {
        role: 'npc',
        actor_id: 'npc_xiaoyu',
        model: 'gemma4:e2b',
        duration_ms: 420,
        first_text_ms: 135,
        allowed_fact_ids: ['fact_tide_gate_1700', 'fact_cargo_slot_single'],
      },
      {
        role: 'npc',
        actor_id: 'npc_qiaojie',
        model: 'gemma4:e2b',
        duration_ms: 380,
        first_text_ms: 120,
        allowed_fact_ids: [],
      },
      {
        role: 'dm',
        model: 'gemma4:e2b',
        duration_ms: 210,
        first_text_ms: 85,
        allowed_fact_ids: ['fact_tide_gate_1700'],
      },
      {
        role: 'narrator',
        model: 'template',
        duration_ms: 2,
        first_text_ms: null,
        allowed_fact_ids: ['fact_tide_gate_1700'],
      },
    ],
  };
}
