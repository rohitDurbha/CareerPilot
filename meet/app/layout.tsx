import '../styles/globals.css';
import '@livekit/components-styles';
import '@livekit/components-styles/prefabs';
import type { Metadata, Viewport } from 'next';
import { Toaster } from 'react-hot-toast';

const TITLE = 'CareerPilot';
const DESCRIPTION =
  'Search live openings with your resume, see how well you match each one and practice the interview.';

export const metadata: Metadata = {
  title: { default: TITLE, template: '%s' },
  description: DESCRIPTION,
  openGraph: { title: TITLE, description: DESCRIPTION, siteName: TITLE, type: 'website' },
  icons: { icon: { rel: 'icon', url: '/favicon.ico' } },
};

export const viewport: Viewport = {
  themeColor: '#070707',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body data-lk-theme="default">
        <Toaster />
        {children}
      </body>
    </html>
  );
}
