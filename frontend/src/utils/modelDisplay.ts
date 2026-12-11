import { resolveRoleModelName } from '../hooks/useModelConfig';
import type {
  DevModelsResponse,
  ModelRoleKey,
  NarratorMode,
  ObservedModelsMap,
  SafeModelPreset,
  SafeRoutingProfile,
  TraceModelCallItem,
} from '../types';

/**
 * Format a raw model identifier into a compact, legible badge code for tight UI slots.
 * Examples:
 * - "gemma3:27b" -> "G3-27B"
 * - "google/gemma-3-27b-it" -> "G3-27B"
 * - "gemma4:26b" -> "G4-26B"
 * - "gemma4:e2b" -> "G4-E2B"
 * - "deepseek-chat" -> "DS-Chat"
 */
export function formatShortModelName(rawModel: string): string {
  const cleaned = rawModel.trim();
  if (!cleaned) return '';

  // Strip vendor/org prefix such as "google/" or "meta-llama/"
  const withoutVendor = cleaned.includes('/') ? cleaned.slice(cleaned.lastIndexOf('/') + 1) : cleaned;
  const lower = withoutVendor.toLowerCase();

  // Gemma family (gemma3:27b, gemma-3-27b-it, gemma4:26b, gemma4:e2b)
  const gemmaMatch = lower.match(/^gemma[-_]?(\d+(?:\.\d+)?)[:_-](e?\d+(?:\.\d+)?b)(?:[-_].*)?$/);
  if (gemmaMatch) {
    return `G${gemmaMatch[1]}-${gemmaMatch[2].toUpperCase()}`;
  }

  // DeepSeek family
  if (lower.startsWith('deepseek-reasoner') || lower.includes('deepseek-r1')) {
    return 'DS-R1';
  }
  if (lower.startsWith('deepseek-chat') || lower.startsWith('deepseek-v3')) {
    return 'DS-Chat';
  }

  // Qwen family (qwen2.5:32b, qwen3-14b-instruct)
  const qwenMatch = lower.match(/^qwen[-_]?(\d+(?:\.\d+)?)[:_-](\d+(?:\.\d+)?b)(?:[-_].*)?$/);
  if (qwenMatch) {
    return `Q${qwenMatch[1]}-${qwenMatch[2].toUpperCase()}`;
  }

  // Llama family (llama3.3:70b, llama-3.1-8b-instruct)
  const llamaMatch = lower.match(/^llama[-_]?(\d+(?:\.\d+)?)[:_-](\d+(?:\.\d+)?b)(?:[-_].*)?$/);
  if (llamaMatch) {
    return `L${llamaMatch[1]}-${llamaMatch[2].toUpperCase()}`;
  }

  // Generic fallback: strip common instruction/quant suffixes and uppercase size tag
  const compact = withoutVendor
    .replace(/-(?:it|instruct|chat|fp8|bf16|q4_k_m|q8_0)$/i, '')
    .replace(/:(\w+)$/, (_, tag: string) => `-${tag.toUpperCase()}`);

  return compact.length > 14 ? `${compact.slice(0, 13)}…` : compact;
}

export interface MastheadModelBadgeInfo {
  isDual: boolean;
  dmModel: string;
  npcModel: string;
  narratorModel: string;
  narratorMode?: NarratorMode;
  dmShort: string;
  npcShort: string;
  singleText: string;
  title: string;
  ariaLabel: string;
}

