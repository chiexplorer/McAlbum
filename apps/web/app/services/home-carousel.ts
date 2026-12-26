import type { ResolvedPhoto } from '~/repositories/content-repository'

/** 静态首屏按同样的精选、拍摄时间和稳定 ID 顺序选图。 */
export function automaticCarouselPhotos(photos: ResolvedPhoto[]): ResolvedPhoto[] {
  return [...photos].sort((a, b) => Number(b.photo.featured) - Number(a.photo.featured)
    || b.photo.capturedAt.localeCompare(a.photo.capturedAt)
    || b.photo.id.localeCompare(a.photo.id)).slice(0, 5)
}
