<script setup lang="ts">
type ContentKind = 'photos' | 'stories'
interface ContentItem {
  id: string
  title: string
  status: string
  author_user_id: string
  description?: string
  summary?: string
}

const api = useManageApi()
const kinds = computed(() => [
  { value: 'photos' as const, label: '照片', permission: 'photo.delete.any' },
  { value: 'stories' as const, label: '作品集', permission: 'story.delete.any' },
].filter(kind => api.can(kind.permission)))
const selectedKind = ref<ContentKind>('photos')
const records = reactive<Record<ContentKind, ContentItem[]>>({ photos: [], stories: [] })
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const message = ref('')

useHead({ title: '内容管理 · 数字影集' })
onMounted(async () => {
  if (!await api.restore()) return
  if (!kinds.value.length) return navigateTo('/manage')
  selectedKind.value = kinds.value[0]!.value
  await reload()
})

/** 按各模块的管理权限获取全站记录，失败时保留重试入口。 */
async function reload() {
  loading.value = true
  error.value = ''
  try {
    await Promise.all(kinds.value.map(async (kind) => {
      records[kind.value] = await api.request<ContentItem[]>(`/admin/${kind.value}`)
    }))
  }
  catch (caught) { error.value = api.errorMessage(caught) }
  finally { loading.value = false }
}

async function remove(item: ContentItem) {
  if (busy.value || !window.confirm(`确认删除“${item.title}”？原图和历史记录仍会保留。`)) return
  const kind = selectedKind.value
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const updated = await api.request<ContentItem>(`/manage/${kind}/${item.id}`, { method: 'DELETE' })
    const index = records[kind].findIndex(record => record.id === updated.id)
    records[kind][index] = updated
    message.value = `“${item.title}”已删除。`
  }
  catch (caught) { error.value = api.errorMessage(caught) }
  finally { busy.value = false }
}
</script>

<template>
  <ManageShell>
    <template v-if="kinds.length">
      <header class="manage-heading">
        <h1>内容管理</h1>
        <p>查看全站照片和作品集，处理需要删除的内容。个人上传与编目请进入“上传照片”或“作品集”。</p>
      </header>
      <ManageNotice v-if="error" kind="error">{{ error }}</ManageNotice>
      <ManageNotice v-if="message" kind="success">{{ message }}</ManageNotice>
      <div class="manage-form">
        <label>内容类型<select v-model="selectedKind" :disabled="busy"><option v-for="kind in kinds" :key="kind.value" :value="kind.value">{{ kind.label }}</option></select></label>
      </div>
      <LoadingState v-if="loading" label="正在读取全站内容" />
      <div v-else-if="error" class="manage-actions"><button type="button" :disabled="busy" @click="reload">重新读取</button></div>
      <section v-else class="manage-records" aria-label="全站内容记录">
        <p v-if="!records[selectedKind].length">暂无相关内容。</p>
        <article v-for="item in records[selectedKind]" :key="item.id">
          <div>
            <span class="manage-status" :data-status="item.status">{{ item.status }}</span>
            <h3>{{ item.title }}</h3>
            <p>{{ item.description ?? item.summary }}</p>
            <small>{{ item.author_user_id === api.session.value?.user.id ? '本人上传' : '其他玩家上传' }}</small>
          </div>
          <div class="manage-actions"><button v-if="item.status !== 'deleted'" type="button" :disabled="busy" @click="remove(item)">删除</button></div>
        </article>
      </section>
    </template>
  </ManageShell>
</template>
