/**
 * Zero-dependency procedural Web Audio tabletop sound synthesizer.
 * Muted by default, persisted in localStorage, strictly safe in headless/restricted environments.
 */

const STORAGE_KEY = 'aidnd.tabletopAudio.enabled';

let audioCtx: AudioContext | null = null;

function readStoredPreference(): boolean {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return false;
    return window.localStorage.getItem(STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

function writeStoredPreference(enabled: boolean): void {
  try {
    if (typeof window === 'undefined' || !window.localStorage) return;
    window.localStorage.setItem(STORAGE_KEY, enabled ? 'true' : 'false');
  } catch {
    // Ignore storage quota or private mode restrictions
  }
}

function getAudioContext(): AudioContext | null {
  try {
    if (typeof window === 'undefined') return null;
    const Ctor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;
    if (!audioCtx) {
      audioCtx = new Ctor();
    }
    if (audioCtx.state === 'suspended') {
      void audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  } catch {
    return null;
  }
}

export function isTabletopAudioEnabled(): boolean {
  return readStoredPreference();
}

export function setTabletopAudioEnabled(enabled: boolean): boolean {
  writeStoredPreference(enabled);
  if (enabled) {
    // Unlock AudioContext inside user click gesture and play a subtle confirmation tap.
    playToneTap(520, 0.06, 0.045, 'triangle');
  }
  return enabled;
}

function playToneTap(
  freq: number,
  durationSec: number,
  peakGain: number,
  type: OscillatorType = 'sine',
  delaySec = 0,
  endFreq?: number,
): void {
  try {
    const ctx = getAudioContext();
    if (!ctx) return;
    const start = ctx.currentTime + delaySec;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, start);
    if (typeof endFreq === 'number') {
      osc.frequency.exponentialRampToValueAtTime(Math.max(40, endFreq), start + durationSec);
    }
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.linearRampToValueAtTime(peakGain, start + Math.min(0.012, durationSec * 0.25));
    gain.gain.exponentialRampToValueAtTime(0.0001, start + durationSec);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(start);
    osc.stop(start + durationSec + 0.02);
  } catch {
    // Silent fallback
  }
}

function playFilteredNoiseBurst(
  durationSec: number,
  peakGain: number,
  centerFreq: number,
  q = 2.5,
  delaySec = 0,
): void {
  try {
    const ctx = getAudioContext();
    if (!ctx) return;
    const sampleCount = Math.max(1, Math.floor(ctx.sampleRate * durationSec));
    const buffer = ctx.createBuffer(1, sampleCount, ctx.sampleRate);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < sampleCount; i++) {
      channel[i] = Math.random() * 2 - 1;
    }
    const source = ctx.createBufferSource();
    source.buffer = buffer;

    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.value = centerFreq;
    filter.Q.value = q;

    const gain = ctx.createGain();
    const start = ctx.currentTime + delaySec;
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.linearRampToValueAtTime(peakGain, start + 0.006);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + durationSec);

    source.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    source.start(start);
    source.stop(start + durationSec + 0.02);
  } catch {
    // Silent fallback
  }
}

/** 1. Short warm wooden dice tumble sound */
export function playDiceRoll(): void {
  if (!isTabletopAudioEnabled()) return;
  playFilteredNoiseBurst(0.04, 0.075, 1150, 2.2, 0);
  playToneTap(240, 0.045, 0.04, 'triangle', 0, 180);
  playFilteredNoiseBurst(0.045, 0.065, 920, 2.5, 0.065);
  playToneTap(195, 0.055, 0.045, 'triangle', 0.065, 150);
}

/** 2. Crisp gilded double-chime for Natural 20 / Critical Hit */
export function playCrit(): void {
  if (!isTabletopAudioEnabled()) return;
  playToneTap(587.33, 0.16, 0.06, 'sine', 0); // D5
  playToneTap(880.0, 0.22, 0.065, 'triangle', 0.07); // A5
  playToneTap(1174.66, 0.34, 0.055, 'sine', 0.14); // D6
}

/** 3. Muted dull descending wood thud for Natural 1 / Fumble */
export function playFumble(): void {
  if (!isTabletopAudioEnabled()) return;
  playToneTap(210, 0.14, 0.065, 'triangle', 0, 125);
  playToneTap(148, 0.22, 0.06, 'sine', 0.1, 88);
}

/** 4. Gentle two-tone brass bell when a Pending Reaction Window opens */
export function playPendingAlert(): void {
  if (!isTabletopAudioEnabled()) return;
  playToneTap(659.25, 0.14, 0.055, 'sine', 0); // E5
  playToneTap(987.77, 0.22, 0.05, 'sine', 0.095); // B5
}

/** 5. Light arcane shimmer for soft-adjudication accept / partial */
export function playSoftAccept(): void {
  if (!isTabletopAudioEnabled()) return;
  playToneTap(523.25, 0.18, 0.045, 'sine', 0); // C5
  playToneTap(783.99, 0.24, 0.045, 'sine', 0.06); // G5
  playToneTap(1046.5, 0.28, 0.035, 'triangle', 0.12); // C6
}

/** 6. Taut arcane thread snapping for bounded_refusal / concentration break */
export function playSoftSnap(): void {
  if (!isTabletopAudioEnabled()) return;
  playFilteredNoiseBurst(0.055, 0.085, 2400, 3.2, 0);
  playToneTap(420, 0.11, 0.06, 'sawtooth', 0.01, 130);
  playToneTap(165, 0.18, 0.045, 'triangle', 0.09, 92);
}
