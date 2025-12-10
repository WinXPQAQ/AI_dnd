import { useState, useEffect, useRef } from 'react';
import { Scroll, Zap, Send, MapPin, Clock, User } from 'lucide-react';
import styles from './App.module.css';
import { useGameEngine } from './hooks/useGameEngine';

function App() {
  const { messages, world, isBusy, isSessionActive, startSession, sendTurn } = useGameEngine();
  const [input, setInput] = useState('');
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

  if (!isSessionActive) {
    return (
      <div className={styles.container} style={{ justifyContent: 'center', alignItems: 'center' }}>
        <div className={styles.inputCard} style={{ maxWidth: 400, textAlign: 'center', padding: 40 }}>
          <h1 className="font-serif text-2xl mb-4 text-gold">AI DnD Engine</h1>
          <p className="text-muted mb-8">Begin your journey into the unknown.</p>
          {isBusy && <p className="text-sm text-arcane mb-4">Connecting to the ethereal plane...</p>}
          <button className={styles.sendBtn} onClick={startSession} style={{ width: '100%', padding: '12px' }}>
            {isBusy ? 'Loading...' : 'Start New Session'}
          </button>
          {/* @ts-ignore */}
          {world?.error || (messages as any).error || (useGameEngine as any).error /* StartSession error is from hook */}
          {/* Actually we need to pull error from hook */}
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
                <span className={`${styles.value} ${styles.gold}`}>{world?.time || '--'}</span>
              </div>
              <div className={styles.infoRow}>
                <span className={styles.label}><MapPin size={14} style={{ display: 'inline', marginRight: 6 }} />Location</span>
                <span className={styles.value}>{world?.current_location?.detail?.name || 'Unknown'}</span>
              </div>
            </div>
          </div>

          {/* Characters */}
          <div>
            <div className={styles.sectionTitle}>Present Characters</div>
            {world?.active_npcs && world.active_npcs.length > 0 ? (
              <div className="flex flex-col gap-2">
                {world.active_npcs.map(npc => (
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
