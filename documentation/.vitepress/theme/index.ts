import DefaultTheme from 'vitepress/theme'
import { inBrowser, withBase } from 'vitepress'
import type { Theme } from 'vitepress'
import { h } from 'vue'
import SiteFooter from './SiteFooter.vue'
import PageStrip from './PageStrip.vue'
import './custom.css'
import redirects from '../redirects.json'

// Extend the VitePress default theme with the duckdb-vectors house skin.
// Keeping the default theme (rather than forking it) means the brand lives
// entirely in custom.css and survives VitePress upgrades. Slot:
//   layout-bottom — two-part site footer (SiteFooter)
//   doc-before    — level, time and path strip (PageStrip), moved under the H1
// Old anchors: redirects.json maps "page#old-anchor" to "page#new-anchor".
// When a page opens on an anchor that it does not define, the location is
// replaced by the mapped target, so that old links land on the new section.
const moved: Record<string, string> = redirects

function followMovedAnchor(): void {
  const hash = decodeURIComponent(window.location.hash.slice(1))
  if (!hash || document.getElementById(hash)) return
  const path = window.location.pathname
  const page = path.slice(withBase('/').length).replace(/(\.html)?\/?$/, '')
  const target = moved[`${page}#${hash}`]
  if (target) window.location.replace(withBase(`/${target}`))
}

export default {
  extends: DefaultTheme,
  enhanceApp({ router }) {
    if (!inBrowser) return
    // Wait for the page to render, then look for the anchor.
    router.onAfterRouteChange = () => {
      setTimeout(followMovedAnchor, 100)
    }
  },
  Layout() {
    return h(DefaultTheme.Layout, null, {
      'doc-before': () => h(PageStrip),
      'layout-bottom': () => h(SiteFooter),
    })
  },
} satisfies Theme
