import { useCallback, useEffect, useState } from 'react';
import {
  ApiNotAvailableError,
  fetchModelConfig,
  probeModelEndpoint,
  readableError,
  updateModelConfig,
} from '../api/client';
import type {
  ModelConfigPatch,
  ModelConfigResponse,
  ModelProbeRequest,
  ModelProbeResponse,
  ModelRoleKey,
} from '../types';
import { createFallbackModelConfig } from '../utils/defaultPresets';

export interface ProbeState {
  loading: boolean;
  result: ModelProbeResponse | null;
}

export function useModelConfig() {
  const [config, setConfig] = useState<ModelConfigResponse>(createFallbackModelConfig);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [backendAvailable, setBackendAvailable] = useState(true);
  const [statusMessage, setStatusMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [probes, setProbes] = useState<Partial<Record<ModelRoleKey, ProbeState>>>({});

  const refresh = useCallback(async (): Promise<ModelConfigResponse | null> => {
    setLoading(true);
    setErrorMessage('');
    try {
      const data = await fetchModelConfig();
      const normalized: ModelConfigResponse = {
        ...data,
        presets: data.presets?.length ? data.presets : createFallbackModelConfig().presets,
      };
      setConfig(normalized);
      setBackendAvailable(true);
      setStatusMessage('');
      return normalized;
    } catch (err) {
      if (err instanceof ApiNotAvailableError) {
        setBackendAvailable(false);
        setConfig((prev) => prev || createFallbackModelConfig());
        setStatusMessage('等待后端模型路由接口上线，当前处于本地预设预览模式。');
      } else {
        setErrorMessage(readableError(err));
      }
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const save = useCallback(async (patch: ModelConfigPatch): Promise<boolean> => {
    setSaving(true);
    setErrorMessage('');
    setStatusMessage('');
    try {
      const updated = await updateModelConfig(patch);
      setConfig({
        ...updated,
        presets: updated.presets?.length ? updated.presets : createFallbackModelConfig().presets,
      });
      setBackendAvailable(true);
      setStatusMessage('模型路由配置已生效，下一回合将立即按新路由执行。');
      return true;
    } catch (err) {
      if (err instanceof ApiNotAvailableError) {
        setBackendAvailable(false);
        setConfig((prev) => ({
          ...prev,
          narrator_mode: patch.narrator_mode ?? prev.narrator_mode,
          roles: {
            dm: { ...prev.roles.dm, ...(patch.roles?.dm ?? {}) },
            narrator: { ...prev.roles.narrator, ...(patch.roles?.narrator ?? {}) },
            npc: { ...prev.roles.npc, ...(patch.roles?.npc ?? {}) },
          },
        }));
        setStatusMessage('等待后端模型路由接口上线（POST /api/models/config）；当前已在前端暂存预览配置。');
        return false;
      }
      setErrorMessage(readableError(err));
      return false;
    } finally {
      setSaving(false);
    }
  }, []);

  const probe = useCallback(async (role: ModelRoleKey, req: ModelProbeRequest) => {
    setProbes((prev) => ({ ...prev, [role]: { loading: true, result: null } }));
    try {
      const result = await probeModelEndpoint(req);
      setBackendAvailable(true);
      setProbes((prev) => ({ ...prev, [role]: { loading: false, result } }));
    } catch (err) {
      if (err instanceof ApiNotAvailableError) {
        setBackendAvailable(false);
        setProbes((prev) => ({
          ...prev,
          [role]: {
            loading: false,
            result: { ok: false, error: '等待后端探测接口上线（POST /api/models/probe）' },
          },
        }));
      } else {
        setProbes((prev) => ({
          ...prev,
          [role]: { loading: false, result: { ok: false, error: readableError(err) } },
        }));
      }
    }
  }, []);

  return {
    config,
    loading,
    saving,
    backendAvailable,
    statusMessage,
    errorMessage,
    probes,
    refresh,
    save,
    probe,
  };
}
