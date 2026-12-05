"""人工复核领域服务：复核签字只认生效风险结论，来源留痕供对照。

复核记录通过「原评估结果」领用风险评估的评估编号。意见起草与提交随时可进行；
复核确认（签字）时要求所领评估编号恰有一份生效结论：尚未生效的提示续办或
重新领用，查无来源或结论不唯一的直接拒绝。签字成功后记录生效评估来源，
人工核定可按来源对照，且各复核记录独立确认、互不合并且不影响其它模块。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    OPERATION_TERM = "复核确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["复核编号", "原评估结果", "复核意见", "最终结论", "负责人", "附注"]
    REQUIRED_FIELDS = ["复核编号", "原评估结果", "复核意见"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"复核确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # 领用关系：原评估结果 -> 风险评估的评估编号（同轮判断的唯一标识）。
    SOURCE_MODULE = "risk_result"
    SOURCE_FIELD = "原评估结果"
    SOURCE_KEY = "评估编号"
    EFFECTIVE_STATUS = "已确认"

    def source_rows(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """所领评估编号下的全部风险评估候选。"""
        key = str(entry.get(self.SOURCE_FIELD) or "").strip()
        if not key:
            return []
        return [
            row for row in store.rows(self.SOURCE_MODULE)
            if str(row.get(self.SOURCE_KEY) or "").strip() == key
        ]

    def before_action(self, entry, action):
        if action != self.OPERATION_TERM:
            return None
        key = str(entry.get(self.SOURCE_FIELD) or "").strip()
        if not key:
            return f"缺少{self.SOURCE_FIELD}，无法领用生效风险结论"
        rows = self.source_rows(entry)
        if not rows:
            return f"{self.SOURCE_FIELD}「{key}」查无风险评估记录，无法领用，请核对评估来源"
        winners = [row for row in rows if row.get("status") == self.EFFECTIVE_STATUS]
        if not winners:
            return (
                f"{self.SOURCE_KEY}{key}本轮尚无生效结论，所领意见暂不能{self.OPERATION_TERM}；"
                "待评估确认生效后可原位续办，或重新领用生效风险结论"
            )
        if len(winners) > 1:
            return f"{self.SOURCE_KEY}{key}存在多份生效结论，需先清理重复登记再领用"
        return None

    def after_action(self, entry, action):
        if action != self.OPERATION_TERM or entry.get("status") != self.EFFECTIVE_STATUS:
            return
        winners = [
            row for row in self.source_rows(entry)
            if row.get("status") == self.EFFECTIVE_STATUS
        ]
        if len(winners) != 1:
            return
        # 签字落定时记下实际生效的评估来源，人工核定可按来源对照。
        winner = winners[0]
        entry["生效评估"] = winner["id"]
        entry["评估来源"] = (
            f"风险评估#{winner['id']}"
            f"（{winner.get('评估编号') or '—'}·{winner.get('风险等级') or '—'}）"
        )
