import { useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ArrowDown, ArrowRight, BookMarked, BookOpen, Check, ChevronRight, CloudRain, Compass, Feather, FlameKindling, FolderOpen, MapPin, ScrollText, Send, X } from 'lucide-react';
import { useGameEngine } from './hooks/useGameEngine';
import type { ArchiveInfo, DialogueLine, WorldView } from './types';
import styles from './App.module.css';

function archiveName(place: string) {
  return place + ' · ' + new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(new Date());
}

function Modal({ title: heading, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.showModal();
    return () => { dialog.close(); };
  }, []);
  return (
    <dialog ref={ref} className={styles.dialog} aria-labelledby="dialog-title"
      onCancel={(event) => { event.preventDefault(); close(); }}
      onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
      <div className={styles.dialogInside}>
        <div className={styles.dialogHeading}>
          <h2 id="dialog-title">{heading}</h2>
          <button type="button" className={styles.iconBtn} aria-label="关闭" onClick={close}><X size={20} /></button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function Archives({ items, loading, error, currentId, busy, open, refresh }: {
  items: ArchiveInfo[]; loading: boolean; error: string; currentId?: string | null;
  busy: boolean; open: (id: string) => void; refresh: () => void;
}) {
  if (loading && !items.length) return <p className={styles.quiet}>正在读取存档…</p>;
  if (error) return <p role="alert">{error} <button className={styles.linkBtn} onClick={refresh}>重试</button></p>;
  if (!items.length) return <p className={styles.quiet}>开始冒险后，每个回合都会自动存档。</p>;
  return <ul className={styles.archives}>
    {items.map((item) => <li key={item.id}>
      <button type="button" disabled={busy} onClick={() => open(item.id)}>
        <BookMarked size={17} aria-hidden="true" />
        <span className={styles.archiveName}>{item.name}{item.id === currentId && <small>当前</small>}</span>
        <span className={styles.archiveDate}>{item.created_at_display}</span>
        <ChevronRight size={16} aria-hidden="true" />
      </button>
    </li>)}
  </ul>;
}

function Notebook({ world, planVisit }: { world: WorldView; planVisit: (action: string) => void }) {
  return <div className={styles.notebook}>
    <div className={styles.sceneHeading}>
      <p className={styles.tag}><MapPin size={14} /> {world.finished ? '收场时所在' : '此刻所在'}</p>
      <h2>{world.location.name}</h2>
      <p className={styles.sceneTime}>{world.time}</p>
      {world.weather && <p className={styles.weather}><CloudRain size={16} />{world.weather}</p>}
    </div>
    {world.appointment && <section><h3>{world.appointment.label}</h3><p>{world.appointment.when} · {world.appointment.where}</p>
      <button type="button" className={styles.linkBtn} onClick={() => planVisit(world.appointment!.action)}>把赴会写入行动</button></section>}
    {!!world.meetings?.length && <section><h3>约见</h3><ul className={styles.clues}>{world.meetings.map(meeting => <li key={meeting.id}>{meeting.status} · {meeting.text}</li>)}</ul></section>}
    <section><h3>相连的路</h3><p>{world.location.connections.map((place) => place.name).join('、') || '此处没有岔路。'}</p></section>
    <section><h3>{world.finished ? '收场时在场' : '眼前的人'}</h3><p>{world.npcs.map((npc) => npc.name).join('、') || '此刻只有你自己。'}</p></section>
    <section><h3>随身物品</h3><ul className={styles.inventory}>{world.inventory.map((item) => <li key={item.id}>{item.name}</li>)}</ul>
      {!world.inventory.length && <p className={styles.quiet}>空着手。</p>}</section>
    {!!world.witnesses?.length && <section><h3>见证人</h3><ul className={styles.clues}>{world.witnesses.map((entry) => <li key={entry.id}>{entry.text}</li>)}</ul></section>}
    {!!world.receipts?.length && <section><h3>经手记录</h3><ul className={styles.clues}>{world.receipts.map((entry) => <li key={entry.item}>{entry.text}</li>)}</ul></section>}
    {!!world.agreements?.length && <section><h3>当面约定</h3><ul className={styles.clues}>{world.agreements.map((deal) => <li key={deal.id}>{deal.followup ? `${world.time} · ` : ''}{deal.status} · {deal.text}{deal.followup && <p>{deal.followup}</p>}</li>)}</ul></section>}
    <section><h3>已知线索</h3>{world.clues.length ? <ul className={styles.clues}>{world.clues.map((clue) => <li key={clue.id}>{clue.text}</li>)}</ul>
      : <p className={styles.quiet}>还没有记下线索。</p>}</section>
  </div>;
}

function Passage({ line }: { line: DialogueLine }) {
  const byline = line.kind === 'player' ? '你的行动' : line.kind === 'npc' ? line.speaker : undefined;
  return <div className={styles[line.kind]}>
    {byline && <p className={styles.byline}>{line.kind === 'player' && <Feather size={13} />} {byline}</p>}
    <p className={styles.passageText}>{line.text}</p>
  </div>;
}

function App() {
  const { session, messages, loading, busy, error, archiveChanged, archives, archiveError, archivesLoading, refreshArchives, startSession, sendTurn } = useGameEngine();
  const [modal, setModal] = useState<'archive' | 'notes' | null>(null);
  const [customName, setCustomName] = useState('');
  const [draft, setDraft] = useState('');
  const [nearBottom, setNearBottom] = useState(true);
  const scroll = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const follow = useRef(true);
  const world = session?.world_view;
  const reader = session?.reader;
  const place = reader?.place || '冒险';
  useEffect(() => {
    if (reader) document.title = reader.title + ' · 单人文字冒险';
  }, [reader]);

  useEffect(() => {
    // Preserve the player's reading position while words stream in.
    if (follow.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [messages, session?.session_id]);

  const openArchives = () => { setModal('archive'); void refreshArchives(); };
  const planVisit = (action: string) => {
    setModal(null);
    setDraft(current => current.includes(action) ? current : [current.trim(), action].filter(Boolean).join('\n'));
    requestAnimationFrame(() => input.current?.focus());
  };
  const select = async (id?: string) => {
    const ok = await startSession(id ? { dialogue_id: id } : { session_name: customName.trim() || archiveName(place) });
    if (ok) {
      setDraft('');
      setCustomName('');
      setModal(null);
      follow.current = true;
      setNearBottom(true);
      requestAnimationFrame(() => { if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight; });
    }
  };
  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!draft.trim() || busy || archiveChanged) return;
    const action = draft;
    setDraft('');
    follow.current = true;
    setNearBottom(true);
    if (!(await sendTurn(action))) setDraft(action);
  };
  const commonArchives = {
    items: archives, loading: archivesLoading, error: archiveError, currentId: session?.session_id,
    busy: busy || loading, open: (id: string) => { void select(id); }, refresh: refreshArchives,
  };
  const archiveDialog = modal === 'archive' && (
    <Modal title="冒险存档" close={() => setModal(null)}>
      <Archives {...commonArchives} />
      <form className={styles.newArchive} onSubmit={(e) => { e.preventDefault(); void select(); }}>
        <label htmlFor="name">另开一局</label>
        <div><input id="name" value={customName} maxLength={64} onChange={(e) => setCustomName(e.target.value)}
          placeholder="存档名称（可选）" autoComplete="off" />
          <button className={styles.primary} disabled={busy || loading}>开始 <ArrowRight size={15} /></button></div>
      </form>
      {error && <p className={styles.error} role="alert">{error}</p>}
    </Modal>
  );

  if (!world || !session?.session_id) return (
    <div className={styles.landing}>
      <header className={styles.landingHead}><span className={styles.brand}><FlameKindling className={styles.brandIcon} size={23} />{place}</span>
        <button className={styles.textBtn} onClick={openArchives} disabled={loading || busy}><FolderOpen size={17} />冒险存档</button></header>
      <main className={styles.landingBody}>
        <div className={styles.hero}>
          {reader?.cover && <div className={styles.coverArt} style={{ backgroundImage: `url(${reader.cover})` }} aria-hidden="true" />}
          <div className={styles.coverCopy}>
            <p className={styles.coverGenre}><BookOpen size={16} />单人文字冒险</p>
            <h1>{reader?.cover_title || reader?.title}</h1>
            <p className={styles.premise}>{reader?.premise}</p>
            <button type="button" className={styles.coverButton} disabled={loading || busy} onClick={() => { void select(); }}>
              {loading ? '正在读取存档' : busy ? '正在翻开' : '进入' + place}<ArrowRight size={19} /></button>
          </div>
        </div>
        {error && <p className={styles.error} role="alert">{error}</p>}
        <section className={styles.bookshelf}><h2><BookMarked size={19} />续读存档</h2><Archives {...commonArchives} /></section>
      </main>
      {archiveDialog}
    </div>
  );

  return (
    <div className={styles.reader}>
      <header className={styles.masthead}>
        <h1><FlameKindling size={23} />{world.title}</h1>
        <div className={styles.nav}>
          <button className={styles.mobileNotes} onClick={() => setModal('notes')}><Compass size={17} />手记</button>
          <button onClick={openArchives} disabled={busy}><FolderOpen size={17} />存档</button>
        </div>
      </header>
      <div className={styles.readerLayout}>
        <main className={styles.story}>
          <div className={styles.scroll} ref={scroll} role="region" aria-label="冒险正文" tabIndex={0}
            onScroll={() => {
              if (!scroll.current) return;
              const node = scroll.current;
              follow.current = node.scrollHeight - node.clientHeight - node.scrollTop < 75;
              setNearBottom(follow.current);
            }}>
            <article className={styles.transcript}>
              <div className={styles.chapterHeading}><p><BookOpen size={15} />{session.player_name}的手记</p><h2>{reader?.chapter || world.title}</h2></div>
              {messages.map((line, index) => {
                if (world.ending?.afterword && index === messages.length - 1 && line.text === world.ending.text) return null;
                return <Passage key={index} line={line} />;
              })}
              {busy && <span role="status" className={styles.waiting}>等候回应<span>…</span></span>}
              {world.finished && world.ending && <section className={styles.ending}>
                <FlameKindling size={24} /><p>{reader?.finale} · 终局</p><h2>{world.ending.title}</h2>
                {world.ending.afterword ? <>
                  <p className={styles.passageText}>{world.ending.scene}</p>
                  <h3>{world.ending.afterword.label}</h3>
                  <p className={styles.passageText}>{world.ending.afterword.text}</p>
                </> : messages.at(-1)?.text !== world.ending.text && <p className={styles.passageText}>{world.ending.text}</p>}
              </section>}
            </article>
          </div>
          {!nearBottom && <button type="button" className={styles.latest} onClick={() => {
            if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
          }}><ArrowDown size={15} />回到最新一段</button>}
          <footer className={styles.composer}>
            {error && <p className={styles.error} role="alert">{error}
              {archiveChanged && <button type="button" className={styles.linkBtn} disabled={busy} onClick={() => {
                if (session.session_id) void startSession({ dialogue_id: session.session_id });
              }}>重读此局</button>}
            </p>}
            {world.finished ? (
              <div className={styles.completed}><span><Check size={16} />结局已存档</span>
                <button className={styles.primary} disabled={busy} onClick={() => { void select(); }}>{reader?.restart || '重新开始'} <ArrowRight size={16} /></button></div>
            ) : (
              <form onSubmit={submit}>
                <label htmlFor="action" className={styles.actionLabel}><Feather size={15} />你的行动</label>
                <div className={styles.composeLine}><textarea ref={input} id="action" rows={2} value={draft}
                  placeholder="写下你想说的话，或要做的事…" onChange={(e) => setDraft(e.target.value)}
                  readOnly={busy}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.nativeEvent.keyCode !== 229) {
                      e.preventDefault();
                      void submit();
                    }
                  }} />
                  <button className={styles.primary} type="submit" disabled={!draft.trim() || busy || archiveChanged}><Send size={15} />行动</button>
                </div>
              </form>
            )}
          </footer>
        </main>
        <aside className={styles.sidebar} aria-label="冒险手记"><div className={styles.sideTitle}><ScrollText size={16} />现场手记</div>
          <Notebook world={world} planVisit={planVisit} /></aside>
      </div>
      {modal === 'notes' && <Modal title="现场手记" close={() => setModal(null)}><Notebook world={world} planVisit={planVisit} /></Modal>}
      {archiveDialog}
    </div>
  );
}

export default App;
