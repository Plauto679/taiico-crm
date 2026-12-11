import Image from 'next/image';
import styles from './PlautoLoading.module.css';

export function PlautoLoading({ label = 'Cargando módulo…', compact = false }: { label?: string; compact?: boolean }) {
    return <div role="status" aria-live="polite" className={`${styles.loading} ${compact ? styles.compact : ''}`}>
        <div className={styles.sceneFrame} aria-hidden="true"><div className={styles.scene}>
            <div className={styles.cabinet}><span className={styles.drawer}><i /></span><span className={styles.openDrawer}><i /></span><span className={styles.drawer}><i /></span></div>
            <div className={styles.document}><span /><span /><span /></div>
            <Image src="/plauto/plauto.png" alt="" width={98} height={114} className={styles.plauto} priority />
            <div className={styles.page}><span /><span /><span /></div>
        </div>
        </div>
        <span className={styles.label}>{label}</span>
    </div>;
}
