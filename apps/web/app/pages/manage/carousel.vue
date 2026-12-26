<script setup lang="ts">
import type { ResolvedPhoto } from '~/repositories/content-repository'
import { ApiContentRepository } from '~/repositories/api-content'
import { automaticCarouselPhotos } from '~/services/home-carousel'

interface CarouselSettings {
  mode: 'auto' | 'manual'
  photo_ids: string[]
  selections: Array<{ photo_id: string, title: string, available: boolean }>
}

const api = useManageApi()
const config = useRuntimeConfig()
const repository = new ApiContentRepository(String(config.public.apiBase).replace(/\/$/, ''))
const photos = ref<ResolvedPhoto[]>([])
const mode = ref<'auto' | 'manual'>('auto')
const photoIds = ref<string[]>([])
const savedSelections = ref<CarouselSettings['selections']>([])
const savedState = ref('')
const search = ref('')
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const message = ref('')
const photosById = computed(() => new Map(photos.value.map(entry => [entry.photo.id, entry])))
const selectedIds = computed(() => new Set(photoIds.value))
const selected = computed(() => photoIds.value.map(id => ({
  id,
  entry: photosById.value.get(id),
  title: photosById.value.get(id)?.photo.title
    ?? savedSelections.value.find(item => item.photo_id === id)?.title ?? '照片已失效',
})))
const automatic = computed(() => automaticCarouselPhotos(photos.value))
const candidates = computed(() => {
  const query = search.value.trim().toLocaleLowerCase()
  return photos.value.filter(entry => entry.photo.title.toLocaleLowerCase().includes(query))
})
const payload = computed(() => ({ mode: mode.value, photo_ids: photoIds.value }))
const dirty = computed(() => JSON.stringify(payload.value) !== savedState.value)
const canSave = computed(() => !busy.value && dirty.value
  && (mode.value === 'auto' || (selected.value.length > 0 && selected.value.every(item => item.entry))))

useHead({ title: '首页轮播 · 数字影集' })
onMounted(async () => {
  if (!await api.restore()) return
  if (!api.can('home.carousel.manage')) return navigateTo('/manage')
  await load()
})

function applySettings(settings: CarouselSettings): void {
  mode.value = settings.mode
  photoIds.value = [...settings.photo_ids]
  savedSelections.value = settings.selections
  savedState.value = JSON.stringify(payload.value)
}

async function load(): Promise<void> {
  loading.value = true
  error.value = ''
  try {
    const [settings, entries] = await Promise.all([
      api.request<CarouselSettings>('/admin/home-carousel'), repository.getPhotos(),
    ])
    photos.value = entries
    applySettings(settings)
  }
  catch (caught) { error.value = api.errorMessage(caught) }
  finally { loading.value = false }
}

/** 使用按钮调整稳定照片 ID 的顺序，同时支持键盘与触屏。 */
function move(index: number, offset: number): void {
  const target = index + offset
  if (target < 0 || target >= photoIds.value.length) return
  const ids = [...photoIds.value]
  const [id] = ids.splice(index, 1)
  if (!id) return
  ids.splice(target, 0, id)
  photoIds.value = ids
}

function add(id: string): void {
  if (busy.value || selectedIds.value.has(id) || photoIds.value.length >= 5) return
  photoIds.value.push(id)
}

/** 图片文件实际加载失败时，同时更新候选和已选列表的可用提示。 */
function markUnavailable(id: string): void {
  photos.value = photos.value.filter(entry => entry.photo.id !== id)
}

async function save(): Promise<void> {
  if (!canSave.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    applySettings(await api.request<CarouselSettings>('/admin/home-carousel', {
      method: 'PUT', body: payload.value,
    }))
    message.value = '轮播设置已保存，刷新首页即可查看。'
  }
  catch (caught) { error.value = api.errorMessage(caught) }
  finally { busy.value = false }
}
</script>

