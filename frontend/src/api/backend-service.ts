import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- cross-module APIs ----
export function fetchTrenchGrid(siteCode = '') {
  return fetchJson<{ ok: boolean; grid: any[]; count: number }>(
    `/api/trench-grid?site_code=${encodeURIComponent(siteCode)}`,
  )
}

export function fetchStratumProfile(trenchCode = '') {
  return fetchJson<{ ok: boolean; profile: any[]; count: number }>(
    `/api/stratum-profile?trench_code=${encodeURIComponent(trenchCode)}`,
  )
}

export function fetchRestorationProgress() {
  return fetchJson<{ ok: boolean; total: number; completed: number; in_progress: number; pending: number; redo: number; completion_rate: number; env_issues: number; items: any[] }>(
    '/api/restoration-progress',
  )
}

// ---- 年代比对 / 地层年代解释单 ----

export type CompareBundle = any

async function sendJson<T>(path: string, init?: RequestInit): Promise<{ status: number; data: T }> {
  const response = await request(path, init)
  const data = (await response.json().catch(() => ({}))) as T
  return { status: response.status, data }
}

export function fetchCompareStrata() {
  return fetchJson<{ ok: boolean; strata: any[] }>('/api/dating-comparison/strata')
}

export function fetchCompareOverview(stratum = 'STRA-0061') {
  return fetchJson<CompareBundle>(
    `/api/dating-comparison/overview?stratum=${encodeURIComponent(stratum)}`,
  )
}

export function fetchCompare(stratum = 'STRA-0061') {
  return fetchJson<any>(`/api/dating-comparison/compare?stratum=${encodeURIComponent(stratum)}`)
}

export function supplementInterval(body: Record<string, unknown>) {
  return sendJson<{ ok: boolean; message?: string; comparison?: any; duplicated?: boolean }>(
    '/api/dating-comparison/supplement',
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function publishSheet(stratum_code: string, note?: string) {
  return sendJson<{ ok: boolean; message?: string; sheet?: any; citation?: any; idempotent?: boolean }>(
    '/api/dating-comparison/publish',
    { method: 'POST', body: JSON.stringify({ stratum_code, note }) },
  )
}

export function issueRetest(sheetId: number) {
  return sendJson<{ ok: boolean; message?: string; order?: any; sheet?: any }>(
    `/api/dating-comparison/sheets/${sheetId}/retest`,
    { method: 'POST', body: JSON.stringify({ actor: '地层剖面办触发' }) },
  )
}

export function acceptRetest(orderId: number) {
  return sendJson<{ ok: boolean; message?: string; order?: any }>(
    `/api/dating-comparison/retest-orders/${orderId}/accept`,
    { method: 'POST', body: JSON.stringify({ actor: '测年组' }) },
  )
}

export function concludeRetest(orderId: number, body: Record<string, unknown>) {
  return sendJson<{ ok: boolean; message?: string; order?: any; experiment?: any; sheet?: any }>(
    `/api/dating-comparison/retest-orders/${orderId}/conclude`,
    { method: 'POST', body: JSON.stringify(body) },
  )
}

export function lookupCitation(citationCode: string) {
  return sendJson<{ ok: boolean; citation?: any; message?: string }>(
    `/api/dating-comparison/citations/${encodeURIComponent(citationCode)}`,
  )
}

export function fetchReaderBundle(stratum: string) {
  return fetchJson<any>(
    `/api/dating-comparison/reader/${encodeURIComponent(stratum)}`,
  )
}

export function fetchInterpretationMap(stratum: string) {
  return sendJson<any>(
    `/api/dating-comparison/interpretation-map/${encodeURIComponent(stratum)}`,
  )
}
