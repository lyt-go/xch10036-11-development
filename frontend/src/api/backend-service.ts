import { request } from './client'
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

export async function fetchCrossRefs(module: string, entryId: number): Promise<{
  entry: Record<string, unknown>
  refs: { outgoing: Array<{ module: string; id: number; ref_type: string; summary: string | null }>; incoming: Array<{ module: string; id: number; ref_type: string; summary: string | null }> }
  total_outgoing: number
  total_incoming: number
}> {
  const response = await request(`/api/cross/refs/${module}/${entryId}`)
  if (!response.ok) throw new Error('关联信息读取失败')
  return await response.json()
}

export async function fetchBridgeRelations(bridgeName: string): Promise<{
  bridge: Record<string, unknown>
  related: Record<string, Array<Record<string, unknown>>>
  total_links: number
}> {
  const response = await request(`/api/cross/bridge/${encodeURIComponent(bridgeName)}/relations`)
  if (!response.ok) throw new Error('桥梁关联信息读取失败')
  return await response.json()
}

export async function fetchSensorDataChain(sensorNo: string): Promise<{
  sensor: Record<string, unknown>
  data_links: Record<string, Array<Record<string, unknown>>>
  total_data_count: number
}> {
  const response = await request(`/api/cross/sensor/${encodeURIComponent(sensorNo)}/data`)
  if (!response.ok) throw new Error('传感器关联数据读取失败')
  return await response.json()
}

export type ApprovalAcceptPayload = {
  委托编号: string
  外协审批人: string
  方案编号: string
  审批工序: string
  病害编号: string
  对应桥梁: string
}

export async function acceptExternalApproval(payload: ApprovalAcceptPayload): Promise<ActionResult> {
  const response = await request('/api/approval/accept', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export type DefectApprovalCheck = {
  ok: boolean
  病害编号: string
  对应桥梁: string
  管养单位: string
  可执行: boolean
  message: string
  方案核对: Array<{
    方案编号: string
    方案状态: string
    审批工序: string
    可执行批准: Array<Record<string, unknown>>
    核对不通过: Array<Record<string, unknown>>
    受理中请求: Array<Record<string, unknown>>
  }>
  可采用回执: Array<Record<string, unknown>>
  下一步审批人: Array<{
    方案编号: string
    审批工序: string
    审批人: string
    身份: string
    委托编号: string
    授权截止: string
  }>
}

export async function fetchDefectApprovalCheck(defectNo: string): Promise<DefectApprovalCheck> {
  const response = await request(`/api/approval/defect/${encodeURIComponent(defectNo)}/check`)
  if (!response.ok) throw new Error('病害批准核对失败')
  return await response.json()
}

export async function fetchReceiptStatus(receiptNo: string): Promise<{
  批准编号: string
  status: string
  方案编号: string
  审批工序: string
  审批人: string
  批准来源: string
  委托编号: string
  可作为生效凭据: boolean
  核对说明: string
  失效原因: string
}> {
  const response = await request(`/api/approval/receipt/${encodeURIComponent(receiptNo)}`)
  if (!response.ok) throw new Error('批准回执读取失败')
  return await response.json()
}
