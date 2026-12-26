import { ApiContentRepository } from '~/repositories/api-content'
import { getHomeCarousel } from '~/repositories/json-content'

/** 首屏保留构建快照，浏览器刷新时同步管理员保存的轮播配置。 */
export function useHomeCarousel() {
  const config = useRuntimeConfig()
  const content = ref(getHomeCarousel())
  const repository = new ApiContentRepository(String(config.public.apiBase).replace(/\/$/, ''))

  onMounted(async () => {
    try {
      content.value = await repository.getHomeCarousel()
    }
    catch {
      // 接口不可用时保留同一次构建的模式与照片顺序。
    }
  })
  return { slides: computed(() => content.value.items) }
}
