import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  KeyRound,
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
  ModelRoleKey,
  NarratorMode,
  ObservedModelsMap,
} from '../types';
import type { DevModelsStatus } from '../hooks/useModelConfig';
import { resolveRoleModelName, resolveRolePresetId } from '../hooks/useModelConfig';
import { ROLE_META } from '../utils/defaultPresets';
import { Modal } from './Modal';
import styles from './ModelConfigModal.module.css';

interface ModelConfigModalProps {
  data: DevModelsResponse | null;
  status: DevModelsStatus;
  loading: boolean;
  saving: boolean;
  statusMessage: string;
  errorMessage: string;
  observedModels: ObservedModelsMap;
  debugToken: string;
  onSaveDebugToken: (token: string) => void;
  onClearDebugToken: () => void;
  onRefresh: (token: string) => Promise<DevModelsResponse | null>;
  onSave: (payload: DevModelsUpdatePayload, token: string) => Promise<boolean>;
  onClose: () => void;
}

const ROLE_ORDER: ModelRoleKey[] = ['dm', 'npc', 'narrator'];

export function ModelConfigModal({
  data,
  status,
  loading,
  saving,
  statusMessage,
  errorMessage,
  observedModels,
  debugToken,
  onSaveDebugToken,
  onClearDebugToken,
  onRefresh,
  onSave,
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
    onSaveDebugToken(cleaned);
    void onRefresh(cleaned).then((fresh) => {
      if (!fresh) return;
      setNarratorMode(fresh.narrator_mode);
      setRolePresets({
        dm: resolveRolePresetId(fresh, 'dm'),
        npc: resolveRolePresetId(fresh, 'npc'),
        narrator: resolveRolePresetId(fresh, 'narrator'),
      });
    });
  };

  const handleClearToken = () => {
    setTokenInput('');
    onClearDebugToken();
  };

  const applyPresetToAll = (presetId: string) => {
    setRolePresets({
      dm: presetId,
      npc: presetId,
      narrator: presetId,
    });
  };

  const handleSave = async () => {
    const rolesPayload: Partial<Record<ModelRoleKey, { preset_id: string }>> = {};
    for (const roleKey of ROLE_ORDER) {
      if (rolePresets[roleKey]) {
        rolesPayload[roleKey] = { preset_id: rolePresets[roleKey] };
      }
    }
    await onSave(
      {
        narrator_mode: narratorMode,
        roles: rolesPayload,
      },
      debugToken,
    );
  };

  const isReady = status === 'ready' && data !== null;
  const presets = data?.presets ?? [];

  return (
    <Modal
      title="模型状态与安全预设"
      subtitle="遵循服务端托管安全边界：前端不采集、不提交任何模型地址（base_url）或明文密钥（api_key）。"
      size="wide"
      close={onClose}
    >
      <div className={styles.wrap}>
        {/* Security Boundary Banner */}
        <div className={styles.securityBanner}>
          <ShieldCheck size={16} />
          <div>
            <strong>服务端统一托管安全边界</strong>
            <p>
              模型端点、凭据与白名单预设均由服务端统一配置管理；受控调试接口{' '}
              <code>GET/POST /api/dev/models</code> 仅允许携带 <code>X-Debug-Token</code>{' '}
              按白名单 <code>preset_id</code> 切换角色模型预设与旁白模式。
            </p>
          </div>
        </div>

        {/* Debug Token Input Bar */}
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
                当前后端尚未开放受控预设端点 <code>/api/dev/models</code>。角色路由模型由服务端配置文件直接托管，端点地址与密钥均隔离在后端。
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

        {/* Managed M0 Read-only Observation View */}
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

        {/* Ready State: Whitelist Preset Switching */}
        {isReady && (
          <>
            {presets.length > 0 && (
              <section className={styles.section}>
                <div className={styles.sectionHead}>
                  <h3>
                    <Cpu size={15} />
                    服务端白名单预设（preset_id）
                  </h3>
                  <span className={styles.sectionHint}>点选可一键将全部角色切至同一安全预设</span>
                </div>
                <div className={styles.presetGrid}>
                  {presets.map((preset) => {
                    const allMatched =
                      rolePresets.dm === preset.preset_id &&
                      rolePresets.npc === preset.preset_id &&
                      rolePresets.narrator === preset.preset_id;
                    return (
                      <button
                        key={preset.preset_id}
                        type="button"
                        className={`${styles.presetCard} ${allMatched ? styles.presetActive : ''}`}
                        onClick={() => applyPresetToAll(preset.preset_id)}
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
                <span className={styles.sectionHint}>仅提交 preset_id，不暴露底层地址与凭据</span>
              </div>
              <div className={styles.roleStack}>
                {ROLE_ORDER.map((roleKey) => {
                  const meta = ROLE_META[roleKey];
                  const isNarratorTemplate = roleKey === 'narrator' && narratorMode === 'template';
                  const currentModel = observedModels[roleKey] || resolveRoleModelName(data, roleKey);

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
                        {currentModel && <code className={styles.modelCode}>{currentModel}</code>}
                      </div>

                      <label className={styles.selectField}>
                        <span>白名单预设 preset_id</span>
                        <select
                          value={rolePresets[roleKey]}
                          disabled={isNarratorTemplate}
                          onChange={(e) =>
                            setRolePresets((prev) => ({ ...prev, [roleKey]: e.target.value }))
                          }
                        >
                          {!rolePresets[roleKey] && <option value="">沿用服务端默认预设</option>}
                          {presets.map((preset) => (
                            <option key={preset.preset_id} value={preset.preset_id}>
                              {preset.label} ({preset.preset_id})
                            </option>
                          ))}
                        </select>
                      </label>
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
              ? '正在检测服务端受控预设端点…'
              : isReady
                ? '提交后仅更新服务端白名单预设索引，绝不传递密钥或外部 URL。'
                : '服务端托管模式：可在后端开启 /api/dev/models 后无缝解锁预设切换。'}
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
