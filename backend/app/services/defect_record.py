"""病害记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

「制定方案」是批准回执落到病害待处理清单后的核对关口：只接受身份
（批准人/委托/管养单位）和范围（桥梁、病害、方案、工序）都核对通过的
已生效批准；欠签字时明确告知该找哪一位审批人。
"""
from __future__ import annotations

from app.services import approval
from app.services.base import BaseModuleService
from app.services.domain import on_defect_confirmed


class DefectRecordService(BaseModuleService):
    MODULE = "defect_record"
    ENTITY = "病害记录"
    OPERATION_TERM = "确认病害"
    ACTION_HOLD = None
    LIST_FIELDS = ["病害编号", "对应桥梁", "病害类型", "严重等级", "发现位置", "影像编号", "记录人", "记录日期"]
    REQUIRED_FIELDS = ["病害编号", "对应桥梁", "病害类型"]
    STATUS_ORDER = ["待确认", "已确认", "制定方案", "已修复"]
    ACTION_RULES = {"确认病害": "已确认", "制定方案": "制定方案", "修复完成": "已修复"}
    NEGATIVE_ACTIONS = []

    def _post_action(self, entry, action):
        if action == "确认病害":
            on_defect_confirmed(entry)

    def _run_action(self, entry_id: int, action: str):
        if action != "制定方案":
            return super()._run_action(entry_id, action)

        from app.store import store
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

            defect_no = str(entry.get("病害编号", ""))
            check = approval.check_defect_approval(defect_no)
            if not check.get("可执行"):
                who = check.get("下一步审批人") or []
                if who:
                    guide = "；".join(
                        f"方案 {item['方案编号']} 工序「{item['审批工序']}」找"
                        f"{item['身份']} {item['审批人']}"
                        + (f"（委托 {item['委托编号']}，截止 {item['授权截止']}）"
                           if item.get("委托编号") else "")
                        for item in who
                    )
                else:
                    guide = "该病害暂无维修方案，应先编制方案再发起审批"
                return None, f"病害 {defect_no} 缺少可执行的维修批准：{guide}"

            entry["status"] = "制定方案"
            # 与基类口径一致：终态/已确认不再挂待处理，其余状态挂待处理。
            entry["pending"] = "制定方案" not in ("已确认", self.STATUS_ORDER[-1])
            entry["abnormal"] = False
            # 关联采用的批准回执，留痕「凭哪张批准办理」
            for receipt in check.get("可采用回执", []):
                target = approval.find_receipt(receipt["批准编号"])
                if target is not None:
                    store.add_cross_ref(
                        self.MODULE, entry["id"], approval.APPROVAL_MODULE,
                        target["id"], "defect_to_approval",
                    )
            self._post_action(entry, action)
            nos = "、".join(r["批准编号"] for r in check["可采用回执"])
            return entry, f"{self.ENTITY}已{action}，采用核对通过的批准回执：{nos}"
