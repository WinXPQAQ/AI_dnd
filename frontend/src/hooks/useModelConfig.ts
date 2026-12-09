import { useCallback, useState } from 'react';
import {
  ApiAuthError,
  ApiNotAvailableError,
  fetchDevModels,
  readableError,
  updateDevModels,
} from '../api/client';
import type {
  DevModelsResponse,
  DevModelsUpdatePayload,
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
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  const refresh = useCallback(async (debugToken: string): Promise<DevModelsResponse | null> => {
    setLoading(true);
    setErrorMessage('');
    setStatusMessage('');
    try {
      const res = await fetchDevModels(debugToken);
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
        const updated = await updateDevModels(payload, debugToken);
        setData(updated);
        setStatus('ready');
        setStatusMessage('服务端安全预设已更新，下一回合将按新预设执行。');
        return true;
      } catch (err) {
        if (err instanceof ApiNotAvailableError) {
          setStatus('managed_m0');
          setErrorMessage('当前为服务端托管路由模式（M0），暂未开放 /api/dev/models 切换。');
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

  return {
    data,
    status,
    loading,
    saving,
    statusMessage,
    errorMessage,
    refresh,
    save,
  };
}
