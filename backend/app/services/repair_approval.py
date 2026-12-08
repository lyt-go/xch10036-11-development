"""维修批准回执领域服务。

回执不能手工登记，只能由外协受理（approval.accept_external_request）或
管养单位内部批准（approval.issue_internal_receipt）产生；「审批接续」与
「断线重试」共用同一条判定路径，保证同一方案工序只有一份对外生效。
"""
from __future__ import annotations

from app.services import approval
from app.services.base import BaseModuleService


class RepairApprovalService(BaseModuleService):
    MODULE = "repair_approval"
    ENTITY = "维修批准回执"
    OPERATION_TERM = "受理外协批准"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "批准编号", "委托编号", "管养单位", "方案编号", "病害编号", "对应桥梁",
        "审批工序", "审批人", "批准来源", "受理时间", "生效时间", "失效原因",
    ]
    REQUIRED_FIELDS = []
    STATUS_ORDER = ["受理中", "已生效", "已失效"]
    # 接续与断线重试是同一幂等判定的两个入口，最终状态由领域逻辑裁决。
    ACTION_RULES = {"审批接续": "已生效", "断线重试": "已生效"}
    NEGATIVE_ACTIONS = []

    def _create_entry(self, values):
        # 阻断基类登记：回执只能走受理/内部批准两条受控路径
        return None, ["维修批准回执不接受手工登记，请通过外协受理或内部批准生成"]

    def run_action(self, entry_id: int, action: str) -> tuple:
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        from app.store import store
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            receipt_no = str(entry.get("批准编号", ""))
            return approval.resolve_pending_receipt(receipt_no)
