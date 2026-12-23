<script setup lang="ts">
import { useServerStatus } from '~/composables/useServerStatus'
import { getHomeContent, getPlayerIndexContent } from '~/repositories/json-content'

const { site, coverAsset } = getHomeContent()
const { players: profiles } = getPlayerIndexContent()
const { photos } = usePublicPhotos()
const { status } = useServerStatus()
const slides = computed(() => [...photos.value]
  .sort((a, b) => Number(b.photo.featured) - Number(a.photo.featured)
    || b.photo.capturedAt.localeCompare(a.photo.capturedAt))
  .slice(0, 5))
const slide = ref(0)
const paused = ref(false)
const reducedMotion = ref(false)
const hovering = ref(false)
const focused = ref(false)
const activeSlide = computed(() => slides.value[slide.value % (slides.value.length || 1)])
const autoPlaying = computed(() => !paused.value && !reducedMotion.value)
const minecraftVersion = computed(() => status.value?.minecraft_version
  ?? (site.minecraftVersion === '待确认' ? '版本待更新' : site.minecraftVersion))
const statusNote = computed(() => {
  if (status.value?.stale && status.value.checked_at) {
    const time = new Date(status.value.checked_at).toLocaleTimeString('zh-CN', {
      timeZone: 'Asia/Shanghai', hour12: false,
    })
    return `更新暂时失败 · 上次成功 ${time}（北京时间）`
  }
  return status.value?.available ? '每 30 秒更新 · Ping 为监控接口耗时' : '暂未获取到监测数据'
})
const features = [
  { title: '原版风格', text: '保持原版的探索、采集与建造节奏' },
  { title: '纯净生存', text: '无领地、商店等插件，纯净体验' },
  { title: '支持离线账号', text: '离线账号也可申请加入，但需通过审核与白名单' },
  { title: '稳定运行', text: '长期周目，技术型运维，保障联机质量' },
]
const failedAvatars = ref<Record<string, string>>({})
const playerCards = computed(() => (status.value?.players ?? []).map(name => ({
  name,
  avatar: status.value?.player_avatars[name],
  profile: profiles.find(profile => profile.name.toLowerCase() === name.toLowerCase()),
})))

/** 手动切换后暂停自动播放，避免打断浏览。 */
function moveSlide(offset: number): void {
  paused.value = true
  slide.value = (slide.value + offset + slides.value.length) % (slides.value.length || 1)
}

let interval: ReturnType<typeof setInterval> | undefined
let motion: MediaQueryList | undefined
function updateMotion(): void {
  reducedMotion.value = motion?.matches ?? false
}
onMounted(() => {
  motion = window.matchMedia('(prefers-reduced-motion: reduce)')
  updateMotion()
  motion.addEventListener('change', updateMotion)
  interval = setInterval(() => {
    if (autoPlaying.value && !hovering.value && !focused.value && !document.hidden && slides.value.length > 1) {
      slide.value = (slide.value + 1) % slides.value.length
    }
  }, 7000)
})
onBeforeUnmount(() => {
  clearInterval(interval)
  motion?.removeEventListener('change', updateMotion)
})
usePageSeo({
  title: `轻规则，长相处 · ${site.title}`,
  description: '原版生存风格，离线可进，白名单审核。自2025年4月运营至今，长期存档不换周目。',
})
</script>

