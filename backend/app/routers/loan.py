"""巡展批量调拨路由：策展人成组调拨，作品创作台逐件交接。

路由层只做参数接收与 HTTP 状态映射，全部业务判断在 services/loan_transfer.py。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import loan_transfer

router = APIRouter(prefix="/api/loan", tags=["巡展调拨"])


class BatchPayload(BaseModel):
    exhibition_id: int
    artifact_ids: list[int] = Field(default_factory=list)


class NoteIdPayload(BaseModel):
    note_id: int


class SupplementPayload(BaseModel):
    note_id: int
    replacement_artifact_id: int


def _raise_if_failed(result: dict[str, Any]) -> dict[str, Any]:
    if not result.get("ok"):
        # 业务拒绝（冲突/状态不符）统一 400，消息保留中文可读原因。
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail=result.get("message", "操作被业务规则拒绝"))
    return result


@router.get("/artifacts")
def get_artifacts() -> dict[str, Any]:
    """实物台账：每件实物的编号与当前持有方。"""
    return {"items": loan_transfer.list_artifacts()}


@router.get("/exhibitions")
def get_exhibitions() -> dict[str, Any]:
    """可发起巡展调拨的展览及其展期。"""
    return {"items": loan_transfer.list_exhibitions()}


@router.post("/batches")
def submit_batch(payload: BatchPayload) -> dict[str, Any]:
    """策展人按借展展品清单成组提交批量调拨（同清单重传幂等）。"""
    result = loan_transfer.submit_batch(payload.exhibition_id, payload.artifact_ids)
    return _raise_if_failed(result)


@router.get("/batches")
def get_batches() -> dict[str, Any]:
    """全部批量调拨单及其逐件交接签单。"""
    return {"items": loan_transfer.list_batches()}


@router.get("/notes")
def get_notes(status: str | None = None) -> dict[str, Any]:
    """作品创作台：逐件交接签单工作台，可按状态筛选。"""
    return {"items": loan_transfer.list_notes(status)}


@router.post("/notes/{note_id}/deliver")
def deliver(note_id: int) -> dict[str, Any]:
    """创作台凭签单交付实物（待交付 → 在途）。"""
    return _raise_if_failed(loan_transfer.deliver_note(note_id))


@router.post("/notes/{note_id}/receive")
def receive(note_id: int) -> dict[str, Any]:
    """场馆当日收件确认（在途 → 已签收）；已签收件凭原编号幂等。"""
    return _raise_if_failed(loan_transfer.receive_note(note_id))


@router.post("/notes/{note_id}/return")
def return_artifact(note_id: int) -> dict[str, Any]:
    """退回单件实物，仅解除该件在途安排。"""
    return _raise_if_failed(loan_transfer.return_note(note_id))


@router.post("/notes/supplement")
def supplement(payload: SupplementPayload) -> dict[str, Any]:
    """退回后补件，沿用原交接凭据编号。"""
    return _raise_if_failed(
        loan_transfer.supplement_note(payload.note_id, payload.replacement_artifact_id)
    )
