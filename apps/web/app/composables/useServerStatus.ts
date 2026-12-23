import { getServerStatus, type ServerStatus } from '~/repositories/server-status'

/** 静态首屏显示未知状态；挂载后轮询，卸载后停止。 */
export function useServerStatus() {
  const config = useRuntimeConfig()
  const status = ref<ServerStatus | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined
  let disposed = false

  async function refresh(): Promise<void> {
    try {
      const next = await getServerStatus(String(config.public.apiBase))
      if (!disposed) status.value = next
    }
    catch {
      if (!disposed) status.value = null
    }
    finally {
      if (!disposed) timer = setTimeout(refresh, 30000)
    }
  }
  onMounted(refresh)
  onBeforeUnmount(() => {
    disposed = true
    clearTimeout(timer)
  })
  return { status }
}
