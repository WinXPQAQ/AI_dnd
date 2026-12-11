import { useEffect, useId, useRef } from 'react';
import type { ReactNode } from 'react';
import { X } from 'lucide-react';
import styles from './Modal.module.css';

interface ModalProps {
  title: string;
  subtitle?: string;
  size?: 'medium' | 'wide';
  close: () => void;
  children: ReactNode;
}

export function Modal({ title, subtitle, size = 'medium', close, children }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (!dialog.open) dialog.showModal();
    return () => {
      if (dialog.open) dialog.close();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      className={`${styles.dialog} ${size === 'wide' ? styles.wide : ''}`}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
    >
      <div className={styles.dialogInside}>
        <div className={styles.dialogHeading}>
          <div>
            <h2 id={titleId}>{title}</h2>
            {subtitle && <p className={styles.dialogSubtitle}>{subtitle}</p>}
          </div>
          <button type="button" className={styles.iconBtn} aria-label="关闭" onClick={close}>
            <X size={20} />
          </button>
        </div>
        <div className={styles.dialogBody}>{children}</div>
      </div>
    </dialog>
  );
}
