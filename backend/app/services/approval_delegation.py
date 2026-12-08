"""外协审批委托领域服务。

委托把「指定管养单位 + 指定维修方案 + 指定工序」在有限期限内交给指定
外协审批人；期限内只能领取授权工序，期限届满或管养单位接回后委托关闭。
"""
from __future__ import annotations

from app.services import approval
from app.services.base import BaseModuleService
from app.clock import stamp


class ApprovalDelegationService(BaseModuleService):
    MODULE = "approval_delegation"
    ENTITY = "外协审批委托"
    OPERATION_TERM = "登记委托"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "委托编号", "管养单位", "方案编号", "审批工序", "外协审批人",
        "授权开始", "授权截止", "委托时间", "备注说明",
    ]
    REQUIRED_FIELDS = [
        "委托编号", "管养单位", "方案编号", "审批工序", "外协审批人",
        "授权开始", "授权截止",
    ]
    STATUS_ORDER = ["授权中", "已到期", "已撤销"]
    ACTION_RULES = {"到期关闭": "已到期", "接回撤销": "已撤销"}
    NEGATIVE_ACTIONS = ["接回撤销"]

    def _validate_create(self, entry, values):
        errors: list[str] = []
        # 期限窗口必须合法
        try:
            start = approval.datetime_from_text(entry.get("授权开始"))
            end = approval.datetime_from_text(entry.get("授权截止"))
        except ValueError as exc:
            return [str(exc)]
        if end <= start:
            return ["授权截止必须晚于授权开始"]
        # 委托的方案必须真实存在，且管养单位要与方案所属桥梁一致
        plan = approval.find_plan(str(entry.get("方案编号", "")))
        if plan is None:
            return [f"维修方案 {entry.get('方案编号')} 不存在，无法委托"]
        defect = approval.find_defect(str(plan.get("对应病害", "")))
        if defect is None:
            return ["方案对应病害不存在，无法委托"]
        owner = approval.owner_of_bridge(str(defect.get("对应桥梁", "")))
        if owner and entry.get("管养单位") != owner:
            return [f"管养单位应为 {owner}，与桥梁实际管养单位不符"]
        # 委托编号唯一，避免两份委托共用一个授权凭据编号
        if any(row.get("委托编号") == entry["委托编号"]
               for row in self._sibling_rows()):
            return [f"委托编号 {entry['委托编号']} 已存在，不能重复登记"]
        entry["委托时间"] = entry.get("委托时间") or stamp()
        return errors

    def _sibling_rows(self):
        from app.store import store
        return store.rows(self.MODULE)

    def _run_action(self, entry_id: int, action: str):
        entry, message = super()._run_action(entry_id, action)
        if entry is None:
            return entry, message
        if action in ("到期关闭", "接回撤销"):
            entry["pending"] = False
            entry["abnormal"] = action == "接回撤销"
        return entry, f"{self.ENTITY}已{action}"