<template>
  <ManageShell>
    <template v-if="api.can('home.carousel.manage')">
      <header class="manage-heading">
        <h1>首页轮播</h1>
        <p>从全站已发布照片中选择代表性画面，安排首页的播放顺序。</p>
      </header>
      <ManageNotice v-if="error" kind="error">{{ error }}</ManageNotice>
      <ManageNotice v-if="message" kind="success">{{ message }}</ManageNotice>
      <LoadingState v-if="loading" label="正在读取轮播设置" />
      <div v-else-if="!savedState" class="manage-actions"><button type="button" @click="load">重新读取</button></div>
      <form v-else class="manage-form manage-carousel-form" @submit.prevent="save">
        <label class="carousel-mode">选图方式<select v-model="mode" :disabled="busy"><option value="auto">自动选图</option><option value="manual">手动指定</option></select></label>
        <p class="manage-field-note">{{ mode === 'auto' ? '精选候选优先，同组按拍摄时间从新到旧，最多展示 5 张。' : '选择 1 到 5 张照片，按左侧列表顺序播放。失效图片会被跳过，全部失效时展示兜底封面。' }}</p>
        <div class="carousel-editor">
          <section class="carousel-selection" aria-labelledby="carousel-selected-title">
            <h2 id="carousel-selected-title">{{ mode === 'auto' ? '当前自动选图' : `已选照片 ${photoIds.length} / 5` }}</h2>
            <ol v-if="mode === 'auto'" class="carousel-selection__list">
              <li v-for="entry in automatic" :key="entry.photo.id"><AppMedia :asset="entry.asset" :alt="entry.asset.altText" sizes="120px" @error="markUnavailable(entry.photo.id)" /><span>{{ entry.photo.title }}</span></li>
            </ol>
            <ol v-else class="carousel-selection__list">
              <li v-for="(item, index) in selected" :key="item.id" :aria-label="item.title">
                <AppMedia v-if="item.entry" :asset="item.entry.asset" :alt="item.entry.asset.altText" sizes="120px" @error="markUnavailable(item.id)" />
                <div v-else class="carousel-selection__missing">图片不可用</div>
                <div><strong>{{ item.title }}</strong><small v-if="!item.entry" class="carousel-selection__warning">已下架或图片不可用，请移除后重新选择。</small></div>
                <div class="manage-actions">
                  <button type="button" :disabled="busy || index === 0" :aria-label="`上移 ${item.title}`" @click="move(index, -1)">上移</button>
                  <button type="button" :disabled="busy || index === selected.length - 1" :aria-label="`下移 ${item.title}`" @click="move(index, 1)">下移</button>
                  <button type="button" :disabled="busy" :aria-label="`移除 ${item.title}`" @click="photoIds.splice(index, 1)">移除</button>
                </div>
              </li>
            </ol>
            <p v-if="mode === 'manual' && !selected.length" class="manage-field-note">从已发布照片中添加画面。</p>
            <p v-if="mode === 'auto' && !automatic.length" class="manage-field-note">暂无可用照片，首页将展示兜底封面。</p>
          </section>
          <section v-if="mode === 'manual'" class="carousel-candidates" aria-labelledby="carousel-candidates-title">
            <h2 id="carousel-candidates-title">已发布照片</h2>
            <label>搜索照片标题<input v-model="search" type="search" placeholder="输入标题关键词"></label>
            <div class="carousel-candidates__grid">
              <button v-for="entry in candidates" :key="entry.photo.id" type="button" :aria-label="`添加 ${entry.photo.title}`" :disabled="busy || selectedIds.has(entry.photo.id) || photoIds.length >= 5" :class="{ 'is-selected': selectedIds.has(entry.photo.id) }" @click="add(entry.photo.id)">
                <AppMedia :asset="entry.asset" :alt="entry.asset.altText" sizes="(max-width: 640px) 40vw, 180px" @error="markUnavailable(entry.photo.id)" />
                <span>{{ entry.photo.title }}<small>{{ selectedIds.has(entry.photo.id) ? '已选' : '添加' }}</small></span>
              </button>
            </div>
            <p v-if="!candidates.length" class="manage-field-note">{{ search ? '没有匹配的已发布照片。' : '暂无可用的已发布照片。' }}</p>
          </section>
        </div>
        <div class="manage-actions"><button class="manage-primary" type="submit" :disabled="!canSave">{{ busy ? '正在保存……' : '保存轮播设置' }}</button><span v-if="dirty" class="manage-field-note">有尚未保存的调整</span></div>
      </form>
    </template>
  </ManageShell>
</template>

<style scoped>
.manage-carousel-form { max-width: none; }
.carousel-mode { max-width: 18rem; }
.manage-carousel-form > p { margin: 0; }
.carousel-editor { display: grid; grid-template-columns: minmax(16rem, .85fr) minmax(0, 1.15fr); gap: 2rem; align-items: start; }
.carousel-editor h2 { margin: 0 0 1rem; font: 700 1.25rem var(--font-display); }
.carousel-selection__list { display: grid; gap: 1rem; margin: 0; padding: 0; list-style: none; }
.carousel-selection__list li { display: grid; grid-template-columns: 6rem minmax(0, 1fr); gap: .6rem 1rem; align-items: center; padding-bottom: 1rem; border-bottom: 1px solid var(--line); }
.carousel-selection__list img, .carousel-selection__missing { width: 6rem; height: 4rem; object-fit: cover; }
.carousel-selection__list strong { display: block; overflow-wrap: anywhere; font-size: .9rem; }
.carousel-selection__list .manage-actions { grid-column: 1 / -1; }
.carousel-selection__list .manage-actions button { padding: .3rem .65rem; font-size: .8rem; }
.carousel-selection__missing { display: grid; place-items: center; background: color-mix(in srgb, var(--line) 35%, transparent); font-size: .75rem; }
.carousel-selection__warning { color: var(--gate-red); }
.carousel-candidates__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; margin-top: 1rem; }
.carousel-candidates__grid button { min-width: 0; padding: 0; overflow: hidden; border: 1px solid transparent; background: var(--paper-raised); color: var(--ink); text-align: left; cursor: pointer; }
.carousel-candidates__grid button.is-selected { border-color: var(--moss); }
.carousel-candidates__grid button:disabled { cursor: default; }
.carousel-candidates__grid button:disabled:not(.is-selected) { opacity: .55; }
.carousel-candidates__grid img { width: 100%; height: 7rem; object-fit: cover; }
.carousel-candidates__grid span { display: flex; justify-content: space-between; gap: .5rem; padding: .6rem; font-size: .8rem; overflow-wrap: anywhere; }
.carousel-candidates__grid small { flex: none; color: var(--moss); }
.manage-actions button:disabled { opacity: .5; cursor: default; }
@media (max-width: 68rem) { .carousel-editor { grid-template-columns: minmax(0, 1fr); } }
</style>
