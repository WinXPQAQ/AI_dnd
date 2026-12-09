import { useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Cpu,
  KeyRound,
  Loader2,
  Save,
  Sparkles,
  Zap,
} from 'lucide-react';
import type {
  ModelConfigPatch,
  ModelConfigResponse,
  ModelPreset,
  ModelProbeRequest,
  ModelRoleKey,
  NarratorMode,
  RoleModelConfig,
} from '../types';
import type { ProbeState } from '../hooks/useModelConfig';
import { ROLE_META } from '../utils/defaultPresets';
import { Modal } from './Modal';
import styles from './ModelConfigModal.module.css';

interface ModelConfigModalProps {
  config: ModelConfigResponse;
  loading: boolean;
  saving: boolean;
  backendAvailable: boolean;
  statusMessage: string;
  errorMessage: string;
  probes: Partial<Record<ModelRoleKey, ProbeState>>;
  onRefresh: () => Promise<ModelConfigResponse | null>;
  onSave: (patch: ModelConfigPatch) => Promise<boolean>;
  onProbe: (role: ModelRoleKey, req: ModelProbeRequest) => Promise<void>;
  onClose: () => void;
}

const ROLE_ORDER: ModelRoleKey[] = ['dm', 'narrator', 'npc'];

export function ModelConfigModal({
  config,
  loading,
  saving,
  backendAvailable,
  statusMessage,
  errorMessage,
  probes,
  onRefresh,
  onSave,
  onProbe,
  onClose,
}: ModelConfigModalProps) {
  const [narratorMode, setNarratorMode] = useState<NarratorMode>(config.narrator_mode);
  const [roles, setRoles] = useState<Record<ModelRoleKey, RoleModelConfig>>(() => ({
    dm: { ...config.roles.dm, api_key: '' },
    narrator: { ...config.roles.narrator, api_key: '' },
    npc: { ...config.roles.npc, api_key: '' },
  }));
  const [activePresetId, setActivePresetId] = useState<string>('');

  useEffect(() => {
    let active = true;
    void onRefresh().then((fresh) => {
      if (!active || !fresh) return;
      setNarratorMode(fresh.narrator_mode);
      setRoles({
        dm: { ...fresh.roles.dm, api_key: '' },
        narrator: { ...fresh.roles.narrator, api_key: '' },
        npc: { ...fresh.roles.npc, api_key: '' },
      });
    });
    return () => {
      active = false;
    };
  }, [onRefresh]);

  const applyPresetToAll = (preset: ModelPreset) => {
    setActivePresetId(preset.id);
    setRoles((prev) => ({
      dm: {
        ...prev.dm,
        base_url: preset.base_url,
        model: preset.model,
        temperature: ROLE_META.dm.defaultTemp,
      },
      narrator: {
        ...prev.narrator,
        base_url: preset.base_url,
        model: preset.model,
        temperature: ROLE_META.narrator.defaultTemp,
      },
      npc: {
        ...prev.npc,
        base_url: preset.base_url,
        model: preset.model,
        temperature: ROLE_META.npc.defaultTemp,
      },
    }));
  };

  const updateRoleField = <K extends keyof RoleModelConfig>(
    role: ModelRoleKey,
    field: K,
    value: RoleModelConfig[K],
  ) => {
    setActivePresetId('');
    setRoles((prev) => ({
      ...prev,
      [role]: { ...prev[role], [field]: value },
    }));
  };

  const handleSave = async () => {
    const patchRoles: Partial<Record<ModelRoleKey, Partial<RoleModelConfig>>> = {};
    for (const key of ROLE_ORDER) {
      const r = roles[key];
      patchRoles[key] = {
        base_url: r.base_url.trim(),
        model: r.model.trim(),
        temperature: Number(r.temperature),
        ...(r.api_key && r.api_key.trim() ? { api_key: r.api_key.trim() } : {}),
      };
    }
    await onSave({
      narrator_mode: narratorMode,
      roles: patchRoles,
    });
  };

  return (
    <Modal
      title="模型路由设置"
      subtitle="按角色独立配置本地 Gemma（Ollama / vLLM）或云端 OpenAI 兼容端点，实时生效。"
      size="wide"
      close={onClose}
    >
      <div className={styles.wrap}>
        {!backendAvailable && (
          <div className={styles.noticeBanner} role="status">
            <AlertCircle size={16} />
            <div>
              <strong>等待后端模型路由接口上线</strong>
              <p>
                当前后端尚未暴露 <code>/api/models/*</code>，你仍可先预览本地 Gemma 预设与分角色参数。
              </p>
            </div>
          </div>
        )}

        {statusMessage && backendAvailable && (
          <div className={styles.successBanner} role="status">
            <CheckCircle2 size={16} />
            <span>{statusMessage}</span>
          </div>
        )}

        {errorMessage && (
          <div className={styles.errorBanner} role="alert">
            <AlertCircle size={16} />
            <span>{errorMessage}</span>
          </div>
        )}

        {/* Quick Presets */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h3>
              <Cpu size={15} />
              一键应用模型预设
            </h3>
            <span className={styles.sectionHint}>点选后同步填充三角色端点与推荐温度</span>
          </div>
          <div className={styles.presetGrid}>
            {config.presets.map((preset) => {
              const matched =
                activePresetId === preset.id ||
                (roles.dm.base_url === preset.base_url &&
                  roles.dm.model === preset.model &&
                  roles.npc.model === preset.model);
              return (
                <button
                  key={preset.id}
                  type="button"
                  className={`${styles.presetCard} ${matched ? styles.presetActive : ''}`}
                  onClick={() => applyPresetToAll(preset)}
                >
                  <div className={styles.presetTitle}>{preset.label}</div>
                  <div className={styles.presetMeta}>
                    <code>{preset.model}</code>
                    <span>{preset.base_url}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </section>

        {/* Narrator Mode */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h3>
              <Sparkles size={15} />
              旁白生成模式
            </h3>
            <span className={styles.sectionHint}>快慢双轨一键切换，便于盲测手感</span>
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
                <strong>模板旁白（零延迟）</strong>
                <span>纯确定性中文模板直出，最省算力与等待时间</span>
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
                <strong>LLM 动态润色</strong>
                <span>说书人只读已落账事实，用本地/云端模型润色舞台描写</span>
              </div>
            </button>
          </div>
        </section>

        {/* Per-role cards */}
        <section className={styles.section}>
          <div className={styles.sectionHead}>
            <h3>分角色独立路由（DM / 旁白 / NPC）</h3>
            <span className={styles.sectionHint}>可自由混搭，例如强模型跑 DM + 本地 Gemma 跑 NPC</span>
          </div>

          <div className={styles.roleStack}>
            {ROLE_ORDER.map((roleKey) => {
              const meta = ROLE_META[roleKey];
              const roleCfg = roles[roleKey];
              const probeState = probes[roleKey];
              const isNarratorMuted = roleKey === 'narrator' && narratorMode === 'template';

              return (
                <div
                  key={roleKey}
                  className={`${styles.roleCard} ${isNarratorMuted ? styles.roleCardMuted : ''}`}
                >
                  <div className={styles.roleHeader}>
                    <div>
                      <h4>
                        {meta.title}
                        <span className={styles.roleTag}>{roleKey.toUpperCase()}</span>
                        {isNarratorMuted && <span className={styles.mutedTag}>模板模式已接管</span>}
                      </h4>
                      <p>{meta.subtitle}</p>
                    </div>
                    <button
                      type="button"
                      className={styles.probeBtn}
                      disabled={probeState?.loading || !roleCfg.base_url.trim() || !roleCfg.model.trim()}
                      onClick={() =>
                        void onProbe(roleKey, {
                          base_url: roleCfg.base_url.trim(),
                          model: roleCfg.model.trim(),
                          api_key: roleCfg.api_key?.trim() || '',
                        })
                      }
                    >
                      {probeState?.loading ? (
                        <>
                          <Loader2 size={13} className={styles.spin} />
                          探测中…
                        </>
                      ) : (
                        <>
                          <Activity size={13} />
                          测试连接
                        </>
                      )}
                    </button>
                  </div>

                  <div className={styles.fieldGrid}>
                    <label className={styles.field}>
                      <span>Base URL</span>
                      <input
                        type="url"
                        value={roleCfg.base_url}
                        placeholder="http://127.0.0.1:11434/v1"
                        onChange={(e) => updateRoleField(roleKey, 'base_url', e.target.value)}
                      />
                    </label>
                    <label className={styles.field}>
                      <span>Model 名称</span>
                      <input
                        type="text"
                        value={roleCfg.model}
                        placeholder="gemma3:27b"
                        onChange={(e) => updateRoleField(roleKey, 'model', e.target.value)}
                      />
                    </label>
                    <label className={styles.fieldSmall}>
                      <span>Temperature ({roleCfg.temperature.toFixed(2)})</span>
                      <input
                        type="range"
                        min={0}
                        max={1.2}
                        step={0.05}
                        value={roleCfg.temperature}
                        onChange={(e) =>
                          updateRoleField(roleKey, 'temperature', parseFloat(e.target.value))
                        }
                      />
                    </label>
                    <label className={styles.field}>
                      <span className={styles.keyLabel}>
                        <KeyRound size={11} />
                        API Key（本地模型留空即可）
                        {roleCfg.has_api_key && <em>已配置</em>}
                      </span>
                      <input
                        type="password"
                        value={roleCfg.api_key || ''}
                        placeholder={roleCfg.has_api_key ? '留空沿用已保存密钥' : '本地 Ollama / vLLM 无需填写'}
                        autoComplete="off"
                        onChange={(e) => updateRoleField(roleKey, 'api_key', e.target.value)}
                      />
                    </label>
                  </div>

                  {probeState?.result && (
                    <div
                      className={`${styles.probeResult} ${
                        probeState.result.ok ? styles.probeOk : styles.probeFail
                      }`}
                    >
                      {probeState.result.ok ? (
                        <>
                          <CheckCircle2 size={14} />
                          <span>
                            连通成功 · 延迟 <strong>{probeState.result.latency_ms ?? 0} ms</strong>
                            {probeState.result.reply_preview
                              ? ` · 返回「${probeState.result.reply_preview}」`
                              : ''}
                          </span>
                        </>
                      ) : (
                        <>
                          <AlertCircle size={14} />
                          <span>{probeState.result.error || '连接失败'}</span>
                        </>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        <div className={styles.footerBar}>
          <span className={styles.footerNote}>
            {loading ? '正在同步服务端配置…' : '保存后仅热更新运行时路由，不会写入明文密钥到剧本存档。'}
          </span>
          <div className={styles.footerButtons}>
            <button type="button" className={styles.secondaryBtn} onClick={onClose}>
              关闭
            </button>
            <button
              type="button"
              className={styles.primaryBtn}
              disabled={saving}
              onClick={() => void handleSave()}
            >
              {saving ? <Loader2 size={15} className={styles.spin} /> : <Save size={15} />}
              保存配置
            </button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
