<script setup lang="ts">
// A one-line strip under the H1 of a page: level, time and path, read from
// the front matter. The default theme has no slot under the H1, so the strip
// is rendered in the doc-before slot, then moved after the first H1.
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useData, useRoute } from 'vitepress'

const { frontmatter } = useData()
const route = useRoute()
const strip = ref<HTMLElement | null>(null)

const items = computed(() => {
  const fm = frontmatter.value
  return [
    ['Level', fm.level],
    ['Time', fm.time],
    ['Path', fm.path],
  ].filter(([, value]) => value)
})

function place() {
  const heading = document.querySelector('.vp-doc h1')
  if (strip.value && heading && heading.nextElementSibling !== strip.value) {
    heading.insertAdjacentElement('afterend', strip.value)
  }
}

onMounted(() => nextTick(place))
watch(() => route.path, () => nextTick(place))
</script>

<template>
  <p v-if="items.length" ref="strip" class="page-strip">
    <template v-for="([label, value], index) in items" :key="label">
      <span v-if="index > 0" aria-hidden="true"> · </span>
      <span class="page-strip-item"><strong>{{ label }}:</strong> {{ value }}</span>
    </template>
  </p>
</template>

<style scoped>
.page-strip {
  margin: 0 0 24px;
  color: var(--vp-c-text-2);
  font-size: 14px;
}
</style>
