import { useState, useEffect, useRef } from 'react';
import { Scroll, Zap, Send, MapPin, Clock, User } from 'lucide-react';
import styles from './App.module.css';
import { useGameEngine } from './hooks/useGameEngine';
import type { NPCProfileView } from './types';

function App() {
  const {
    messages,
    world,
    isBusy,
    isSessionActive,
    startSession,
    sendTurn,
    archives,
    archivesLoading,
    error,
  } = useGameEngine();
  const [input, setInput] = useState('');
  const [selectedArchive, setSelectedArchive] = useState<string | null>(null);
  const [newSessionName, setNewSessionName] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  const handleSend = () => {
    if (!input.trim() || isBusy) return;
    sendTurn(input);
    setInput('');
  };

  const handleStartExisting = () => {
    if (!selectedArchive || isBusy) return;
    startSession({ archiveId: selectedArchive });
  };

  const handleCreateNew = () => {
    const trimmed = newSessionName.trim();
    if (!trimmed || isBusy) return;
    startSession({ sessionName: trimmed });
  };

  const currentScene = world?.current_scene;
  const locationNpcEntries = currentScene?.location_npcs ?? [];
  const locationNpcMap = new Map<string, NPCProfileView>(
    locationNpcEntries.map((npc) => [npc.npc_id, npc])
  );
  const activeNpcDetails = (currentScene?.active_npcs ?? [])
    .map((id) => locationNpcMap.get(id))
    .filter((npc): npc is NPCProfileView => Boolean(npc));

  if (!isSessionActive) {
    return (
      <div className={`${styles.container} ${styles.landing}`}>
        <div className={styles.landingCard}>
          <h1 className={styles.landingTitle}>AI DnD Engine</h1>
          <p className={styles.landingSubtitle}>Load an existing chronicle or forge a fresh one.</p>

          <div className={styles.selectionGrid}>
            <div className={styles.selectionColumn}>
              <div className={styles.sectionTitle}>Existing Archives</div>
              <p className={styles.sectionHint}>Choose one of the saved runs below.</p>
              <div className={styles.archiveList}>
                {archivesLoading ? (
                  <div className={styles.mutedText}>Loading archives...</div>
                ) : archives.length ? (
                  archives.map((archive) => (
                    <button
                      key={archive.id}
                      className={`${styles.archiveItem} ${selectedArchive === archive.id ? styles.archiveItemActive : ''}`}
                      onClick={() => setSelectedArchive(archive.id)}
                    >
                      <span className={styles.archiveName}>{archive.name}</span>
                      <span className={styles.archiveTimestamp}>{archive.created_at_display}</span>
                    </button>
                  ))
                ) : (
                  <div className={styles.mutedText}>暂无历史档案</div>
                )}
              </div>
              <button
                className={styles.sendBtn}
                onClick={handleStartExisting}
                disabled={!selectedArchive || isBusy}
              >
                {isBusy ? 'Loading...' : 'Load Selected Archive'}
              </button>
            </div>

            <div className={styles.selectionColumn}>
              <div className={styles.sectionTitle}>Create New</div>
              <p className={styles.sectionHint}>命名新的冒险档案，方便日后查阅。</p>
              <input
                className={styles.textInput}
                type="text"
                value={newSessionName}
                placeholder="e.g. Twilight Vigil"
                onChange={(e) => setNewSessionName(e.target.value)}
                disabled={isBusy}
              />
              <button
                className={styles.sendBtn}
                onClick={handleCreateNew}
                disabled={!newSessionName.trim() || isBusy}
              >
                {isBusy ? 'Creating...' : 'Create & Begin'}
              </button>
            </div>
          </div>

          {error && <div className={styles.errorMessage}>{error}</div>}
        </div>
      </div>
    );
  }

  return (
    <div className={styles.container}>
      {/* Sidebar */}
      <aside className={styles.sidebar}>
        <div className={styles.sidebarHeader}>
          <Zap size={20} color="var(--accent-gold)" />
          <h1 className="font-serif font-bold text-lg">AI DnD Engine</h1>
        </div>

        <div className={styles.scroller}>
          {/* World State */}
          <div>
            <div className={styles.sectionTitle}>World State</div>
            <div className={styles.infoCard}>
              <div className={styles.infoRow}>
                <span className={styles.label}><Clock size={14} style={{ display: 'inline', marginRight: 6 }} />Time</span>
                <span className={`${styles.value} ${styles.gold}`}>{currentScene?.time || '--'}</span>
              </div>
              <div className={styles.infoRow}>
                <span className={styles.label}><MapPin size={14} style={{ display: 'inline', marginRight: 6 }} />Location</span>
                <span className={styles.value}>{currentScene?.location?.name || 'Unknown'}</span>
              </div>
            </div>
          </div>

          {/* Characters */}
          <div>
            <div className={styles.sectionTitle}>Present Characters</div>
            {activeNpcDetails.length > 0 ? (
              <div className="flex flex-col gap-2">
                {activeNpcDetails.map(npc => (
                  <div key={npc.npc_id} className={styles.infoCard} style={{ padding: 10, flexDirection: 'row', alignItems: 'center' }}>
                    <User size={16} className="text-muted" />
                    <span className="text-sm font-medium">{npc.name}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className={styles.infoCard} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                No one else is here.
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* Main Chat */}
      <main className={styles.main}>
        <div className={styles.chatStream} ref={scrollRef}>
          {messages.map((msg, idx) => (
            <div key={idx} className={`${styles.messageWrapper} ${styles[msg.kind]}`}>
              <div className={styles.messageHeader}>
                {msg.kind === 'dm' && <Scroll size={14} />}
                <span>{msg.speaker || (msg.kind === 'dm' ? 'The Narrator' : 'You')}</span>
              </div>
              <div className={styles.messageBody}>
                {msg.text}
              </div>
            </div>
          ))}
          {isBusy && (
            <div className={styles.thinking}>
              <div className={styles.thinkingDots}>
                <span></span>
                <span></span>
                <span></span>
              </div>
            </div>
          )}
        </div>

        {/* Input */}
        <div className={styles.inputArea}>
          <div className={`${styles.inputCard} ${isBusy ? 'opacity-50' : ''}`}>
            <textarea
              placeholder="What do you do?"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={isBusy}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
            />
            <div className={styles.controls}>
              <button className={styles.sendBtn} onClick={handleSend} disabled={isBusy}>
                <Send size={16} style={{ marginRight: 6 }} /> Action
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}

export default App;
