"""风险评估领域服务：同轮重复登记的评估只能确认生效一份，其余候选礼让留痕。

评估编号标识同一合同同一段原文的同轮判断；重复登记会让多份候选共用同一评估编号。
评估确认在写事务内检查同编号记录：已有生效结论时本次确认礼让（不生效），
并把生效来源留在候选上供回查；其它合同的同编号条款、独立人工核定使用各自
的评估编号，不会被错误合并。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class RiskResultService(BaseModuleService):
    MODULE = "risk_result"
    ENTITY = "风险评估"
    OPERATION_TERM = "评估确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["评估编号", "条款编号", "风险等级", "置信度值", "负责人", "附注"]
    REQUIRED_FIELDS = ["评估编号", "条款编号", "风险等级"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"评估确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # 同轮判断的分组键：同一评估编号下的候选只能有一份生效结论。
    GROUP_FIELD = "评估编号"
    EFFECTIVE_STATUS = "已确认"

    def group_members(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """同一评估编号下的全部候选（含本人、含已撤回），供同轮核验与回查。"""
        key = str(entry.get(self.GROUP_FIELD) or "").strip()
        if not key:
            return []
        return [
            row for row in store.rows(self.MODULE)
            if str(row.get(self.GROUP_FIELD) or "").strip() == key
        ]

    def before_action(self, entry, action):
        if action != self.OPERATION_TERM:
            return None
        key = str(entry.get(self.GROUP_FIELD) or "").strip()
        if not key:
            return f"缺少{self.GROUP_FIELD}，无法核验同轮判断"
        winner = next(
            (
                row for row in self.group_members(entry)
                if row["id"] != entry["id"] and row.get("status") == self.EFFECTIVE_STATUS
            ),
            None,
        )
        if winner is None:
            return None
        # 本轮已有生效结论：本次确认礼让，留痕生效来源，过期候选可回查。
        entry["确认结果"] = "未生效"
        entry["生效记录"] = winner["id"]
        return (
            f"{self.GROUP_FIELD}{key}本轮已有生效结论：记录#{winner['id']}"
            f"（风险等级{winner.get('风险等级') or '—'}，经办{winner.get('负责人') or '—'}），"
            f"本次{self.OPERATION_TERM}未生效"
        )

    def after_action(self, entry, action):
        if action != self.OPERATION_TERM or entry.get("status") != self.EFFECTIVE_STATUS:
            return
        # 生效结论留痕：同轮其它候选可从此处回查，胜出来源可查证。
        others = [row for row in self.group_members(entry) if row["id"] != entry["id"]]
        entry["确认结果"] = "生效"
        entry["同轮候选"] = [row["id"] for row in others]
        entry.pop("生效记录", None)
