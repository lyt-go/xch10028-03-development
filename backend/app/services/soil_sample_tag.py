"""土样采集 -- 发掘过程中的土壤样品采集与管理。上游依赖地层记录，下游供测年鉴定引用。"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.store import store


class SoilSampleTagService(BaseModuleService):
    MODULE = "soil_sample_tag"
    ENTITY = "土样档案"
    LIST_FIELDS = ["样品编号", "样袋编号", "取样探方", "取样层位", "取样目的", "取样方法", "取样人", "取样日期", "备注说明"]
    REQUIRED_FIELDS = ["样品编号", "取样探方", "取样层位"]
    STATUS_ORDER = ["待取样", "已取样", "已送检", "已分析"]
    ACTION_RULES = {"登记样品": "已取样", "送检分析": "已送检", "记录结果": "已分析"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "取样层位"
    LINK_TARGET = "stratum_record"
    LINK_TARGET_FIELD = "层位编号"
    CROSS_CHECK = [
        {"actions": ["登记样品"], "module": "stratum_record",
         "link_field": "取样层位", "target_field": "层位编号",
         "require_statuses": ["已记录", "已复核"], "require_exists": True},
    ]

    def sample_dating_pipeline(self, sample_id: int) -> dict[str, Any]:
        """土样到测年的完整链路追踪。"""
        entry = store.find(self.MODULE, sample_id)
        if entry is None:
            return {"ok": False, "message": f"土样 {sample_id} 不存在"}
        sample_code = entry.get("样品编号", "")
        dating_tests = [r for r in store.rows("dating_test")
                        if str(r.get("送检样品", "")) == sample_code]
        return {
            "ok": True, "sample": entry,
            "dating_tests": [{"id": d["id"], "method": d.get("测年方法"),
                              "result": d.get("测年结果"), "error": d.get("误差范围"),
                              "status": d.get("status")}
                             for d in dating_tests],
            "has_result": any(d.get("status") == "已确认" for d in dating_tests),
        }