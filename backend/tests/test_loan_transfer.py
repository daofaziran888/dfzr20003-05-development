"""巡展批量调拨与逐件交接测试。

完整剧情：市博与县馆都要同一把藤椅且展期冲突；市博成组调拨（藤椅+木梳）先建单，
木梳先行签收、藤椅尚未交付；县馆同清单重传与当日收件确认均被规则拒绝。
验证：藤椅最终在市博签收、木梳凭已签编号无须再签、单件退回不影响同组在展品。
"""
from __future__ import annotations

import pytest

from app.services import loan_transfer as loan
from app.store import store


@pytest.fixture(autouse=True)
def fresh_store():
    """每个用例从同一份种子数据开始，避免签单状态互相污染。"""
    store.reset()
    yield
    store.reset()


# 种子数据主键
CITY = 101          # 市博物馆展览（2026-10-01 ~ 2026-10-31）
COUNTY = 102        # 县文化馆展览（2026-10-15 ~ 2026-11-15，与市博展期重叠）
RATTAN = 1          # 藤椅
COMB = 2            # 木梳


def _notes_for(batch_id: int):
    return [n for n in loan.list_notes() if int(n["调拨单ID"]) == batch_id]


def _note_by_artifact(batch_id: int, artifact_id: int):
    return next(n for n in _notes_for(batch_id) if int(n["实物ID"]) == artifact_id)


class TestBatchConflictScenario:
    """测试1: 两馆同时提交批量调拨，同件实物展期冲突只能一场接收。"""

    def test_two_museums_battle_for_one_rattan_chair(self):
        # 市博先提交：藤椅 + 木梳 成组调拨
        city = loan.submit_batch(CITY, [RATTAN, COMB])
        assert city["ok"] is True
        assert city["reused"] is False
        city_batch_id = city["batch"]["id"]
        assert len(city["batch"]["交接签单"]) == 2

        # 县馆几乎同时提交，也要藤椅——展期冲突，整单拒收，不产生任何签单
        note_count_before = len(loan.list_notes())
        county = loan.submit_batch(COUNTY, [RATTAN])
        assert county["ok"] is False
        assert "冲突" in county["message"]
        assert "只能由一场展览接收" in county["message"]
        assert len(loan.list_notes()) == note_count_before

        # 县馆没有自己的藤椅签单，当日收件确认无从谈起
        county_notes = [n for n in loan.list_notes() if int(n["展览ID"]) == COUNTY]
        assert county_notes == []

        # 藤椅签单归属市博
        rattan_note = _note_by_artifact(city_batch_id, RATTAN)
        assert rattan_note["巡展馆"] == "市博物馆"
        assert rattan_note["状态"] == loan.NOTE_PENDING

    def test_conflict_rejects_whole_batch_atomically(self):
        # 市博先锁藤椅
        first = loan.submit_batch(CITY, [RATTAN])
        assert first["ok"] is True

        # 县馆清单里即使混了不冲突的木梳，只要藤椅冲突，整单都不能建
        result = loan.submit_batch(COUNTY, [RATTAN, COMB])
        assert result["ok"] is False
        # 木梳也不能被县馆悄悄占用——没有任何县馆签单落地
        assert not any(int(n["展览ID"]) == COUNTY for n in loan.list_notes())


class TestPerItemHandover:
    """测试2: 作品创作台按逐件交接签单办理交付/签收/退回。"""

    def test_deliver_then_receive_one_item(self):
        batch = loan.submit_batch(CITY, [RATTAN, COMB])
        comb_note = _note_by_artifact(batch["batch"]["id"], COMB)

        # 创作台先交付木梳：待交付 → 在途
        delivered = loan.deliver_note(int(comb_note["id"]))
        assert delivered["ok"] is True
        assert delivered["note"]["状态"] == loan.NOTE_IN_TRANSIT

        # 未交付不能直接签收
        rattan_note = _note_by_artifact(batch["batch"]["id"], RATTAN)
        early = loan.receive_note(int(rattan_note["id"]))
        assert early["ok"] is False
        assert "尚未交付" in early["message"]

        # 场馆当日收件确认：在途 → 已签收
        received = loan.receive_note(int(comb_note["id"]))
        assert received["ok"] is True
        assert received["note"]["状态"] == loan.NOTE_RECEIVED

        artifact = store.find("physical_artifact", COMB)
        assert artifact["当前持有方"] == "市博物馆"

    def test_signed_note_is_idempotent_no_second_signature(self):
        """木梳凭已签编号再确认，沿用原凭据，不重复签收。"""
        batch = loan.submit_batch(CITY, [RATTAN, COMB])
        comb_note = _note_by_artifact(batch["batch"]["id"], COMB)
        loan.deliver_note(int(comb_note["id"]))
        first = loan.receive_note(int(comb_note["id"]))
        assert first["ok"] is True and first.get("reused") is False
        first_code = first["note"]["交接凭据编号"]

        again = loan.receive_note(int(comb_note["id"]))
        assert again["ok"] is True
        assert again.get("reused") is True
        assert again["note"]["交接凭据编号"] == first_code
        assert "无须再签一次" in again["message"]
        # 签单总数不增加
        assert len(loan.list_notes()) == 2


