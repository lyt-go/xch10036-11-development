/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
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
