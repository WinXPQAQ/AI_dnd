import { useCallback, useEffect, useState } from 'react';

const DEV_MODE_STORAGE_KEY = 'aidnd_dev_mode';
const DEBUG_TOKEN_STORAGE_KEY = 'aidnd_debug_token';

function readInitialDevMode(): boolean {
  try {
    const params = new URLSearchParams(window.location.search);
    const devParam = params.get('dev');
    if (devParam === '1' || devParam === 'true') {
      return true;
    }
    if (devParam === '0' || devParam === 'false') {
      return false;
    }
    if (window.sessionStorage.getItem(DEV_MODE_STORAGE_KEY) === '1') {
      return true;
    }
    if (window.sessionStorage.getItem(DEBUG_TOKEN_STORAGE_KEY)?.trim()) {
      return true;
    }
  } catch {
    // Ignore storage/URL access errors in restricted contexts.
  }
  return false;
}

/**
 * Controls visibility of developer/director tools (dual-model badge, model modal,
 * director inspector drawer, and per-turn trace triggers).
 *
 * Defaults to OFF for a 100% pure player masthead.
 * Can be enabled via:
 * 1) URL query `?dev=1`
 * 2) `sessionStorage` key `aidnd_dev_mode=1` or existing `aidnd_debug_token`
 * 3) Keyboard shortcut `Ctrl+Shift+D` / `Cmd+Shift+D`
 * 4) Explicit toggle button inside the Archive modal
 */
export function useDevMode() {
  const [devMode, setDevModeState] = useState<boolean>(readInitialDevMode);

  const setDevMode = useCallback((next: boolean | ((prev: boolean) => boolean)) => {
    setDevModeState((prev) => {
      const resolved = typeof next === 'function' ? next(prev) : next;
      try {
        window.sessionStorage.setItem(DEV_MODE_STORAGE_KEY, resolved ? '1' : '0');
      } catch {
        // Ignore storage errors.
      }
      return resolved;
    });
  }, []);

  const toggleDevMode = useCallback(() => {
    setDevMode((prev) => !prev);
  }, [setDevMode]);

  // Global keyboard shortcut: Ctrl+Shift+D / Cmd+Shift+D
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === 'd') {
        event.preventDefault();
        toggleDevMode();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [toggleDevMode]);

  return {
    devMode,
    setDevMode,
    toggleDevMode,
  };
}
