"""维修方案领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

「批准方案」分两条身份路径：
- 方案工序处于外协授权窗口内时，内部无权批准，须由外协审批人受理并接续；
- 无有效委托（未委托/已接回/已到期）时，管养单位内部批准并落内部回执。
"""
from __future__ import annotations

from app.services import approval
from app.services.base import BaseModuleService


class RepairPlanService(BaseModuleService):
    MODULE = "repair_plan"
    ENTITY = "维修方案"
    OPERATION_TERM = "提交审批"
    ACTION_HOLD = None
    LIST_FIELDS = ["方案编号", "对应病害", "维修工艺", "材料清单", "工期预估", "编制人", "方案状态", "备注说明"]
    REQUIRED_FIELDS = ["方案编号", "对应病害", "维修工艺"]
    STATUS_ORDER = ["编制中", "待审批", "已批准", "已竣工"]
    ACTION_RULES = {"提交审批": "待审批", "批准方案": "已批准", "竣工验收": "已竣工"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        if action != "批准方案":
            return super()._run_action(entry_id, action)

        # 批准方案需要跨写 repair_approval，整体放进维修方案事务，
        # store 的跨模块写入会检测到当前事务并复用同一连接。
        from app.store import store
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            plan_no = str(entry.get("方案编号", ""))
            process = approval.PLAN_PROCESS
            defect_no = str(entry.get("对应病害", ""))
            bridge_name = approval.bridge_of_defect(defect_no)
            owner = approval.owner_of_bridge(bridge_name)

            # 已有对外生效回执：幂等对齐状态，不再重复批准
            if approval.effective_receipts(plan_no, process):
                entry["status"] = "已批准"
                entry["pending"] = False
                entry["方案状态"] = "已批准"
                return entry, "该方案已有对外生效的批准回执，状态对齐为已批准"

            # 授权窗口内：内部不能抢批，须走外协受理
            active = approval.active_delegations_for(owner, plan_no, process)
            if active:
                names = "、".join(str(d.get("外协审批人")) for d in active)
                return None, (
                    f"方案 {plan_no} 的「{process}」已在授权期限内委托给外协审批人 {names}，"
                    "管养单位应等待外协批准或先接回撤销委托"
                )

            approver = str(entry.get("编制人", "") or owner or "管养单位审批人")
            receipt, msg = approval.issue_internal_receipt(entry, approver)
            if receipt is None:
                return None, msg
            entry["status"] = "已批准"
            entry["pending"] = False
            entry["方案状态"] = "已批准"
            store.add_cross_ref(
                self.MODULE, entry["id"], approval.APPROVAL_MODULE, receipt["id"],
                "plan_to_approval",
            )
            return entry, f"{self.ENTITY}已{action}，内部批准回执 {receipt['批准编号']} 已生效"
