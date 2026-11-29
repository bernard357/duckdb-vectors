import { defineConfig } from 'vitepress'
import { withMermaid } from 'vitepress-plugin-mermaid'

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
      sidebar: [
        {
          text: 'Get started',
          items: [
            { text: 'Is it for me?', link: '/fit-workbook' },
            { text: 'Try it in 5 minutes', link: '/quickstart-tutorial' },
            { text: 'Core concepts', link: '/concepts-workbook' },
            { text: 'Your first agent', link: '/containerized-agent-guide' },
            { text: 'User guide', link: '/duckdb-vectors-guide' },
          ],
        },
        {
          text: 'Connect',
          items: [
            { text: 'Connect to your agent or editor', link: '/connect-guide' },
            { text: 'Docker Agent', link: '/docker-agent-guide' },
            { text: 'LangChain', link: '/langchain-guide' },
            { text: 'LangGraph', link: '/langgraph-guide' },
            { text: 'Hermes', link: '/hermes-guide' },
            { text: 'n8n', link: '/n8n-guide' },
            { text: 'Strands Agents', link: '/strands-agent-guide' },
            { text: 'Pydantic AI', link: '/pydantic-ai-guide' },
            { text: 'Kilo Code', link: '/setup-kilo-code-knowledge-base-procedure' },
            { text: 'Kiro', link: '/setup-kiro-knowledge-base-procedure' },
            { text: 'OpenCode', link: '/setup-opencode-knowledge-base-procedure' },
          ],
        },
        {
          text: 'Recipes',
          items: [
            { text: 'Answer questions over a Markdown folder', link: '/setup-rag-procedure' },
            { text: 'Chat with an LLM wiki', link: '/setup-llm-wiki-to-rag-procedure' },
            { text: 'Let an agent pick its skills', link: '/setup-skills-search-procedure' },
            { text: 'Index Word and PowerPoint files', link: '/transcode-to-markdown-procedure' },
          ],
        },
        {
          text: 'Deploy',
          items: [
            { text: 'AWS Lambda', link: '/aws-lambda-guide' },
            { text: 'AWS Bedrock AgentCore', link: '/aws-bedrock-agentcore-guide' },
            { text: 'Agent sandbox on Kubernetes', link: '/agent-sandbox-kubernetes-guide' },
          ],
        },
        {
          text: 'Build a knowledge base',
          items: [
            { text: 'Build a knowledge base', link: '/build-knowledge-base-procedure' },
            { text: 'Inspect a knowledge base', link: '/inspect-knowledge-base-procedure' },
          ],
        },
        {
          text: 'Improve retrieval <span class="VPBadge tip">Advanced</span>',
          items: [
            { text: 'Troubleshoot wrong passages', link: '/troubleshoot-retrieval-procedure' },
            { text: 'Project tags in embeddings', link: '/project-tags-in-embeddings-procedure' },
            { text: 'Evaluate retrieval', link: '/evaluate-retrieval-procedure' },
            { text: 'Generate contextual tags', link: '/generate-contextual-tags-procedure' },
          ],
        },
        {
          text: 'Reference',
          collapsed: true,
          items: [
            { text: 'CLI', link: '/cli-reference' },
            { text: 'Python API', link: '/python-api-reference' },
            { text: 'MCP', link: '/mcp-reference' },
            { text: 'Configuration', link: '/configuration-reference' },
            { text: 'Embedders', link: '/embedders-reference' },
            { text: 'Chunkers', link: '/chunkers-reference' },
            { text: 'Ranking SQL', link: '/ranking-sql-reference' },
            { text: 'Tags', link: '/tags-reference' },
            { text: 'Agents', link: '/agents-reference' },
          ],
        },
        {
          text: 'Under the hood',
          items: [
            { text: 'Architecture', link: '/duckdb-vectors-primitive' },
            { text: 'DuckDB inside', link: '/duckdb-workbook' },
            { text: 'Performance workbook', link: '/performance-workbook' },
          ],
        },
        {
          text: 'Research',
          collapsed: true,
          items: [
            { text: 'Tagged retrieval results', link: '/tagged-retrieval-results-workbook' },
            { text: 'Tagged retrieval background', link: '/tagged-retrieval-background-workbook' },
            { text: 'Reproduce the tagged benchmark', link: '/reproduce-tagged-retrieval-procedure' },
            { text: 'Free tags experiment', link: '/metainformation-evaluation-procedure' },
            { text: 'Free tags results', link: '/metainformation-results-workbook' },
          ],
        },
        {
          text: 'Community',
          collapsed: true,
          items: [
            { text: 'Developer workbook', link: '/developer-workbook' },
            { text: 'Communication kit', link: '/communication-kit' },
          ],
        },
      ],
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
