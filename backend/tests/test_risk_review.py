# 风险评估同轮重复登记的唯一生效确认，以及人工复核领用生效结论的联动测试。
import threading

from app.services import SERVICES

risk = SERVICES["risk_result"]
review = SERVICES["review"]


def make_assessment(no, clause, level, owner, conf="0.90"):
    entry, missing = risk.create_entry({
        "评估编号": no,
        "条款编号": clause,
        "风险等级": level,
        "置信度值": conf,
        "负责人": owner,
        "附注": "",
    })
    assert not missing
    return entry


def make_review(no, source, opinion, owner="复核员赵"):
    entry, missing = review.create_entry({
        "复核编号": no,
        "原评估结果": source,
        "复核意见": opinion,
        "最终结论": "",
        "负责人": owner,
        "附注": "",
    })
    assert not missing
    return entry


def confirmed(entries):
    return [row for row in entries if row.get("status") == "已确认"]


class TestRiskResultDedup:
    def test_same_round_only_one_effective(self):
        """同一原文两份不同等级候选先后确认，列表只有一份本轮生效。"""
        high = make_assessment("RISK-T10", "CLAU-T10", "高", "经办甲")
        mid = make_assessment("RISK-T10", "CLAU-T10", "中", "经办乙")
        for entry in (high, mid):
            done, _ = risk.run_action(entry["id"], "提交确认")
            assert done["status"] == "待确认"

        first, msg1 = risk.run_action(high["id"], "评估确认")
        assert first is not None and first["status"] == "已确认"
        second, msg2 = risk.run_action(mid["id"], "评估确认")
        assert second is None and "未生效" in msg2
        assert "RISK-T10" in msg2 and f"#{high['id']}" in msg2  # 胜出来源可查证

        items, _ = risk.list_entries(filters={"评估编号": "RISK-T10"})
        winners = confirmed(items)
        assert len(winners) == 1 and winners[0]["id"] == high["id"]
        assert winners[0]["风险等级"] == "高"

        # 从已生效记录可查另一份候选及当时确认结果。
        assert mid["id"] in winners[0]["同轮候选"]
        loser = risk.get_entry(mid["id"])
        assert loser["确认结果"] == "未生效"
        assert loser["生效记录"] == high["id"]
        assert loser["status"] == "待确认"  # 过期候选仍在列表中，可回查

        # 重复确认仍只生效一次：败者再确认仍礼让，胜者再确认幂等。
        again, _ = risk.run_action(mid["id"], "评估确认")
        assert again is None
        winner_again, _ = risk.run_action(high["id"], "评估确认")
        assert winner_again is not None and winner_again["status"] == "已确认"
        items, _ = risk.list_entries(filters={"评估编号": "RISK-T10"})
        assert len(confirmed(items)) == 1

    def test_other_contract_same_clause_independent(self):
        """另一份合同的同编号条款使用各自评估编号，判断独立确认、不被错误合并。"""
        first = make_assessment("RISK-T11A", "CLAU-T11", "高", "经办甲")
        other = make_assessment("RISK-T11B", "CLAU-T11", "低", "经办丙")
        manual = make_assessment("RISK-T11C", "CLAU-T11", "中", "人工核定丁")

        first_done, _ = risk.run_action(first["id"], "评估确认")
        assert first_done is not None
        other_done, other_msg = risk.run_action(other["id"], "评估确认")
        assert other_done is not None and other_done["status"] == "已确认", other_msg
        manual_done, manual_msg = risk.run_action(manual["id"], "评估确认")
        assert manual_done is not None and manual_done["status"] == "已确认", manual_msg

        for no in ("RISK-T11A", "RISK-T11B", "RISK-T11C"):
            items, _ = risk.list_entries(filters={"评估编号": no})
            assert len(confirmed(items)) == 1

    def test_concurrent_confirm_effect_once(self):
        """同一原文评估由不同经办人并发确认，只生效一次。"""
        high = make_assessment("RISK-T12", "CLAU-T12", "高", "经办甲")
        mid = make_assessment("RISK-T12", "CLAU-T12", "中", "经办乙")
        results = {}

        def confirm(key, entry_id):
            results[key] = risk.run_action(entry_id, "评估确认")

        threads = [
            threading.Thread(target=confirm, args=("high", high["id"])),
            threading.Thread(target=confirm, args=("mid", mid["id"])),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        oks = [entry for entry, _ in results.values() if entry is not None]
        assert len(oks) == 1
        items, _ = risk.list_entries(filters={"评估编号": "RISK-T12"})
        winners = confirmed(items)
        assert len(winners) == 1
        loser = risk.get_entry(mid["id"] if winners[0]["id"] == high["id"] else high["id"])
        assert loser["确认结果"] == "未生效"
        assert loser["生效记录"] == winners[0]["id"]


class TestReviewClaim:
    def test_cross_submit_review_follows_effective(self):
        """高、中候选确认与人工意见交叉提交：复核原位续办并认唯一生效候选。"""
        high = make_assessment("RISK-T13", "CLAU-T13", "高", "经办甲")
        mid = make_assessment("RISK-T13", "CLAU-T13", "中", "经办乙")
        for entry in (high, mid):
            risk.run_action(entry["id"], "提交确认")
        rec = make_review("REVI-T13", "RISK-T13", "倾向采信中风险")

        # 评估尚未生效：意见可提交，但签字被拦下并说明如何接着处理。
        drafting, _ = review.run_action(rec["id"], "提交确认")
        assert drafting is not None and drafting["status"] == "待确认"
        blocked, block_msg = review.run_action(rec["id"], "复核确认")
        assert blocked is None and "尚无生效结论" in block_msg

        # 交叉提交：高候选先生效，中候选确认礼让。
        high_done, _ = risk.run_action(high["id"], "评估确认")
        assert high_done is not None
        mid_done, mid_msg = risk.run_action(mid["id"], "评估确认")
        assert mid_done is None and "未生效" in mid_msg

        # 所领记录原位续办：签字认唯一生效的高候选，来源留痕可对照。
        signed, sign_msg = review.run_action(rec["id"], "复核确认")
        assert signed is not None and signed["status"] == "已确认", sign_msg
        assert signed["生效评估"] == high["id"]
        assert "RISK-T13" in signed["评估来源"] and "高" in signed["评估来源"]

        # 历史与另一合同不受影响。
        items, _ = risk.list_entries(filters={"评估编号": "RISK-T13"})
        assert [row["id"] for row in confirmed(items)] == [high["id"]]
        loser = risk.get_entry(mid["id"])
        assert loser["status"] == "待确认" and loser["确认结果"] == "未生效"

    def test_review_requires_existing_source(self):
        """查无来源的领用被拒绝，独立人工核定互不影响。"""
        rec = make_review("REVI-T14", "RISK-T14-VOID", "无来源意见")
        done, msg = review.run_action(rec["id"], "复核确认")
        assert done is None and "查无风险评估记录" in msg

        other = make_review("REVI-T14B", "RISK-T14-VOID", "另一条独立核定")
        done2, _ = review.run_action(other["id"], "复核确认")
        assert done2 is None
        # 两条复核各自独立，没有被合并。
        assert review.get_entry(rec["id"])["status"] != "已确认"
        assert review.get_entry(other["id"])["status"] != "已确认"

    def test_review_reclaim_after_winner_withdrawn(self):
        """生效结论被撤回后，复核需明确重领新的生效结论。"""
        cand = make_assessment("RISK-T15", "CLAU-T15", "高", "经办甲")
        risk.run_action(cand["id"], "评估确认")
        rec = make_review("REVI-T15", "RISK-T15", "待签意见")
        review.run_action(rec["id"], "提交确认")

        risk.run_action(cand["id"], "撤回记录")
        blocked, msg = review.run_action(rec["id"], "复核确认")
        assert blocked is None and "尚无生效结论" in msg

        # 同轮另一候选在旧结论撤回后可确认生效，复核随即原位续办。
        backup = make_assessment("RISK-T15", "CLAU-T15", "中", "经办乙")
        done, _ = risk.run_action(backup["id"], "评估确认")
        assert done is not None and done["status"] == "已确认"
        signed, sign_msg = review.run_action(rec["id"], "复核确认")
        assert signed is not None and signed["生效评估"] == backup["id"], sign_msg
