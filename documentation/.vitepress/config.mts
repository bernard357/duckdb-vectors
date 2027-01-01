import { defineConfig } from 'vitepress'
import { withMermaid } from 'vitepress-plugin-mermaid'
import { writeMovedPages } from './moved'
import redirects from './redirects.json'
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
      'Give your agent your documents, your code and a memory: local RAG, air-gapped knowledge bases and agent memory, in one DuckDB file.',
    // Served from the project Pages URL bernard357.github.io/duckdb-vectors/.
    // If a custom domain is added later, this flips to '/'.
    base: '/duckdb-vectors/',
    lang: 'en-US',
    cleanUrls: true,
    // Include fragments (_include-*.md) are never pages.
    srcExclude: ['_*.md'],
    lastUpdated: true,
    // Published addresses of merged pages keep working.
    buildEnd: ({ outDir, site }) => writeMovedPages(outDir, site.base, redirects),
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
          icon: 'pypi',
          link: 'https://pypi.org/project/duckdb-vectors/',
          ariaLabel: 'PyPI project',
        },
        {
          icon: 'github',
          link: 'https://github.com/bernard357/duckdb-vectors',
          ariaLabel: 'GitHub repository',
        },
      ],
    },
  }),
)
