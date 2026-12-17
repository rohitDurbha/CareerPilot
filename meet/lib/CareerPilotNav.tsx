import Link from 'next/link';
import styles from '@/styles/CareerPilot.module.css';

export type CareerPilotSection = 'jobs' | 'dashboard' | 'practice' | 'room';

const LINKS: { section: CareerPilotSection; href: string; label: string }[] = [
  { section: 'jobs', href: '/jobs', label: 'Search jobs' },
  { section: 'dashboard', href: '/dashboard', label: 'Dashboard' },
  { section: 'practice', href: '/practice', label: 'Practice' },
  { section: 'room', href: '/', label: 'Interview room' },
];

/** The header shared by the search page, the dashboard and the interview room. */
export function CareerPilotNav({
  current,
  inset = false,
}: {
  current?: CareerPilotSection;
  /** Add the side gutter on pages that do not have one, like the room home. */
  inset?: boolean;
}) {
  return (
    <nav
      className={inset ? `${styles.nav} ${styles.roomNav}` : styles.nav}
      aria-label="CareerPilot"
    >
      <Link className={styles.brand} href="/jobs">
        CareerPilot
      </Link>
      {LINKS.map((link) => (
        <Link
          key={link.section}
          className={styles.navLink}
          href={link.href}
          aria-current={current === link.section ? 'page' : undefined}
        >
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
