import publicMediaSources from '~/generated/media-assets.json'
import publicContentSources from '~/generated/content.json'
import builtInStorySource from '@mcalbum/content/built-in-stories/2026-mid-autumn-night.json'
import type {
  AlbumContent,
  ContentRepository,
  HomeContent,
  HomeCarouselContent,
  PhotoDetailContent,
  PlayerDetailContent,
  PlayerIndexContent,
  ResolvedPhoto,
  StoryDetailContent,
  StoryIndexContent,
} from './content-repository'
import {
  photoSchema,
  homeCarouselSchema,
  playerSchema,
  siteContentSchema,
  storySchema,
  publicMediaAssetSchema,
  builtInStoryPackageSchema,
} from '~/schemas/content'
import { automaticCarouselPhotos } from '~/services/home-carousel'

class JsonContentRepository implements ContentRepository {
  private readonly site = siteContentSchema.parse(publicContentSources.site)
  private readonly assets = publicMediaAssetSchema.array().parse(publicMediaSources)
  private readonly builtInStory = builtInStoryPackageSchema.parse(builtInStorySource)
  private readonly photos = publicContentSources.photos.map(source => photoSchema.parse(source))
  private readonly stories = [
    ...publicContentSources.stories
      .map(source => storySchema.parse(source))
      .filter(story => story.id !== this.builtInStory.story.id),
    this.builtInStory.story,
  ]
  private readonly players = publicContentSources.players.map(source => playerSchema.parse(source))
  private readonly assetsById = new Map(this.assets.map(asset => [asset.id, asset]))
  private readonly displayAssetsById = new Map([
    ...this.assets.map(asset => [asset.id, asset] as const),
    ...this.builtInStory.assets.map(asset => [asset.id, asset] as const),
  ])
  private readonly photosById = new Map(this.photos.map(photo => [photo.id, photo]))

  private resolvePhoto(photoId: string): ResolvedPhoto {
    const photo = this.photosById.get(photoId)
    if (!photo) throw new Error(`照片 ${photoId} 不存在`)
    const asset = this.assetsById.get(photo.assetId)
    if (!asset) throw new Error(`照片 ${photo.id} 引用的媒体 ${photo.assetId} 不存在`)
    return { photo, asset }
  }

  getHomeContent(): HomeContent {
    const recentPhotos = [...this.photos]
      .sort((left, right) => right.capturedAt.localeCompare(left.capturedAt))
      .slice(0, 6)
      .map(photo => this.resolvePhoto(photo.id))
    const featuredStory = this.builtInStory.story
    const coverAsset = this.displayAssetsById.get(featuredStory.coverAssetId)
    if (!coverAsset) {
      throw new Error(`内置作品集封面媒体 ${featuredStory.coverAssetId} 不存在`)
    }

    return { site: this.site, featuredStory, coverAsset, recentPhotos }
  }

  getHomeCarousel(): HomeCarouselContent {
    const settings = homeCarouselSchema.parse(publicContentSources.homeCarousel)
    const photos = this.getAlbumContent().photos
    const byId = new Map(photos.map(entry => [entry.photo.id, entry]))
    return {
      mode: settings.mode,
      items: settings.mode === 'auto' ? automaticCarouselPhotos(photos)
        : settings.photoIds.flatMap((id) => {
            const entry = byId.get(id)
            return entry ? [entry] : []
          }),
    }
  }

  getAlbumContent(): AlbumContent {
    const photos = [...this.photos]
      .sort((left, right) => left.capturedAt.localeCompare(right.capturedAt))
      .map(photo => this.resolvePhoto(photo.id))
    const tags = [...new Set(this.photos.flatMap(photo => photo.tags))].sort((a, b) => a.localeCompare(b, 'zh-CN'))
    return { photos, tags }
  }

  getPhotoContent(id: string): PhotoDetailContent | undefined {
    const photo = this.photosById.get(id)
    if (!photo) return undefined
    const resolved = this.resolvePhoto(id)
    const stories = this.stories.filter(story => photo.storyIds?.includes(story.id))
    const relatedPhotos = this.photos
      .filter(item => item.id !== id && item.tags.some(tag => photo.tags.includes(tag)))
      .slice(0, 3)
      .map(item => this.resolvePhoto(item.id))
    return { ...resolved, stories, relatedPhotos }
  }

  getStoryContent(id: string): StoryDetailContent | undefined {
    const story = this.stories.find(item => item.id === id)
    if (!story) return undefined
    return {
      story,
      assetsById: this.displayAssetsById,
    }
  }

  getStoryIndexContent(): StoryIndexContent {
    return {
      stories: [...this.stories]
        .map((story) => {
          const coverAsset = this.displayAssetsById.get(story.coverAssetId)
          if (!coverAsset) throw new Error(`专题封面媒体 ${story.coverAssetId} 不存在`)
          return { story, coverAsset }
        })
        .sort((left, right) => left.story.title.localeCompare(right.story.title, 'zh-CN')),
    }
  }


  getPlayerIndexContent(): PlayerIndexContent {
    return { players: this.players.filter(player => player.status !== 'private') }
  }

  getPlayerContent(id: string): PlayerDetailContent | undefined {
    const player = this.players.find(item => item.id === id && item.status !== 'private')
    if (!player) return undefined
    return {
      player,
      avatarAsset: player.avatarAssetId ? this.assetsById.get(player.avatarAssetId) : undefined,
      works: this.stories.filter(story => player.workIds?.includes(story.id)),
    }
  }
}

const repository = new JsonContentRepository()

export const getHomeContent = (): HomeContent => repository.getHomeContent()
export const getHomeCarousel = (): HomeCarouselContent => repository.getHomeCarousel()
export const getAlbumContent = (): AlbumContent => repository.getAlbumContent()
export const getPhotoContent = (id: string): PhotoDetailContent | undefined => repository.getPhotoContent(id)
export const getStoryContent = (id: string): StoryDetailContent | undefined => repository.getStoryContent(id)
export const getStoryIndexContent = (): StoryIndexContent => repository.getStoryIndexContent()
export const getBuiltInStoryContent = (id: string): StoryDetailContent | undefined => (
  id === builtInStorySource.id ? repository.getStoryContent(id) : undefined
)
export const getBuiltInStoryIndexContent = (): StoryIndexContent => {
  const content = repository.getStoryContent(builtInStorySource.id)
  if (!content) throw new Error(`内置作品集 ${builtInStorySource.id} 不存在`)
  const coverAsset = content.assetsById.get(content.story.coverAssetId)
  if (!coverAsset) throw new Error(`内置作品集封面媒体 ${content.story.coverAssetId} 不存在`)
  return { stories: [{ story: content.story, coverAsset }] }
}
export const getPlayerIndexContent = (): PlayerIndexContent => repository.getPlayerIndexContent()
export const getPlayerContent = (id: string): PlayerDetailContent | undefined => repository.getPlayerContent(id)
