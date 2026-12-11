/* Klien API: tipe mengikuti docs/api/openapi.json, ditambah cache kecil yang bisa dibuat basi
   setelah tulisan, supaya semua layar yang memakai data yang sama ikut diperbarui. */
import { useEffect, useSyncExternalStore } from 'react'

export type Level = 'review' | 'ok' | 'insufficient'
export type InvitationStatus = 'offered' | 'done' | 'postponed' | 'budget' | 'hold' | 'off' | 'none'

export interface Skill {
  skill_id: number
  title: string
  node_code: string
  elemen: string
  basis: 'practiced' | 'prior_only' | 'unavailable'
  n_practice: number
  n_correct: number
  last_practiced_at: string | null
  mastery: number | null
  level: Level | null
  practice_items: number
}

export interface StudentSummary {
  student_id: string
  display_name: string
  n_review_skills: number
  guard: 'go' | 'hold'
  n_correct: number
  n_interactions: number
  last_interaction_at: string
  invitation_status: InvitationStatus
}

export interface Answer {
  correct: boolean
  problem_id: number
  skill_ids: number[]
  hint_count: number
  end_time: string
}

export interface Invitation {
  offer_id: number
  skill_id: number
  reason: 'review' | 'probe'
  offered_at: string
  status: 'offered' | 'done' | 'postponed'
  answered: number
  needed: number
}

export interface StudentDetail extends StudentSummary {
  review_below: number
  min_practice: number
  skills: Skill[]
  history: Answer[]
  invitation: Invitation | null
  engagement: number
  expired_share: number
}

export interface Decision {
  skill_id: number
  decision: 'review' | 'skip'
  reason: string | null
  decided_at: string
}

export interface Review {
  rule: { below: number; min_practice: number; escalate_share: number }
  items: { student_id: string; display_name: string; skill: Skill }[]
  decisions: Decision[]
  invitations: boolean
}

export interface ModelCard {
  name: string
  sha256: string
  created_at: string
  target: string
  n_skills: number
  n_items: number
  metrics: Record<string, Record<string, number>>
  limitations: string[]
}

export interface PracticeItem {
  problem_id: number
  body_html: string
  options: string[]
  repeated: boolean
  attribution: string
}

export interface PracticeResult {
  correct: boolean
  selected_option: number
  correct_option: number
  seconds: number
  rapid: boolean
}

export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(status: number, title: string, detail = '') {
    super(title)
    this.status = status
    this.detail = detail
  }
}

const TITLES: Record<number, string> = {
  0: 'Server tidak bisa dihubungi',
  403: 'Hanya bisa dibuka di komputer ini',
  404: 'Data ini tidak ada',
  409: 'Soal sudah berganti',
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiError(0, TITLES[0], 'Periksa apakah server masih berjalan, lalu muat ulang.')
  }
  const body = await response.json().catch(() => ({}))
  if (response.ok) return body as T
  const detail = typeof body.detail === 'string' ? body.detail : ''
  throw new ApiError(response.status, TITLES[response.status] ?? 'Terjadi gangguan di server', detail)
}

interface Snapshot<T> {
  data?: T
  error?: ApiError
  pending: boolean
}

interface Entry {
  snapshot: Snapshot<unknown>
  stale: boolean
  listeners: Set<() => void>
}

const cache = new Map<string, Entry>()

function entryFor(path: string): Entry {
  let entry = cache.get(path)
  if (!entry) {
    entry = { snapshot: { pending: false }, stale: false, listeners: new Set() }
    cache.set(path, entry)
  }
  return entry
}

function publish(entry: Entry, snapshot: Snapshot<unknown>) {
  entry.snapshot = snapshot
  entry.listeners.forEach((listener) => listener())
}

function load(path: string) {
  const entry = entryFor(path)
  if (entry.snapshot.pending) return
  entry.stale = false
  publish(entry, { ...entry.snapshot, pending: true })
  request(path).then(
    (data) => publish(entry, { data, pending: false }),
    (error: ApiError) => publish(entry, { ...entry.snapshot, error, pending: false }),
  )
}

/** Read a GET endpoint; data stays on screen while a newer copy loads. */
export function useResource<T>(path: string) {
  const entry = entryFor(path)
  const snapshot = useSyncExternalStore(
    (listener) => {
      entry.listeners.add(listener)
      return () => entry.listeners.delete(listener)
    },
    () => entry.snapshot,
  ) as Snapshot<T>
  useEffect(() => {
    const { data, error, pending } = entry.snapshot
    if (!pending && (entry.stale || (data === undefined && !error))) load(path)
  }, [entry, path, snapshot])
  return { ...snapshot, reload: () => load(path) }
}

/** Mark every cached path under ``prefix`` stale; the ones on screen refetch now. */
export function invalidate(prefix = '/v1/') {
  cache.forEach((entry, path) => {
    if (!path.startsWith(prefix)) return
    entry.stale = true
    if (entry.listeners.size) load(path)
  })
}

/** Send a write, then refresh everything that may have changed. */
export async function send<T>(path: string, method: 'POST' | 'PUT', body: unknown): Promise<T> {
  const result = await request<T>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  invalidate()
  return result
}

export interface ClassSummary {
  elemen: string[]
  days: { date: string; correct: number; wrong: number }[]
  students: {
    student_id: string
    display_name: string
    n_review: number
    n_ok: number
    elemen: Record<string, number | null>
  }[]
}
