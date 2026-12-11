import { useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import {
  Activity,
  AlertCircle,
  Award,
  CheckCircle2,
  Cpu,
  KeyRound,
  Layers,
  Loader2,
  Lock,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Zap,
} from 'lucide-react';
import type {
  DevModelsResponse,
  DevModelsUpdatePayload,
  ModelProbeResponse,
  ModelRoleKey,
  NarratorMode,
  ObservedModelsMap,
  SafeModelPreset,
} from '../types';
import type { DevModelsStatus } from '../hooks/useModelConfig';
import { resolveRoleModelName, resolveRolePresetId } from '../hooks/useModelConfig';
import { ROLE_META } from '../utils/defaultPresets';
import { findRecommendedDualCombo } from '../utils/modelDisplay';
import { Modal } from './Modal';
import styles from './ModelConfigModal.module.css';

interface ModelConfigModalProps {
  data: DevModelsResponse | null;
  status: DevModelsStatus;
  loading: boolean;
  saving: boolean;
  probingRole: ModelRoleKey | null;
  probeResults: Partial<Record<ModelRoleKey, ModelProbeResponse>>;
  statusMessage: string;
  errorMessage: string;
  observedModels: ObservedModelsMap;
  debugToken: string;
  onSaveDebugToken: (token: string) => void;
  onClearDebugToken: () => void;
  onRefresh: (token: string) => Promise<DevModelsResponse | null>;
  onSave: (payload: DevModelsUpdatePayload, token: string) => Promise<boolean>;
  onProbe: (
    role: ModelRoleKey,
    presetId: string,
    token: string,
  ) => Promise<ModelProbeResponse>;
  onClose: () => void;
}

const ROLE_ORDER: ModelRoleKey[] = ['dm', 'npc', 'narrator'];

export function ModelConfigModal({
  data,
  status,
  loading,
  saving,
  probingRole,
  probeResults,
  statusMessage,
  errorMessage,
  observedModels,
  debugToken,
  onSaveDebugToken,
  onClearDebugToken,
  onRefresh,
  onSave,
  onProbe,
  onClose,
}: ModelConfigModalProps) {
  const [tokenInput, setTokenInput] = useState(debugToken);
  const [narratorMode, setNarratorMode] = useState<NarratorMode>(data?.narrator_mode ?? 'template');
  const [rolePresets, setRolePresets] = useState<Record<ModelRoleKey, string>>(() => ({
    dm: resolveRolePresetId(data, 'dm'),
    npc: resolveRolePresetId(data, 'npc'),
    narrator: resolveRolePresetId(data, 'narrator'),
  }));

  useEffect(() => {
    setTokenInput(debugToken);
  }, [debugToken]);

  useEffect(() => {
    let active = true;
    void onRefresh(debugToken).then((fresh) => {
      if (!active || !fresh) return;
      setNarratorMode(fresh.narrator_mode);
      setRolePresets({
        dm: resolveRolePresetId(fresh, 'dm'),
        npc: resolveRolePresetId(fresh, 'npc'),
        narrator: resolveRolePresetId(fresh, 'narrator'),
      });
    });
    return () => {
      active = false;
    };
  }, [onRefresh, debugToken]);

  const handleTokenSubmit = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = tokenInput.trim();
    if (cleaned === debugToken) {
      void onRefresh(cleaned).then((fresh) => {
        if (!fresh) return;
        setNarratorMode(fresh.narrator_mode);
        setRolePresets({
          dm: resolveRolePresetId(fresh, 'dm'),
          npc: resolveRolePresetId(fresh, 'npc'),
          narrator: resolveRolePresetId(fresh, 'narrator'),
        });
      });
      return;
    }
    onSaveDebugToken(cleaned);
  };

  const handleClearToken = () => {
    setTokenInput('');
    onClearDebugToken();
  };

  const applyPresetCard = (preset: SafeModelPreset) => {
    if (preset.roles && (preset.roles.dm || preset.roles.npc || preset.roles.narrator)) {
      setRolePresets((prev) => ({
        dm: preset.roles?.dm || prev.dm,
        npc: preset.roles?.npc || prev.npc,
        narrator: preset.roles?.narrator || prev.narrator,
      }));
      if (preset.narrator_mode) {
        setNarratorMode(preset.narrator_mode);
      }
      return;
    }
    setRolePresets({
      dm: preset.preset_id,
      npc: preset.preset_id,
      narrator: preset.preset_id,
    });
  };

  const isReady = status === 'ready' && data !== null;
  const presets = useMemo(() => data?.presets ?? [], [data?.presets]);
  const profiles = useMemo(() => data?.profiles ?? [], [data?.profiles]);
  const recommendedCombo = useMemo(
    () => findRecommendedDualCombo(presets, profiles),
    [presets, profiles],
  );

  const resolveEffectivePresetId = (roleKey: ModelRoleKey): string => {
    return rolePresets[roleKey] || resolveRolePresetId(data, roleKey);
  };

  const resolveEffectiveModelName = (roleKey: ModelRoleKey): string => {
    const effectivePresetId = resolveEffectivePresetId(roleKey);
    if (effectivePresetId) {
      const matched = presets.find((p) => p.preset_id === effectivePresetId);
      if (matched?.model) return matched.model;
    }
    return resolveRoleModelName(data, roleKey) || observedModels[roleKey] || '';
  };

  const effectiveDmModel = resolveEffectiveModelName('dm');
  const effectiveNpcModel = resolveEffectiveModelName('npc');
  const effectiveNarratorModel = resolveEffectiveModelName('narrator');
  const isDualActive = Boolean(
    effectiveDmModel && effectiveNpcModel && effectiveDmModel !== effectiveNpcModel,
  );
  const hasAnyKnownModel = Boolean(effectiveDmModel || effectiveNpcModel || effectiveNarratorModel);

  const hasUnsavedChanges = Boolean(
    isReady &&
      (narratorMode !== data.narrator_mode ||
        rolePresets.dm !== resolveRolePresetId(data, 'dm') ||
        rolePresets.npc !== resolveRolePresetId(data, 'npc') ||
        rolePresets.narrator !== resolveRolePresetId(data, 'narrator')),
  );

  const comboSelectedInDraft = Boolean(
    recommendedCombo &&
      rolePresets.dm === recommendedCombo.dmPresetId &&
      rolePresets.npc === recommendedCombo.npcPresetId &&
      narratorMode === recommendedCombo.narratorMode,
  );

  const comboActiveOnServer = Boolean(
    recommendedCombo &&
      isReady &&
      resolveRolePresetId(data, 'dm') === recommendedCombo.dmPresetId &&
      resolveRolePresetId(data, 'npc') === recommendedCombo.npcPresetId &&
      data.narrator_mode === recommendedCombo.narratorMode,
  );

  const applyRecommendedDraft = () => {
    if (!recommendedCombo) return;
    setRolePresets((prev) => ({
      dm: recommendedCombo.dmPresetId,
      npc: recommendedCombo.npcPresetId,
      narrator: recommendedCombo.narratorPresetId || prev.narrator || recommendedCombo.dmPresetId,
    }));
    setNarratorMode(recommendedCombo.narratorMode);
  };

  const applyAndSaveRecommended = async () => {
    if (!recommendedCombo) return;
    const nextNarrator =
      recommendedCombo.narratorPresetId || rolePresets.narrator || recommendedCombo.dmPresetId;
    setRolePresets({
      dm: recommendedCombo.dmPresetId,
      npc: recommendedCombo.npcPresetId,
      narrator: nextNarrator,
    });
    setNarratorMode(recommendedCombo.narratorMode);
    if (recommendedCombo.profileId) {
      await onSave(
        {
          narrator_mode: recommendedCombo.narratorMode,
          profile_id: recommendedCombo.profileId,
        },
        debugToken,
      );
      return;
    }
    await onSave(
      {
        narrator_mode: recommendedCombo.narratorMode,
        roles: {
          dm: { preset_id: recommendedCombo.dmPresetId },
          npc: { preset_id: recommendedCombo.npcPresetId },
          ...(nextNarrator ? { narrator: { preset_id: nextNarrator } } : {}),
        },
      },
      debugToken,
    );
  };

  const handleSave = async () => {
    const rolesPayload: Partial<Record<ModelRoleKey, { preset_id: string }>> = {};
    for (const roleKey of ROLE_ORDER) {
      const selected = rolePresets[roleKey];
      if (selected) {
        rolesPayload[roleKey] = { preset_id: selected };
      }
    }
    const payload: DevModelsUpdatePayload = {
      narrator_mode: narratorMode,
      ...(Object.keys(rolesPayload).length > 0 ? { roles: rolesPayload } : {}),
    };
    await onSave(payload, debugToken);
  };

  return (
    <Modal
      title="模型状态与安全预设"
      subtitle="遵循服务端托管安全边界：前端不采集、不提交任何端点地址或明文密钥，仅按服务端白名单 preset_id 切换与探测。"
      size="wide"
      close={onClose}
    >
      <div className={styles.wrap}>
        {/* Current Role Routing Overview Strip */}
        <section className={styles.routingOverview} aria-label="当前角色路由总览">
          <div className={styles.overviewHead}>
            <span className={styles.overviewTitle}>
              <Layers size={14} />
              当前角色路由总览
            </span>
            <div className={styles.overviewBadges}>
              <span
                className={`${styles.routingModeBadge} ${
                  isDualActive
                    ? styles.routingModeDual
                    : hasAnyKnownModel
                      ? styles.routingModeSingle
                      : styles.routingModeManaged
                }`}
              >
                {isDualActive
                  ? '双模型混跑'
                  : hasAnyKnownModel
                    ? '单模型统一'
                    : '服务端托管'}
              </span>
              {hasUnsavedChanges && <span className={styles.unsavedBadge}>待保存</span>}
            </div>
          </div>
          <div className={styles.overviewCapsules}>
            <div className={styles.roleCapsule}>
              <span className={`${styles.capsuleRoleTag} ${styles.capsuleRoleDm}`}>DM</span>
              <div className={styles.capsuleBody}>
                <span className={styles.capsuleLabel}>导演裁定</span>
                <code className={styles.capsuleModel}>
                  {effectiveDmModel || '服务端默认'}
                </code>
              </div>
            </div>
            <div className={styles.roleCapsule}>
              <span className={`${styles.capsuleRoleTag} ${styles.capsuleRoleNpc}`}>NPC</span>
              <div className={styles.capsuleBody}>
                <span className={styles.capsuleLabel}>对白生成</span>
                <code className={styles.capsuleModel}>
                  {effectiveNpcModel || '服务端默认'}
                </code>
              </div>
            </div>
            <div className={styles.roleCapsule}>
              <span className={`${styles.capsuleRoleTag} ${styles.capsuleRoleNarrator}`}>旁白</span>
              <div className={styles.capsuleBody}>
                <span className={styles.capsuleLabel}>
                  {isReady ? (narratorMode === 'template' ? '确定性模板' : 'LLM 润色') : '叙事模式'}
                </span>
                <code className={styles.capsuleModel}>
                  {isReady && narratorMode === 'template'
                    ? 'template（零延迟）'
                    : effectiveNarratorModel || (isReady ? '服务端默认' : '模板直出')}
                </code>
              </div>
            </div>
          </div>
        </section>

        {/* Security Boundary Banner */}
        <div className={styles.securityBanner}>
          <ShieldCheck size={16} />
          <div>
            <strong>
              {isReady ? '已连接服务端受控模型预设（/api/models/config）' : '服务端统一托管安全边界'}
            </strong>
            <p>
              {isReady ? (
                <>
                  当前通过 <code>GET/POST /api/models/config</code> 与{' '}
                  <code>POST /api/models/probe</code> 管理会话角色路由与旁白模式；所有请求仅传递白名单{' '}
                  <code>preset_id</code> 与 <code>X-Debug-Token</code>，底层端点与密钥始终隔离在服务端。
                </>
              ) : (
                <>
                  模型端点、凭据与白名单预设均由服务端统一托管；通过有效 <code>X-Debug-Token</code>{' '}
                  验证后，仅允许按服务端白名单 <code>preset_id</code> 切换角色路由与连通性探测。
                </>
              )}
            </p>
          </div>
        </div>

        {/* Debug Token Input Bar (type="password", stored only in sessionStorage) */}
        <form className={styles.tokenBar} onSubmit={handleTokenSubmit}>
          <label className={styles.tokenLabel} htmlFor="models-debug-token">
            <KeyRound size={13} />
            <span>调试凭证（X-Debug-Token）</span>
          </label>
          <div className={styles.tokenControls}>
            <input
              id="models-debug-token"
              type="password"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="输入服务端调试凭证（仅保存在当前会话 sessionStorage）"
              autoComplete="off"
              spellCheck={false}
            />
            <button type="submit" className={styles.syncBtn} disabled={loading}>
              {loading ? <Loader2 size={13} className={styles.spin} /> : <RefreshCw size={13} />}
              验证并读取
            </button>
            {(debugToken || tokenInput) && (
              <button
                type="button"
                className={styles.clearBtn}
                title="清除浏览器会话中的调试凭证"
                aria-label="清除调试凭证"
                onClick={handleClearToken}
              >
                <Trash2 size={13} />
              </button>
            )}
          </div>
        </form>

        {/* Status Banners */}
        {status === 'managed_m0' && (
          <div className={styles.managedBanner} role="status">
            <Lock size={16} />
            <div>
              <strong>当前为服务端托管路由模式（M0）</strong>
              <p>
                当前后端尚未开放 <code>/api/models/config</code> 或 <code>/api/dev/models</code>
                。角色路由模型由服务端配置文件直接托管，端点地址与密钥均隔离在后端。
              </p>
            </div>
          </div>
        )}

        {status === 'auth_required' && (
          <div className={styles.errorBanner} role="alert">
            <AlertCircle size={16} />
            <div>
              <strong>需要有效调试凭证</strong>
              <p>{errorMessage || '请输入正确的 X-Debug-Token 后重新读取白名单预设。'}</p>
            </div>
          </div>
        )}

        {statusMessage && isReady && (
          <div className={styles.successBanner} role="status">
            <CheckCircle2 size={16} />
            <span>{statusMessage}</span>
          </div>
        )}

        {errorMessage && status !== 'auth_required' && (
          <div className={styles.errorBanner} role="alert">
            <AlertCircle size={16} />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* Unauthenticated / Managed M0 Read-only Observation View */}
        {!isReady && (
          <section className={styles.section}>
            <div className={styles.sectionHead}>
              <h3>
                <Cpu size={15} />
                角色模型观测状态
              </h3>
              <span className={styles.sectionHint}>
                若导演透视已观测到 model_calls，下方将自动回显实际运行的模型名
              </span>
            </div>

            <div className={styles.roleStack}>
              {ROLE_ORDER.map((roleKey) => {
                const meta = ROLE_META[roleKey];
                const observed = observedModels[roleKey];
                return (
                  <div key={roleKey} className={styles.roleCard}>
                    <div className={styles.roleHeader}>
                      <div>
                        <h4>
                          {meta.title}
                          <span className={styles.roleTag}>{meta.badge}</span>
                        </h4>
                        <p>{meta.subtitle}</p>
                      </div>
                      <div className={styles.modelStatusCell}>
                        {observed ? (
                          <>
                            <span className={styles.observedBadge}>实测观测</span>
                            <code className={styles.modelCode}>{observed}</code>
                          </>
                        ) : (
                          <span className={styles.managedPill}>服务端托管配置</span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* Ready State: Recommended Dual-Model Card + Whitelist Preset Switching + Live Probe ({preset_id}) */}
        {isReady && (
          <>
            {recommendedCombo && (
              <section
                className={`${styles.comboCard} ${comboActiveOnServer ? styles.comboCardActive : comboSelectedInDraft ? styles.comboCardSelected : ''}`}
                aria-label="双盲实测推荐双模型组合"
              >
                <div className={styles.comboMain}>
                  <div className={styles.comboHeaderRow}>
                    <span className={styles.comboEyebrow}>
                      <Award size={13} />
                      双盲实测推荐 · 混跑黄金组合
                    </span>
                    {comboActiveOnServer ? (
                      <span className={styles.comboStateLive}>
                        <CheckCircle2 size={12} />
                        当前已生效
                      </span>
                    ) : comboSelectedInDraft ? (
                      <span className={styles.comboStateDraft}>已填入待保存</span>
                    ) : null}
                  </div>
                  <h3 className={styles.comboTitle}>{recommendedCombo.title}</h3>
                  <p className={styles.comboNote}>{recommendedCombo.metricsNote}</p>
                  <div className={styles.comboRoutes}>
                    <span className={styles.comboRouteChip}>
                      <em>DM</em>
                      <code>{recommendedCombo.dmModel}</code>
                    </span>
                    <span className={styles.comboRouteChip}>
                      <em>NPC</em>
                      <code>{recommendedCombo.npcModel}</code>
                    </span>
                    <span className={styles.comboRouteChip}>
                      <em>旁白</em>
                      <code>{recommendedCombo.narratorMode}</code>
                    </span>
                  </div>
                </div>
                <div className={styles.comboActions}>
                  <button
                    type="button"
                    className={styles.comboDraftBtn}
                    disabled={saving || comboSelectedInDraft}
                    onClick={applyRecommendedDraft}
                  >
                    {comboSelectedInDraft ? '已填入配置' : '一键填入待保存'}
                  </button>
                  <button
                    type="button"
                    className={styles.comboSaveBtn}
                    disabled={saving || comboActiveOnServer}
                    onClick={() => void applyAndSaveRecommended()}
                  >
                    {saving ? (
                      <Loader2 size={13} className={styles.spin} />
                    ) : (
                      <Sparkles size={13} />
                    )}
                    {comboActiveOnServer ? '已启用此组合' : '一键装配并保存'}
                  </button>
                </div>
              </section>
            )}

            {presets.length > 0 && (
              <section className={styles.section}>
                <div className={styles.sectionHead}>
                  <h3>
                    <Cpu size={15} />
                    服务端白名单预设
                  </h3>
                  <span className={styles.sectionHint}>点选可一键将全部角色切至同一安全预设</span>
                </div>
                <div className={styles.presetGrid}>
                  {presets.map((preset) => {
                    const isComboPreset = Boolean(
                      preset.roles && (preset.roles.dm || preset.roles.npc || preset.roles.narrator),
                    );
                    const allMatched = isComboPreset
                      ? (!preset.roles?.dm || rolePresets.dm === preset.roles.dm) &&
                        (!preset.roles?.npc || rolePresets.npc === preset.roles.npc) &&
                        (!preset.roles?.narrator || rolePresets.narrator === preset.roles.narrator)
                      : rolePresets.dm === preset.preset_id &&
                        rolePresets.npc === preset.preset_id &&
                        rolePresets.narrator === preset.preset_id;
                    return (
                      <button
                        key={preset.preset_id}
                        type="button"
                        className={`${styles.presetCard} ${allMatched ? styles.presetActive : ''}`}
                        onClick={() => applyPresetCard(preset)}
                      >
                        <div className={styles.presetTitle}>{preset.label}</div>
                        <div className={styles.presetMeta}>
                          <code>{preset.preset_id}</code>
                          {preset.model && <span>模型：{preset.model}</span>}
                          {preset.note && <span>{preset.note}</span>}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </section>
            )}

            <section className={styles.section}>
              <div className={styles.sectionHead}>
                <h3>
                  <Sparkles size={15} />
                  旁白生成模式（narrator_mode）
                </h3>
                <span className={styles.sectionHint}>模板零延迟与 LLM 润色双轨切换</span>
              </div>
              <div className={styles.modeToggle} role="radiogroup" aria-label="旁白生成模式">
                <button
                  type="button"
                  role="radio"
                  aria-checked={narratorMode === 'template'}
                  className={`${styles.modeOption} ${narratorMode === 'template' ? styles.modeActive : ''}`}
                  onClick={() => setNarratorMode('template')}
                >
                  <Zap size={15} />
                  <div>
                    <strong>template · 确定性模板</strong>
                    <span>证词、交付、时钟与正式叙事零延迟直出</span>
                  </div>
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={narratorMode === 'llm'}
                  className={`${styles.modeOption} ${narratorMode === 'llm' ? styles.modeActive : ''}`}
                  onClick={() => setNarratorMode('llm')}
                >
                  <Sparkles size={15} />
                  <div>
                    <strong>llm · 附加润色描写</strong>
                    <span>仅接收已落账公开事件，失败时自动保留模板输出</span>
                  </div>
                </button>
              </div>
            </section>

            <section className={styles.section}>
              <div className={styles.sectionHead}>
                <h3>按角色绑定白名单预设</h3>
                <span className={styles.sectionHint}>
                  仅提交 preset_id，支持逐角色连通性探测（/api/models/probe）
                </span>
              </div>
              <div className={styles.roleStack}>
                {ROLE_ORDER.map((roleKey) => {
                  const meta = ROLE_META[roleKey];
                  const isNarratorTemplate = roleKey === 'narrator' && narratorMode === 'template';
                  const currentServerPresetId = resolveRolePresetId(data, roleKey);
                  const currentServerModel = resolveRoleModelName(data, roleKey);
                  const effectivePresetId = resolveEffectivePresetId(roleKey);
                  const effectiveModel = resolveEffectiveModelName(roleKey);
                  const probeRes = probeResults[roleKey];

                  return (
                    <div
                      key={roleKey}
                      className={`${styles.roleCard} ${isNarratorTemplate ? styles.roleCardMuted : ''}`}
                    >
                      <div className={styles.roleHeader}>
                        <div>
                          <h4>
                            {meta.title}
                            <span className={styles.roleTag}>{meta.badge}</span>
                            {isNarratorTemplate && (
                              <span className={styles.mutedTag}>模板模式已接管</span>
                            )}
                          </h4>
                          <p>{meta.subtitle}</p>
                        </div>
                        {effectiveModel && <code className={styles.modelCode}>{effectiveModel}</code>}
                      </div>

                      <div className={styles.roleControlsRow}>
                        <label className={styles.selectField}>
                          <span>白名单预设</span>
                          <select
                            value={rolePresets[roleKey]}
                            disabled={isNarratorTemplate}
                            onChange={(e) =>
                              setRolePresets((prev) => ({ ...prev, [roleKey]: e.target.value }))
                            }
                          >
                            <option value="">
                              {currentServerPresetId
                                ? `沿用当前服务端路由 (${currentServerModel || currentServerPresetId})`
                                : '沿用服务端默认预设'}
                            </option>
                            {presets.map((preset) => (
                              <option key={preset.preset_id} value={preset.preset_id}>
                                {preset.label} ({preset.model || preset.preset_id})
                              </option>
                            ))}
                          </select>
                        </label>

                        {effectivePresetId && (
                          <button
                            type="button"
                            className={styles.probeBtn}
                            disabled={probingRole !== null || isNarratorTemplate}
                            onClick={() => void onProbe(roleKey, effectivePresetId, debugToken)}
                          >
                            {probingRole === roleKey ? (
                              <Loader2 size={13} className={styles.spin} />
                            ) : (
                              <Activity size={13} />
                            )}
                            探测连通
                          </button>
                        )}
                      </div>

                      {probeRes && (
                        <div
                          className={probeRes.ok ? styles.probeResultOk : styles.probeResultFail}
                          role="status"
                        >
                          {probeRes.ok ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                          <div>
                            {probeRes.ok ? (
                              <>
                                <strong>
                                  探测成功 · {probeRes.latency_ms ?? 0} ms
                                </strong>
                                {probeRes.reply_preview && (
                                  <span> · 回复预览：「{probeRes.reply_preview}」</span>
                                )}
                                {probeRes.available_models && probeRes.available_models.length > 0 && (
                                  <span>
                                    {' '}
                                    · 服务端模型列表：
                                    <code>{probeRes.available_models.slice(0, 4).join(', ')}</code>
                                  </span>
                                )}
                              </>
                            ) : (
                              <span>探测失败：{probeRes.error || '端点未响应'}</span>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          </>
        )}

        <div className={styles.footerBar}>
          <span className={styles.footerNote}>
            {loading
              ? '正在读取服务端模型配置…'
              : isReady
                ? '提交后仅更新当前浏览器会话的白名单预设绑定，绝不传递端点地址或明文密钥。'
                : '输入有效 X-Debug-Token 后可解锁白名单预设切换与连通性探测。'}
          </span>
          <div className={styles.footerButtons}>
            <button type="button" className={styles.secondaryBtn} onClick={onClose}>
              关闭
            </button>
            {isReady && (
              <button
                type="button"
                className={styles.primaryBtn}
                disabled={saving}
                onClick={() => void handleSave()}
              >
                {saving ? <Loader2 size={15} className={styles.spin} /> : <Save size={15} />}
                应用安全预设
              </button>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}
