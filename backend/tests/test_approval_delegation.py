"""外协审批交接领域测试。

覆盖业务约束：
- 委托面向「指定管养单位 + 方案 + 工序 + 期限」，超范围/超期/错人不能受理；
- 同一方案工序无论受理、接续、断线重试多少次，只有一份对外生效回执；
- 委托接回或到期后，外协人不能凭原页在已撤销范围重新签批；
- 病害「制定方案」只采用身份与范围都核对通过的生效回执，欠签时给出审批人；
- 本桥未委托方案与他桥同号病害使用各自的批准，互不串用。

运行：cd backend && .venv/bin/python -m pytest tests/test_approval_delegation.py -q
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime

# 与既有测试一致：模块导入前指定临时文件数据库
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
tmpdir = tempfile.mkdtemp(prefix="test_approval_db_")
os.environ["WORKBENCH_DB"] = os.path.join(tmpdir, "workbench.sqlite3")

import pytest  # noqa: E402

from app.clock import clock  # noqa: E402
from app.services import approval  # noqa: E402
from app.services.approval_delegation import ApprovalDelegationService  # noqa: E402
from app.services.defect_record import DefectRecordService  # noqa: E402
from app.services.repair_approval import RepairApprovalService  # noqa: E402
from app.services.repair_plan import RepairPlanService  # noqa: E402
from app.store import store  # noqa: E402

OWNER = "广东省管养局"
OUTSIDER_BRIDGE_OWNER = "江苏省管养局"
EAST = {"plan": "REPA-M14-E", "defect": "DEFE-M14-E", "bridge": "珠江跨海大桥"}
WEST = {"plan": "REPA-M14-W", "defect": "DEFE-M14-W", "bridge": "珠江跨海大桥"}
OTHER = {"plan": "REPA-M14-C", "defect": "DEFE-M14-C", "bridge": "长江公路大桥"}
PROCESS = "方案审批"
DELEGATE = "外协-郑工"
WINDOW_START = datetime(2026, 12, 1, 0, 0, 0)
WINDOW_END = datetime(2026, 12, 31, 23, 59, 0)


@pytest.fixture(autouse=True)
def freeze_in_window():
    """默认冻结在授权窗口中段，结束后还原时钟。"""
    clock.freeze(datetime(2026, 12, 15, 10, 0, 0))
    yield
    clock.reset()


# 本文件多个用例会改写同一批 M-14 数据；每个用例后把相关模块还原到种子态，
# 避免共享文件数据库下的跨用例污染。
_RESET_MODULES = (
    "approval_delegation",
    "repair_approval",
    "repair_plan",
    "defect_record",
)
_SEED_SNAPSHOT = {
    name: [dict(row) for row in __import__("app.seed", fromlist=["SEED_ROWS"]).SEED_ROWS[name]]
    for name in _RESET_MODULES
}


@pytest.fixture(autouse=True)
def reset_m14_state():
    yield
    for name in _RESET_MODULES:
        with store.edit(name):
            store.rows(name).clear()
            store.rows(name).extend(dict(row) for row in _SEED_SNAPSHOT[name])


def _accept(delegation_no="DELE-001", approver=DELEGATE, target=EAST, process=PROCESS):
    # 与路由层一致：受理在 repair_approval 事务内完成
    with store.edit(approval.APPROVAL_MODULE):
        return approval.accept_external_request(
            delegation_no=delegation_no,
            approver=approver,
            plan_no=target["plan"],
            process=process,
            defect_no=target["defect"],
            bridge_name=target["bridge"],
        )


def _receipt_id(receipt_no: str) -> int:
    return approval.find_receipt(receipt_no)["id"]


def _delegation_id(delegation_no: str) -> int:
    return approval.find_delegation(delegation_no)["id"]


def _resolve_via_service(receipt_no: str, action: str = "审批接续"):
    svc = RepairApprovalService()
    return svc.run_action(_receipt_id(receipt_no), action)


# --------------------------------------------------------------------------- #
# 1. 授权范围：期限内只能领取授权工序
# --------------------------------------------------------------------------- #
class TestDelegationScope:
    def test_delegation_is_active_inside_window(self):
        delegation = approval.find_delegation("DELE-001")
        assert approval.is_active(delegation) is True
        assert delegation["管养单位"] == OWNER
        assert delegation["方案编号"] == EAST["plan"]
        assert delegation["审批工序"] == PROCESS

    def test_wrong_approver_cannot_accept(self):
        receipt, msg = _accept(approver="外协-王工")
        assert receipt is None
        assert "不是委托" in msg and "外协审批人" in msg

    def test_cannot_accept_unauthorized_plan_same_bridge(self):
        # 本桥另一份未委托的西段方案
        receipt, msg = _accept(target=WEST)
        assert receipt is None
        assert "未被委托" in msg

    def test_cannot_accept_other_bridge_same_process(self):
        # 他桥同号 M-14 工序：委托的管养单位/方案都对不上
        receipt, msg = _accept(target=OTHER)
        assert receipt is None
        assert "未被委托" in msg or "管养单位" in msg

    def test_cannot_accept_wrong_process(self):
        receipt, msg = _accept(process="竣工验收")
        assert receipt is None
        assert "工序" in msg

    def test_cannot_accept_outside_window_last_minute_boundary(self):
        # 授权截止最后一分钟之前可受理；截止时刻之后不可受理
        clock.freeze(datetime(2026, 12, 31, 23, 58, 0))
        receipt, msg = _accept()
        assert receipt is not None, f"最后一分钟内应可受理: {msg}"
        assert receipt["status"] == "受理中"

        clock.freeze(datetime(2026, 12, 31, 23, 59, 30))
        late, late_msg = _accept()
        assert late is None
        assert "授权期限" in late_msg

    def test_duplicate_accept_rejected_when_pending_exists(self):
        first, _ = _accept()
        assert first is not None
        again, msg = _accept()
        assert again is None
        assert "受理中" in msg or "生效" in msg

    def test_delegation_validation_on_create(self):
        import uuid

        svc = ApprovalDelegationService()
        unique = f"DELE-TIME-{uuid.uuid4().hex[:8]}"
        # 截止早于开始
        entry, errors = svc.create_entry({
            "委托编号": unique, "管养单位": OWNER,
            "方案编号": EAST["plan"], "审批工序": PROCESS, "外协审批人": "外协-赵工",
            "授权开始": "2026-12-20 00:00:00", "授权截止": "2026-12-10 00:00:00",
        })
        assert entry is None and any("截止" in e for e in errors)

        # 管养单位与桥梁实际归属不符
        entry, errors = svc.create_entry({
            "委托编号": f"DELE-OWNER-{uuid.uuid4().hex[:8]}", "管养单位": "江苏省管养局",
            "方案编号": EAST["plan"], "审批工序": PROCESS, "外协审批人": "外协-赵工",
            "授权开始": "2026-12-01 00:00:00", "授权截止": "2026-12-31 23:59:00",
        })
        assert entry is None and any("管养单位" in e for e in errors)

        # 合法委托可登记
        entry, errors = svc.create_entry({
            "委托编号": f"DELE-OK-{uuid.uuid4().hex[:8]}", "管养单位": OWNER,
            "方案编号": WEST["plan"], "审批工序": PROCESS, "外协审批人": "外协-赵工",
            "授权开始": "2026-12-01 00:00:00", "授权截止": "2026-12-31 23:59:00",
        })
        assert entry is not None, errors
        assert entry["status"] == "授权中"


# --------------------------------------------------------------------------- #
# 2. 接续冲突：同一工序只能有一份对外生效
# --------------------------------------------------------------------------- #
class TestSingleEffectiveReceipt:
    def test_accept_then_resolve_makes_effective(self):
        receipt, _ = _accept()
        assert receipt["status"] == "受理中"
        resolved, msg = _resolve_via_service(receipt["批准编号"])
        assert resolved["status"] == "已生效"
        assert "唯一对外生效" in msg

        effective = approval.effective_receipts(EAST["plan"], PROCESS)
        assert len(effective) == 1
        assert effective[0]["批准编号"] == receipt["批准编号"]

        # 生效后维修方案状态联动为已批准
        plan = approval.find_plan(EAST["plan"])
        assert plan["status"] == "已批准"

    def test_two_competing_receipts_only_first_wins(self):
        # 第一张受理并接续成功
        first, _ = _accept()
        _resolve_via_service(first["批准编号"])

        # 第二张来自同一授权页的重复请求：受理环节即被拦
        second, msg = _accept()
        assert second is None
        assert "生效" in msg

    def test_revoke_blocks_new_signature_on_cancelled_scope(self):
        # 管养单位接回撤销委托
        svc = ApprovalDelegationService()
        done, msg = svc.run_action(_delegation_id("DELE-001"), "接回撤销")
        assert done is not None and done["status"] == "已撤销"

        # 外协人不能借原页在已撤销范围重新签一份
        receipt, accept_msg = _accept()
        assert receipt is None
        assert "接回撤销" in accept_msg or "授权" in accept_msg

    def test_pending_receipt_invalidated_after_revoke(self):
        # 已受理但未接续的回执，在委托接回后接续 -> 失效而非生效
        receipt, _ = _accept()
        ApprovalDelegationService().run_action(_delegation_id("DELE-001"), "接回撤销")
        resolved, msg = _resolve_via_service(receipt["批准编号"])
        assert resolved["status"] == "已失效"
        assert "接回" in msg
        assert approval.effective_receipts(EAST["plan"], PROCESS) == []

    def test_expired_delegation_invalidates_pending_receipt(self):
        receipt, _ = _accept()
        clock.freeze(datetime(2027, 1, 2, 9, 0, 0))
        resolved, msg = _resolve_via_service(receipt["批准编号"])
        assert resolved["status"] == "已失效"
        assert "期限" in msg

    def test_internal_approval_after_revoke_then_external_loses_conflict(self):
        """接回后内部批准先生效；随后外协受理中的回执接续冲突，判定失效。"""
        external, _ = _accept()  # 授权最后一分钟前已受理
        ApprovalDelegationService().run_action(_delegation_id("DELE-001"), "接回撤销")

        # 管养单位内部批准同一方案工序
        plan_service = RepairPlanService()
        plan_row = approval.find_plan(EAST["plan"])
        internal, internal_msg = plan_service.run_action(plan_row["id"], "批准方案")
        assert internal is not None, internal_msg
        internal_receipts = [
            r for r in store.rows(approval.APPROVAL_MODULE)
            if r["方案编号"] == EAST["plan"] and r["批准来源"] == "内部批准"
        ]
        assert len(internal_receipts) == 1
        assert internal_receipts[0]["status"] == "已生效"

        # 外协回执再接续：与内部生效批准冲突，只能失效
        resolved, msg = _resolve_via_service(external["批准编号"])
        assert resolved["status"] == "已失效"
        assert "冲突" in msg

        # 全局仍只有一份对外生效
        effective = approval.effective_receipts(EAST["plan"], PROCESS)
        assert len(effective) == 1
        assert effective[0]["批准来源"] == "内部批准"


# --------------------------------------------------------------------------- #
# 3. 断线重试：幂等，且可确认原批准是否成为生效凭据
# --------------------------------------------------------------------------- #
class TestRetryAfterDisconnect:
    def test_retry_is_idempotent_when_effective(self):
        receipt, _ = _accept()
        first, _ = _resolve_via_service(receipt["批准编号"])
        assert first["status"] == "已生效"

        # 断线后无论重试多少次，原批准仍是同一份生效凭据
        retried, msg = _resolve_via_service(receipt["批准编号"], "断线重试")
        assert retried["status"] == "已生效"
        assert "幂等" in msg
        again, _ = _resolve_via_service(receipt["批准编号"], "断线重试")
        assert again["批准编号"] == receipt["批准编号"]
        assert len(approval.effective_receipts(EAST["plan"], PROCESS)) == 1

    def test_retry_keeps_invalidated_receipt_invalid(self):
        receipt, _ = _accept()
        ApprovalDelegationService().run_action(_delegation_id("DELE-001"), "接回撤销")
        resolved, _ = _resolve_via_service(receipt["批准编号"])
        assert resolved["status"] == "已失效"

        retried, msg = _resolve_via_service(receipt["批准编号"], "断线重试")
        assert retried["status"] == "已失效"
        assert "不会重新生效" in msg

    def test_receipt_status_endpoint_confirms_effective_voucher(self):
        receipt, _ = _accept()
        _resolve_via_service(receipt["批准编号"])
        ok, reason = approval.verify_receipt(approval.find_receipt(receipt["批准编号"]))
        assert ok is True
        status = approval.find_receipt(receipt["批准编号"])
        assert status["status"] == "已生效"


# --------------------------------------------------------------------------- #
# 4. 病害制定方案：只采用身份与范围都核对通过的批准
# --------------------------------------------------------------------------- #
class TestDefectGate:
    def test_defect_blocked_without_effective_approval(self):
        # 委托已授权但尚未受理，更没有生效回执
        svc = DefectRecordService()
        defect_id = approval.find_defect(EAST["defect"])["id"]
        entry, msg = svc.run_action(defect_id, "制定方案")
        assert entry is None
        assert "缺少可执行的维修批准" in msg
        # 欠签字时指明该找哪位审批人
        assert DELEGATE in msg and "DELE-001" in msg

    def test_defect_allowed_after_external_approval_verified(self):
        receipt, _ = _accept()
        _resolve_via_service(receipt["批准编号"])

        check = approval.check_defect_approval(EAST["defect"])
        assert check["可执行"] is True
        assert len(check["可采用回执"]) == 1
        assert check["可采用回执"][0]["批准编号"] == receipt["批准编号"]

        svc = DefectRecordService()
        defect_id = approval.find_defect(EAST["defect"])["id"]
        entry, msg = svc.run_action(defect_id, "制定方案")
        assert entry is not None, msg
        assert entry["status"] == "制定方案"

        # 留痕：病害关联到所采用的批准回执
        refs = store.get_cross_refs(approval.DEFECT_MODULE, defect_id)
        approval_refs = [r for r in refs["outgoing"] if r["module"] == approval.APPROVAL_MODULE]
        assert len(approval_refs) == 1

    def test_check_endpoint_reports_pending_and_next_approver(self):
        # 先受理一张请求，使其进入受理中清单
        accepted, _ = _accept()
        check = approval.check_defect_approval(EAST["defect"])
        assert check["可执行"] is False
        pending = check["方案核对"][0]["受理中请求"]
        assert any(item["批准编号"] == accepted["批准编号"] for item in pending)
        approvers = check["下一步审批人"]
        assert any(a["审批人"] == DELEGATE and a["委托编号"] == "DELE-001" for a in approvers)

    def test_other_bridge_approval_never_satisfies_local_defect(self):
        # 让东段外协批准生效
        east_receipt, _ = _accept()
        _resolve_via_service(east_receipt["批准编号"])

        # 他桥同号病害不能用这张外协批准
        check = approval.check_defect_approval(OTHER["defect"])
        assert check["可执行"] is False
        assert check["可采用回执"] == []
        # 他桥无委托，下一步指向本桥管养单位内部审批
        assert check["下一步审批人"][0]["身份"] == "管养单位内部审批"
        assert check["下一步审批人"][0]["审批人"] == OUTSIDER_BRIDGE_OWNER

    def test_west_plan_uses_own_internal_approval(self):
        # 西段方案未委托：内部批准生成自己的回执，与东段互不干扰
        plan_row = approval.find_plan(WEST["plan"])
        done, msg = RepairPlanService().run_action(plan_row["id"], "批准方案")
        assert done is not None, msg
        west_effective = approval.effective_receipts(WEST["plan"], PROCESS)
        assert len(west_effective) == 1
        assert west_effective[0]["批准来源"] == "内部批准"
        assert west_effective[0]["委托编号"] == ""

        # 西段病害可凭自己的内部批准办理
        check = approval.check_defect_approval(WEST["defect"])
        assert check["可执行"] is True

        # 东段仍只有外协链路，两份回执不串用
        east_nos = {r["批准编号"] for r in approval.usable_receipts_for_defect(EAST["defect"])}
        west_nos = {r["批准编号"] for r in approval.usable_receipts_for_defect(WEST["defect"])}
        assert east_nos.isdisjoint(west_nos)

    def test_other_bridge_uses_own_approval(self):
        plan_row = approval.find_plan(OTHER["plan"])
        done, msg = RepairPlanService().run_action(plan_row["id"], "批准方案")
        assert done is not None, msg
        check = approval.check_defect_approval(OTHER["defect"])
        assert check["可执行"] is True
        receipt = check["可采用回执"][0]
        assert receipt["批准来源"] == "内部批准"
        assert receipt["方案编号"] == OTHER["plan"]
        assert receipt["委托编号"] == ""


# --------------------------------------------------------------------------- #
# 5. 内部批准与授权窗口的互斥
# --------------------------------------------------------------------------- #
class TestInternalVsDelegation:
    def test_internal_approval_blocked_while_delegation_active(self):
        plan_row = approval.find_plan(EAST["plan"])
        entry, msg = RepairPlanService().run_action(plan_row["id"], "批准方案")
        assert entry is None
        assert "委托给外协审批人" in msg

    def test_receipt_cannot_be_created_manually(self):
        svc = RepairApprovalService()
        entry, errors = svc.create_entry({"批准编号": "RAPP-FAKE"})
        assert entry is None
        assert any("不接受手工登记" in e for e in errors)

    def test_invalid_action_rejected(self):
        accepted, _ = _accept()
        svc = RepairApprovalService()
        entry, msg = svc.run_action(_receipt_id(accepted["批准编号"]), "随便签批")
        assert entry is None and "不属于" in msg


# --------------------------------------------------------------------------- #
# 6. M-14 业务叙事完整回放
# --------------------------------------------------------------------------- #
class TestM14Narrative:
    """按需求叙事顺序回放：最后一分钟受理 → 接回与两次审批冲突 → 断线重试。"""

    def test_full_m14_story(self):
        delegation_svc = ApprovalDelegationService()
        plan_svc = RepairPlanService()
        approval_svc = RepairApprovalService()
        defect_svc = DefectRecordService()

        # —— 第一段：授权最后一分钟受理 ——
        clock.freeze(datetime(2026, 12, 31, 23, 58, 0))
        external, accept_msg = _accept()
        assert external is not None, accept_msg
        assert external["status"] == "受理中"

        # 此时经办人第一次点制定方案：东段单尚无生效批准，应告知找外协-郑工
        check_before = approval.check_defect_approval(EAST["defect"])
        assert check_before["可执行"] is False
        who = check_before["下一步审批人"][0]
        assert who["审批人"] == DELEGATE and who["委托编号"] == "DELE-001"
        blocked, blocked_msg = defect_svc.run_action(
            approval.find_defect(EAST["defect"])["id"], "制定方案")
        assert blocked is None and DELEGATE in blocked_msg

        # —— 第二段：管养单位接回，同一工序发生两次审批 ——
        delegation_svc.run_action(_delegation_id("DELE-001"), "接回撤销")
        # 接回后外协人不能借原页重新签一份
        again, again_msg = _accept()
        assert again is None and "接回撤销" in again_msg

        # 管养单位内部批准同一工序，先生效
        plan_row = approval.find_plan(EAST["plan"])
        internal, internal_msg = plan_svc.run_action(plan_row["id"], "批准方案")
        assert internal is not None, internal_msg

        # 外协受理中的回执接续：与内部批准冲突，只能有一份对外生效
        ext_resolved, ext_msg = approval_svc.run_action(
            _receipt_id(external["批准编号"]), "审批接续")
        assert ext_resolved["status"] == "已失效" and "冲突" in ext_msg
        effective = approval.effective_receipts(EAST["plan"], PROCESS)
        assert len(effective) == 1 and effective[0]["批准来源"] == "内部批准"

        # —— 第三段：维修审批断线后重试 ——
        retried, retry_msg = approval_svc.run_action(
            _receipt_id(external["批准编号"]), "断线重试")
        # 原外协批准没成为生效凭据，重试也不会复活
        assert retried["status"] == "已失效" and "不会重新生效" in retry_msg

        # 内部那份才是实际生效凭据，可被核对接口确认
        internal_no = effective[0]["批准编号"]
        ok, reason = approval.verify_receipt(approval.find_receipt(internal_no))
        assert ok and "核对通过" in reason

        # 经办人此时再点制定方案：东段单已有可执行的内部批准，放行
        check_after = approval.check_defect_approval(EAST["defect"])
        assert check_after["可执行"] is True
        done, done_msg = defect_svc.run_action(
            approval.find_defect(EAST["defect"])["id"], "制定方案")
        assert done is not None and done["status"] == "制定方案"

        # —— 西段与他桥同号工序仍用各自的批准 ——
        west_plan = approval.find_plan(WEST["plan"])
        west_done, west_msg = plan_svc.run_action(west_plan["id"], "批准方案")
        assert west_done is not None, west_msg
        other_plan = approval.find_plan(OTHER["plan"])
        other_done, other_msg = plan_svc.run_action(other_plan["id"], "批准方案")
        assert other_done is not None, other_msg
        # 三张批准分属三个方案，编号互不相同
        all_effective = {
            (r["方案编号"], r["批准编号"])
            for r in store.rows(approval.APPROVAL_MODULE) if r["status"] == "已生效"
        }
        plans_covered = {plan_no for plan_no, _ in all_effective}
        assert {EAST["plan"], WEST["plan"], OTHER["plan"]} <= plans_covered
        assert len({no for _, no in all_effective}) == 3