class TestResubmitKeepsOriginalCredentials:
    """测试3: 同一批清单重传，已收件展品沿用原交接凭据。"""

    def test_resubmit_same_list_reuses_batch_and_signed_note(self):
        first = loan.submit_batch(CITY, [RATTAN, COMB])
        batch_id = first["batch"]["id"]
        comb_note = _note_by_artifact(batch_id, COMB)
        loan.deliver_note(int(comb_note["id"]))
        loan.receive_note(int(comb_note["id"]))
        signed_code = comb_note["交接凭据编号"]

        # 市博重传同一批清单（顺序调换也应识别为同批）
        again = loan.submit_batch(CITY, [COMB, RATTAN])
        assert again["ok"] is True
        assert again["reused"] is True
        assert again["batch"]["id"] == batch_id
        assert "沿用原交接凭据" in again["message"]

        # 木梳仍是原来那张已签收签单，编号不变、状态不变
        comb_after = _note_by_artifact(batch_id, COMB)
        assert comb_after["交接凭据编号"] == signed_code
        assert comb_after["状态"] == loan.NOTE_RECEIVED
        assert len(loan.list_notes()) == 2


class TestSingleItemReturnKeepsGroupOnDisplay:
    """测试4: 单件退回只解除该件在途安排，同组已签收品仍算在展。"""

    def test_return_rattan_while_comb_stays_received(self):
        batch = loan.submit_batch(CITY, [RATTAN, COMB])
        batch_id = batch["batch"]["id"]
        rattan = _note_by_artifact(batch_id, RATTAN)
        comb = _note_by_artifact(batch_id, COMB)

        # 木梳完成交付+签收（已在展）
        loan.deliver_note(int(comb["id"]))
        loan.receive_note(int(comb["id"]))

        # 藤椅仅交付在途，随后被退回
        loan.deliver_note(int(rattan["id"]))
        result = loan.return_note(int(rattan["id"]))
        assert result["ok"] is True
        assert result["note"]["状态"] == loan.NOTE_RETURNED
        assert "仅解除该件" in result["message"]
        assert "仍算在展" in result["message"]

        # 藤椅回到创作台，占用被释放；木梳仍在市博在展
        assert store.find("physical_artifact", RATTAN)["当前持有方"] == "作品创作台"
        comb_after = _note_by_artifact(batch_id, COMB)
        assert comb_after["状态"] == loan.NOTE_RECEIVED
        assert store.find("physical_artifact", COMB)["当前持有方"] == "市博物馆"

        # 藤椅退回释放后，县馆此时再申请藤椅（展期仍重叠）已无阻挡
        county = loan.submit_batch(COUNTY, [RATTAN])
        assert county["ok"] is True
        county_rattan = next(
            n for n in county["batch"]["交接签单"] if int(n["实物ID"]) == RATTAN
        )
        assert county_rattan["巡展馆"] == "县文化馆"

    def test_cannot_return_received_item_directly(self):
        batch = loan.submit_batch(CITY, [COMB])
        comb = _note_by_artifact(batch["batch"]["id"], COMB)
        loan.deliver_note(int(comb["id"]))
        loan.receive_note(int(comb["id"]))
        result = loan.return_note(int(comb["id"]))
        assert result["ok"] is False
        assert "已签收" in result["message"]


