"""年代比对视图接口：同袋区间比对、解释单发布、复测单、引用回查与读者取件。

路由同时挂载在 /api/dating-comparison 与 /api/dating_comparison 两个前缀下，
便于按前端 kebab-case 或后端模块 snake_case 约定访问。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.services.dating_comparison import (
    DomainError,
    dating_comparison_service as svc,
)

router = APIRouter(tags=["年代比对"])


class SupplementPayload(BaseModel):
    stratum_code: str = "STRA-0061"
    bag_code: str = "LAB-612"
    lab: str
    source_name: str | None = None
    method: str = "碳十四(AMS)"
    lower_bp: int
    upper_bp: int
    confidence: str = "95%"
    confidence_label: str | None = None
    experiment_code: str | None = None
    result_text: str | None = None
    note: str | None = None
    test_date: str | None = None
    report_batch: str | None = None
    actor: str = "第二实验室补报"


class PublishPayload(BaseModel):
    stratum_code: str = "STRA-0061"
    actor: str = "地层剖面办"
    note: str | None = None
    new_version: bool = False


class ConcludePayload(BaseModel):
    lab: str
    source_name: str | None = None
    method: str = "碳十四(AMS)复测"
    lower_bp: int
    upper_bp: int
    confidence: str = "95%"
    confidence_label: str | None = None
    experiment_code: str | None = None
    result_text: str | None = None
    conclusion: str | None = None
    note: str | None = None
    error_range: str | None = None
    actor: str = "测年组"


class ActorPayload(BaseModel):
    actor: str = "测年组"


def _error(exc: DomainError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "code": exc.code, "message": exc.message},
    )


@router.get("")
def index(stratum: str = "STRA-0061") -> dict[str, Any]:
    """年代比对视图总览（默认 STRA-0061 / LAB-612 场景）。"""
    try:
        return svc.overview(stratum)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/strata")
def strata_index() -> dict[str, Any]:
    return {"ok": True, "strata": svc.strata_index()}


@router.get("/overview")
def overview(stratum: str = "STRA-0061") -> dict[str, Any]:
    try:
        return svc.overview(stratum)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/compare")
def compare(stratum: str = "STRA-0061") -> dict[str, Any]:
    """核心比对入口：按（样袋编号, 取样层位）归集两份实验区间。"""
    try:
        return svc.build_comparison(stratum)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/compare/{stratum_code}")
def compare_by_code(stratum_code: str) -> dict[str, Any]:
    try:
        return svc.build_comparison(stratum_code)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.post("/supplement")
def supplement(payload: SupplementPayload) -> dict[str, Any]:
    try:
        return svc.supplement_interval(payload.model_dump())
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.post("/publish")
def publish(payload: PublishPayload) -> dict[str, Any]:
    try:
        return svc.publish(
            payload.stratum_code,
            actor=payload.actor,
            note_text=payload.note,
            new_version=payload.new_version,
        )
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/sheets")
def list_sheets() -> dict[str, Any]:
    return {"ok": True, "items": svc.list_sheets(), "total": len(svc.list_sheets())}


@router.get("/sheets/{sheet_id}")
def get_sheet(sheet_id: int) -> dict[str, Any]:
    sheet = svc.find_sheet(sheet_id)
    if sheet is None:
        return JSONResponse(status_code=404,
                             content={"ok": False, "code": "SHEET_NOT_FOUND",
                                      "message": f"地层年代解释单 {sheet_id} 不存在"})
    return {"ok": True, "sheet": svc.sheet_dto(sheet)}


@router.post("/sheets/{sheet_id}/retest")
def issue_retest(sheet_id: int, payload: ActorPayload | None = Body(default=None)) -> dict[str, Any]:
    try:
        return svc.issue_retest(sheet_id, actor=payload.actor if payload else "测年组调度")
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/retest-orders")
def list_orders(stratum: str | None = None) -> dict[str, Any]:
    items = svc.list_orders(stratum)
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/retest-orders/{order_id}")
def get_order(order_id: int) -> dict[str, Any]:
    order = svc.find_order(order_id)
    if order is None:
        return JSONResponse(status_code=404,
                             content={"ok": False, "code": "ORDER_NOT_FOUND",
                                      "message": f"复测单 {order_id} 不存在"})
    return {"ok": True, "order": svc.order_dto(order)}


@router.post("/retest-orders/{order_id}/accept")
def accept_order(order_id: int, payload: ActorPayload | None = Body(default=None)) -> dict[str, Any]:
    try:
        return svc.accept_order(order_id, actor=payload.actor if payload else "测年组")
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.post("/retest-orders/{order_id}/conclude")
def conclude_order(order_id: int, payload: ConcludePayload) -> dict[str, Any]:
    try:
        return svc.conclude_order(order_id, payload.model_dump(), actor=payload.actor)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/citations")
def list_citations(stratum: str | None = None) -> dict[str, Any]:
    items = svc.list_citations(stratum)
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/citations/{citation_code}")
def get_citation(citation_code: str) -> dict[str, Any]:
    try:
        return svc.get_citation(citation_code)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/reader/{stratum_code}")
def reader_view(stratum_code: str) -> dict[str, Any]:
    try:
        return svc.reader_view(stratum_code)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]


@router.get("/interpretation-map/{stratum_code}")
def interpretation_map(stratum_code: str) -> dict[str, Any]:
    try:
        return svc.interpretation_map(stratum_code, raise_on_gated=True)
    except DomainError as exc:
        return _error(exc)  # type: ignore[return-value]
