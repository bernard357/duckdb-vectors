<script setup>
import { computed } from 'vue'
import { useData } from 'vitepress'

const { page } = useData()
const repository = 'https://github.com/bernard357/duckdb-vectors'

// A new GitHub issue pre-filled with the path of the page being read.
const feedbackUrl = computed(() => {
  const path = `documentation/${page.value.relativePath}`
  const params = new URLSearchParams({
    title: `docs feedback: ${path}`,
    body: `Page: \`${path}\`\n\nWhat was missing or unclear?\n`,
    labels: 'documentation',
  })
  return `${repository}/issues/new?${params}`
})
</script>
<template>
  <footer class="site-footer">
    <span>
      Released under the
      <a :href="`${repository}/blob/main/LICENSE`">MIT licence</a>
    </span>
    <span>
      <a :href="feedbackUrl">Was this page helpful? Tell us</a>
      ·
      <a href="https://pypi.org/project/duckdb-vectors/">PyPI</a>
      ·
      <a :href="repository">GitHub</a>
    </span>
  </footer>
</template>