export function buildMastheadModelBadge(
  data: DevModelsResponse | null,
  observed: ObservedModelsMap,
  isOpenTrpg = false,
): MastheadModelBadgeInfo {
  // Prefer explicitly fetched/saved server config when available; fall back to observed trace models.
  const dmModel = resolveRoleModelName(data, 'dm') || observed.dm || '';
  const npcModel = resolveRoleModelName(data, 'npc') || observed.npc || '';
  const narratorModel = resolveRoleModelName(data, 'narrator') || observed.narrator || '';
  const narratorMode = isOpenTrpg ? undefined : data?.narrator_mode;

  const isDual = Boolean(dmModel && npcModel && dmModel !== npcModel);
  const dmShort = formatShortModelName(dmModel);
  const npcShort = formatShortModelName(npcModel);

  const primaryModel = npcModel || dmModel;
  const baseSingle = primaryModel || '服务端托管路由';
  let singleText = baseSingle;
  if (narratorMode === 'template') {
    singleText = `${baseSingle} · 模板旁白`;
  } else if (narratorMode === 'llm') {
    singleText = `${baseSingle} · LLM 旁白`;
  }

  const narratorDetail = isOpenTrpg
    ? `DM 即兴旁白 (${dmModel || '服务端默认'})`
    : narratorMode === 'template'
      ? '确定性模板直出 (template)'
      : narratorMode === 'llm'
        ? `LLM 润色 (${narratorModel || '服务端默认'})`
        : narratorModel || '服务端默认';

  const titleLines = [
    isDual ? '当前模型路由：双模型混跑（点击打开模型预设）' : '当前模型路由（点击打开模型预设）',
    `DM 导演：${dmModel || '服务端默认'}`,
    `NPC 对白：${npcModel || '服务端默认'}`,
    `旁白模式：${narratorDetail}`,
  ];

  const ariaLabel = isDual
    ? `双模型路由：DM ${dmModel}，NPC ${npcModel}，点击打开模型设置`
    : `当前模型：${singleText}，点击打开模型设置`;

  return {
    isDual,
    dmModel,
    npcModel,
    narratorModel,
    narratorMode,
    dmShort,
    npcShort,
    singleText,
    title: titleLines.join('\n'),
    ariaLabel,
  };
}

export interface RecommendedDualCombo {
  profileId?: string;
  dmPresetId: string;
  npcPresetId: string;
  narratorPresetId?: string;
  dmModel: string;
  npcModel: string;
  narratorMode: NarratorMode;
  title: string;
  metricsNote: string;
}

function matchesModelToken(preset: SafeModelPreset, idNeedle: string, modelPatterns: RegExp[]): boolean {
  const pid = (preset.preset_id || '').toLowerCase();
  const model = (preset.model || '').toLowerCase();
  if (pid === idNeedle) return true;
  if (pid.includes(idNeedle)) return true;
  return modelPatterns.some((re) => re.test(model));
}

/**
 * Detect whether the server whitelist presets support the blind-tested dual-model combo:
 * DM = gemma3:27b + NPC = gemma4:26b.
 * Also forward-compatible with a direct server-provided combo preset declaring `roles`.
 */
