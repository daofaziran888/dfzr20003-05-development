/** 巡展批量调拨与逐件交接接口封装，对应后端 /api/loan。 */
import { request } from './client'

export interface Artifact {
  id: number
  实物编号: string
  实物名称: string
  作品ID: number
  登记编号: string
  当前持有方: string
  备注: string
}

export interface LoanExhibition {
  id: number
  展览主题: string
  展出地点: string
  展期开始: string
  展期结束: string
  巡展馆: string
}

export type NoteStatus = '待交付' | '在途' | '已签收' | '已退回'

export interface HandoverNote {
  id: number
  交接凭据编号: string
  调拨单ID: number
  展览ID: number
  巡展馆: string
  巡展安排: string
  实物ID: number
  实物编号: string
  实物名称: string
  作品ID: number
  登记编号: string
  状态: NoteStatus
  来源凭据编号: string
}

export interface LoanBatch {
  id: number
  调拨单编号: string
  展览ID: number
  展览主题: string
  巡展馆: string
  展期起止: string
  清单实物ID: number[]
  状态: string
  交接签单: HandoverNote[]
}

export interface LoanResult {
  ok: boolean
  message: string
  reused?: boolean
  batch?: LoanBatch
  note?: HandoverNote
  conflicts?: string[]
}

async function callJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = (data as { detail?: string }).detail ?? '接口返回异常，操作未生效'
    throw new Error(detail)
  }
  return data as T
}

export async function getArtifacts(): Promise<Artifact[]> {
  const data = await callJson<{ items: Artifact[] }>('/api/loan/artifacts')
  return data.items
}

export async function getExhibitions(): Promise<LoanExhibition[]> {
  const data = await callJson<{ items: LoanExhibition[] }>('/api/loan/exhibitions')
  return data.items
}

export async function getBatches(): Promise<LoanBatch[]> {
  const data = await callJson<{ items: LoanBatch[] }>('/api/loan/batches')
  return data.items
}

export async function getNotes(status?: string): Promise<HandoverNote[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : ''
  const data = await callJson<{ items: HandoverNote[] }>(`/api/loan/notes${query}`)
  return data.items
}

export async function submitBatch(exhibitionId: number, artifactIds: number[]): Promise<LoanResult> {
  return callJson<LoanResult>('/api/loan/batches', {
    method: 'POST',
    body: JSON.stringify({ exhibition_id: exhibitionId, artifact_ids: artifactIds }),
  })
}

export function noteAction(action: 'deliver' | 'receive' | 'return', noteId: number): Promise<LoanResult> {
  return callJson<LoanResult>(`/api/loan/notes/${noteId}/${action}`, { method: 'POST' })
}

export async function supplementNote(noteId: number, replacementArtifactId: number): Promise<LoanResult> {
  return callJson<LoanResult>('/api/loan/notes/supplement', {
    method: 'POST',
    body: JSON.stringify({ note_id: noteId, replacement_artifact_id: replacementArtifactId }),
  })
}
