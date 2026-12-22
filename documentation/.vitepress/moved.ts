import { existsSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

// The pages that were merged or renamed. redirects.json maps "old-page" to
// "new-page#anchor", and "old-page#old-anchor" to a more precise target. The
// build writes one small HTML file at each old address, so that a published
// link keeps working on a host that knows no redirects, with or without
// JavaScript.
export function writeMovedPages(
  outDir: string,
  base: string,
  redirects: Record<string, string>,
): void {
  for (const [page, target] of Object.entries(redirects)) {
    if (page.includes('#')) continue
    const file = join(outDir, `${page}.html`)
    if (existsSync(file)) {
      throw new Error(`redirects.json: ${page} is still a page`)
    }
    const anchors = Object.fromEntries(
      Object.entries(redirects)
        .filter(([old]) => old.startsWith(`${page}#`))
        .map(([old, moved]) => [old.slice(page.length + 1), moved]),
    )
    const url = `${base}${target}`
    writeFileSync(
      file,
      `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>This page moved</title>
<meta name="robots" content="noindex">
<link rel="canonical" href="${url}">
<script>
const anchors = ${JSON.stringify(anchors)}
const anchor = decodeURIComponent(location.hash.slice(1))
location.replace(${JSON.stringify(base)} + (anchors[anchor] || ${JSON.stringify(target)}))
</script>
<noscript><meta http-equiv="refresh" content="0; url=${url}"></noscript>
</head>
<body><p>This page moved. Go to <a href="${url}">its new address</a>.</p></body>
</html>
`,
    )
  }
}
