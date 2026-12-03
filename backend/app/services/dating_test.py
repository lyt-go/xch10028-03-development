"""测年鉴定 -- 样品年代测定与管理。上游依赖土样采集，结果用于地层年代标注。"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.store import store


class DatingTestService(BaseModuleService):
    MODULE = "dating_test"
    ENTITY = "测年记录"
    LIST_FIELDS = ["送检样品", "实验编号", "样袋编号", "取样层位", "测年方法", "测年结果",
                   "区间下限BP", "区间上限BP", "误差范围", "置信区间", "可信级别",
                   "检测机构", "检测日期", "报告批次", "备注说明"]
    REQUIRED_FIELDS = ["送检样品", "测年方法", "测年结果"]
    STATUS_ORDER = ["待送检", "已送检", "已出结果", "已确认"]
    ACTION_RULES = {"送检测试": "已送检", "记录结果": "已出结果", "确认年代": "已确认"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "送检样品"
    LINK_TARGET = "soil_sample_tag"
    LINK_TARGET_FIELD = "样品编号"
    CROSS_CHECK = [
        {"actions": ["送检测试"], "module": "soil_sample_tag",
         "link_field": "送检样品", "target_field": "样品编号",
         "require_statuses": ["已取样", "已送检"], "require_exists": True},
    ]

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        """测年动作沿用基类流转；失败的跨模块/状态校验以 ok=False 回执返回。"""
        try:
            return super().run_action(entry_id, action)
        except Exception as exc:  # 领域规则异常统一转成业务回执，避免 500
            return None, str(getattr(exc, "message", exc))

    def dating_summary(self) -> dict[str, Any]:
        """测年汇总：按方法和结果状态统计。"""
        rows = store.rows(self.MODULE)
        by_method = {}
        for r in rows:
            m = r.get("测年方法", "未知")
            by_method[m] = by_method.get(m, 0) + 1
        return {
            "ok": True, "total": len(rows),
            "confirmed": sum(1 for r in rows if r.get("status") == "已确认"),
            "by_method": by_method,
            "method_distribution": [{"method": k, "count": v} for k, v in by_method.items()],
        }