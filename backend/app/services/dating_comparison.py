"""年代比对领域服务。

按「同一样袋 + 同一取样层位」比对两个实验室的测年区间，为地层剖面出具
「地层年代解释单」：

* 可比实验必须归属目标层位的原样袋；相邻层同编号样袋及其实验一律排除；
* 两个同级可信区间不相交时，解释单保留各自区间与实验来源，
  绝不生成已经确定的单个年代（determined_age 恒为 None）；
* 剖面发布接口以解释单为依据，发布时生成带原引用编号的剖面说明版本，
  并关联参与比对的两份实验；
* 按解释单开出的复测单沿原样袋保存核来历；复测结论另记所用实验，
  不覆盖两家原始实验，也不改写已发布的旧引用说明。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

TARGET_STRATUM = "STRA-0061"
TARGET_BAG = "LAB-612"
RESULT_STATUSES = {"已出结果", "已确认"}


class DomainError(Exception):
    """可映射为 HTTP 状态码的领域错误。"""

    def __init__(self, message: str, status_code: int = 400, code: str = "DOMAIN_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(module)), default=0) + 1


def parse_interval(row: dict[str, Any]) -> tuple[int, int] | None:
    """从结构化字段或结果文本解析 BP 区间，返回 (较小值, 较大值)。"""
    lower = row.get("区间下限BP")
    upper = row.get("区间上限BP")
    if lower not in (None, "") and upper not in (None, ""):
        try:
            a, b = int(float(str(lower))), int(float(str(upper)))
            return min(a, b), max(a, b)
        except (TypeError, ValueError):
            pass
    text = " ".join(
        str(row.get(field, "") or "")
        for field in ("测年结果", "备注说明", "实验来源")
    )
    match = re.search(r"(\d{3,5})\s*[–—\-~至到]+\s*(\d{3,5})\s*BP", text, re.IGNORECASE)
    if match:
        a, b = int(match.group(1)), int(match.group(2))
        return min(a, b), max(a, b)
    match = re.search(r"距今\s*(\d{4,5})\s*[±+]\s*(\d{2,4})", text)
    if match:
        base, err = int(match.group(1)), int(match.group(2))
        return base - err, base + err
    return None


def confidence_percent(row: dict[str, Any]) -> float | None:
    for field in ("置信水平", "可信级别", "置信区间"):
        value = row.get(field)
        if value in (None, ""):
            continue
        if isinstance(value, (int, float)):
            return float(value)
        match = re.search(r"(\d+(?:\.\d+)?)\s*%", str(value))
        if match:
            return float(match.group(1))
    return None


def range_label(interval: tuple[int, int] | None, ascii_dash: bool = True) -> str | None:
    if interval is None:
        return None
    dash = "-" if ascii_dash else "–"
    return f"{interval[0]}{dash}{interval[1]} BP"


class DatingComparisonService:
    """年代比对 / 解释单 / 复测单 / 剖面引用的全部业务规则。"""

    # ------------------------------------------------------------------ 读取

    def find_stratum(self, stratum_code: str) -> dict[str, Any] | None:
        code = str(stratum_code or "").strip()
        return next(
            (row for row in store.rows("stratum_record")
             if str(row.get("层位编号", "")) == code),
            None,
        )

    def find_sheet(self, sheet_id: int) -> dict[str, Any] | None:
        return store.find("dating_sheet", int(sheet_id))

    def find_order(self, order_id: int) -> dict[str, Any] | None:
        return store.find("retest_order", int(order_id))

    def strata_index(self) -> list[dict[str, Any]]:
        """地层选择器数据：每层附带样袋、比对状态与最新引用编号。"""
        result = []
        for stratum in store.rows("stratum_record"):
            code = str(stratum.get("层位编号", ""))
            comparison = self.build_comparison(code)
            latest_citation = self.latest_citation(code)
            latest_sheet = self.latest_sheet(code)
            result.append({
                "id": stratum.get("id"),
                "stratum_code": code,
                "trench_code": stratum.get("所属探方", ""),
                "description": stratum.get("土层描述", ""),
                "status": stratum.get("status", ""),
                "bag_codes": comparison["bag_codes"],
                "comparable_count": len(comparison["comparable"]),
                "relation": comparison["relation"],
                "verdict": comparison["verdict"],
                "citation_code": latest_citation.get("引用编号") if latest_citation else None,
                "sheet_code": latest_sheet.get("sheet_code") if latest_sheet else None,
                "map_available": bool(latest_sheet and latest_sheet.get("conclusion")),
            })
        return result

    # ------------------------------------------------------------------ 比对

    def _bag_rows(self, stratum_code: str) -> list[dict[str, Any]]:
        return [
            row for row in store.rows("soil_sample_tag")
            if str(row.get("取样层位", "")) == stratum_code
        ]

    def _experiment_dto(self, row: dict[str, Any]) -> dict[str, Any]:
        interval = parse_interval(row)
        percent = confidence_percent(row)
        code = row.get("实验编号") or f"DT-{row.get('id')}"
        return {
            "id": row.get("id"),
            "experiment_code": code,
            "bag_code": row.get("样袋编号") or row.get("送检样品"),
            "stratum_code": row.get("取样层位") or None,
            "lab": row.get("检测机构") or row.get("实验来源") or "",
            "source_name": row.get("实验来源") or row.get("检测机构") or "",
            "method": row.get("测年方法", ""),
            "result_text": row.get("测年结果", ""),
            "interval_bp": (
                {"lower": interval[0], "upper": interval[1],
                 "range_text": range_label(interval), "range_display": range_label(interval, False)}
                if interval else None
            ),
            "confidence": {
                "label": row.get("可信级别") or row.get("置信区间") or "",
                "percent": percent,
            },
            "test_date": row.get("检测日期", ""),
            "report_batch": row.get("报告批次", ""),
            "supplement": bool(row.get("补报")),
            "role": row.get("实验角色", "原始实验"),
            "status": row.get("status", ""),
            "remark": row.get("备注说明", ""),
        }

    def build_comparison(self, stratum_code: str) -> dict[str, Any]:
        """按层位解析原样袋，归集可比实验并计算区间关系。"""
        stratum = self.find_stratum(stratum_code)
        if stratum is None:
            raise DomainError(f"地层档案中不存在层位 {stratum_code}", 404, "STRATUM_NOT_FOUND")

        target_bags = self._bag_rows(stratum_code)
        bag_codes = sorted({
            str(bag.get("样品编号") or bag.get("样袋编号") or "").strip()
            for bag in target_bags
            if str(bag.get("样品编号") or bag.get("样袋编号") or "").strip()
        })

        # 同编号样袋在其他层位（典型陷阱：相邻层重号袋）。
        same_code_other_bags = [
            bag for bag in store.rows("soil_sample_tag")
            if str(bag.get("样品编号") or bag.get("样袋编号") or "") in bag_codes
            and str(bag.get("取样层位", "")) != stratum_code
        ]

        comparable: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []
        retest_experiments: list[dict[str, Any]] = []

        for test in store.rows("dating_test"):
            bag_code = str(test.get("样袋编号") or test.get("送检样品") or "").strip()
            if bag_code not in bag_codes:
                continue
            dto = self._experiment_dto(test)
            # 复测结论所用实验走复测单/解释图轨道，不属于两家原始实验室的区间比对。
            if test.get("实验角色") == "复测实验" or test.get("复测单号"):
                retest_experiments.append(dto)
                continue
            interval = parse_interval(test)
            layer = str(test.get("取样层位") or "").strip()

            if not layer:
                layers = {
                    str(bag.get("取样层位", ""))
                    for bag in store.rows("soil_sample_tag")
                    if str(bag.get("样品编号") or bag.get("样袋编号") or "") == bag_code
                }
                if len(layers) == 1:
                    layer = next(iter(layers))
                    dto["stratum_code"] = layer
                elif stratum_code in layers:
                    # 重号且实验未注明层位：不能擅自归到目标层。
                    excluded.append({
                        **dto,
                        "reason": f"样袋 {bag_code} 在多个层位存在同编号记录且实验未注明取样层位，无法沿原样袋核到 {stratum_code}，不参与本层比对",
                        "reason_code": "LAYER_UNRESOLVED",
                    })
                    continue
                else:
                    excluded.append({
                        **dto,
                        "reason": f"实验未注明取样层位，且 {bag_code} 同编号样袋不属于 {stratum_code}",
                        "reason_code": "LAYER_UNKNOWN",
                    })
                    continue

            if layer != stratum_code:
                adjacent = next(
                    (bag for bag in same_code_other_bags
                     if str(bag.get("取样层位", "")) == layer
                     and str(bag.get("样品编号") or bag.get("样袋编号") or "") == bag_code),
                    None,
                )
                excluded.append({
                    **dto,
                    "reason": (
                        f"同编号样袋 {bag_code} 取自相邻/其他层 {layer}"
                        f"（土样档案 id={adjacent.get('id') if adjacent else '?'}），"
                        f"按原样袋归属不能参与 {stratum_code} 的区间比对"
                    ),
                    "reason_code": "ADJACENT_LAYER_BAG",
                    "origin_stratum": layer,
                })
                continue

            if interval is None:
                excluded.append({
                    **dto,
                    "reason": "该实验尚无可解析的 BP 区间结果，不能进入区间比对",
                    "reason_code": "NO_INTERVAL",
                })
                continue

            if test.get("status") not in RESULT_STATUSES:
                excluded.append({
                    **dto,
                    "reason": f"实验状态为「{test.get('status')}」，尚未出具可比结果",
                    "reason_code": "RESULT_NOT_READY",
                })
                continue

            comparable.append(dto)

        # 区间关系判定（闭区间）。
        relation = "no_result"
        overlap = False
        gap_bp: int | None = None
        disjoint_pairs: list[dict[str, Any]] = []
        if len(comparable) == 1:
            relation = "single"
            overlap = True
        elif len(comparable) >= 2:
            intervals = [c["interval_bp"] for c in comparable]
            overlap = True
            for i in range(len(intervals)):
                for j in range(i + 1, len(intervals)):
                    a, b = intervals[i], intervals[j]
                    if a["upper"] < b["lower"] or b["upper"] < a["lower"]:
                        overlap = False
                        lo_side, hi_side = (a, b) if a["upper"] < b["lower"] else (b, a)
                        gap = hi_side["lower"] - lo_side["upper"]
                        if gap_bp is None or gap < gap_bp:
                            gap_bp = gap
                        disjoint_pairs.append({
                            "first": {"experiment_code": comparable[i]["experiment_code"],
                                      "range_text": a["range_text"]},
                            "second": {"experiment_code": comparable[j]["experiment_code"],
                                       "range_text": b["range_text"]},
                            "gap_bp": gap,
                        })
            relation = "disjoint" if not overlap else "overlapping"

        confidence_percents = {c["confidence"]["percent"] for c in comparable
                               if c["confidence"]["percent"] is not None}
        confidence_equal = len(confidence_percents) <= 1 and len(comparable) >= 2
        confidence_label = comparable[0]["confidence"]["label"] if comparable else ""

        verdict = self._verdict_text(relation, comparable, confidence_equal, gap_bp)
        determined_age: dict[str, Any] | None = None
        if relation == "single":
            only = comparable[0]["interval_bp"]
            determined_age = {
                "lower_bp": only["lower"], "upper_bp": only["upper"],
                "range_text": only["range_text"],
                "basis": "单一可比实验区间（仍保留实验来源，不作为跨实验室定论）",
            }
        # disjoint / overlapping 时 determined_age 保持 None：
        # 系统绝不把冲突区间压成一个已确定年代。

        bag_provenance = [self._bag_dto(bag) for bag in target_bags]
        return {
            "ok": True,
            "stratum_code": stratum_code,
            "stratum": {
                "id": stratum.get("id"),
                "stratum_code": stratum.get("层位编号"),
                "trench_code": stratum.get("所属探方", ""),
                "description": stratum.get("土层描述", ""),
                "soil_color": stratum.get("土质土色", ""),
                "thickness": stratum.get("层厚数据", ""),
                "recorder": stratum.get("记录人", ""),
                "status": stratum.get("status", ""),
                "remark": stratum.get("备注说明", ""),
            },
            "bag_codes": bag_codes,
            "bags": bag_provenance,
            "same_code_other_bags": [self._bag_dto(b) for b in same_code_other_bags],
            "comparable": comparable,
            "excluded": excluded,
            "retest_experiments": retest_experiments,
            "relation": relation,
            "overlap": overlap,
            "gap_bp": gap_bp,
            "disjoint_pairs": disjoint_pairs,
            "confidence_equal": confidence_equal,
            "confidence_label": confidence_label,
            "verdict": verdict,
            "determined_age": determined_age,
            "age_mark": self._age_mark(relation),
            "rule": "比对键为（样袋编号, 取样层位）；相邻层同编号样袋不参与本层比对；不相交区间保留双区间与来源，不生成确定单一年代。",
        }

    @staticmethod
    def _bag_dto(bag: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": bag.get("id"),
            "bag_code": bag.get("样品编号") or bag.get("样袋编号"),
            "sample_code": bag.get("样品编号"),
            "trench_code": bag.get("取样探方", ""),
            "stratum_code": bag.get("取样层位", ""),
            "purpose": bag.get("取样目的", ""),
            "method": bag.get("取样方法", ""),
            "sampler": bag.get("取样人", ""),
            "sampled_at": bag.get("取样日期", ""),
            "status": bag.get("status", ""),
            "remark": bag.get("备注说明", ""),
        }

    def _age_mark(self, relation: str) -> str:
        return {
            "disjoint": "年代不定：双区间并存（待复测）",
            "overlapping": "区间相容：保留各实验区间与来源",
            "single": "单一区间：按该实验来源标注",
            "no_result": "暂无可比区间",
        }.get(relation, "年代待比对")

    def _verdict_text(
        self,
        relation: str,
        comparable: list[dict[str, Any]],
        confidence_equal: bool,
        gap_bp: int | None,
    ) -> str:
        if relation == "no_result":
            return "本层原样袋下暂无可解析的测年区间，不能出具年代解释。"
        ranges = "、".join(c["interval_bp"]["range_text"] for c in comparable)
        sources = "；".join(f"{c['source_name'] or c['lab']}（{c['experiment_code']}）"
                            for c in comparable)
        conf = f"可信级别均为{comparable[0]['confidence']['label']}" if confidence_equal else "可信级别不完全一致"
        if relation == "disjoint":
            gap = f"，区间间隔约{gap_bp}年" if gap_bp is not None else ""
            return (
                f"两个可比区间不相交（{ranges}），{conf}{gap}；"
                f"参与实验：{sources}。解释单保留各自区间与实验来源，"
                f"不生成已经确定的单个年代，地层年代标注为「不定年代·双区间并存」，"
                f"须按解释单开出复测单核验原样袋。"
            )
        if relation == "overlapping":
            return (
                f"多个可比区间相交（{ranges}），{conf}；仍逐条保留区间与来源（{sources}），"
                f"不自动压成单一年代，可在解释单中并列呈现并结合层位关系判断。"
            )
        only = comparable[0]
        return (
            f"本层目前只有一个可比区间 {only['interval_bp']['range_text']}"
            f"（来源：{only['source_name'] or only['lab']}，{only['experiment_code']}）；"
            f"按该区间标注并保留实验来源，待第二实验室结果补报后再做同袋比对。"
        )

    # ------------------------------------------------------------------ 解释单

    def latest_sheet(self, stratum_code: str) -> dict[str, Any] | None:
        sheets = [s for s in store.rows("dating_sheet")
                  if str(s.get("stratum_code", "")) == stratum_code]
        return sheets[-1] if sheets else None

    def badge_for(self, stratum_code: str) -> dict[str, Any]:
        """地层柱状图上的年代解释状态徽标数据。"""
        comparison = self.build_comparison(stratum_code)
        sheet = self.latest_sheet(stratum_code)
        citation = self.latest_citation(stratum_code)
        return {
            "stratum_code": stratum_code,
            "relation": comparison["relation"],
            "age_mark": comparison["age_mark"],
            "comparable_count": len(comparison["comparable"]),
            "excluded_count": len(comparison["excluded"]),
            "latest_sheet_code": sheet.get("sheet_code") if sheet else None,
            "latest_citation_code": citation.get("引用编号") if citation else None,
            "retest_pending": bool(sheet and sheet.get("retest_order_ids") and not sheet.get("conclusion")),
            "map_available": bool(sheet and sheet.get("conclusion")),
        }

    def list_sheets(self) -> list[dict[str, Any]]:
        return [self.sheet_dto(s) for s in store.rows("dating_sheet")]

    def sheet_summary(self, sheet: dict[str, Any] | None) -> dict[str, Any] | None:
        if sheet is None:
            return None
        return {
            "id": sheet.get("id"),
            "sheet_code": sheet.get("sheet_code"),
            "stratum_code": sheet.get("stratum_code"),
            "trench_code": sheet.get("trench_code"),
            "bag_code": sheet.get("bag_code"),
            "status": sheet.get("status"),
            "age_mark": sheet.get("age_mark"),
            "relation": sheet.get("relation"),
            "retest_order_ids": sheet.get("retest_order_ids", []),
            "citation_codes": sheet.get("citation_codes", []),
            "has_conclusion": bool(sheet.get("conclusion")),
            "interpretation_map_available": bool(sheet.get("conclusion")),
        }

    def sheet_dto(self, sheet: dict[str, Any]) -> dict[str, Any]:
        orders = [self.order_dto(o) for o in store.rows("retest_order")
                  if o.get("id") in sheet.get("retest_order_ids", [])]
        citations = [
            self.note_ref(n) for n in store.rows("profile_note")
            if n.get("引用编号") in sheet.get("citation_codes", [])
        ]
        conclusion = sheet.get("conclusion")
        return {
            **sheet,
            "sheet_code": sheet.get("sheet_code"),
            "citation_codes": sheet.get("citation_codes", []),
            "retest_orders": orders,
            "citations": citations,
            "conclusion": conclusion,
            "interpretation_map_available": bool(conclusion),
        }

    @staticmethod
    def note_ref(note: dict[str, Any]) -> dict[str, Any]:
        """剖面说明的轻量引用（不反向内嵌解释单 DTO，避免对象环）。"""
        code = note.get("引用编号") or note.get("citation_code")
        return {
            "id": note.get("id"),
            "citation_code": code,
            "reference_code": code,
            "note_type": note.get("note_type"),
            "version": note.get("version"),
            "stratum_code": note.get("stratum_code"),
            "trench_code": note.get("trench_code"),
            "bag_code": note.get("bag_code"),
            "title": note.get("title"),
            "content": note.get("content"),
            "age_status": note.get("age_status"),
            "relation": note.get("relation"),
            "source_snapshot": note.get("source_snapshot", []),
            "retest_order_refs": note.get("retest_order_refs", []),
            "sheet_id": note.get("sheet_id"),
            "sheet_code": note.get("sheet_code"),
            "author": note.get("author"),
            "status": note.get("status"),
            "published_at": note.get("published_at"),
        }

    def publish(
        self,
        stratum_code: str,
        actor: str = "地层剖面办",
        note_text: str | None = None,
        *,
        new_version: bool = False,
    ) -> dict[str, Any]:
        """以年代解释单办理地层剖面年代发布。幂等：已有解释单时返回原单。"""
        comparison = self.build_comparison(stratum_code)
        if not comparison["comparable"]:
            raise DomainError(
                f"{stratum_code} 暂无可比测年区间，不能凭解释单发布剖面年代说明",
                409, "NO_COMPARABLE_INTERVAL",
            )

        existing = self.latest_sheet(stratum_code)
        if existing is not None and not new_version:
            # 幂等返回既有解释单与其最新引用，避免重复发布产生重复引用编号。
            latest_citation = self.latest_citation(stratum_code)
            return {
                "ok": True,
                "message": f"{stratum_code} 的地层年代解释单 {existing.get('sheet_code')} 已发布，无需重复办理",
                "sheet": self.sheet_dto(existing),
                "citation": self.note_dto(latest_citation) if latest_citation else None,
                "idempotent": True,
            }

        with store.edit("dating_sheet"):
            sheets = store.rows("dating_sheet")
            sheet_id = next_id("dating_sheet")
            seq = sum(1 for s in sheets if s.get("stratum_code") == stratum_code) + 1
            sheet_code = f"JSD-{stratum_code}-{today_text().replace('-', '')}-{seq:02d}"
            relation = comparison["relation"]
            status = "已发布-年代不定" if relation == "disjoint" else "已发布"
            sheet = {
                "id": sheet_id,
                "sheet_code": sheet_code,
                "stratum_code": stratum_code,
                "trench_code": comparison["stratum"]["trench_code"],
                "bag_code": comparison["bag_codes"][0] if comparison["bag_codes"] else TARGET_BAG,
                "title": f"{stratum_code} 地层年代解释单",
                "status": status,
                "age_mark": comparison["age_mark"],
                "relation": relation,
                "verdict": comparison["verdict"],
                "determined_age": None,  # 硬性规则：冲突/双区间时永不落定单一年代
                "comparison_snapshot": comparison,
                "experiment_ids": [c["id"] for c in comparison["comparable"]],
                "experiments": comparison["comparable"],
                "excluded": comparison["excluded"],
                "retest_order_ids": [],
                "citation_codes": [],
                "conclusion": None,
                "events": [{"at": now_text(), "action": "出具解释单并办理剖面年代发布",
                            "actor": actor, "note": comparison["age_mark"]}],
                "created_by": actor,
                "created_at": now_text(),
                "published_at": now_text(),
                "pending": relation != "single",
                "abnormal": relation == "disjoint",
            }
            sheets.append(sheet)

        citation = self._create_citation(sheet_id, sheet_code, comparison, actor, note_text)

        with store.edit("dating_sheet"):
            current = store.find("dating_sheet", sheet_id)
            if current is not None:
                current.setdefault("citation_codes", []).append(citation["引用编号"])

        # 把勘图组的待发草稿标记为已被正式引用编号替代（草稿内容保留）。
        with store.edit("profile_note"):
            for row in store.rows("profile_note"):
                if (row.get("note_type") == "待发说明"
                        and row.get("stratum_code") == stratum_code
                        and row.get("status") == "待发布"):
                    row["status"] = "已发布"
                    row["published_citation_code"] = citation["引用编号"]
                    row["published_at"] = now_text()
                    row["pending"] = False

        return {
            "ok": True,
            "message": f"已凭地层年代解释单 {sheet_code} 发布 {stratum_code} 剖面年代说明，引用编号 {citation['引用编号']}",
            "sheet": self.sheet_dto(store.find("dating_sheet", sheet_id) or sheet),
            "citation": self.note_dto(citation),
            "idempotent": False,
        }

    def _create_citation(
        self,
        sheet_id: int,
        sheet_code: str,
        comparison: dict[str, Any],
        actor: str,
        note_text: str | None,
    ) -> dict[str, Any]:
        with store.edit("profile_note"):
            notes = store.rows("profile_note")
            note_id = next_id("profile_note")
            versions = [
                int(n.get("version", 0) or 0)
                for n in notes
                if n.get("stratum_code") == comparison["stratum_code"]
                and n.get("note_type") == "已发布剖面说明"
            ]
            version = max(versions, default=0) + 1
            citation_code = f"CITE-{comparison['stratum_code']}-{today_text()[:4]}-{version:03d}"
            previous = None
            for note in notes:
                if (note.get("stratum_code") == comparison["stratum_code"]
                        and note.get("note_type") == "已发布剖面说明"):
                    if int(note.get("version", 0) or 0) == version - 1:
                        previous = note.get("引用编号")
            content = note_text or self.render_note_content(comparison, sheet_code)
            citation = {
                "id": note_id,
                "note_type": "已发布剖面说明",
                "草稿编号": None,
                "引用编号": citation_code,
                "citation_code": citation_code,
                "version": version,
                "previous_citation_code": previous,
                "stratum_code": comparison["stratum_code"],
                "trench_code": comparison["stratum"]["trench_code"],
                "bag_code": comparison["bag_codes"][0] if comparison["bag_codes"] else TARGET_BAG,
                "title": f"{comparison['stratum_code']} 地层剖面年代说明（解释单 {sheet_code}）",
                "content": content,
                "age_status": comparison["age_mark"],
                "age_mark": comparison["age_mark"],
                "relation": comparison["relation"],
                "determined_age": None,
                "source_snapshot": [
                    {
                        "experiment_id": c["id"],
                        "experiment_code": c["experiment_code"],
                        "lab": c["lab"],
                        "source_name": c["source_name"],
                        "method": c["method"],
                        "interval_bp": [c["interval_bp"]["lower"], c["interval_bp"]["upper"]]
                        if c["interval_bp"] else None,
                        "range_text": c["interval_bp"]["range_text"] if c["interval_bp"] else None,
                        "confidence": c["confidence"]["label"],
                    }
                    for c in comparison["comparable"]
                ],
                "excluded_snapshot": [
                    {"experiment_code": e.get("experiment_code"),
                     "lab": e.get("lab"), "reason": e.get("reason"),
                     "stratum_code": e.get("stratum_code")}
                    for e in comparison["excluded"]
                ],
                "sheet_id": sheet_id,
                "sheet_code": sheet_code,
                "retest_order_refs": [],
                "author": actor,
                "created_at": now_text(),
                "published_at": now_text(),
                "status": "已发布",
                "pending": False,
                "abnormal": comparison["relation"] == "disjoint",
            }
            notes.append(citation)
            return citation

    @staticmethod
    def render_note_content(comparison: dict[str, Any], sheet_code: str) -> str:
        """生成读者可见的剖面说明正文：双区间、来源、不定年代声明一应俱全。"""
        code = comparison["stratum_code"]
        trench = comparison["stratum"]["trench_code"]
        desc = comparison["stratum"]["description"]
        bag = comparison["bag_codes"][0] if comparison["bag_codes"] else TARGET_BAG
        lines = [
            f"【地层剖面年代说明 · 地层年代解释单 {sheet_code}】",
            f"层位：{code}（探方 {trench}；{desc}）。",
            f"比对原样袋：{bag}（取样层位 {code}，沿原样袋可核取样来历）。",
            f"比对规则：仅归集归属 {code} 原样袋的实验；相邻层同编号样袋不参与本层比对。",
            "参与比对的两份实验（可信级别相同）：",
        ]
        for idx, exp in enumerate(comparison["comparable"], start=1):
            interval = exp["interval_bp"]["range_text"] if exp["interval_bp"] else "区间待解析"
            conf = exp["confidence"]["label"] or "未注明"
            batch = f"（{exp['report_batch']}）" if exp.get("report_batch") else ""
            lines.append(
                f"{idx}. {exp['source_name'] or exp['lab']}｜{exp['method']}{batch}"
                f"｜实验编号 {exp['experiment_code']}｜区间 {interval}｜可信级别 {conf}。"
            )
        if comparison["excluded"]:
            lines.append("已排除的同编号样袋/实验：")
            for item in comparison["excluded"]:
                lines.append(f"· {item.get('experiment_code') or item.get('bag_code')}：{item['reason']}。")
        lines.append(f"比对结论：{comparison['verdict']}")
        if comparison["relation"] == "disjoint":
            lines.append(
                "读者提示：本说明提供的是注明「不定年代」的双区间结果，"
                "不代表任何一个已确定的单一年代；依据解释单开出的复测单结论另记所用实验，"
                "复测闭合前不提供确定年代的解释图。"
            )
        lines.append(f"本说明按引用编号发布，关联解释单 {sheet_code} 及参与比对的实验记录。")
        return "\n".join(lines)

    # ------------------------------------------------------------------ 复测单

    def issue_retest(self, sheet_id: int, actor: str = "测年组调度") -> dict[str, Any]:
        sheet = self.find_sheet(sheet_id)
        if sheet is None:
            raise DomainError(f"地层年代解释单 {sheet_id} 不存在", 404, "SHEET_NOT_FOUND")
        if sheet.get("conclusion"):
            raise DomainError("该解释单的复测已有结论，不能重复开出复测单", 409, "RETEST_CONCLUDED")

        comparison = sheet.get("comparison_snapshot") or self.build_comparison(sheet["stratum_code"])
        bag_code = sheet.get("bag_code") or (comparison.get("bag_codes") or [TARGET_BAG])[0]
        provenance = next(
            (b for b in comparison.get("bags", []) if b.get("bag_code") == bag_code),
            None,
        )
        conflict_ranges = [
            c["interval_bp"]["range_text"] for c in comparison.get("comparable", [])
            if c.get("interval_bp")
        ]

        with store.edit("retest_order"):
            orders = store.rows("retest_order")
            order_id = next_id("retest_order")
            seq = sum(1 for o in orders if o.get("sheet_id") == sheet_id) + 1
            order_code = f"FCD-{sheet['stratum_code']}-{seq:03d}"
            order = {
                "id": order_id,
                "order_code": order_code,
                "sheet_id": sheet_id,
                "sheet_code": sheet.get("sheet_code"),
                "stratum_code": sheet["stratum_code"],
                "trench_code": sheet.get("trench_code", ""),
                "bag_code": bag_code,
                "title": f"对原样袋 {bag_code}（{sheet['stratum_code']}）的年代复测单",
                "reason": (
                    f"解释单 {sheet.get('sheet_code')} 比对发现两个同级可信区间不相交"
                    f"（{' 与 '.join(conflict_ranges)}），按规则不得落定单一年代，"
                    f"须沿原样袋 {bag_code} 核来历后复测核验。"
                ),
                "conflict_intervals": conflict_ranges,
                "provenance": provenance or {},
                "requested_action": "测年组接手后沿原样袋核对封袋与取样层位，重新制样并以可靠方法复测，结论须注明所用实验",
                "assignee": "测年组",
                "status": "已开出",
                "timeline": [{
                    "at": now_text(), "action": "开出复测单", "actor": actor,
                    "note": f"由地层年代解释单 {sheet.get('sheet_code')} 触发，关联参与比对的两份实验",
                }],
                "result_experiment_id": None,
                "conclusion": None,
                "issued_at": now_text(),
                "pending": True,
                "abnormal": False,
            }
            orders.append(order)

        with store.edit("dating_sheet"):
            current = store.find("dating_sheet", sheet_id)
            if current is not None:
                current.setdefault("retest_order_ids", []).append(order_id)
                current["status"] = "复测中"
                current["pending"] = True
                current.setdefault("events", []).append({
                    "at": now_text(), "action": "按解释单触发复测", "actor": actor,
                    "note": f"开出复测单 {order_code}",
                })

        with store.edit("profile_note"):
            for note in store.rows("profile_note"):
                if note.get("sheet_id") == sheet_id and note.get("note_type") == "已发布剖面说明":
                    note.setdefault("retest_order_refs", []).append({
                        "order_id": order_id,
                        "order_code": order_code,
                        "status": "已开出",
                        "issued_at": now_text(),
                    })

        return {
            "ok": True,
            "message": f"已按解释单 {sheet.get('sheet_code')} 开出复测单 {order_code}，测年组可沿原样袋 {bag_code} 核来历",
            "order": self.order_dto(store.find("retest_order", order_id) or order),
            "sheet": self.sheet_dto(store.find("dating_sheet", sheet_id) or sheet),
        }

    def accept_order(self, order_id: int, actor: str = "测年组") -> dict[str, Any]:
        order = self.find_order(order_id)
        if order is None:
            raise DomainError(f"复测单 {order_id} 不存在", 404, "ORDER_NOT_FOUND")
        if order["status"] not in ("已开出", "测年组已接手"):
            raise DomainError(f"复测单当前状态为「{order['status']}」，不能接手", 409, "ORDER_BAD_STATE")
        with store.edit("retest_order"):
            current = store.find("retest_order", order_id)
            current["status"] = "测年组已接手"
            current.setdefault("timeline", []).append({
                "at": now_text(), "action": "测年组接手", "actor": actor,
                "note": f"已沿原样袋 {current.get('bag_code')} / {current.get('stratum_code')} 核对封袋来历",
            })
            current["pending"] = True
        return {"ok": True, "message": f"复测单 {order.get('order_code')} 已由测年组接手",
                "order": self.order_dto(store.find("retest_order", order_id))}

    def conclude_order(self, order_id: int, payload: dict[str, Any],
                       actor: str = "测年组") -> dict[str, Any]:
        order = self.find_order(order_id)
        if order is None:
            raise DomainError(f"复测单 {order_id} 不存在", 404, "ORDER_NOT_FOUND")
        if order.get("conclusion"):
            raise DomainError("该复测单已记录结论，复测结论不得覆盖；如需再测请另开复测单",
                              409, "ORDER_CONCLUDED")

        lower = payload.get("lower_bp")
        upper = payload.get("upper_bp")
        try:
            interval = (int(float(str(lower))), int(float(str(upper))))
            interval = (min(interval), max(interval))
        except (TypeError, ValueError):
            raise DomainError("复测结论必须给出有效的区间下限/上限 BP 数值", 422, "BAD_INTERVAL")

        lab = str(payload.get("lab") or "").strip()
        method = str(payload.get("method") or "碳十四(AMS)复测").strip()
        confidence = str(payload.get("confidence") or "95%").strip()
        experiment_code = str(payload.get("experiment_code") or
                              f"DT-RETEST-{order.get('order_code')}").strip()
        result_text = str(payload.get("result_text") or
                           f"复测区间{interval[0]}-{interval[1]} BP（{method}）").strip()
        conclusion_text = str(payload.get("conclusion") or payload.get("note") or "").strip()
        if not lab:
            raise DomainError("复测结论必须注明所用实验的实验室/来源", 422, "MISSING_LAB")

        # 复测结论另记为一条独立实验（不改动两家原始实验）。
        with store.edit("dating_test"):
            tests = store.rows("dating_test")
            experiment_id = next_id("dating_test")
            experiment = {
                "id": experiment_id,
                "送检样品": order.get("bag_code"),
                "实验编号": experiment_code,
                "样袋编号": order.get("bag_code"),
                "取样层位": order.get("stratum_code"),
                "测年方法": method,
                "测年结果": result_text,
                "误差范围": payload.get("error_range") or f"区间宽{interval[1] - interval[0]}年",
                "区间下限BP": interval[0],
                "区间上限BP": interval[1],
                "置信区间": confidence,
                "可信级别": payload.get("confidence_label") or confidence,
                "置信水平": confidence_percent({"可信级别": confidence}),
                "实验来源": payload.get("source_name") or "测年组复测实验室",
                "检测机构": lab,
                "检测日期": today_text(),
                "报告批次": "复测",
                "补报": False,
                "实验角色": "复测实验",
                "复测单号": order.get("order_code"),
                "备注说明": conclusion_text or f"复测单 {order.get('order_code')} 结论所用实验，独立记录。",
                "status": "已确认",
                "pending": False,
                "abnormal": False,
            }
            tests.append(experiment)

        used_experiment = self._experiment_dto(experiment)
        conclusion = {
            "text": conclusion_text or (
                f"复测采用 {lab} 的 {method}，所得区间 {range_label(interval)}"
                f"（可信级别 {confidence}）；结论另记所用实验 {experiment_code}。"
            ),
            "used_experiment": used_experiment,
            "experiment_id": experiment_id,
            "order_code": order.get("order_code"),
            "recorded_at": now_text(),
            "actor": actor,
        }

        with store.edit("retest_order"):
            current = store.find("retest_order", order_id)
            current["status"] = "已出结论"
            current["result_experiment_id"] = experiment_id
            current["conclusion"] = conclusion
            current["pending"] = False
            current.setdefault("timeline", []).append({
                "at": now_text(), "action": "记录复测结论", "actor": actor,
                "note": f"所用实验 {experiment_code}（{lab} {method}）：{range_label(interval)}",
            })

        sheet_id = order.get("sheet_id")
        with store.edit("dating_sheet"):
            sheet = store.find("dating_sheet", sheet_id)
            if sheet is not None:
                sheet["status"] = "复测已结论"
                sheet["conclusion"] = conclusion
                sheet["conclusion_experiment_id"] = experiment_id
                sheet["pending"] = False
                sheet["abnormal"] = False
                sheet.setdefault("events", []).append({
                    "at": now_text(), "action": "复测结论回填解释单", "actor": actor,
                    "note": f"解释图可依据复测实验 {experiment_code} 出具，原始双区间保留",
                })

        return {
            "ok": True,
            "message": f"复测结论已另记所用实验 {experiment_code}，解释单 {order.get('sheet_code')} 已可出具解释图",
            "order": self.order_dto(store.find("retest_order", order_id)),
            "experiment": used_experiment,
            "sheet": self.sheet_dto(store.find("dating_sheet", sheet_id)),
        }

    def order_dto(self, order: dict[str, Any]) -> dict[str, Any]:
        return {**order, "order_code": order.get("order_code"),
                "conclusion": order.get("conclusion")}

    def list_orders(self, stratum_code: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows("retest_order")
        if stratum_code:
            rows = [o for o in rows if o.get("stratum_code") == stratum_code]
        return [self.order_dto(o) for o in rows]

    # ------------------------------------------------------------------ 引用/读者

    def latest_citation(self, stratum_code: str) -> dict[str, Any] | None:
        notes = [
            n for n in store.rows("profile_note")
            if n.get("note_type") == "已发布剖面说明"
            and n.get("stratum_code") == stratum_code
        ]
        return notes[-1] if notes else None

    def list_citations(self, stratum_code: str | None = None) -> list[dict[str, Any]]:
        notes = store.rows("profile_note")
        if stratum_code:
            notes = [n for n in notes if n.get("stratum_code") == stratum_code]
        return [self.note_dto(n) for n in notes if n.get("note_type") == "已发布剖面说明"]

    def note_dto(self, note: dict[str, Any], *, include_sheet: bool = False) -> dict[str, Any]:
        code = note.get("引用编号") or note.get("citation_code")
        dto = {
            **note,
            "citation_code": code,
            "reference_code": code,
            "sheet": None,
        }
        if include_sheet and note.get("sheet_id"):
            dto["sheet"] = self.sheet_summary(self.find_sheet(note["sheet_id"]))
        return dto

    def get_citation(self, citation_code: str) -> dict[str, Any]:
        code = str(citation_code or "").strip()
        note = next(
            (n for n in store.rows("profile_note")
             if str(n.get("引用编号") or n.get("citation_code") or "") == code
             or str(n.get("引用编号") or n.get("citation_code") or "").casefold() == code.casefold()),
            None,
        )
        if note is None:
            raise DomainError(f"未按原引用编号 {code} 查回剖面说明", 404, "CITATION_NOT_FOUND")
        dto = self.note_dto(note, include_sheet=True)
        # 回查时附上当时出处对应的实验现状（冻结快照仍以 source_snapshot 为准）。
        dto["source_experiments_now"] = [
            self._experiment_dto(t) for t in store.rows("dating_test")
            if t.get("id") in {s.get("experiment_id") for s in note.get("source_snapshot", [])}
        ]
        dto["readback"] = {
            "citation_code": code,
            "retrieved_at": now_text(),
            "immutable": True,
            "note": "引用版本内容与来源快照按发布当时冻结；复测结论另记于复测单与新实验，不改写本说明。",
        }
        return {"ok": True, "citation": dto}

    def reader_view(self, stratum_code: str) -> dict[str, Any]:
        """读者取件：始终能拿到注明不定年代的双区间说明；解释图按复测状态门禁。"""
        comparison = self.build_comparison(stratum_code)
        citation = self.latest_citation(stratum_code)
        draft = next(
            (n for n in store.rows("profile_note")
             if n.get("note_type") == "待发说明" and n.get("stratum_code") == stratum_code),
            None,
        )
        sheet = self.latest_sheet(stratum_code)
        orders = self.list_orders(stratum_code)
        map_data = self.interpretation_map(stratum_code, raise_on_gated=False)
        return {
            "ok": True,
            "stratum_code": stratum_code,
            "published": citation is not None,
            "dual_interval_note": self.note_dto(citation) if citation else None,
            "draft_note": self.note_dto(draft) if draft else None,
            "age_mark": comparison["age_mark"],
            "relation": comparison["relation"],
            "verdict": comparison["verdict"],
            "intervals": [c["interval_bp"] for c in comparison["comparable"] if c.get("interval_bp")],
            "sources": [
                {"experiment_code": c["experiment_code"], "lab": c["lab"],
                 "method": c["method"], "range_text": c["interval_bp"]["range_text"] if c["interval_bp"] else None,
                 "confidence": c["confidence"]["label"]}
                for c in comparison["comparable"]
            ],
            "sheet": self.sheet_dto(sheet) if sheet else None,
            "retest_orders": orders,
            "interpretation_map": map_data,
        }

    def interpretation_map(self, stratum_code: str, *, raise_on_gated: bool = True) -> dict[str, Any]:
        sheet = self.latest_sheet(stratum_code)
        conclusion = sheet.get("conclusion") if sheet else None
        if not conclusion:
            message = (
                f"{stratum_code} 的双区间冲突尚未经复测结论闭合：读者可获取注明"
                f"「不定年代」的双区间剖面说明，但解释图需等复测结论（所用实验另记）后才可取。"
            )
            if raise_on_gated:
                raise DomainError(message, 409, "INTERPRETATION_MAP_PENDING")
            return {"available": False, "status": "RETEST_PENDING", "gate_reason": message,
                    "sheet_code": sheet.get("sheet_code") if sheet else None}

        used = conclusion["used_experiment"]
        original_tracks = []
        snapshot = sheet.get("comparison_snapshot", {}) if sheet else {}
        for exp in snapshot.get("comparable", []):
            if exp.get("interval_bp"):
                original_tracks.append({
                    "kind": "original_comparison",
                    "experiment_code": exp["experiment_code"],
                    "lab": exp["lab"],
                    "method": exp["method"],
                    "lower_bp": exp["interval_bp"]["lower"],
                    "upper_bp": exp["interval_bp"]["upper"],
                    "range_text": exp["interval_bp"]["range_text"],
                    "confidence": exp["confidence"]["label"],
                    "label": f"原始比对 {exp['experiment_code']}：{exp['interval_bp']['range_text']}",
                })
        map_data = {
            "available": True,
            "status": "READY",
            "stratum_code": stratum_code,
            "trench_code": sheet.get("trench_code", ""),
            "sheet_code": sheet.get("sheet_code"),
            "title": f"{stratum_code} 地层年代解释图（复测结论版）",
            "tracks": original_tracks + [{
                "kind": "retest_conclusion",
                "experiment_code": used["experiment_code"],
                "lab": used["lab"],
                "method": used["method"],
                "lower_bp": used["interval_bp"]["lower"] if used.get("interval_bp") else None,
                "upper_bp": used["interval_bp"]["upper"] if used.get("interval_bp") else None,
                "range_text": used["interval_bp"]["range_text"] if used.get("interval_bp") else None,
                "confidence": used["confidence"]["label"],
                "order_code": conclusion.get("order_code"),
                "label": f"复测结论（所用实验 {used['experiment_code']}）：{used['interval_bp']['range_text'] if used.get('interval_bp') else ''}",
                "adopted": True,
            }],
            "current_age": {
                "lower_bp": used["interval_bp"]["lower"] if used.get("interval_bp") else None,
                "upper_bp": used["interval_bp"]["upper"] if used.get("interval_bp") else None,
                "range_text": used["interval_bp"]["range_text"] if used.get("interval_bp") else None,
                "source_experiment_code": used["experiment_code"],
                "source_lab": used["lab"],
                "order_code": conclusion.get("order_code"),
            },
            "caveat": "两家原始实验室的不相交双区间作为比对记录保留；当前解释图依据复测结论所记实验绘制，不追溯改写原始区间与旧引用说明。",
            "conclusion_text": conclusion.get("text"),
            "recorded_at": conclusion.get("recorded_at"),
        }
        return map_data

    # ------------------------------------------------------------------ 补报

    def supplement_interval(self, payload: dict[str, Any]) -> dict[str, Any]:
        """登记第二实验室补报区间（也可用于任意同袋补充实验），返回最新比对。"""
        stratum_code = str(payload.get("stratum_code") or TARGET_STRATUM).strip()
        self.find_stratum(stratum_code)
        bag_code = str(payload.get("bag_code") or TARGET_BAG).strip()
        try:
            lower = int(float(str(payload["lower_bp"])))
            upper = int(float(str(payload["upper_bp"])))
        except (KeyError, TypeError, ValueError):
            raise DomainError("补报区间必须给出 lower_bp 与 upper_bp 数值", 422, "BAD_INTERVAL")
        lower, upper = min(lower, upper), max(lower, upper)
        lab = str(payload.get("lab") or "").strip()
        if not lab:
            raise DomainError("补报必须注明实验来源（实验室）", 422, "MISSING_LAB")
        method = str(payload.get("method") or "碳十四(AMS)").strip()
        confidence = str(payload.get("confidence") or "95%").strip()
        code = str(payload.get("experiment_code") or f"DT-{bag_code}-SUP-{today_text().replace('-', '')}").strip()

        # 幂等：同层同袋同编号（或同实验室同区间）的补报不重复落库。
        for existing in store.rows("dating_test"):
            if existing.get("实验编号") == code:
                comparison = self.build_comparison(stratum_code)
                return {"ok": True, "message": f"补报实验 {code} 已存在，未重复登记",
                        "experiment": self._experiment_dto(existing), "comparison": comparison,
                        "duplicated": True}
            iv = parse_interval(existing)
            if (str(existing.get("取样层位") or "") == stratum_code
                    and str(existing.get("样袋编号") or existing.get("送检样品") or "") == bag_code
                    and iv == (lower, upper)
                    and lab in str(existing.get("检测机构", ""))):
                comparison = self.build_comparison(stratum_code)
                return {"ok": True, "message": "相同区间与来源的补报已存在，未重复登记",
                        "experiment": self._experiment_dto(existing), "comparison": comparison,
                        "duplicated": True}

        with store.edit("dating_test"):
            tests = store.rows("dating_test")
            experiment_id = next_id("dating_test")
            experiment = {
                "id": experiment_id,
                "送检样品": bag_code,
                "实验编号": code,
                "样袋编号": bag_code,
                "取样层位": stratum_code,
                "测年方法": method,
                "测年结果": str(payload.get("result_text") or f"距今{lower}-{upper} BP（补报区间）"),
                "误差范围": payload.get("error_range") or f"区间宽{upper - lower}年",
                "区间下限BP": lower,
                "区间上限BP": upper,
                "置信区间": confidence,
                "可信级别": payload.get("confidence_label") or confidence,
                "置信水平": confidence_percent({"可信级别": confidence}),
                "实验来源": payload.get("source_name") or lab,
                "检测机构": lab,
                "检测日期": str(payload.get("test_date") or today_text()),
                "报告批次": payload.get("report_batch") or "补报",
                "补报": True,
                "实验角色": "原始实验",
                "备注说明": str(payload.get("note") or f"第二实验室对同一样袋 {bag_code} 的补报区间。"),
                "status": "已出结果",
                "pending": True,
                "abnormal": False,
            }
            tests.append(experiment)

        comparison = self.build_comparison(stratum_code)
        return {
            "ok": True,
            "message": f"已补报 {lab} 对原样袋 {bag_code}（{stratum_code}）的区间 {lower}-{upper} BP",
            "experiment": self._experiment_dto(experiment),
            "comparison": comparison,
            "duplicated": False,
        }

    # ------------------------------------------------------------------ 场景总览

    def overview(self, stratum_code: str = TARGET_STRATUM) -> dict[str, Any]:
        comparison = self.build_comparison(stratum_code)
        sheet = self.latest_sheet(stratum_code)
        citation = self.latest_citation(stratum_code)
        draft = next(
            (n for n in store.rows("profile_note")
             if n.get("note_type") == "待发说明" and n.get("stratum_code") == stratum_code),
            None,
        )
        bag_code = comparison.get("bag_codes", [""])[0] if comparison.get("bag_codes") else ""
        intro = next(
            (m for m in store.rows("public_outreach")
             if str(stratum_code) in str(m.get("资料名称", ""))
             or (bool(bag_code) and bag_code in str(m.get("备注说明", "")))),
            None,
        )
        return {
            "ok": True,
            "target_stratum": TARGET_STRATUM,
            "comparison": comparison,
            "draft_note": self.note_dto(draft) if draft else None,
            "citation": self.note_dto(citation) if citation else None,
            "sheet": self.sheet_dto(sheet) if sheet else None,
            "retest_orders": self.list_orders(stratum_code),
            "intro_draft": intro,
            "strata": self.strata_index(),
            "workflow": self.workflow_state(stratum_code, sheet, citation),
        }

    @staticmethod
    def workflow_state(stratum_code: str, sheet: dict[str, Any] | None,
                       citation: dict[str, Any] | None) -> list[dict[str, Any]]:
        """介绍稿式流程的当前进度，供视图引导核对。"""
        has_second = False
        comparison_ref = None
        return [
            {"step": 1, "key": "first_result", "label": "介绍稿已拿到第一家实验结果并写入待发说明",
             "done": True},
            {"step": 2, "key": "supplement", "label": "另一实验室对同一样袋补报第二个区间",
             "done": True},
            {"step": 3, "key": "publish", "label": "从地层剖面凭年代解释单办理年代发布（生成引用编号）",
             "done": citation is not None},
            {"step": 4, "key": "retest", "label": "按解释单触发复测并由测年组沿原样袋接手",
             "done": bool(sheet and sheet.get("retest_order_ids"))},
            {"step": 5, "key": "conclusion", "label": "复测结论另记所用实验，解释图开放",
             "done": bool(sheet and sheet.get("conclusion"))},
        ]


def bag_code_ref(comparison: dict[str, Any]) -> str:
    return comparison.get("bag_codes", [""])[0] if comparison.get("bag_codes") else ""


# 单例，供路由与其他服务复用。
dating_comparison_service = DatingComparisonService()
# 薄模块服务：让解释单 / 复测单 / 剖面说明也走统一资源接口与动作约定。
# 业务规则仍全部委托 DatingComparisonService，路由层不写判断。
# ---------------------------------------------------------------------------

class DatingSheetService(BaseModuleService):
    MODULE = "dating_sheet"
    ENTITY = "地层年代解释单"
    LIST_FIELDS = ["sheet_code", "stratum_code", "trench_code", "bag_code", "status", "age_mark", "verdict"]
    REQUIRED_FIELDS = ["sheet_code", "stratum_code"]
    STATUS_ORDER = ["已发布-年代不定", "已发布", "复测中", "复测已结论"]
    ACTION_RULES = {}

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        rows = [dating_comparison_service.sheet_dto(r) for r in store.rows(self.MODULE)]
        if status:
            rows = [r for r in rows if r.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        if action == "触发复测":
            try:
                result = dating_comparison_service.issue_retest(entry_id)
            except DomainError as exc:
                return None, exc.message
            return dating_comparison_service.find_sheet(entry_id), result["message"]
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"


class RetestOrderService(BaseModuleService):
    MODULE = "retest_order"
    ENTITY = "复测单"
    LIST_FIELDS = ["order_code", "sheet_code", "stratum_code", "bag_code", "status", "assignee", "reason"]
    REQUIRED_FIELDS = ["order_code", "sheet_code", "stratum_code", "bag_code"]
    STATUS_ORDER = ["已开出", "测年组已接手", "复测中", "已出结论"]
    ACTION_RULES = {"测年组接手": "测年组已接手"}

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        rows = [dating_comparison_service.order_dto(r) for r in store.rows(self.MODULE)]
        if status:
            rows = [r for r in rows if r.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        if action == "测年组接手":
            try:
                result = dating_comparison_service.accept_order(entry_id)
            except DomainError as exc:
                return None, exc.message
            return dating_comparison_service.find_order(entry_id), result["message"]
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"


class ProfileNoteService(BaseModuleService):
    MODULE = "profile_note"
    ENTITY = "地层剖面说明"
    LIST_FIELDS = ["引用编号", "note_type", "stratum_code", "trench_code", "bag_code", "title", "status", "author"]
    REQUIRED_FIELDS = ["note_type", "stratum_code", "title"]
    STATUS_ORDER = ["待发布", "已发布"]
    ACTION_RULES = {}
