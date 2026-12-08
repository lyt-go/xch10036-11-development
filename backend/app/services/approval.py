"""外协审批委托与维修批准回执的领域逻辑。

设计要点（对应业务约束）：
1. 审批委托面向「指定管养单位 + 指定维修方案 + 指定工序 + 授权期限」，
   外协审批人只能领取授权范围内的工序；本桥未委托的另一方案、他桥同号
   病害都不会匹配到这张委托。
2. 同一「方案 + 工序」无论受理、接续多少次，对外只能有一份「已生效」
   批准回执；后到且冲突的回执被判定为失效。
3. 委托被管养单位接回（撤销）或期限届满后，外协人不能再凭原页签新批，
   断线重试也不会让原批准重新生效。
4. 病害「制定方案」时只接受身份（批准人/委托/管养单位）和范围
   （桥梁、病害、方案、工序）都能核对上的已生效回执。
"""
from __future__ import annotations

from typing import Any, Optional

from app.clock import now, stamp
from app.store import store

DELEGATION_MODULE = "approval_delegation"
APPROVAL_MODULE = "repair_approval"
REPAIR_MODULE = "repair_plan"
DEFECT_MODULE = "defect_record"
BRIDGE_MODULE = "bridge_register"

# 维修方案动作里没有独立的工序字段，方案级审批统一记为该工序。
PLAN_PROCESS = "方案审批"


# --------------------------------------------------------------------------- #
# 基础查询
# --------------------------------------------------------------------------- #
def find_delegation(delegation_no: str) -> Optional[dict[str, Any]]:
    return store.find_by_field(DELEGATION_MODULE, "委托编号", delegation_no)


def find_receipt(receipt_no: str) -> Optional[dict[str, Any]]:
    return store.find_by_field(APPROVAL_MODULE, "批准编号", receipt_no)


def find_plan(plan_no: str) -> Optional[dict[str, Any]]:
    return store.find_by_field(REPAIR_MODULE, "方案编号", plan_no)


def find_defect(defect_no: str) -> Optional[dict[str, Any]]:
    return store.find_by_field(DEFECT_MODULE, "病害编号", defect_no)


def find_bridge(bridge_name: str) -> Optional[dict[str, Any]]:
    return store.find_by_field(BRIDGE_MODULE, "桥梁名称", bridge_name)


def bridge_of_defect(defect_no: str) -> str:
    defect = find_defect(defect_no)
    return defect.get("对应桥梁", "") if defect else ""


def owner_of_bridge(bridge_name: str) -> str:
    bridge = find_bridge(bridge_name)
    return bridge.get("管养单位", "") if bridge else ""


def is_active(delegation: dict[str, Any], at=None) -> bool:
    """委托当前是否在授权窗口内（未撤销、未到期）。"""
    if delegation.get("status") != "授权中":
        return False
    moment = at or now()
    try:
        start = datetime_from_text(delegation.get("授权开始"))
        end = datetime_from_text(delegation.get("授权截止"))
    except ValueError:
        return False
    return start <= moment <= end


def datetime_from_text(text: Any):
    from datetime import datetime, date

    text = str(text or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"无法解析的时间：{text!r}")


def active_delegations_for(owner: str, plan_no: str, process: str):
    """命中「管养单位 + 方案 + 工序」三维范围且仍在期限内的委托。"""
    return [
        d for d in store.rows(DELEGATION_MODULE)
        if d.get("管养单位") == owner
        and d.get("方案编号") == plan_no
        and d.get("审批工序") == process
        and is_active(d)
    ]


def effective_receipts(plan_no: str, process: str):
    """某方案某工序当前对外生效的批准回执（正常只可能有 0 或 1 份）。"""
    return [
        r for r in store.rows(APPROVAL_MODULE)
        if r.get("方案编号") == plan_no
        and r.get("审批工序") == process
        and r.get("status") == "已生效"
    ]


def receipts_for_defect(defect_no: str):
    return [
        r for r in store.rows(APPROVAL_MODULE)
        if r.get("病害编号") == defect_no
    ]


