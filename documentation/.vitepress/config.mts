import { defineConfig } from 'vitepress'
import { withMermaid } from 'vitepress-plugin-mermaid'
import sidebar from './sidebar.json'

// https://vitepress.dev/reference/site-config
//
// A documentation site over the existing documentation/ pages — a curated
// sidebar, local search, and the duckdb-vectors house skin. No blog
// machinery: no state filter, no Atom feed, no post components.
export default withMermaid(
  defineConfig({
    title: 'duckdb-vectors',
    description:
      'A frugal, embeddable semantic-search building block for agentic systems.',
    // Served from the project Pages URL bernard357.github.io/duckdb-vectors/.
    // If a custom domain is added later, this flips to '/'.
    base: '/duckdb-vectors/',
    lang: 'en-US',
    cleanUrls: true,
    // Include fragments (_include-*.md) are never pages.
    srcExclude: ['_*.md'],
    lastUpdated: true,
    // Pre-bundle Mermaid's CommonJS dependencies so the Vite dev server
    // resolves their ESM interop; without this the dev page can render blank.
    // The production (Rollup) build already handles this.
    vite: {
      optimizeDeps: {
        include: ['mermaid', 'dayjs', 'fastdom', 'cytoscape'],
      },
    },
    themeConfig: {
      // https://vitepress.dev/reference/default-theme-config
      nav: [
        { text: 'PyPI', link: 'https://pypi.org/project/duckdb-vectors/' },
        {
          text: 'GitHub',
          link: 'https://github.com/bernard357/duckdb-vectors',
        },
      ],
      editLink: {
        pattern:
          'https://github.com/bernard357/duckdb-vectors/edit/main/documentation/:path',
        text: 'Edit this page on GitHub',
      },
      sidebar,
      outline: { level: [2, 3], label: 'On this page' },
      search: {
        provider: 'local',
      },
      socialLinks: [
        {
          icon: 'github',
          link: 'https://github.com/bernard357/duckdb-vectors',
        },
      ],
    },
  }),
)
