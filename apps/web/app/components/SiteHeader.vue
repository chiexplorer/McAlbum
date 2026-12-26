<script setup lang="ts">
const route = useRoute()
const api = useManageApi()
const header = ref<HTMLElement | null>(null)
const mobileOpen = ref(false)
const openGroup = ref<string | null>(null)
const groups = computed(() => [
  { id: 'server', to: '/history', label: '服务器', links: [
    { label: '服务器规则', to: '/rules' },
    { label: '历史', to: '/history' },
    { label: '公共设施', to: '/facilities' },
    { label: '违规处理记录', to: '/violations' },
    { label: '玩家志', to: '/players' },
  ] },
  { id: 'scenery', to: '/album', label: '风貌', links: [
    { label: '相册', to: '/album' },
    { label: '作品集', to: '/stories' },
    { label: '原创作品', to: '/creations' },
  ] },
  { id: 'personal', to: '/manage', label: '个人', links: api.session.value ? [
    { label: '我的资料', to: '/manage/profile' },
    { label: '编目室', to: '/manage' },
  ] : [
    { label: '登录', to: '/manage/login' },
    { label: '申请账号', to: '/manage/login?mode=register' },
  ] },
])

function isActive(links: { to: string }[]): boolean {
  return links.some(link => route.path === link.to.split('?')[0]
    || route.path.startsWith(`${link.to.split('?')[0]}/`))
}

let closeTimer: ReturnType<typeof setTimeout> | undefined

/** 留出横移到子菜单的时间，切换栏目时取消旧的收起操作。 */
function cancelHoverClose(): void {
  clearTimeout(closeTimer)
}

function desktopHover(event: PointerEvent): boolean {
  return event.pointerType === 'mouse' && window.matchMedia('(width > 56rem) and (any-hover: hover)').matches
}

function enterGroup(event: PointerEvent, id: string): void {
  if (!desktopHover(event)) return
  cancelHoverClose()
  openGroup.value = id
}

function leaveGroup(event: PointerEvent, id: string): void {
  if (!desktopHover(event)) return
  cancelHoverClose()
  const panel = header.value?.querySelector(`#nav-panel-${id}`)
  closeTimer = setTimeout(() => {
    if (openGroup.value === id && !panel?.contains(document.activeElement)) openGroup.value = null
  }, 180)
}

function closeNavigation(): void {
  cancelHoverClose()
  openGroup.value = null
  mobileOpen.value = false
}

/** 关闭展开菜单并恢复键盘焦点，避免焦点落在隐藏链接中。 */
function escapeNavigation(): void {
  const trigger = openGroup.value ? `#nav-label-${openGroup.value}` : '#mobile-nav-toggle'
  header.value?.querySelector<HTMLElement>(trigger)?.focus()
  if (openGroup.value) openGroup.value = null
  else mobileOpen.value = false
}

function outsideClick(event: PointerEvent): void {
  if (!header.value?.contains(event.target as Node)) closeNavigation()
}

function focusLeft(event: FocusEvent): void {
  if (!header.value?.contains(event.relatedTarget as Node | null)) closeNavigation()
}

watch(() => route.fullPath, closeNavigation)
onMounted(() => {
  void api.restore()
  document.addEventListener('pointerdown', outsideClick)
})
onBeforeUnmount(() => {
  cancelHoverClose()
  document.removeEventListener('pointerdown', outsideClick)
})
</script>

<template>
  <header ref="header" class="site-header" @keydown.esc.prevent="escapeNavigation" @focusout="focusLeft">
    <div class="site-header__inner page-container">
      <NuxtLink class="site-mark" to="/" aria-label="数字影集 世界首页">
        <span class="site-mark__seal" aria-hidden="true">数</span>
        <span>数字影集</span>
      </NuxtLink>
      <button id="mobile-nav-toggle" class="mobile-nav-toggle" aria-controls="primary-navigation" :aria-expanded="mobileOpen" @click="mobileOpen = !mobileOpen; openGroup = null">导航</button>
      <nav id="primary-navigation" class="primary-navigation" :class="{ 'is-open': mobileOpen }" aria-label="主导航">
        <ul class="site-nav">
          <li><NuxtLink class="site-nav__label" to="/" @click="closeNavigation">世界首页</NuxtLink></li>
          <li v-for="group in groups" :key="group.id" class="site-nav__group" @pointerenter="enterGroup($event, group.id)" @pointerleave="leaveGroup($event, group.id)">
            <div class="site-nav__row" :class="{ 'is-current': isActive(group.links) || (group.id === 'scenery' && route.path.startsWith('/photos/')) }">
              <NuxtLink
                :id="`nav-label-${group.id}`" class="site-nav__label" :to="group.to"
                :aria-expanded="openGroup === group.id" :aria-controls="`nav-panel-${group.id}`"
                @keydown.down.prevent="openGroup = group.id" @click="closeNavigation"
              >{{ group.label }}</NuxtLink>
              <button
                :id="`nav-trigger-${group.id}`" class="site-nav__trigger"
                :aria-label="`${group.label}子菜单`" :aria-expanded="openGroup === group.id"
                :aria-controls="`nav-panel-${group.id}`"
                @click="openGroup = openGroup === group.id ? null : group.id"
              >{{ openGroup === group.id ? '收起' : '展开' }}</button>
            </div>
            <ul
              :id="`nav-panel-${group.id}`" class="site-nav__panel"
              :class="{ 'is-open': openGroup === group.id }" :inert="openGroup !== group.id"
              :aria-labelledby="`nav-label-${group.id}`"
            >
              <li v-for="link in group.links" :key="link.to"><NuxtLink :to="link.to" @click="closeNavigation">{{ link.label }}</NuxtLink></li>
              <li v-if="group.id === 'personal' && api.session.value"><button @click="closeNavigation(); api.logout()">退出登录</button></li>
            </ul>
          </li>
        </ul>
      </nav>
    </div>
  </header>
</template>
