# Dracula documentation site

Static documentation site for Dracula, built with Astro and Starlight.

## Local development

Requires Bun 1.5+ (the site uses Bun for installing and for the Astro build;
no Node.js is needed).

```sh
cd site
bun install --frozen-lockfile
bun run dev        # http://localhost:4321
bun run build      # builds dist/, /llms.txt and /llms-full.txt
bun run preview
bun run check-links
```

## Content

Pages live in `src/content/docs/`:

- `index.mdx` - landing page.
- `getting-started.md` - install, first app, next steps.
- `guides/` - task-oriented guides.
- `reference/` - API reference and limits.
- `src/pages/raw/[...slug].md.ts` - raw Markdown endpoint for every documentation
  page (`/raw/<slug>.md`, frontmatter stripped, title + description header).
- `src/components/PageTitle.astro` - page-title override with the **Copy
  Markdown** button and raw-Markdown link shown on every docs page.
- `src/assets/logo.svg` and `public/favicon.svg` - minimalist eyes-and-fangs
  Dracula mark (transparent SVG); `public/favicon.ico` (32/64 px) and
  `public/apple-touch-icon.png` (180 px dark tile) serve legacy and home-screen
  icons. `astro.config.mjs` emits cache-busted icon links.
- `src/content/docs/index.mdx`, `src/styles/custom.css` - shared crimson/border
  theme and landing hero, feature grid and code panel; docs pages use the same
  type scale, sidebar/TOC labels, cards, tables and code framing.

`bun run build` also generates `dist/llms.txt` (agent index) and
`dist/llms-full.txt` (all docs concatenated as Markdown) via
`scripts/gen-llms.mjs`, and verifies the raw Markdown endpoints exist.
`bun run check-links` checks internal links in the built HTML.

## Deploying with Coolify on aether

The site is a static container, so Coolify handles the domain, reverse proxy
and TLS certificates; nothing certificate-related lives in this repository.

Create a Coolify application pointing at the Dracula repository with:

- Build pack: Dockerfile.
- Base directory: `/site` (the repository root is the build context; the
  Dockerfile lives at `site/Dockerfile`).
- Dockerfile path: `Dockerfile` when base directory is `/site`.
- Exposed port: `80`.
- Domain: your chosen docs hostname, with DNS pointing at aether.
- Environment: `SITE_URL` build variable (for example
  `https://dracula-docs.shizain.me`) so canonical/Open Graph URLs and
  `llms.txt` links use the public origin. Enable its build-time option.
- Health check: path `/` (the image also has a container health check).

Coolify builds the multi-stage image with `bun install --frozen-lockfile && bun run build` and serves
`dist/` from Nginx. Set the domain in Coolify and let it issue/renew TLS; no
certificates or proxy configuration are managed here.
