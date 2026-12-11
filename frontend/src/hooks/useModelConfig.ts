import { useCallback, useState } from 'react';
import {
  ApiAuthError,
  ApiNotAvailableError,
  fetchDevModels,
  fetchModelsConfig,
  probeModelPreset,
  readableError,
  updateDevModels,
  updateModelsConfig,
} from '../api/client';
import type {
  DevModelsResponse,
  DevModelsUpdatePayload,
  ModelProbeResponse,
  ModelRoleKey,
  SafeRoleRouting,
} from '../types';

export type DevModelsStatus = 'idle' | 'managed_m0' | 'auth_required' | 'ready' | 'error';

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
): string {
  const norm = normalizeRoleRouting(data?.roles?.[role]);
  if (norm?.model) return norm.model;
  if (norm?.preset_id && data?.presets) {
    const match = data.presets.find((p) => p.preset_id === norm.preset_id);
    if (match?.model) return match.model;
    if (match?.label) return match.label;
  }
  return norm?.preset_id || '';
}

export function useModelConfig() {
  const [data, setData] = useState<DevModelsResponse | null>(null);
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
    const hasToken = Boolean(debugToken.trim());
    try {
      let res: DevModelsResponse;
      if (hasToken) {
        try {
          res = await fetchModelsConfig(debugToken);
        } catch (err) {
          if (err instanceof ApiNotAvailableError) {
            res = await fetchDevModels(debugToken);
          } else {
            throw err;
          }
        }
      } else {
        // Without X-Debug-Token, /api/models/config uses hide_missing=True (404),
        // while /api/dev/models directly returns 401 when debug auth is enabled.
        res = await fetchDevModels('');
      }
      setData(res);
      setStatus('ready');
      return res;
    } catch (err) {
      if (err instanceof ApiNotAvailableError) {
        setData(null);
        setStatus('managed_m0');
      } else if (err instanceof ApiAuthError) {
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

  const save = useCallback(
    async (payload: DevModelsUpdatePayload, debugToken: string): Promise<boolean> => {
      setSaving(true);
      setErrorMessage('');
      setStatusMessage('');
      try {
        let updated: DevModelsResponse;
        try {
          updated = await updateModelsConfig(payload, debugToken);
        } catch (err) {
          if (err instanceof ApiNotAvailableError) {
            updated = await updateDevModels(payload, debugToken);
          } else {
            throw err;
          }
        }
        setData(updated);
        setStatus('ready');
        setStatusMessage('服务端白名单模型预设已保存，下一回合立即生效。');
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
      presetId: string,
      debugToken = '',
    ): Promise<ModelProbeResponse> => {
      const cleanedPreset = presetId.trim();
      if (!cleanedPreset) {
        const fail: ModelProbeResponse = { ok: false, error: '当前角色未绑定可探测的服务端预设。' };
        setProbeResults((prev) => ({ ...prev, [role]: fail }));
        return fail;
      }
      setProbingRole(role);
      setErrorMessage('');
      try {
        const res = await probeModelPreset({ preset_id: cleanedPreset }, debugToken);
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
    status,
    loading,
    saving,
    probingRole,
    probeResults,
    statusMessage,
    errorMessage,
    refresh,
    save,
    probe,
  };
}
