<script setup lang="ts">
interface Profile {
  name: string
  bio: string
  status: string
  joined_at: string | null
  avatar_asset_id: string | null
  avatar_url?: string | null
}
interface AvatarMedia {
  id: string
  alt_text: string
  processing_status: string
  variants: Array<{ name: string, url: string }>
}

const api = useManageApi()
const missing = ref(false)
const loaded = ref(false)
const busy = ref(false)
const error = ref('')
const message = ref('')
const form = reactive({ name: '', bio: '', status: 'private', joined_at: '', avatar_asset_id: '' })
const media = ref<AvatarMedia[]>([])
const file = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)
const localPreviewUrl = ref('')
const savedAvatar = ref({ id: '', url: '' })
const availableMedia = computed(() => media.value.filter(item => item.processing_status === 'ready'))
const previewUrl = computed(() => localPreviewUrl.value
  || availableMedia.value.find(item => item.id === form.avatar_asset_id)?.variants.find(item => item.name !== 'placeholder')?.url
  || (savedAvatar.value.id === form.avatar_asset_id ? savedAvatar.value.url : ''))

useHead({ title: '玩家档案 · 数字影集' })
onMounted(async () => {
  if (!await api.restore()) return
  if (!api.can('profile.manage.own')) return navigateTo('/manage')
  await load()
})

// 预览保留在浏览器本地，切换图片或离开页面时释放文件引用。
watch(file, (selected) => {
  if (localPreviewUrl.value) URL.revokeObjectURL(localPreviewUrl.value)
  localPreviewUrl.value = selected ? URL.createObjectURL(selected) : ''
}, { flush: 'sync' })
onBeforeUnmount(() => {
  if (localPreviewUrl.value) URL.revokeObjectURL(localPreviewUrl.value)
})

function applyProfile(profile: Profile): void {
  Object.assign(form, {
    name: profile.name, bio: profile.bio, status: profile.status,
    joined_at: profile.joined_at || '', avatar_asset_id: profile.avatar_asset_id || '',
  })
  savedAvatar.value = { id: profile.avatar_asset_id || '', url: profile.avatar_url || '' }
}

async function load(): Promise<void> {
  error.value = ''
  const [profile, assets] = await Promise.allSettled([
    api.request<Profile>('/manage/profile'), api.request<AvatarMedia[]>('/manage/media'),
  ])
  if (profile.status === 'fulfilled') {
    applyProfile(profile.value)
    loaded.value = true
  }
  else {
    const reason = profile.reason as { statusCode?: number }
    if (reason.statusCode === 404) {
      missing.value = true
      form.name = api.session.value?.user.display_name || ''
      loaded.value = true
    }
    else error.value = api.errorMessage(profile.reason)
  }
  if (assets.status === 'fulfilled') media.value = assets.value
  else error.value = api.errorMessage(assets.reason)
}

function selectFile(event: Event): void {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null
}

function clearFile(): void {
  file.value = null
  if (fileInput.value) fileInput.value.value = ''
}

function removeAvatar(): void {
  clearFile()
  form.avatar_asset_id = ''
}

/** 头像先安全入库，再保存档案；后一步失败时保留媒体 ID 供重试。 */
async function save(): Promise<void> {
  if (busy.value || !loaded.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  let uploaded = false
  try {
    if (file.value) {
      const data = new FormData()
      data.append('file', file.value)
      const created = await api.request<AvatarMedia>('/manage/media/avatar', { method: 'POST', body: data })
      media.value = [created, ...media.value.filter(item => item.id !== created.id)]
      form.avatar_asset_id = created.id
      clearFile()
      uploaded = true
    }
    const profile = await api.request<Profile>('/manage/profile', {
      method: 'PUT', body: {
        ...form, joined_at: form.joined_at || null, avatar_asset_id: form.avatar_asset_id || null,
      },
    })
    applyProfile(profile)
    missing.value = false
    message.value = '玩家档案已保存。公开档案的头像会优先用于首页在线玩家展示。'
  }
  catch (caught) {
    error.value = uploaded
      ? `头像已安全入库，但档案保存失败：${api.errorMessage(caught)}。请重试保存。`
      : api.errorMessage(caught)
  }
  finally { busy.value = false }
}
</script>

<template>
  <ManageShell>
    <header class="manage-heading">
      <p class="section-kicker">玩家档案</p>
      <h1>{{ missing ? '建立你的档案' : '维护你的档案' }}</h1>
      <p>账号用于登录，玩家档案用于公开展示。即使账号以后停用，历史记录也不会被级联删除。</p>
    </header>
    <ManageNotice v-if="message" kind="success">{{ message }}</ManageNotice>
    <ManageNotice v-if="error" kind="error">{{ error }}</ManageNotice>
    <div v-if="!loaded" class="manage-actions"><button type="button" @click="load">重新读取档案</button></div>
    <form v-else class="manage-form" @submit.prevent="save">
      <label>公开名称<input v-model.trim="form.name" required :disabled="busy"></label>
      <label>加入日期<input v-model="form.joined_at" type="date" :disabled="busy"></label>
      <label>公开范围<select v-model="form.status" :disabled="busy"><option value="private">暂不公开</option><option value="resident">当前玩家</option><option value="historical">历史玩家</option></select></label>
      <fieldset class="manage-step profile-avatar-editor" :disabled="busy">
        <legend>玩家头像</legend>
        <div class="profile-avatar-preview">
          <img v-if="previewUrl" :src="previewUrl" alt="所选玩家头像预览" width="96" height="96">
          <span v-else aria-hidden="true">{{ form.name.slice(0, 1).toUpperCase() }}</span>
          <p>公开档案后，这张头像会优先显示在首页在线玩家栏。移除后将尝试在线皮肤、LittleSkin，最后显示昵称首字母。</p>
        </div>
        <label>上传头像图片<input ref="fileInput" type="file" accept="image/png,image/jpeg,image/webp" @change="selectFile"><small>建议上传方形头像，支持 PNG、JPEG、WebP。点击保存玩家档案后生效。</small></label>
        <label>使用已上传的图片<select v-model="form.avatar_asset_id" @change="clearFile"><option value="">不使用手动头像</option><option v-if="form.avatar_asset_id && !availableMedia.some(item => item.id === form.avatar_asset_id)" :value="form.avatar_asset_id">当前头像</option><option v-for="item in availableMedia" :key="item.id" :value="item.id">{{ item.alt_text }}</option></select></label>
        <div class="manage-actions"><button v-if="file || form.avatar_asset_id" type="button" @click="removeAvatar">移除手动头像</button></div>
      </fieldset>
      <label>个人简介<textarea v-model.trim="form.bio" rows="7" maxlength="4000" :disabled="busy" /></label>
      <button class="manage-primary" type="submit" :disabled="busy">{{ busy ? '正在保存……' : '保存玩家档案' }}</button>
    </form>
  </ManageShell>
</template>

<style scoped>
.profile-avatar-editor { display: grid; gap: 1rem; }
.profile-avatar-preview { display: flex; gap: 1rem; align-items: center; }
.profile-avatar-preview img, .profile-avatar-preview > span { flex: none; width: 6rem; height: 6rem; object-fit: cover; }
.profile-avatar-preview > span { display: grid; place-items: center; background: var(--moss); color: var(--paper-raised); font: 700 2rem var(--font-display); }
.profile-avatar-preview p { margin: 0; color: var(--ink-muted); font-size: .85rem; }
.profile-avatar-editor small { color: var(--ink-muted); font-weight: 400; }
</style>
