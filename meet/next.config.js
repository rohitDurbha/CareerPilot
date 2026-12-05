// CAREERPILOT_STATIC_EXPORT=1 builds the static GitHub Pages copy of the search
// page and dashboard (see scripts/build-static-demo.mjs). It exports plain files
// under CAREERPILOT_BASE_PATH, since GitHub Pages serves the repository's site
// at /CareerPilot, and skips the headers that a file host cannot send.
const staticExport = process.env.CAREERPILOT_STATIC_EXPORT === '1';
const basePath = staticExport ? (process.env.CAREERPILOT_BASE_PATH || '').replace(/\/+$/, '') : '';

/** @type {import('next').NextConfig} */
const nextConfig = {
  ...(staticExport
    ? {
        output: 'export',
        basePath,
        trailingSlash: true,
        env: { NEXT_PUBLIC_CAREERPILOT_BASE_PATH: basePath },
      }
    : {}),
  reactStrictMode: false,
  productionBrowserSourceMaps: true,
  images: {
    formats: ['image/webp'],
    unoptimized: staticExport,
  },
  webpack: (config, { buildId, dev, isServer, defaultLoaders, nextRuntime, webpack }) => {
    // Important: return the modified config
    config.module.rules.push({
      test: /\.mjs$/,
      enforce: 'pre',
      use: ['source-map-loader'],
    });

    return config;
  },
  headers: async () => {
    return [
      {
        source: '/(.*)',
        headers: [
          {
            key: 'Cross-Origin-Opener-Policy',
            value: 'same-origin',
          },
          {
            key: 'Cross-Origin-Embedder-Policy',
            value: 'credentialless',
          },
        ],
      },
    ];
  },
};

// A file host cannot send headers, and Next.js warns when an export defines them.
if (staticExport) delete nextConfig.headers;

module.exports = nextConfig;
