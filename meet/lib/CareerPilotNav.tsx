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
export function CareerPilotNav({ current }: { current?: CareerPilotSection }) {
  return (
    <nav className={styles.nav} aria-label="CareerPilot">
      <Link className={styles.brand} href="/jobs">
        CareerPilot
      </Link>
      {LINKS.map((link) => (
        <Link
          key={link.section}
          className={styles.navLink}
          href={link.href}
          // The room's page is rendered for each request, so fetching it ahead on
          // every page view would run a server function nobody asked for.
          prefetch={link.section === 'room' ? false : undefined}
          aria-current={current === link.section ? 'page' : undefined}
        >
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
