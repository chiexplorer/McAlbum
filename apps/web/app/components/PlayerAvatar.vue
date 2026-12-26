<script setup lang="ts">
const props = defineProps<{
  name: string
  uploadedUrl?: string
  onlineUrl?: string
}>()
const failedUrls = ref<string[]>([])
const urls = computed(() => [
  props.uploadedUrl,
  props.onlineUrl,
  /^[A-Za-z0-9_]{1,16}$/.test(props.name)
    ? `https://littleskin.cn/avatar/player/${encodeURIComponent(props.name)}?size=64` : undefined,
].filter((url): url is string => Boolean(url)))
const currentUrl = computed(() => urls.value.find(url => !failedUrls.value.includes(url)))

// 更新了头像地址或玩家身份后，重新尝试更高优先级的来源。
watch(() => [props.name, props.uploadedUrl, props.onlineUrl], () => { failedUrls.value = [] })

function failed(event: Event): void {
  const url = (event.target as HTMLImageElement).getAttribute('src')
  if (url) failedUrls.value.push(url)
}
</script>

<template>
  <span class="server-player-avatar" aria-hidden="true">
    <img v-if="currentUrl" :key="currentUrl" :src="currentUrl" width="64" height="64" alt="" loading="lazy" referrerpolicy="no-referrer" @error="failed">
    <template v-else>{{ name.slice(0, 1).toUpperCase() }}</template>
  </span>
</template>