# --------------------------------------------------------------------------- #
# 回执范围核对：身份 + 范围都必须对得上
# --------------------------------------------------------------------------- #
def verify_receipt(receipt: dict[str, Any]) -> tuple[bool, str]:
    """核对批准回执的身份与范围，返回 (是否可采用, 说明)。"""
    if receipt.get("status") != "已生效":
        return False, f"批准 {receipt.get('批准编号')} 状态为{receipt.get('status')}，不是生效凭据"

    plan = find_plan(str(receipt.get("方案编号", "")))
    if plan is None:
        return False, "回执指向的维修方案不存在，范围无法核对"
    if plan.get("对应病害") != receipt.get("病害编号"):
        return False, "回执病害与方案对应病害不一致，范围核对失败"

    defect = find_defect(str(receipt.get("病害编号", "")))
    if defect is None:
        return False, "回执指向的病害记录不存在，范围无法核对"
    if defect.get("对应桥梁") != receipt.get("对应桥梁"):
        return False, "回执桥梁与病害所属桥梁不一致，范围核对失败"

    owner = owner_of_bridge(str(receipt.get("对应桥梁", "")))
    if not owner:
        return False, "桥梁管养单位缺失，身份无法核对"

    delegation_no = receipt.get("委托编号")
    if delegation_no:
        # 外协批准：身份链 = 委托 -> 管养单位/方案/工序 -> 批准人
        delegation = find_delegation(str(delegation_no))
        if delegation is None:
            return False, "回执引用的外协委托不存在，身份无法核对"
        if delegation.get("管养单位") != owner:
            return False, "委托管养单位与桥梁管养单位不符，身份核对失败"
        if delegation.get("方案编号") != receipt.get("方案编号"):
            return False, "委托方案与回执方案不符，范围核对失败"
        if delegation.get("审批工序") != receipt.get("审批工序"):
            return False, "委托工序与回执工序不符，范围核对失败"
        if delegation.get("外协审批人") != receipt.get("审批人"):
            return False, "回执审批人不是委托指定的外协审批人，身份核对失败"
        # 已生效的外协回执即使委托随后被接回，仍是历史生效凭据；
        # 新签/接续在受理与接续环节被拦，核对环节不翻旧账。
    else:
        # 内部批准：审批人必须属于该桥管养单位
        if receipt.get("管养单位") != owner:
            return False, "内部批准的管养单位与桥梁管养单位不符，身份核对失败"
    return True, "批准回执身份与范围核对通过"


def usable_receipts_for_defect(defect_no: str) -> list[dict[str, Any]]:
    """病害待处理清单可采用的回执：本病害下、身份与范围全部核对通过。"""
    usable: list[dict[str, Any]] = []
    for receipt in receipts_for_defect(defect_no):
        ok, _ = verify_receipt(receipt)
        if ok:
            usable.append(receipt)
    return usable


# --------------------------------------------------------------------------- #
# 受理：外协审批人领取授权工序
# --------------------------------------------------------------------------- #
def accept_external_request(
    *,
    delegation_no: str,
    approver: str,
    plan_no: str,
    process: str,
    defect_no: str,
    bridge_name: str,
) -> tuple[Optional[dict[str, Any]], str]:
    """受理一张外协批准请求，生成「受理中」回执。"""
    approver = str(approver or "").strip()
    delegation = find_delegation(delegation_no)
    if delegation is None:
        return None, f"委托 {delegation_no} 不存在，无法受理外协批准"
    if not approver:
        return None, "缺少外协审批人身份，无法受理"
    if delegation.get("外协审批人") != approver:
        return None, f"{approver} 不是委托 {delegation_no} 指定的外协审批人，无权受理"
    if not is_active(delegation):
        if delegation.get("status") == "已撤销":
            return None, "授权已被管养单位接回撤销，外协人不能再凭原页受理"
        return None, "受理时间不在授权期限内，外协审批委托已失效"

    # 范围逐项核对：管养单位、方案、工序、桥梁、病害
    plan = find_plan(plan_no)
    if plan is None:
        return None, f"维修方案 {plan_no} 不存在，授权范围无法核对"
    if plan.get("对应病害") != defect_no:
        return None, "受理病害与方案对应病害不一致，超出委托范围"
    defect = find_defect(defect_no)
    if defect is None:
        return None, f"病害 {defect_no} 不存在，授权范围无法核对"
    if defect.get("对应桥梁") != bridge_name:
        return None, "受理桥梁与病害所属桥梁不一致，超出委托范围"
    owner = owner_of_bridge(bridge_name)
    if delegation.get("管养单位") != owner:
        return None, "委托管养单位与桥梁实际管养单位不符"
    if delegation.get("方案编号") != plan_no:
        return None, f"委托仅授权方案 {delegation.get('方案编号')}，本方案未被委托"
    if delegation.get("审批工序") != process:
        return None, f"委托仅授权工序「{delegation.get('审批工序')}」，无权领取「{process}」"

    # 同一方案+工序已存在生效回执时，不允许再受理第二张对外批准
    if effective_receipts(plan_no, process):
        return None, "该方案工序已有对外生效的批准回执，不能重复受理"

    rows = store.rows(APPROVAL_MODULE)
    if any(
        r.get("方案编号") == plan_no
        and r.get("审批工序") == process
        and r.get("status") == "受理中"
        for r in rows
    ):
        return None, "该方案工序已有受理中的批准请求，请勿重复受理"

    receipt = _new_receipt(
        plan_no=plan_no, process=process, defect_no=defect_no, bridge_name=bridge_name,
        approver=approver, source="外协批准", owner=owner, delegation_no=delegation_no,
    )
    receipt["status"] = "受理中"
    receipt["pending"] = True
    receipt["受理时间"] = stamp()
    rows.append(receipt)
    return receipt, "外协批准请求已受理，等待审批接续"