export function findRecommendedDualCombo(
  presets: SafeModelPreset[],
  profiles?: SafeRoutingProfile[],
): RecommendedDualCombo | null {
  const findPresetById = (id?: string) =>
    id ? presets.find((p) => p.preset_id === id) : undefined;

  // Prefer server-managed hybrid routing profile (e.g. ollama_gemma_hybrid from 790e4a5)
  const serverProfile =
    profiles?.find((p) => p.id === 'ollama_gemma_hybrid' && p.roles?.dm?.preset_id && p.roles?.npc?.preset_id) ??
    profiles?.find((p) => Boolean(p.roles?.dm?.preset_id && p.roles?.npc?.preset_id));
  if (serverProfile?.roles?.dm?.preset_id && serverProfile.roles.npc?.preset_id) {
    const dmId = serverProfile.roles.dm.preset_id;
    const npcId = serverProfile.roles.npc.preset_id;
    const dmModel = serverProfile.roles.dm.model || findPresetById(dmId)?.model || dmId;
    const npcModel = serverProfile.roles.npc.model || findPresetById(npcId)?.model || npcId;
    return {
      profileId: serverProfile.id,
      dmPresetId: dmId,
      npcPresetId: npcId,
      narratorPresetId: serverProfile.roles.narrator?.preset_id,
      dmModel,
      npcModel,
      narratorMode: serverProfile.narrator_mode ?? 'template',
      title: serverProfile.label || `DM ${dmModel} + NPC ${npcModel}`,
      metricsNote: 'NPC 首字延迟减半 · 中文对白双盲高 5.25 分（4090 双模型零驱逐常驻）',
    };
  }

  if (!presets.length) return null;

  // Forward-compatible: direct server combo preset carrying explicit role preset_id bindings
  const directCombo = presets.find((p) => p.roles?.dm && p.roles?.npc);
  if (directCombo?.roles?.dm && directCombo.roles.npc) {
    const dmTarget = findPresetById(directCombo.roles.dm);
    const npcTarget = findPresetById(directCombo.roles.npc);
    return {
      dmPresetId: directCombo.roles.dm,
      npcPresetId: directCombo.roles.npc,
      narratorPresetId: directCombo.roles.narrator,
      dmModel: dmTarget?.model || directCombo.roles.dm,
      npcModel: npcTarget?.model || directCombo.roles.npc,
      narratorMode: directCombo.narrator_mode ?? 'template',
      title: directCombo.label || `DM ${dmTarget?.model || 'gemma3:27b'} + NPC ${npcTarget?.model || 'gemma4:26b'}`,
      metricsNote: directCombo.note || 'NPC 首字延迟减半 · 中文对白双盲高 5.25 分',
    };
  }

  const dmPreset =
    presets.find((p) => p.preset_id === 'ollama_gemma3_27b') ??
    presets.find((p) => matchesModelToken(p, 'gemma3_27b', [/\bgemma[-_]?3[:_-]27b\b/]));

  const npcPreset =
    presets.find((p) => p.preset_id === 'ollama_gemma4_26b') ??
    presets.find((p) => matchesModelToken(p, 'gemma4_26b', [/\bgemma[-_]?4[:_-]26b\b/]));

  if (!dmPreset || !npcPreset) return null;

  return {
    dmPresetId: dmPreset.preset_id,
    npcPresetId: npcPreset.preset_id,
    narratorPresetId: dmPreset.preset_id,
    dmModel: dmPreset.model || 'gemma3:27b',
    npcModel: npcPreset.model || 'gemma4:26b',
    narratorMode: 'template',
    title: `DM ${dmPreset.model || 'gemma3:27b'} + NPC ${npcPreset.model || 'gemma4:26b'}`,
    metricsNote: 'NPC 首字延迟减半 · 中文对白双盲高 5.25 分',
  };
}

export interface TraceRoleChip {
  role: ModelRoleKey;
  label: string;
  model: string;
  minFirstTextMs: number | null;
  totalDurationMs: number;
  callCount: number;
}

export interface TraceRoleModelsSummary {
  chips: TraceRoleChip[];
  isDualModel: boolean;
  hasDmAndNpc: boolean;
}

export function summarizeTraceRoleModels(calls: TraceModelCallItem[]): TraceRoleModelsSummary {
  const byRole: Record<ModelRoleKey, TraceModelCallItem[]> = {
    dm: [],
    npc: [],
    narrator: [],
  };

  for (const call of calls) {
    if (!call.model) continue;
    if (call.role === 'dm') {
      byRole.dm.push(call);
    } else if (call.role === 'npc') {
      byRole.npc.push(call);
    } else if (
      call.role === 'narrator' &&
      call.model !== 'template' &&
      call.model !== 'rule-engine'
    ) {
      byRole.narrator.push(call);
    }
  }

  const buildChip = (role: ModelRoleKey, label: string): TraceRoleChip | null => {
    const items = byRole[role];
    if (items.length === 0) return null;
    const models = Array.from(new Set(items.map((c) => c.model).filter(Boolean)));
    const firstTexts = items
      .map((c) => c.first_text_ms)
      .filter((v): v is number => typeof v === 'number');
    return {
      role,
      label,
      model: models.join(' / '),
      minFirstTextMs: firstTexts.length > 0 ? Math.min(...firstTexts) : null,
      totalDurationMs: items.reduce((sum, c) => sum + (c.duration_ms || 0), 0),
      callCount: items.length,
    };
  };

  const dmChip = buildChip('dm', 'DM');
  const npcChip = buildChip('npc', 'NPC');
  const narratorChip = buildChip('narrator', '旁白');

  const chips = [dmChip, npcChip, narratorChip].filter((c): c is TraceRoleChip => c !== null);
  const hasDmAndNpc = Boolean(dmChip && npcChip);
  const isDualModel = Boolean(
    dmChip &&
      npcChip &&
      dmChip.model !== 'rule-engine' &&
      npcChip.model !== 'rule-engine' &&
      dmChip.model !== npcChip.model,
  );

  return {
    chips,
    isDualModel,
    hasDmAndNpc,
  };
}
