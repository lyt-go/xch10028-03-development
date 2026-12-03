"""地层记录 -- 探方内各层位的地层描述。上游依赖探方布设，下游供遗物登记和土样采集引用。

地层剖面的年代发布不再直接写单一年代，而是委托年代比对服务出具
「地层年代解释单」，由解释单关联两份实验、复测单与引用编号。
"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.store import store


class StratumRecordService(BaseModuleService):
    MODULE = "stratum_record"
    ENTITY = "地层档案"
    LIST_FIELDS = ["所属探方", "层位编号", "土层描述", "包含物特征", "土质土色", "层厚数据", "记录人", "备注说明"]
    REQUIRED_FIELDS = ["所属探方", "层位编号", "土层描述"]
    STATUS_ORDER = ["待记录", "已记录", "已复核", "需补充"]
    ACTION_RULES = {"确认层位": "已记录", "提交复核": "已复核", "补充信息": "需补充"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "所属探方"
    LINK_TARGET = "trench_layout"
    LINK_TARGET_FIELD = "探方编号"
    CROSS_CHECK = [
        {"actions": ["确认层位", "提交复核"], "module": "trench_layout",
         "link_field": "所属探方", "target_field": "探方编号",
         "require_statuses": ["已布设", "发掘中"], "require_exists": True},
    ]

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        """地层剖面发布动作：必须凭地层年代解释单办理（见 dating_comparison）。"""
        if action == "发布年代解释单":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            # 延迟导入避免服务包初始化顺序上的循环依赖。
            from app.services.dating_comparison import (
                DomainError,
                dating_comparison_service,
            )
            try:
                result = dating_comparison_service.publish(
                    str(entry.get("层位编号", "")), actor="地层剖面办"
                )
            except DomainError as exc:
                return None, exc.message
            with store.edit(self.MODULE):
                current = store.find(self.MODULE, entry_id)
                if current is not None:
                    citation = result.get("citation") or {}
                    current["published_sheet_code"] = (result.get("sheet") or {}).get("sheet_code")
                    current["published_citation_code"] = citation.get("citation_code")
                    current["dating_publish_message"] = result.get("message", "")
            return store.find(self.MODULE, entry_id), result["message"]
        return super().run_action(entry_id, action)

    def stratum_profile(self, trench_code: str = "") -> dict[str, Any]:
        """地层柱状图数据：按深度排序并附加包含物、土样与年代解释状态。"""
        from app.services.dating_comparison import dating_comparison_service

        strata = store.rows(self.MODULE)
        if trench_code:
            strata = [s for s in strata if str(s.get("所属探方", "")) == trench_code]
        result = []
        for s in strata:
            stratum_code = s.get("层位编号", "")
            artifacts = [r for r in store.rows("artifact_register")
                         if str(r.get("出土层位", "")) == stratum_code]
            samples = [r for r in store.rows("soil_sample_tag")
                       if str(r.get("取样层位", "")) == stratum_code]
            try:
                dating_badge = dating_comparison_service.badge_for(stratum_code)
            except Exception:
                dating_badge = None
            result.append({
                "id": s["id"], "code": stratum_code,
                "trench": s.get("所属探方", ""),
                "description": s.get("土层描述", ""),
                "soil_color": s.get("土质土色", ""),
                "thickness": s.get("层厚数据", ""),
                "inclusions": s.get("包含物特征", ""),
                "recorder": s.get("记录人", ""),
                "status": s.get("status", ""),
                "artifact_count": len(artifacts),
                "sample_count": len(samples),
                "artifacts": [{"id": a["id"], "name": a.get("器物名称"), "type": a.get("遗物类型")} for a in artifacts[:5]],
                "samples": [{"id": sp["id"], "code": sp.get("样品编号"), "purpose": sp.get("取样目的")} for sp in samples[:3]],
                "dating": dating_badge,
            })
        return {"ok": True, "profile": result, "count": len(result)}