# --------------------------------------------------------------------------- #
# 接续/断线重试：同一方案工序只能有一份对外生效
# --------------------------------------------------------------------------- #
def resolve_pending_receipt(receipt_no: str) -> tuple[Optional[dict[str, Any]], str]:
    """对「受理中」回执做最终接续，判定它成为生效凭据还是失效。

    断线重试走同一条判定路径，保证无论重试多少次结果幂等。
    """
    receipt = find_receipt(receipt_no)
    if receipt is None:
        return None, f"批准回执 {receipt_no} 不存在"
    if receipt["status"] == "已生效":
        return receipt, "原批准已是实际生效凭据，重试保持生效（幂等）"
    if receipt["status"] == "已失效":
        return receipt, "原批准此前已判定失效，重试不会重新生效"
    if receipt["status"] != "受理中":
        return None, f"回执状态 {receipt['status']} 不允许接续"

    plan_no = str(receipt.get("方案编号", ""))
    process = str(receipt.get("审批工序", ""))
    delegation_no = receipt.get("委托编号")

    # 冲突优先：同一方案工序若已存在对外生效凭据（如管养单位接回后的内部
    # 批准），后接续的外协回执无论委托状态如何都只能失效，保证唯一生效。
    existing = [
        r for r in effective_receipts(plan_no, process)
        if r.get("批准编号") != receipt.get("批准编号")
    ]
    if existing:
        winners = "、".join(str(r.get("批准编号")) for r in existing)
        return _invalidate(receipt, f"同一方案工序已有生效批准 {winners}，本回执接续冲突，判定失效")

    if delegation_no:
        delegation = find_delegation(str(delegation_no))
        if delegation is None:
            return _invalidate(receipt, "委托记录缺失，外协批准无法接续，判定失效")
        if delegation.get("status") == "已撤销":
            return _invalidate(receipt, "授权已被管养单位接回，外协人不能在已撤销范围重新签批，回执失效")
        if not is_active(delegation):
            return _invalidate(receipt, "授权期限已过，接续时委托失效，回执失效")
        if delegation.get("外协审批人") != receipt.get("审批人"):
            return _invalidate(receipt, "审批人与委托指定外协人不符，回执失效")

    receipt["status"] = "已生效"
    receipt["pending"] = False
    receipt["生效时间"] = stamp()
    receipt["失效原因"] = ""
    _mark_plan_approved(plan_no)
    return receipt, "批准接续成功，该回执成为本方案工序唯一对外生效凭据"


def _invalidate(receipt: dict[str, Any], reason: str) -> tuple[dict[str, Any], str]:
    receipt["status"] = "已失效"
    receipt["pending"] = False
    receipt["失效时间"] = stamp()
    receipt["失效原因"] = reason
    return receipt, reason


def issue_internal_receipt(plan: dict[str, Any], approver: str) -> tuple[Optional[dict[str, Any]], str]:
    """管养单位内部批准方案时，同步落一份内部批准回执。"""
    plan_no = str(plan.get("方案编号", ""))
    process = PLAN_PROCESS
    if effective_receipts(plan_no, process):
        return None, "该方案工序已有对外生效的批准回执，不能重复批准"
    defect_no = str(plan.get("对应病害", ""))
    bridge_name = bridge_of_defect(defect_no)
    owner = owner_of_bridge(bridge_name)
    rows = store.rows(APPROVAL_MODULE)
    receipt = _new_receipt(
        plan_no=plan_no, process=process, defect_no=defect_no, bridge_name=bridge_name,
        approver=approver, source="内部批准", owner=owner, delegation_no="",
    )
    receipt["status"] = "已生效"
    receipt["pending"] = False
    receipt["受理时间"] = stamp()
    receipt["生效时间"] = stamp()
    rows.append(receipt)
    return receipt, "内部批准回执已生效"


