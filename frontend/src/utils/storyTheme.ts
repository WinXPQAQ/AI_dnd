export type StoryThemeId = 'night_train' | 'ember_road';

/**
 * Resolves the active atmospheric skin for a story.
 * - `blood_key` / `night_train` -> blackout sleeper carriage dark theme
 * - `ember_road` -> cold mountain mist & gray-glass lamp amber theme
 * - `tidepost` / `emberlight_demo_v1` / default -> undefined (baseline warm-paper & forest-ink)
 */
export function resolveStoryTheme(
  readerTheme?: string | null,
  storyId?: string | null,
): StoryThemeId | undefined {
  const normalizedTheme = readerTheme?.trim();
  if (normalizedTheme === 'night_train' || normalizedTheme === 'ember_road') {
    return normalizedTheme;
  }
  if (storyId === 'blood_key') return 'night_train';
  if (storyId === 'ember_road') return 'ember_road';
  return undefined;
}
