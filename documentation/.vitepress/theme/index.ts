import DefaultTheme from 'vitepress/theme'
import type { Theme } from 'vitepress'
import { h } from 'vue'
import SiteFooter from './SiteFooter.vue'
import PageStrip from './PageStrip.vue'
import './custom.css'

// Extend the VitePress default theme with the duckdb-vectors house skin.
// Keeping the default theme (rather than forking it) means the brand lives
// entirely in custom.css and survives VitePress upgrades. Slot:
//   layout-bottom — two-part site footer (SiteFooter)
//   doc-before    — level, time and path strip (PageStrip), moved under the H1
export default {
  extends: DefaultTheme,
  Layout() {
    return h(DefaultTheme.Layout, null, {
      'doc-before': () => h(PageStrip),
      'layout-bottom': () => h(SiteFooter),
    })
  },
} satisfies Theme