def _new_receipt(*, plan_no, process, defect_no, bridge_name, approver, source, owner, delegation_no):
    rows = store.rows(APPROVAL_MODULE)
    next_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
    next_seq = max((int(str(r.get("批准编号", "0")).split("-")[-1]) for r in rows
                    if str(r.get("批准编号", "")).startswith("RAPP-")), default=0) + 1
    return {
        "id": next_id,
        "status": "受理中",
        "pending": True,
        "abnormal": False,
        "批准编号": f"RAPP-{next_seq:03d}",
        "委托编号": delegation_no,
        "管养单位": owner,
        "方案编号": plan_no,
        "病害编号": defect_no,
        "对应桥梁": bridge_name,
        "审批工序": process,
        "审批人": approver,
        "批准来源": source,
        "受理时间": "",
        "生效时间": "",
        "失效时间": "",
        "失效原因": "",
    }


def _mark_plan_approved(plan_no: str) -> None:
    plan = find_plan(plan_no)
    if plan is not None and plan.get("status") != "已批准":
        plan["status"] = "已批准"
        plan["pending"] = False
        plan["方案状态"] = "已批准"


# --------------------------------------------------------------------------- #
# 病害「制定方案」核对
# --------------------------------------------------------------------------- #
def check_defect_approval(defect_no: str) -> dict[str, Any]:
    """病害经办人点「制定方案」时的批准核对结果。"""
    defect = find_defect(defect_no)
    if defect is None:
        return {"ok": False, "message": f"病害 {defect_no} 不存在", "defect_id": defect_no}

    bridge_name = str(defect.get("对应桥梁", ""))
    owner = owner_of_bridge(bridge_name)
    plans = [
        p for p in store.rows(REPAIR_MODULE)
        if p.get("对应病害") == defect_no
    ]
    plan_checks = []
    all_usable: list[dict[str, Any]] = []

    for plan in plans:
        plan_no = str(plan.get("方案编号", ""))
        process = PLAN_PROCESS
        effective = effective_receipts(plan_no, process)
        verified: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for receipt in effective:
            ok, reason = verify_receipt(receipt)
            (verified if ok else rejected).append({
                "批准编号": receipt.get("批准编号"),
                "审批人": receipt.get("审批人"),
                "批准来源": receipt.get("批准来源"),
                "委托编号": receipt.get("委托编号"),
                "核对结果": "通过" if ok else "不通过",
                "说明": reason,
            })
            if ok:
                all_usable.append(receipt)
        pending = [
            r for r in store.rows(APPROVAL_MODULE)
            if r.get("方案编号") == plan_no
            and r.get("审批工序") == process
            and r.get("status") == "受理中"
        ]
        plan_checks.append({
            "方案编号": plan_no,
            "方案状态": plan.get("status"),
            "审批工序": process,
            "可执行批准": verified,
            "核对不通过": rejected,
            "受理中请求": [
                {
                    "批准编号": r.get("批准编号"),
                    "审批人": r.get("审批人"),
                    "委托编号": r.get("委托编号"),
                }
                for r in pending
            ],
        })

    # 下一步该找谁签字
    next_approvers = _next_approvers(owner, plans, bridge_name)
    executable = bool(all_usable)
    if executable:
        message = "存在身份与范围核对通过的生效批准，可执行制定方案"
    else:
        message = "该病害尚无核对通过的生效批准，暂不能制定方案"
    return {
        "ok": True,
        "defect_id": defect_no,
        "病害编号": defect_no,
        "对应桥梁": bridge_name,
        "管养单位": owner,
        "可执行": executable,
        "message": message,
        "方案核对": plan_checks,
        "可采用回执": [
            {
                "批准编号": r.get("批准编号"),
                "方案编号": r.get("方案编号"),
                "审批工序": r.get("审批工序"),
                "审批人": r.get("审批人"),
                "批准来源": r.get("批准来源"),
                "委托编号": r.get("委托编号"),
                "生效时间": r.get("生效时间"),
            }
            for r in all_usable
        ],
        "下一步审批人": next_approvers,
    }


def _next_approvers(owner: str, plans: list[dict[str, Any]], bridge_name: str) -> list[dict[str, Any]]:
    approvers: list[dict[str, Any]] = []
    for plan in plans:
        plan_no = str(plan.get("方案编号", ""))
        process = PLAN_PROCESS
        active = active_delegations_for(owner, plan_no, process)
        if active:
            for d in active:
                approvers.append({
                    "方案编号": plan_no,
                    "审批工序": process,
                    "审批人": d.get("外协审批人"),
                    "身份": "外协审批人",
                    "委托编号": d.get("委托编号"),
                    "授权截止": d.get("授权截止"),
                })
        else:
            approvers.append({
                "方案编号": plan_no,
                "审批工序": process,
                "审批人": owner,
                "身份": "管养单位内部审批",
                "委托编号": "",
                "授权截止": "",
            })
    return approvers
