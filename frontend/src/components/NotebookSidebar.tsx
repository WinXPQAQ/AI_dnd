import {
  ArrowRight,
  Backpack,
  CloudRain,
  Compass,
  Eye,
  Hand,
  MapPin,
  MessageSquare,
  Users,
} from 'lucide-react';
import type { WorldView } from '../types';
import styles from './NotebookSidebar.module.css';

interface NotebookSidebarProps {
  world: WorldView;
  busy: boolean;
  onPrefillAction: (text: string) => void;
  onExecuteAction: (text: string) => void;
}

export function NotebookSidebar({
  world,
  busy,
  onPrefillAction,
  onExecuteAction,
}: NotebookSidebarProps) {
  const interactive = !world.finished && !busy;

  return (
    <div className={styles.notebook}>
      <div className={styles.sceneHeading}>
        <p className={styles.tag}>
          <MapPin size={14} />
          {world.finished ? '收场时所在' : '此刻所在'}
        </p>
        <h2>{world.location.name}</h2>
        <p className={styles.sceneTime}>{world.time}</p>
        {world.weather && (
          <p className={styles.weather}>
            <CloudRain size={15} />
            <span>{world.weather}</span>
          </p>
        )}
      </div>

      {world.appointment && (
        <section className={styles.appointmentBox}>
          <h3>{world.appointment.label}</h3>
          <p>
            {world.appointment.when} · {world.appointment.where}
          </p>
          <button
            type="button"
            className={styles.linkBtn}
            disabled={!interactive}
            onClick={() => onPrefillAction(world.appointment!.action)}
          >
            把赴会写入行动
          </button>
        </section>
      )}

      {!!world.meetings?.length && (
        <section>
          <h3>约见</h3>
          <ul className={styles.clues}>
            {world.meetings.map((meeting) => (
              <li key={meeting.id}>
                {meeting.status} · {meeting.text}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <div className={styles.sectionHeader}>
          <h3>
            <Compass size={13} />
            相连的路
          </h3>
          {interactive && world.location.connections.length > 0 && (
            <span className={styles.hint}>点选填入 / 箭头直行</span>
          )}
        </div>
        {world.location.connections.length > 0 ? (
          <div className={styles.chipGroup}>
            {world.location.connections.map((place) => (
              <div key={place.id} className={styles.splitChip}>
                <button
                  type="button"
                  className={styles.chipMain}
                  disabled={!interactive}
                  title={`填入：前往${place.name}`}
                  onClick={() => onPrefillAction(`前往${place.name}`)}
                >
                  <span>{place.name}</span>
                </button>
                {!world.finished && (
                  <button
                    type="button"
                    className={styles.chipGo}
                    disabled={!interactive}
                    aria-label={`直接前往${place.name}`}
                    title={`直接前往${place.name}`}
                    onClick={() => onExecuteAction(`前往${place.name}`)}
                  >
                    <ArrowRight size={12} />
                  </button>
                )}
              </div>
            ))}
          </div>
        ) : (
          <p className={styles.quiet}>此处没有岔路。</p>
        )}
      </section>

      <section>
        <div className={styles.sectionHeader}>
          <h3>
            <Users size={13} />
            {world.finished ? '收场时在场' : '眼前的人'}
          </h3>
          {interactive && world.npcs.length > 0 && (
            <span className={styles.hint}>点击搭话</span>
          )}
        </div>
        {world.npcs.length > 0 ? (
          <div className={styles.chipGroup}>
            {world.npcs.map((npc) => (
              <button
                key={npc.id}
                type="button"
                className={styles.npcChip}
                disabled={!interactive}
                title={`向${npc.name}询问…`}
                onClick={() => onPrefillAction(`向${npc.name}询问：`)}
              >
                <MessageSquare size={12} />
                <span>{npc.name}</span>
              </button>
            ))}
          </div>
        ) : (
          <p className={styles.quiet}>此刻只有你自己。</p>
        )}
      </section>

      <section>
        <div className={styles.sectionHeader}>
          <h3>
            <Backpack size={13} />
            随身物品
          </h3>
        </div>
        {world.inventory.length > 0 ? (
          <ul className={styles.inventoryList}>
            {world.inventory.map((item) => (
              <li key={item.id} className={styles.inventoryItem}>
                <span className={styles.inventoryName}>{item.name}</span>
                {!world.finished && (
                  <span className={styles.itemActions}>
                    <button
                      type="button"
                      className={styles.microBtn}
                      disabled={!interactive}
                      title={`查看${item.name}`}
                      onClick={() => onPrefillAction(`仔细查看${item.name}`)}
                    >
                      <Eye size={11} />
                      查看
                    </button>
                    <button
                      type="button"
                      className={styles.microBtn}
                      disabled={!interactive}
                      title={`出示${item.name}`}
                      onClick={() => onPrefillAction(`出示${item.name}给眼前的人看`)}
                    >
                      <Hand size={11} />
                      出示
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className={styles.quiet}>空着手。</p>
        )}
      </section>

      {!!world.witnesses?.length && (
        <section>
          <h3>见证人</h3>
          <ul className={styles.clues}>
            {world.witnesses.map((entry) => (
              <li key={entry.id}>{entry.text}</li>
            ))}
          </ul>
        </section>
      )}

      {!!world.receipts?.length && (
        <section>
          <h3>经手记录</h3>
          <ul className={styles.clues}>
            {world.receipts.map((entry) => (
              <li key={entry.item}>{entry.text}</li>
            ))}
          </ul>
        </section>
      )}

      {!!world.agreements?.length && (
        <section>
          <h3>当面约定</h3>
          <ul className={styles.clues}>
            {world.agreements.map((deal) => (
              <li key={deal.id}>
                {deal.followup ? `${world.time} · ` : ''}
                {deal.status} · {deal.text}
                {deal.followup && <p className={styles.followup}>{deal.followup}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3>已知线索</h3>
        {world.clues.length ? (
          <ul className={styles.clues}>
            {world.clues.map((clue) => (
              <li key={clue.id}>{clue.text}</li>
            ))}
          </ul>
        ) : (
          <p className={styles.quiet}>还没有记下线索。</p>
        )}
      </section>
    </div>
  );
}
