import { z } from 'zod'

const statusSchema = z.object({
  available: z.boolean(),
  stale: z.boolean().default(false),
  players_available: z.boolean(),
  checked_at: z.string().nullable(),
  minecraft_version: z.string().nullable(),
  fabric_version: z.string().nullable(),
  latency_ms: z.number().nonnegative().nullable(),
  mspt: z.number().nonnegative().nullable(),
  online_players: z.number().int().nonnegative().nullable(),
  players: z.array(z.string()),
  player_avatars: z.record(z.string(), z.string().url()).default({}),
  player_uploaded_avatars: z.record(z.string(), z.string().regex(/^\/media\/[^?#]+$/)).default({}),
})
export type ServerStatus = z.infer<typeof statusSchema>

/** 浏览器只访问本站公开投影，不接触监控令牌和上游地址。 */
export async function getServerStatus(apiBase: string): Promise<ServerStatus> {
  return statusSchema.parse(await $fetch(`${apiBase.replace(/\/$/, '')}/public/server-status`, {
    timeout: 12000,
    retry: 0,
  }))
}
