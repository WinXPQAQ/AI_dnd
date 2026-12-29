import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Info,
  ScrollText,
  Sparkles,
  Users,
  VenetianMask,
  X,
} from 'lucide-react';
import type { SceneTagKind, SoftSceneTag } from '../../types/softAdjudication';
import styles from './SceneTagsBar.module.css';

interface SceneTagsBarProps {
  tags: SoftSceneTag[];
  maxTags?: number;
  evictedNotice?: string | null;
}

const KIND_META: Record<SceneTagKind, { zh: string }> = {
  illusion_stimulus: { zh: '幻象刺激' },
  social_stance: { zh: '社交态度' },
  disguise: { zh: '伪装掩护' },
  clue: { zh: '叙事线索' },
};

function kindLabel(kind: string): string {
  return (KIND_META as Record<string, { zh: string }>)[kind]?.zh ?? '场景态势';
}

function kindIcon(kind: string) {
  switch (kind) {
    case 'illusion_stimulus':
      return <Sparkles size={12} aria-hidden="true" />;
    case 'social_stance':
      return <Users size={12} aria-hidden="true" />;
    case 'disguise':
      return <VenetianMask size={12} aria-hidden="true" />;
    case 'clue':
    default:
      return <ScrollText size={12} aria-hidden="true" />;
  }
}

function formatTagSourceName(spellName: string): string {
  const trimmed = (spellName ?? '').trim();
  if (!trimmed || trimmed === '交涉' || trimmed === '自由交涉') {
    return '自由交涉';
  }
  if (trimmed === '场景观察' || trimmed === '开放行动') {
    return trimmed;
  }
  return `《${trimmed}》`;
}

export function SceneTagsBar({
  tags,
  maxTags = 5,
  evictedNotice = null,
}: SceneTagsBarProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [canScrollRight, setCanScrollRight] = useState(false);
  const rowRef = useRef<HTMLDivElement>(null);
  const activeCount = tags.filter((t) => !t.exiting).length;
  const selectedTag = tags.find((t) => t.id === selectedId && !t.exiting) ?? null;

  const updateScrollFade = useCallback(() => {
    const el = rowRef.current;
    if (!el) {
      setCanScrollRight(false);
      return;
    }
    const remaining = el.scrollWidth - el.clientWidth - el.scrollLeft;
    setCanScrollRight(el.scrollWidth - el.clientWidth > 2 && remaining > 4);
  }, []);

  useEffect(() => {
    const el = rowRef.current;
    if (!el) return;
    const rafId = window.requestAnimationFrame(updateScrollFade);
    window.addEventListener('resize', updateScrollFade);
    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(updateScrollFade);
      ro.observe(el);
    }
    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener('resize', updateScrollFade);
      ro?.disconnect();
    };
  }, [tags, updateScrollFade]);

  return (
    <div
      className={styles.wrap}
      aria-label="当前叙事态势标签"
      data-testid="dnd-scene-tags-bar"
    >
      <div
        className={`${styles.rowWrap} ${canScrollRight ? styles.rowWrapFadeRight : ''}`}
        data-scroll-fade-right={canScrollRight ? 'true' : undefined}
      >
        <div
          className={styles.row}
          ref={rowRef}
          onScroll={updateScrollFade}
          data-testid="dnd-scene-tags-scroll"
        >
          <span className={styles.capacityBadge} data-testid="dnd-scene-tags-count">
            态势 {activeCount}/{maxTags}
          </span>

          {tags.length === 0 ? (
            <span className={styles.emptyNote} data-testid="dnd-scene-tags-empty">
              当前无活跃叙事态势（施放创意叙事法术或社交法术后自动挂载）
            </span>
          ) : (
            <div className={styles.tagList}>
              {tags.map((tag) => {
                const isOpen = selectedTag?.id === tag.id;
                const sourceLabel = formatTagSourceName(tag.spell_name);
                return (
                  <button
                    key={tag.id}
                    type="button"
                    className={`${styles.tagPill} ${styles[`kind_${tag.kind}`] ?? styles.kind_clue} ${
                      tag.exiting ? styles.tagExiting : ''
                    } ${isOpen ? styles.tagSelected : ''}`}
                    aria-expanded={isOpen}
                    data-testid={`dnd-scene-tag-${tag.id}`}
                    data-kind={tag.kind}
                    data-concentration={tag.concentration ? 'true' : undefined}
                    onClick={() =>
                      setSelectedId((cur) => (cur === tag.id ? null : tag.id))
                    }
                    title={`${kindLabel(tag.kind)} · ${sourceLabel}${
                      tag.concentration ? '（绑定专注）' : ''
                    }`}
                  >
                    {tag.concentration && (
                      <span
                        className={styles.concStar}
                        title="绑定专注：专注打断时此态势将同步清除"
                        aria-label="绑定专注"
                      >
                        ★
                      </span>
                    )}
                    <span className={styles.tagIcon}>{kindIcon(tag.kind)}</span>
                    <span className={styles.tagLabel}>{tag.label}</span>
                    {tag.remaining_label && (
                      <span className={styles.tagRemain}>{tag.remaining_label}</span>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {evictedNotice && (
        <div className={styles.evictedNote} role="status" data-testid="dnd-scene-tags-evicted">
          <Info size={12} aria-hidden="true" />
          <span>{evictedNotice}</span>
        </div>
      )}

      {selectedTag && (
        <div className={styles.detailPopover} role="note" data-testid="dnd-scene-tag-popover">
          <div className={styles.detailHead}>
            <span className={styles.detailTitle}>
              {kindIcon(selectedTag.kind)}
              <strong>
                {kindLabel(selectedTag.kind)} · {formatTagSourceName(selectedTag.spell_name)}
              </strong>
              {selectedTag.concentration && (
                <span className={styles.detailConcTag}>★ 绑定专注</span>
              )}
              {selectedTag.remaining_label && (
                <span className={styles.detailRemain}>{selectedTag.remaining_label}</span>
              )}
            </span>
            <button
              type="button"
              className={styles.detailClose}
              aria-label="关闭态势说明"
              onClick={() => setSelectedId(null)}
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>
          {selectedTag.source_note && (
            <p className={styles.detailSource}>{selectedTag.source_note}</p>
          )}
          <p className={styles.detailReadonly}>
            <Info size={12} aria-hidden="true" />
            叙事态势（只读）· 引导 DM 剧情延续与检定铺垫，不直接篡改硬战斗数值。
          </p>
        </div>
      )}
    </div>
  );
}
