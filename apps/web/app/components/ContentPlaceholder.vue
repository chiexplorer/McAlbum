<script setup lang="ts">
const props = defineProps<{ title: string; description: string }>()
usePageSeo({ title: `${props.title} · 数字影集`, description: props.description })
</script>

<template>
  <main id="main-content" class="listing-page page-container page-container--wide">
    <header class="page-intro"><h1>{{ title }}</h1><p>{{ description }}</p></header>
    <EmptyState title="暂无内容，敬请期待" description="内容整理完成后将在这里发布。" />
  </main>
</template>