<template>
  <main id="main-content" class="server-home">
    <section class="server-welcome" aria-labelledby="welcome-title">
      <AppMedia class="welcome-panorama" :asset="coverAsset" alt="" eager />
      <div class="welcome-layout page-container">
        <div class="server-welcome__intro">
          <p class="section-kicker">Minecraft {{ minecraftVersion }} · Fabric {{ status?.fabric_version || '' }} · 长期生存世界</p>
          <h1 id="welcome-title">轻规则，<br>长相处。</h1>
          <div class="server-welcome__description">
            <p>原版生存风格，离线可进，需通过审核，加白名单后即可游玩。</p>
            <p>自2025年4月运营至今，长期存档不换周目。</p>
          </div>
          <dl class="server-welcome__contact">
            <div><dt>服务器地址：</dt><dd>mc.vanilla-survival.cn</dd></div>
            <div><dt>审核 Q 群：</dt><dd>282637984</dd></div>
          </dl>
          <p class="server-welcome__rule">注意投影放置、打印以及其它破坏平衡的模组不被允许。</p>
          <div class="welcome-links">
            <a href="#recent-photos">浏览世界留影</a>
            <a href="#server-features">了解游玩规则</a>
          </div>
        </div>
        <div class="server-emblem" aria-label="服务器图标预留位置" role="img">
          <span class="emblem-lantern" aria-hidden="true"></span>
        </div>
        <div class="server-metrics" aria-label="服务器实时状态">
          <dl>
            <div><dt>Ping <span>监测延迟</span></dt><dd>{{ status?.latency_ms != null ? `${Math.round(status.latency_ms)} ms` : '—' }}</dd></div>
            <div><dt>在线玩家</dt><dd>{{ status?.online_players != null ? `${status.online_players} 人` : '—' }}</dd></div>
            <div><dt>MSPT <span>每刻耗时</span></dt><dd>{{ status?.mspt != null ? `${status.mspt.toFixed(1)} ms` : '—' }}</dd></div>
          </dl>
          <p>{{ statusNote }}</p>
        </div>
      </div>
    </section>

    <section id="recent-photos" class="server-gallery" aria-labelledby="gallery-title">
      <header class="page-container home-heading">
        <h2 id="gallery-title">世界留影</h2>
        <nav class="gallery-links" aria-label="影像档案"><NuxtLink to="/stories">历史专题</NuxtLink><NuxtLink to="/album">完整相册 ↗</NuxtLink></nav>
      </header>
      <div class="server-carousel page-container" role="region" aria-roledescription="轮播图" aria-label="服务器代表性截图"
        @mouseenter="hovering = true" @mouseleave="hovering = false"
        @focusin="focused = true" @focusout="focused = false">
        <div class="server-carousel__image" :aria-live="autoPlaying ? 'off' : 'polite'">
          <Transition name="server-slide" mode="out-in">
            <NuxtLink v-if="activeSlide" :key="activeSlide.photo.id" :to="`/photos/${activeSlide.photo.id}`" :aria-label="`查看照片：${activeSlide.photo.title}`">
              <AppMedia :asset="activeSlide.asset" :alt="activeSlide.asset.altText" sizes="(max-width: 840px) 100vw, 90vw" />
            </NuxtLink>
            <AppMedia v-else :asset="coverAsset" :alt="coverAsset.altText" />
          </Transition>
        </div>
        <div v-if="slides.length > 1" class="server-carousel__controls">
          <span class="server-carousel__count">{{ String(slide % slides.length + 1).padStart(2, '0') }} / {{ String(slides.length).padStart(2, '0') }}</span>
          <div class="server-carousel__dots" aria-label="选择截图">
            <button v-for="(entry, index) in slides" :key="entry.photo.id" :aria-label="`第 ${index + 1} 张截图`" :aria-pressed="slide % slides.length === index" @click="slide = index; paused = true">
              <AppMedia :asset="entry.asset" alt="" sizes="72px" />
            </button>
          </div>
          <button :disabled="reducedMotion" :aria-label="autoPlaying ? '暂停轮播' : '播放轮播'" @click="paused = !paused">{{ autoPlaying ? '暂停' : '播放' }}</button>
          <button aria-label="上一张截图" @click="moveSlide(-1)">←</button>
          <button aria-label="下一张截图" @click="moveSlide(1)">→</button>
        </div>
      </div>
    </section>

    <section id="server-features" class="server-features page-container" aria-label="服务器特色">
      <ul class="server-feature-grid">
        <li v-for="feature in features" :key="feature.title"><h3>{{ feature.title }}</h3><p>{{ feature.text }}</p></li>
      </ul>
    </section>

    <section class="server-players page-container" aria-labelledby="home-players-title">
      <header class="home-heading"><h2 id="home-players-title">在线玩家</h2><NuxtLink to="/players">翻阅万家志 ↗</NuxtLink></header>
      <ul v-if="playerCards.length" class="server-player-grid">
        <li v-for="player in playerCards" :key="player.name">
          <span class="server-player-avatar" aria-hidden="true">
            <img
              v-if="player.avatar && failedAvatars[player.name] !== player.avatar"
              :src="player.avatar"
              width="64"
              height="64"
              alt=""
              loading="lazy"
              referrerpolicy="no-referrer"
              @error="failedAvatars[player.name] = player.avatar"
            >
            <template v-else>{{ player.name.slice(0, 1).toUpperCase() }}</template>
          </span>
          <h3>{{ player.name }}</h3><p v-if="player.profile?.bio">{{ player.profile.bio }}</p>
          <NuxtLink v-if="player.profile" :to="`/players/${player.profile.id}`">查看玩家档案 ↗</NuxtLink>
        </li>
      </ul>
      <p v-else class="server-players__empty">{{ status?.players_available ? '当前暂无在线玩家。' : '暂未获取到在线玩家信息。' }}</p>
    </section>
  </main>
</template>
