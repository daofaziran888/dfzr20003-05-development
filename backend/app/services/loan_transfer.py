"""巡展批量调拨与逐件交接领域服务。

业务规则（对应巡展借展流程）：
1. 策展人按「借展展品清单」为一场展览成组提交批量调拨；
2. 同一件实物在展期冲突时只能由一场展览接收——同批次整体校验，冲突即整单拒收；
3. 作品创作台凭逐件交接签单逐件办理：交付（在途）、签收（在展，签收即收件确认）、
   退回（仅解除该件的在途安排，同组已签收展品仍算在展）、补件（为已退回件补入替代实物）；
4. 同一批清单重传时幂等：已存在的交接凭据（含已签收件）一律沿用原编号，不重复生成；
5. 每件实物的去向以交接签单为准，确认下一馆拿到的是哪一件、属于哪一次巡展安排。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.store import store

# 调拨单 / 签单状态
BATCH_DRAFT = "已建单"
BATCH_ACTIVE = "调拨中"
BATCH_DONE = "已完成"

NOTE_PENDING = "待交付"      # 已建交接签单，作品创作台尚未交付实物
NOTE_IN_TRANSIT = "在途"     # 作品创作台已交付，等待场馆收件
NOTE_RECEIVED = "已签收"     # 场馆当日收件确认，实物在展
NOTE_RETURNED = "已退回"     # 该件实物被退回，仅解除其自身在途安排

# 实物持有方
HOLDER_WORKBENCH = "作品创作台"


def _parse_day(value: Any) -> date | None:
    """宽容解析展期日期，种子里的非法示例值返回 None。"""
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _next_id(table: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(table)), default=0) + 1


def _find_artifact(artifact_id: int) -> dict[str, Any] | None:
    return store.find("physical_artifact", artifact_id)


def _find_exhibition(exhibition_id: int) -> dict[str, Any] | None:
    return store.find("loan_exhibition", exhibition_id)


def _all_notes() -> list[dict[str, Any]]:
    return store.rows("handover_note")


def _all_batches() -> list[dict[str, Any]]:
    return store.rows("loan_batch")


def _periods_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    """闭区间判定：首尾日重合也算展期冲突。"""
    return max(start_a, start_b) <= min(end_a, end_b)


def _artifact_blocked_for(
    artifact_id: int,
    exhibition_id: int,
    start: date,
    end: date,
) -> dict[str, Any] | None:
    """查找该实物是否被另一场仍占用它的展览安排挡住。

    占用方包括：待交付 / 在途 / 已签收 的交接签单（已退回的签单已释放占用）。
    同一场展览自己的签单不算冲突（支撑同清单重传幂等）。
    """
    for note in _all_notes():
        if int(note.get("实物ID", 0)) != artifact_id:
            continue
        if int(note.get("展览ID", 0)) == exhibition_id:
            continue
        if note.get("状态") == NOTE_RETURNED:
            continue
        other = _find_exhibition(int(note["展览ID"]))
        if other is None:
            continue
        other_start = _parse_day(other.get("展期开始"))
        other_end = _parse_day(other.get("展期结束"))
        if other_start and other_end and _periods_overlap(start, end, other_start, other_end):
            return note
    return None


def _refresh_batch_status(batch_id: int) -> None:
    notes = [n for n in _all_notes() if int(n.get("调拨单ID", 0)) == batch_id]
    batch = store.find("loan_batch", batch_id)
    if batch is None or not notes:
        return
    if all(n.get("状态") == NOTE_RECEIVED for n in notes):
        batch["状态"] = BATCH_DONE
    elif any(n.get("状态") != NOTE_PENDING for n in notes):
        batch["状态"] = BATCH_ACTIVE
    else:
        batch["状态"] = BATCH_DRAFT


def submit_batch(exhibition_id: int, artifact_ids: list[int]) -> dict[str, Any]:
    """策展人按借展展品清单成组提交批量调拨。

    整单原子校验：展览不存在、清单为空、实物不存在、展期冲突——任一不满足则整单拒收，
    不产生任何调拨单或签单。同清单重传时返回原调拨单，已收件展品沿用原交接凭据。
    """
    exhibition = _find_exhibition(exhibition_id)
    if exhibition is None:
        return {"ok": False, "message": f"展览 {exhibition_id} 不存在，无法发起批量调拨"}

    clean_ids: list[int] = []
    for raw in artifact_ids or []:
        aid = int(raw)
        if aid not in clean_ids:
            clean_ids.append(aid)
    if not clean_ids:
        return {"ok": False, "message": "借展展品清单为空，批量调拨至少需要一件实物"}

    start = _parse_day(exhibition.get("展期开始"))
    end = _parse_day(exhibition.get("展期结束"))
    if start is None or end is None or end < start:
        return {"ok": False, "message": f"展览「{exhibition.get('展览主题')}」展期起止无效，无法校验冲突"}

    missing = [aid for aid in clean_ids if _find_artifact(aid) is None]
    if missing:
        return {"ok": False, "message": f"实物 {('、'.join(map(str, missing)))} 不在实物台账，无法调拨"}

    # 幂等：同展览 + 同清单（顺序无关）重传，直接沿用原调拨单与原交接凭据。
    idempotent: dict[str, Any] | None = None
    target_set = set(clean_ids)
    for batch in _all_batches():
        if int(batch.get("展览ID", 0)) != exhibition_id:
            continue
        note_ids = {
            int(n.get("实物ID", 0))
            for n in _all_notes()
            if int(n.get("调拨单ID", 0)) == int(batch["id"])
            and n.get("状态") != NOTE_RETURNED
        }
        if note_ids == target_set:
            idempotent = batch
            break
    if idempotent is not None:
        return {
            "ok": True,
            "message": "同一批清单已提交，沿用原交接凭据，未重复生成签单",
            "batch": _batch_detail(int(idempotent["id"])),
            "reused": True,
        }

    # 展期冲突整单校验：任一件被别的展览占用，整单拒收。
    conflicts: list[str] = []
    for aid in clean_ids:
        blocker = _artifact_blocked_for(aid, exhibition_id, start, end)
        if blocker is not None:
            artifact = _find_artifact(aid)
            other = _find_exhibition(int(blocker["展览ID"]))
            conflicts.append(
                f"实物「{artifact.get('实物名称')}」展期与"
                f"「{other.get('展览主题')}」冲突，已由该展览安排（签单 {blocker.get('交接凭据编号')}）"
            )
    if conflicts:
        return {
            "ok": False,
            "message": "同件实物展期冲突，只能由一场展览接收：" + "；".join(conflicts),
            "conflicts": conflicts,
        }

    # 建单 + 逐件交接签单（每件一张）。
    batch_id = _next_id("loan_batch")
    batch = {
        "id": batch_id,
        "调拨单编号": f"LOAN-{batch_id:04d}",
        "展览ID": exhibition_id,
        "展览主题": exhibition.get("展览主题"),
        "巡展馆": exhibition.get("巡展馆"),
        "展期起止": f"{start.isoformat()} 至 {end.isoformat()}",
        "清单实物ID": list(clean_ids),
        "状态": BATCH_DRAFT,
    }
    _all_batches().append(batch)

    notes: list[dict[str, Any]] = []
    for seq, aid in enumerate(clean_ids, start=1):
        artifact = _find_artifact(aid)
        note_id = _next_id("handover_note")
        note = {
            "id": note_id,
            "交接凭据编号": f"HN-{batch_id:04d}-{seq:02d}",
            "调拨单ID": batch_id,
            "展览ID": exhibition_id,
            "巡展馆": exhibition.get("巡展馆"),
            "巡展安排": f"{exhibition.get('展览主题')}（{exhibition.get('巡展馆')}，"
                        f"{start.isoformat()}~{end.isoformat()}）",
            "实物ID": aid,
            "实物编号": artifact.get("实物编号"),
            "实物名称": artifact.get("实物名称"),
            "作品ID": artifact.get("作品ID"),
            "登记编号": artifact.get("登记编号"),
            "状态": NOTE_PENDING,
            "来源凭据编号": "",
        }
        _all_notes().append(note)
        notes.append(note)

    return {
        "ok": True,
        "message": f"已为展览「{exhibition.get('展览主题')}」生成批量调拨单 {batch['调拨单编号']}，"
                   f"逐件交接签单 {len(notes)} 张，待作品创作台逐件交付",
        "batch": _batch_detail(batch_id),
        "reused": False,
    }


def deliver_note(note_id: int) -> dict[str, Any]:
    """作品创作台凭交接签单交付指定实物：待交付 → 在途。"""
    note = store.find("handover_note", note_id)
    if note is None:
        return {"ok": False, "message": f"交接签单 {note_id} 不存在"}
    if note.get("状态") == NOTE_IN_TRANSIT:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 实物已在途，请勿重复交付"}
    if note.get("状态") == NOTE_RECEIVED:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 已签收在展，无须再交付"}
    if note.get("状态") == NOTE_RETURNED:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 已退回，如需该件请走补件流程"}

    artifact = _find_artifact(int(note["实物ID"]))
    if artifact is None:
        return {"ok": False, "message": f"实物 {note.get('实物ID')} 已不在台账"}
    if artifact.get("当前持有方") != HOLDER_WORKBENCH:
        return {"ok": False, "message": f"实物「{artifact.get('实物名称')}」当前由 {artifact.get('当前持有方')} 持有，创作台无法交付"}

    note["状态"] = NOTE_IN_TRANSIT
    artifact["当前持有方"] = f"在途→{note.get('巡展馆')}"
    _refresh_batch_status(int(note["调拨单ID"]))
    return {"ok": True, "message": f"作品创作台已交付「{note.get('实物名称')}」（{note.get('交接凭据编号')}），等待 {note.get('巡展馆')} 收件", "note": note}


def receive_note(note_id: int) -> dict[str, Any]:
    """场馆当日收件确认：在途 → 已签收（在展）。

    凭已签收编号重复确认时直接幂等返回，不生成新凭据、不重复签收。
    """
    note = store.find("handover_note", note_id)
    if note is None:
        return {"ok": False, "message": f"交接签单 {note_id} 不存在"}
    if note.get("状态") == NOTE_RECEIVED:
        return {"ok": True, "message": f"签单 {note.get('交接凭据编号')} 已签收，凭原编号确认，无须再签一次", "note": note, "reused": True}
    if note.get("状态") == NOTE_PENDING:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 尚未交付实物，不能收件确认"}
    if note.get("状态") == NOTE_RETURNED:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 已退回，不能再签收"}

    artifact = _find_artifact(int(note["实物ID"]))
    note["状态"] = NOTE_RECEIVED
    if artifact is not None:
        artifact["当前持有方"] = str(note.get("巡展馆"))
    _refresh_batch_status(int(note["调拨单ID"]))
    return {"ok": True, "message": f"{note.get('巡展馆')} 已当日收件确认：「{note.get('实物名称')}」（{note.get('交接凭据编号')}）签收在展", "note": note, "reused": False}


def return_note(note_id: int) -> dict[str, Any]:
    """退回单件实物：只解除该件自身的在途安排，同组其他已签收展品仍算在展。"""
    note = store.find("handover_note", note_id)
    if note is None:
        return {"ok": False, "message": f"交接签单 {note_id} 不存在"}
    if note.get("状态") == NOTE_RETURNED:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 已退回，请勿重复操作"}
    if note.get("状态") == NOTE_RECEIVED:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 已签收在展，退回须先撤展，不在本流程范围"}

    artifact = _find_artifact(int(note["实物ID"]))
    note["状态"] = NOTE_RETURNED
    if artifact is not None:
        artifact["当前持有方"] = HOLDER_WORKBENCH
    _refresh_batch_status(int(note["调拨单ID"]))

    siblings = [
        n for n in _all_notes()
        if int(n.get("调拨单ID", 0)) == int(note["调拨单ID"]) and int(n.get("id", 0)) != note_id
    ]
    still_on = [n for n in siblings if n.get("状态") == NOTE_RECEIVED]
    tail = f"；同组另有 {len(still_on)} 件已签收仍算在展" if still_on else "；同组无在展展品"
    return {"ok": True, "message": f"「{note.get('实物名称')}」已退回创作台，仅解除该件在途安排（{note.get('交接凭据编号')}）{tail}", "note": note}


def supplement_note(note_id: int, replacement_artifact_id: int) -> dict[str, Any]:
    """补件：某件退回后，为同一次巡展安排补入替代实物，沿用原签单凭据编号。"""
    note = store.find("handover_note", note_id)
    if note is None:
        return {"ok": False, "message": f"交接签单 {note_id} 不存在"}
    if note.get("状态") != NOTE_RETURNED:
        return {"ok": False, "message": f"签单 {note.get('交接凭据编号')} 当前为「{note.get('状态')}」，仅已退回签单允许补件"}

    replacement = _find_artifact(int(replacement_artifact_id))
    if replacement is None:
        return {"ok": False, "message": f"替代实物 {replacement_artifact_id} 不在实物台账"}

    exhibition = _find_exhibition(int(note["展览ID"]))
    start = _parse_day(exhibition.get("展期开始"))
    end = _parse_day(exhibition.get("展期结束"))
    blocker = _artifact_blocked_for(int(replacement_artifact_id), int(note["展览ID"]), start, end)
    if blocker is not None:
        other = _find_exhibition(int(blocker["展览ID"]))
        return {"ok": False, "message": f"补件实物「{replacement.get('实物名称')}」与「{other.get('展览主题')}」展期冲突，无法补入"}
    if replacement.get("当前持有方") != HOLDER_WORKBENCH:
        return {"ok": False, "message": f"补件实物「{replacement.get('实物名称')}」当前由 {replacement.get('当前持有方')} 持有，无法调出"}

    old_name = note.get("实物名称")
    note["来源凭据编号"] = str(note.get("交接凭据编号"))
    note["实物ID"] = replacement["id"]
    note["实物编号"] = replacement.get("实物编号")
    note["实物名称"] = replacement.get("实物名称")
    note["作品ID"] = replacement.get("作品ID")
    note["登记编号"] = replacement.get("登记编号")
    note["状态"] = NOTE_PENDING
    _refresh_batch_status(int(note["调拨单ID"]))
    return {"ok": True, "message": f"已为巡展安排「{note.get('巡展安排')}」补件：{old_name} → 「{replacement.get('实物名称')}」，沿用原交接凭据 {note.get('交接凭据编号')}", "note": note}


def _batch_detail(batch_id: int) -> dict[str, Any]:
    batch = store.find("loan_batch", batch_id)
    if batch is None:
        return {}
    detail = dict(batch)
    detail["交接签单"] = [
        dict(n) for n in _all_notes() if int(n.get("调拨单ID", 0)) == batch_id
    ]
    return detail


def list_batches() -> list[dict[str, Any]]:
    """全部调拨单（含逐件签单），按建单顺序返回。"""
    return [_batch_detail(int(b["id"])) for b in _all_batches()]


def list_notes(status: str | None = None) -> list[dict[str, Any]]:
    """作品创作台视角：逐件交接签单工作台。"""
    notes = _all_notes()
    if status:
        notes = [n for n in notes if n.get("状态") == status]
    return [dict(n) for n in notes]


def list_artifacts() -> list[dict[str, Any]]:
    return [dict(row) for row in store.rows("physical_artifact")]


def list_exhibitions() -> list[dict[str, Any]]:
    return [dict(row) for row in store.rows("loan_exhibition")]
