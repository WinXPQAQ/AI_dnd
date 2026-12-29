export type StoryThemeId =
  | 'night_train'
  | 'ember_road'
  | 'dnd_ruin_cellar'
  | 'dnd_sunken_belfry'
  | 'dnd_ember_forge'
  | 'dnd_ashen_crypt'
  | 'dnd_frost_watch';

const DND_STORY_THEME_BY_ID: Record<string, StoryThemeId> = {
  ruin_cellar_dnd5e: 'dnd_ruin_cellar',
  sunken_belfry_dnd5e: 'dnd_sunken_belfry',
  ember_forge_dnd5e: 'dnd_ember_forge',
  ashen_crypt_dnd5e: 'dnd_ashen_crypt',
  frost_watch_dnd5e: 'dnd_frost_watch',
};

const VALID_DND_THEMES = new Set<StoryThemeId>([
  'dnd_ruin_cellar',
  'dnd_sunken_belfry',
  'dnd_ember_forge',
  'dnd_ashen_crypt',
  'dnd_frost_watch',
]);

/**
 * Resolves the active atmospheric skin for a story.
 * - D&D 5e 5 modules -> dedicated atmospheric skins (`dnd_*`) prioritized by storyId
 * - `blood_key` / `night_train` -> blackout sleeper carriage dark theme
 * - `ember_road` -> cold mountain mist & gray-glass lamp amber theme
 * - `tidepost` / `emberlight_demo_v1` / default -> undefined (baseline warm-paper & forest-ink)
 */
export function resolveStoryTheme(
  readerTheme?: string | null,
  storyId?: string | null,
): StoryThemeId | undefined {
  const normalizedId = storyId?.trim();
  if (normalizedId && normalizedId in DND_STORY_THEME_BY_ID) {
    return DND_STORY_THEME_BY_ID[normalizedId];
  }
  const normalizedTheme = readerTheme?.trim();
  if (normalizedTheme && VALID_DND_THEMES.has(normalizedTheme as StoryThemeId)) {
    return normalizedTheme as StoryThemeId;
  }
  if (normalizedTheme === 'night_train' || normalizedTheme === 'ember_road') {
    return normalizedTheme;
  }
  if (normalizedId === 'blood_key') return 'night_train';
  if (normalizedId === 'ember_road') return 'ember_road';
  return undefined;
}
