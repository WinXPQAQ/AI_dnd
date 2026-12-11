import { useCallback, useState } from 'react';

const DEBUG_TOKEN_STORAGE_KEY = 'aidnd_debug_token';

function readStoredToken(): string {
  try {
    return window.sessionStorage.getItem(DEBUG_TOKEN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function useDebugToken() {
  const [debugToken, setDebugTokenState] = useState<string>(readStoredToken);

  const setDebugToken = useCallback((value: string) => {
    const trimmed = value.trim();
    setDebugTokenState(trimmed);
    try {
      if (trimmed) {
        window.sessionStorage.setItem(DEBUG_TOKEN_STORAGE_KEY, trimmed);
      } else {
        window.sessionStorage.removeItem(DEBUG_TOKEN_STORAGE_KEY);
      }
    } catch {
      // sessionStorage may be blocked in restricted contexts; keep in memory only.
    }
  }, []);

  const clearDebugToken = useCallback(() => {
    setDebugTokenState('');
    try {
      window.sessionStorage.removeItem(DEBUG_TOKEN_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
  }, []);

  return {
    debugToken,
    setDebugToken,
    clearDebugToken,
  };
}
