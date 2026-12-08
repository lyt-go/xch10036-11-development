"""外协审批交接 API：委托受理、批准接续/断线重试、病害办理前的批准核对。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import approval
from app.store import store

router = APIRouter(prefix="/api/approval", tags=["外协审批交接"])


class AcceptPayload(BaseModel):
    delegation_no: str = Field(alias="委托编号")
    approver: str = Field(alias="外协审批人")
    plan_no: str = Field(alias="方案编号")
    process: str = Field(alias="审批工序")
    defect_no: str = Field(alias="病害编号")
    bridge_name: str = Field(alias="对应桥梁")

    model_config = {"populate_by_name": True}


@router.post("/accept", response_model=ActionResult)
def accept_external(payload: AcceptPayload) -> ActionResult:
    """外协审批人在授权期限内受理一张批准请求，生成「受理中」回执。"""
    with store.edit(approval.APPROVAL_MODULE):
        receipt, message = approval.accept_external_request(
            delegation_no=payload.delegation_no,
            approver=payload.approver,
            plan_no=payload.plan_no,
            process=payload.process,
            defect_no=payload.defect_no,
            bridge_name=payload.bridge_name,
        )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


@router.get("/defect/{defect_no}/check")
def defect_approval_check(defect_no: str) -> dict[str, Any]:
    """病害经办人点「制定方案」前核对：是否已有可执行批准、欠签找谁。"""
    result = approval.check_defect_approval(defect_no)
    if not result.get("ok"):
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/receipt/{receipt_no}")
def receipt_status(receipt_no: str) -> dict[str, Any]:
    """断线重试前确认原批准是否已成为实际生效凭据。"""
    receipt = approval.find_receipt(receipt_no)
    if receipt is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"批准回执 {receipt_no} 不存在")
    ok, reason = approval.verify_receipt(receipt)
    return {
        "批准编号": receipt.get("批准编号"),
        "status": receipt.get("status"),
        "方案编号": receipt.get("方案编号"),
        "审批工序": receipt.get("审批工序"),
        "审批人": receipt.get("审批人"),
        "批准来源": receipt.get("批准来源"),
        "委托编号": receipt.get("委托编号"),
        "可作为生效凭据": ok and receipt.get("status") == "已生效",
        "核对说明": reason,
        "失效原因": receipt.get("失效原因", ""),
    }
