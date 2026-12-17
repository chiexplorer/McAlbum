<script setup lang="ts">
const route = useRoute()
const config = useRuntimeConfig()
const canonical = computed(() => `${String(config.public.siteUrl).replace(/\/$/, '')}${route.path}`)

useHead(() => ({
  titleTemplate: title => title ? `${title}` : '数字影集 · 数字档案馆',
  link: [{ rel: 'canonical', href: canonical.value }],
}))
</script>

<template>
  <div class="site-shell">
    <a class="skip-link" href="#main-content">跳到主要内容</a>
    <SiteHeader />
    <NuxtPage />
    <footer class="site-footer">
      <div class="page-container site-footer__inner">
        <p>数字影集 · 一座由玩家共同整理的数字档案馆</p>
        <p>时间按中国北京（UTC+08:00）记录</p>
        <p>
          <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer">蜀ICP备2026080910号</a>
        </p>
        <p>
          <a class="site-footer__filing" href="https://beian.mps.gov.cn/#/query/webSearch?code=41010502008293" rel="noopener noreferrer" target="_blank">
            <img src="/compliance/public-security.png" width="18" height="20" alt="" loading="lazy">
            <span>豫公网安备41010502008293号</span>
          </a>
        </p>
      </div>
    </footer>
  </div>
</template>
