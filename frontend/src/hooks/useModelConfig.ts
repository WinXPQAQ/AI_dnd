import { useCallback, useState } from 'react';
import {
  ApiAuthError,
  ApiNotAvailableError,
  fetchDevModels,
  fetchSessionModelsConfig,
  probeModelEndpoint,
  readableError,
  updateDevModels,
  updateSessionModelsConfig,
} from '../api/client';
import type {
  DevModelsResponse,
  DevModelsUpdatePayload,
  ModelProbeResponse,
  ModelRoleKey,
  SafeRoleRouting,
  SessionModelsConfigResponse,
  SessionModelsUpdatePayload,
} from '../types';

export type DevModelsStatus =
  | 'idle'
  | 'managed_m0'
  | 'auth_required'
  | 'session_runtime'
  | 'ready'
  | 'error';

export function normalizeRoleRouting(
  raw: SafeRoleRouting | string | undefined,
): SafeRoleRouting | null {
  if (!raw) return null;
  if (typeof raw === 'string') return { preset_id: raw };
  return raw;
}

export function resolveRolePresetId(
  data: DevModelsResponse | null,
  role: ModelRoleKey,
): string {
  const norm = normalizeRoleRouting(data?.roles?.[role]);
  return norm?.preset_id || '';
}

export function resolveRoleModelName(
  data: DevModelsResponse | null,
  role: ModelRoleKey,
  sessionConfig?: SessionModelsConfigResponse | null,
): string {
  if (sessionConfig?.roles?.[role]?.model) {
    return sessionConfig.roles[role].model;
  }
  const norm = normalizeRoleRouting(data?.roles?.[role]);
  if (norm?.model) return norm.model;
  if (norm?.preset_id && data?.presets) {
    const match = data.presets.find((p) => p.preset_id === norm.preset_id);
    if (match?.model) return match.model;
    if (match?.label) return match.label;
  }
  return norm?.preset_id || '';
}

function adaptSessionConfigToDevShape(config: SessionModelsConfigResponse): DevModelsResponse {
  const presets = config.presets.map((p) => ({
    preset_id: p.id,
    label: p.label,
    model: p.model,
    base_url: p.base_url,
    note: p.base_url,
  }));

  const roles: Partial<Record<ModelRoleKey, SafeRoleRouting>> = {};
  for (const roleKey of ['dm', 'npc', 'narrator'] as ModelRoleKey[]) {
    const roleCfg = config.roles[roleKey];
    if (!roleCfg) continue;
    const matched = config.presets.find(
      (p) => p.base_url === roleCfg.base_url && p.model === roleCfg.model,
    );
    roles[roleKey] = {
      preset_id: matched?.id ?? '',
      model: roleCfg.model,
      base_url: roleCfg.base_url,
      temperature: roleCfg.temperature,
      max_tokens: roleCfg.max_tokens,
      has_api_key: roleCfg.has_api_key,
    };
  }

  return {
    narrator_mode: config.narrator_mode,
    roles,
    presets,
  };
}

export function useModelConfig() {
  const [data, setData] = useState<DevModelsResponse | null>(null);
  const [sessionConfig, setSessionConfig] = useState<SessionModelsConfigResponse | null>(null);
  const [status, setStatus] = useState<DevModelsStatus>('idle');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [probingRole, setProbingRole] = useState<ModelRoleKey | null>(null);
  const [probeResults, setProbeResults] = useState<Partial<Record<ModelRoleKey, ModelProbeResponse>>>(
    {},
  );
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  const refresh = useCallback(async (debugToken: string): Promise<DevModelsResponse | null> => {
    setLoading(true);
    setErrorMessage('');
    setStatusMessage('');
    try {
      // 1. Prefer real M1 /api/models/config endpoint (zero 404 noise on M1 backend)
      try {
        const runtime = await fetchSessionModelsConfig(debugToken);
        const adapted = adaptSessionConfigToDevShape(runtime);
        setSessionConfig(runtime);
        setData(adapted);
        setStatus('session_runtime');
        return adapted;
      } catch (err) {
        if (!(err instanceof ApiNotAvailableError)) {
          throw err;
        }
      }

      // 2. Fallback to turn-contract-v1 /api/dev/models
      const res = await fetchDevModels(debugToken);
      setSessionConfig(null);
      setData(res);
      setStatus('ready');
      return res;
    } catch (err) {
      if (err instanceof ApiNotAvailableError) {
        setSessionConfig(null);
        setData(null);
        setStatus('managed_m0');
      } else if (err instanceof ApiAuthError) {
        setSessionConfig(null);
        setData(null);
        setStatus('auth_required');
        setErrorMessage(err.message);
      } else {
        setStatus('error');
        setErrorMessage(readableError(err));
      }
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const saveSessionRuntime = useCallback(
    async (payload: SessionModelsUpdatePayload, debugToken = ''): Promise<boolean> => {
      setSaving(true);
      setErrorMessage('');
      setStatusMessage('');
      try {
        const updated = await updateSessionModelsConfig(payload, debugToken);
        const adapted = adaptSessionConfigToDevShape(updated);
        setSessionConfig(updated);
        setData(adapted);
        setStatus('session_runtime');
        setStatusMessage('当前浏览器会话的模型路由已保存，下一回合立即生效。');
        return true;
      } catch (err) {
        if (err instanceof ApiAuthError) {
          setStatus('auth_required');
        }
        setErrorMessage(readableError(err));
        return false;
      } finally {
        setSaving(false);
      }
    },
    [],
  );

  const save = useCallback(
    async (payload: DevModelsUpdatePayload, debugToken: string): Promise<boolean> => {
      setSaving(true);
      setErrorMessage('');
      setStatusMessage('');
      try {
        const updated = await updateDevModels(payload, debugToken);
        setData(updated);
        setStatus('ready');
        setStatusMessage('服务端安全预设已更新，下一回合将按新预设执行。');
        return true;
      } catch (err) {
        if (err instanceof ApiNotAvailableError) {
          setStatus('managed_m0');
          setErrorMessage('当前为服务端托管路由模式（M0），暂未开放模型切换接口。');
        } else if (err instanceof ApiAuthError) {
          setStatus('auth_required');
          setErrorMessage(err.message);
        } else {
          setErrorMessage(readableError(err));
        }
        return false;
      } finally {
        setSaving(false);
      }
    },
    [],
  );

  const probe = useCallback(
    async (
      role: ModelRoleKey,
      baseUrl: string,
      model: string,
      debugToken = '',
    ): Promise<ModelProbeResponse> => {
      setProbingRole(role);
      setErrorMessage('');
      try {
        const res = await probeModelEndpoint({ base_url: baseUrl, model }, debugToken);
        setProbeResults((prev) => ({ ...prev, [role]: res }));
        return res;
      } catch (err) {
        if (err instanceof ApiAuthError) {
          setStatus('auth_required');
          setErrorMessage(err.message);
        }
        const fail: ModelProbeResponse = { ok: false, error: readableError(err) };
        setProbeResults((prev) => ({ ...prev, [role]: fail }));
        return fail;
      } finally {
        setProbingRole((curr) => (curr === role ? null : curr));
      }
    },
    [],
  );

  return {
    data,
    sessionConfig,
    status,
    loading,
    saving,
    probingRole,
    probeResults,
    statusMessage,
    errorMessage,
    refresh,
    save,
    saveSessionRuntime,
    probe,
  };
}