class TestSupplementAfterReturn:
    """测试5: 退回后补件，沿用原交接凭据编号并锁定同一次巡展安排。"""

    def test_supplement_reuses_credential_and_then_flows(self):
        batch = loan.submit_batch(CITY, [RATTAN])
        rattan = batch["batch"]["交接签单"][0]
        loan.deliver_note(int(rattan["id"]))
        loan.return_note(int(rattan["id"]))

        # 用木梳补藤椅的缺：签单编号不变，实物换成木梳
        result = loan.supplement_note(int(rattan["id"]), COMB)
        assert result["ok"] is True
        patched = result["note"]
        assert patched["交接凭据编号"] == rattan["交接凭据编号"]
        assert int(patched["实物ID"]) == COMB
        assert patched["状态"] == loan.NOTE_PENDING
        # 巡展安排仍是市博这一场
        assert patched["展览ID"] == CITY

        # 补件后继续正常交付、签收
        loan.deliver_note(int(patched["id"]))
        received = loan.receive_note(int(patched["id"]))
        assert received["note"]["状态"] == loan.NOTE_RECEIVED
        assert store.find("physical_artifact", COMB)["当前持有方"] == "市博物馆"

    def test_supplement_blocked_by_conflict(self):
        # 市博先占木梳并签收在展
        city = loan.submit_batch(CITY, [COMB])
        comb_note = city["batch"]["交接签单"][0]
        loan.deliver_note(int(comb_note["id"]))
        loan.receive_note(int(comb_note["id"]))

        # 县馆藤椅走通调拨后又退回，想拿木梳补件——木梳被市博在展占用且展期冲突
        county = loan.submit_batch(COUNTY, [RATTAN])
        county_rattan = county["batch"]["交接签单"][0]
        loan.deliver_note(int(county_rattan["id"]))
        loan.return_note(int(county_rattan["id"]))

        result = loan.supplement_note(int(county_rattan["id"]), COMB)
        assert result["ok"] is False
        assert "冲突" in result["message"]


class TestEndToEndNarrative:
    """测试6: 完整剧情收口——藤椅实际在哪个馆签收，木梳凭已签编号不再签。"""

    def test_full_narrative(self):
        # 1) 两馆同时提交批量调拨
        city = loan.submit_batch(CITY, [RATTAN, COMB])
        county = loan.submit_batch(COUNTY, [RATTAN])
        assert city["ok"] is True
        assert county["ok"] is False

        batch_id = city["batch"]["id"]
        rattan = _note_by_artifact(batch_id, RATTAN)
        comb = _note_by_artifact(batch_id, COMB)

        # 2) 创作台逐条办理：木梳交付并由市博先行签收
        loan.deliver_note(int(comb["id"]))
        comb_sign = loan.receive_note(int(comb["id"]))
        assert comb_sign["note"]["状态"] == loan.NOTE_RECEIVED

        # 3) 藤椅尚未交付；县馆当日送来的藤椅收件确认没有签单可依
        assert rattan["状态"] == loan.NOTE_PENDING
        assert not any(int(n["展览ID"]) == COUNTY for n in loan.list_notes())

        # 4) 创作台交付藤椅，市博当日收件确认
        loan.deliver_note(int(rattan["id"]))
        rattan_sign = loan.receive_note(int(rattan["id"]))
        assert rattan_sign["ok"] is True

        # 5) 断言最终落点：藤椅在市博签收
        assert rattan_sign["note"]["巡展馆"] == "市博物馆"
        assert rattan_sign["note"]["状态"] == loan.NOTE_RECEIVED
        assert store.find("physical_artifact", RATTAN)["当前持有方"] == "市博物馆"

        # 6) 同批清单重传：原单原样返回，木梳沿用已签编号、无须再签
        resubmit = loan.submit_batch(CITY, [RATTAN, COMB])
        assert resubmit["reused"] is True
        comb_again = _note_by_artifact(batch_id, COMB)
        assert comb_again["交接凭据编号"] == comb_sign["note"]["交接凭据编号"]
        second_sign = loan.receive_note(int(comb_again["id"]))
        assert second_sign["reused"] is True
        assert second_sign["note"]["交接凭据编号"] == comb_sign["note"]["交接凭据编号"]

        # 7) 调拨单收口为已完成
        detail = next(b for b in loan.list_batches() if int(b["id"]) == batch_id)
        assert detail["状态"] == loan.BATCH_DONE


class TestGuardrails:
    """测试7: 基础护栏——空清单、未知实物、未知展览、非法展期。"""

    def test_empty_list_rejected(self):
        result = loan.submit_batch(CITY, [])
        assert result["ok"] is False and "清单为空" in result["message"]

    def test_unknown_artifact_rejected(self):
        result = loan.submit_batch(CITY, [999])
        assert result["ok"] is False and "不在实物台账" in result["message"]

    def test_unknown_exhibition_rejected(self):
        result = loan.submit_batch(999, [RATTAN])
        assert result["ok"] is False and "不存在" in result["message"]

    def test_duplicate_deliver_rejected(self):
        batch = loan.submit_batch(CITY, [RATTAN])
        note = batch["batch"]["交接签单"][0]
        assert loan.deliver_note(int(note["id"]))["ok"] is True
        again = loan.deliver_note(int(note["id"]))
        assert again["ok"] is False and "已在途" in again["message"]

    def test_unknown_note_operations_fail(self):
        assert loan.deliver_note(999)["ok"] is False
        assert loan.receive_note(999)["ok"] is False
        assert loan.return_note(999)["ok"] is False
