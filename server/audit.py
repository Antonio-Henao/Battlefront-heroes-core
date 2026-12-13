"""Command 2 (saveUser / AuditChangeBatch) decoder and state mutation handlers."""

from __future__ import annotations

import time
from typing import Any, Callable

from server import battles as battles_mod
from server import state as state_mod
from server.codec import decode_bool, decode_string, decode_uintvar

HandlerFn = Callable[[dict[str, Any], int, int, bytes, int], tuple[int, str]]


# --- Helpers de cola de entrenamiento ---

def _queue_add(q: dict[str, Any], t_type: int, t_amt: int, ts: int) -> None:
    if t_amt <= 0:
        return
    items = q.setdefault("items", [])
    if not items:
        q["startTime"] = ts
    if items and int(items[-1]["typeId"]) == t_type:
        items[-1]["amount"] = int(items[-1]["amount"]) + t_amt
    else:
        items.append({"typeId": t_type, "amount": t_amt})


def _queue_remove(q: dict[str, Any], t_type: int, t_amt: int, from_front: bool) -> None:
    if t_amt <= 0:
        return
    items = q.setdefault("items", [])
    remaining = t_amt
    indices = range(len(items)) if from_front else range(len(items) - 1, -1, -1)
    for idx in indices:
        if remaining <= 0:
            break
        if int(items[idx]["typeId"]) == t_type:
            cur = int(items[idx]["amount"])
            take = min(cur, remaining)
            items[idx]["amount"] = cur - take
            remaining -= take
    q["items"] = [it for it in items if int(it["amount"]) > 0]


# --- Handlers por tipo de AuditChange ---

def _handle_place_unit(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    battle_id, offset = decode_string(payload, offset)
    donate_bid, offset = decode_uintvar(payload, offset)
    p_count, offset = decode_uintvar(payload, offset)
    placed_ids: list[int] = []
    troops = state.setdefault("troops", {})
    cur_battle = battles_mod.CURRENT_BATTLE
    hero_ids = state_mod.GAME_DATA.hero_ids

    for _ in range(p_count):
        # RpcRequest.writeBattleUnitPlacementInfo: instanceId, tileX, tileY, id, tickCount, level
        inst_id, offset = decode_uintvar(payload, offset)
        tile_x, offset = decode_uintvar(payload, offset)
        tile_y, offset = decode_uintvar(payload, offset)
        unit_id, offset = decode_uintvar(payload, offset)
        tick_cnt, offset = decode_uintvar(payload, offset)
        unit_lv, offset = decode_uintvar(payload, offset)
        placed_ids.append(unit_id)

        if cur_battle and cur_battle.get("battleId") == battle_id:
            cur_battle.setdefault("placements", []).append({
                "instanceId": inst_id,
                "tileX": tile_x,
                "tileY": tile_y,
                "id": unit_id,
                "tickCount": tick_cnt,
                "level": unit_lv,
            })
            cur_battle["totalTickCount"] = max(int(cur_battle.get("totalTickCount", 0)), tick_cnt + 1)

        if donate_bid == 0 and unit_id not in hero_ids:
            key = str(unit_id)
            if key in troops:
                troops[key]["amount"] = max(0, int(troops[key].get("amount", 0)) - 1)
        elif donate_bid > 0:
            outpost = state_mod.find_construction(state, donate_bid)
            if outpost is not None:
                cur_don = outpost.get("donatedTroops", [])
                for idx, entry in enumerate(cur_don):
                    if int(entry.get("actorId", 0)) == unit_id:
                        new_cnt = int(entry.get("count", 0)) - 1
                        if new_cnt > 0:
                            entry["count"] = new_cnt
                        else:
                            cur_don.pop(idx)
                        break

    _is_challenge, offset = decode_bool(payload, offset)
    return offset, f"PLACE_UNIT({placed_ids})"


def _handle_battle_validation(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    _bid, offset = decode_string(payload, offset)
    for _ in range(4):  # tickCount, oil, food, minerals
        _, offset = decode_uintvar(payload, offset)
    for fields_per_item in (3, 3, 2):  # unitPositions, buildingDmgs, heroDmgs
        cnt, offset = decode_uintvar(payload, offset)
        for _ in range(cnt * fields_per_item):
            _, offset = decode_uintvar(payload, offset)
    return offset, "BATTLE_VAL"


def _handle_empty(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    if action == 24:  # PURCHASE_WORKER
        max_id = max((int(w["id"]) for w in state["workers"]), default=0)
        state["workers"].append({"id": max_id + 1, "buildingId": 0})
    elif action in (22, 39):  # PURCHASE_RESEARCHING / FINISH_RESEARCH
        state_mod.complete_active_research(state)
    elif action == 23:  # CANCEL_RESEARCH
        state["troopsResearch"] = {"typeId": 0, "finishTime": 0, "labId": 0}
    elif action == 43:  # CLAIM_FACEBOOK_LIKE_REWARD
        state["hasClaimFaceBookLikeReward"] = True
    return offset, f"act={action}"


def _handle_build_msg(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    cid, offset = decode_uintvar(payload, offset)
    type_id, offset = decode_uintvar(payload, offset)
    unit_type, offset = decode_uintvar(payload, offset)
    x, offset = decode_uintvar(payload, offset)
    y, offset = decode_uintvar(payload, offset)

    gd = state_mod.GAME_DATA
    if unit_type == 0 and type_id != 100:
        unit_type = gd.get_unit_type(type_id)

    if unit_type == 7:
        # Newly spawned obstacle enters ready (state=2) without a worker
        build_time = 0
        b_state = 2
        finish_ts = 0
    else:
        build_time = gd.get_build_time(type_id, 0)
        b_state = 0 if build_time > 0 else 2
        finish_ts = ts + build_time if build_time > 0 else 0

    existing = state_mod.find_construction(state, cid)
    entry: dict[str, Any] = {
        "id": cid,
        "typeId": type_id,
        "unitType": unit_type,
        "level": 0,
        "x": x,
        "y": y,
        "state": b_state,
        "finishTime": finish_ts,
        "lastCollectTime": ts,
        "upgrading": False,
    }
    if unit_type == 7:
        pending = state.setdefault("pendingObstacles", {})
        entry["diamond"] = int(pending.pop(str(cid), gd.roll_obstacle_diamond(type_id)))

    if existing is None:
        state["constructions"].append(entry)
    else:
        existing.update(entry)

    if b_state == 0 and unit_type != 7 and gd.needs_worker(type_id, unit_type):
        state_mod.assign_worker(state, cid)
    elif b_state == 2 and gd.get_hero_id_for_building(type_id) is not None:
        state_mod.sync_heroes_with_buildings(state, ts)

    if action == 41:  # MOVE_BUILDING_OUT_OF_INVENTORY
        inv = state.setdefault("inventoryItems", {})
        cur_cnt = int(inv.get(str(type_id), 0))
        if cur_cnt > 1:
            inv[str(type_id)] = cur_cnt - 1
        else:
            inv.pop(str(type_id), None)

    return offset, f"BUILD(id={cid},type={type_id},ut={unit_type},pos={x},{y},bt={build_time}s)"


def _handle_build_id(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    cid, offset = decode_uintvar(payload, offset)
    c = state_mod.find_construction(state, cid)
    gd = state_mod.GAME_DATA

    if c is not None:
        type_id = int(c["typeId"])
        if action == 6:  # UPGRADE_BUILDING
            next_lv = int(c.get("level", 0)) + 1
            bt = gd.get_build_time(type_id, next_lv)
            c["state"] = 1
            c["upgrading"] = True
            c["finishTime"] = ts + bt if bt > 0 else ts
            state_mod.assign_worker(state, cid)
        elif action in (16, 18):  # COMPLETE_BUILDING / SKIP_TIME
            state_mod.complete_construction(state, c, ts)
        elif action == 17:  # CANCEL_BUILDING
            if int(c.get("unitType", 0)) == 7:
                c["state"] = 2
                c["finishTime"] = 0
            elif int(c.get("state", 2)) == 1 or c.get("upgrading"):
                c["state"] = 2
                c["finishTime"] = 0
                c["upgrading"] = False
            else:
                state["constructions"] = [b for b in state["constructions"] if int(b["id"]) != cid]
            state_mod.free_worker(state, cid)
        elif action == 8:  # COLLECT_BUILDING
            c["lastCollectTime"] = ts
            c["storedAmount"] = 0
        elif action == 27:  # REMOVE_OBSTACLE
            bt = gd.get_build_time(type_id, 0)
            c["state"] = 0
            c["finishTime"] = ts + bt if bt > 0 else ts
            state_mod.assign_worker(state, cid)
        elif action == 28:  # REMOVE_OBSTACLE_DONE
            state_mod.complete_construction(state, c, ts)
        elif action == 31:  # REMOVE_TRAPS
            state["constructions"] = [b for b in state["constructions"] if int(b["id"]) != cid]

    if action == 21:  # PURCHASE_TRAINING_SKIP_TIME
        queues = state.setdefault("trainingQueues", {})
        q = queues.pop(str(cid), None)
        if q:
            troops = state.setdefault("troops", {})
            for it in q.get("items", []):
                tid = int(it["typeId"])
                amt = int(it["amount"])
                if amt > 0:
                    key = str(tid)
                    cur = troops.get(key, {"typeId": tid, "amount": 0, "level": 0})
                    cur["amount"] = int(cur.get("amount", 0)) + amt
                    troops[key] = cur

    return offset, f"act={action}(id={cid})"


def _handle_move_building(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    pos_count, offset = decode_uintvar(payload, offset)
    moved = 0
    for _ in range(pos_count):
        cid, offset = decode_uintvar(payload, offset)
        x, offset = decode_uintvar(payload, offset)
        y, offset = decode_uintvar(payload, offset)
        c = state_mod.find_construction(state, cid)
        if c is not None:
            c["x"] = x
            c["y"] = y
            moved += 1
    return offset, f"MOVE({moved})"


def _handle_train(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    bid, offset = decode_uintvar(payload, offset)
    remove_flag, offset = decode_bool(payload, offset)
    t_count, offset = decode_uintvar(payload, offset)
    troop_pairs = []
    for _ in range(t_count):
        t_type, offset = decode_uintvar(payload, offset)
        t_amt, offset = decode_uintvar(payload, offset)
        troop_pairs.append((t_type, t_amt))

    queues = state.setdefault("trainingQueues", {})
    q = queues.setdefault(str(bid), {"startTime": ts, "items": []})
    if action == 9:  # TRAINING_TROOPS
        for t_type, t_amt in troop_pairs:
            if remove_flag:
                _queue_remove(q, t_type, t_amt, from_front=False)
            else:
                _queue_add(q, t_type, t_amt, ts)
        if not q.get("items"):
            queues.pop(str(bid), None)
    elif action == 25:  # FINISH_TRAINING
        troops = state.setdefault("troops", {})
        for t_type, t_amt in troop_pairs:
            key = str(t_type)
            cur = troops.get(key, {"typeId": t_type, "amount": 0, "level": 0})
            if remove_flag:
                cur["amount"] = max(0, int(cur.get("amount", 0)) - t_amt)
            else:
                cur["amount"] = int(cur.get("amount", 0)) + t_amt
            troops[key] = cur
            _queue_remove(q, t_type, t_amt, from_front=True)
        if q.get("items"):
            q["startTime"] = ts
        else:
            queues.pop(str(bid), None)
    return offset, f"TRAIN(act={action},bid={bid},troops={troop_pairs})"


def _handle_resource_msg(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    cur_id, offset = decode_uintvar(payload, offset)
    amt, offset = decode_uintvar(payload, offset)
    _winter, offset = decode_bool(payload, offset)
    if action == 52:  # PURCHASE_COLLECTIBLE
        inv = state.setdefault("inventoryItems", {})
        inv[str(cur_id)] = int(inv.get(str(cur_id), 0)) + max(1, amt)
    return offset, f"RES(act={action},id={cur_id},amt={amt})"


def _handle_research(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    lab_id, offset = decode_uintvar(payload, offset)
    tid, offset = decode_uintvar(payload, offset)
    gd = state_mod.GAME_DATA
    if tid in gd.trap_ids:
        cur_lv = int(state.get("traps", {}).get(str(tid), 0))
    else:
        cur_lv = int(state.get("troops", {}).get(str(tid), {}).get("level", 0))
    next_lv = cur_lv + 1
    r_time = gd.get_research_time(tid, next_lv)
    state["troopsResearch"] = {
        "typeId": tid,
        "finishTime": ts + r_time if r_time > 0 else ts,
        "labId": lab_id,
    }
    return offset, f"RESEARCH(tid={tid},nextLv={next_lv},time={r_time}s)"


def _handle_reset_queue(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    bid, offset = decode_uintvar(payload, offset)
    rt, offset = decode_uintvar(payload, offset)
    queues = state.setdefault("trainingQueues", {})
    if str(bid) in queues:
        queues[str(bid)]["startTime"] = rt
    return offset, f"RESET_QUEUE(bid={bid})"


def _handle_quest(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    qid, offset = decode_uintvar(payload, offset)
    is_ach, offset = decode_bool(payload, offset)
    if action == 29 and not is_ach:
        quests = state.setdefault("quests", {})
        if str(qid) not in quests:
            quests[str(qid)] = {"questId": qid, "rewarded": False, "startAmount": 0}
    elif action == 30:
        if is_ach:
            ach_ids = state.setdefault("achievementIds", [])
            if qid not in ach_ids:
                ach_ids.append(qid)
        else:
            quests = state.setdefault("quests", {})
            quests[str(qid)] = {"questId": qid, "rewarded": True, "startAmount": 0}
    return offset, f"QUEST(act={action},id={qid},ach={is_ach})"


def _handle_mark_battle(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    b_cnt, offset = decode_uintvar(payload, offset)
    read_ids = set()
    for _ in range(b_cnt):
        b_id, offset = decode_string(payload, offset)
        read_ids.add(b_id)
    _is_ch, offset = decode_bool(payload, offset)
    for log in state.get("battleLogs", []):
        if log.get("battleId") in read_ids:
            log["readed"] = True
    return offset, f"MARK_BATTLE({len(read_ids)})"


def _handle_int(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    val, offset = decode_uintvar(payload, offset)
    if action == 33:
        state["setting"] = val
    elif action == 34:
        state["tutorial"] = max(int(state.get("tutorial", 0)), val)
    return offset, f"INT(act={action},val={val})"


def _handle_nickname(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    name, offset = decode_string(payload, offset)
    state["nickName"] = name
    return offset, f"NICK({name})"


def _handle_mail(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    mid, offset = decode_uintvar(payload, offset)
    mails = state.setdefault("mails", [])
    if action == 36:  # READ_MAIL
        for m in mails:
            if int(m.get("id", -1)) == mid:
                m["mailStatus"] = 2
                m["readDate"] = ts
                break
        return offset, f"READ_MAIL(id={mid})"
    if action in (37, 53):  # REWARD_MAIL / DELETE_MAIL
        state["mails"] = [m for m in mails if int(m.get("id", -1)) != mid]
        label = "REWARD_MAIL" if action == 37 else "DELETE_MAIL"
        return offset, f"{label}(id={mid})"
    return offset, f"MAIL(act={action},id={mid})"


def _handle_store_list(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    s_cnt, offset = decode_uintvar(payload, offset)
    shown = []
    for _ in range(s_cnt):
        sid, offset = decode_uintvar(payload, offset)
        shown.append(sid)
    state["shownList"] = shown
    return offset, f"STORE_LIST({len(shown)})"


def _handle_bool(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    _, offset = decode_bool(payload, offset)
    return offset, f"BOOL(act={action})"


def _handle_shield(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    shield_type, offset = decode_uintvar(payload, offset)
    _winter, offset = decode_bool(payload, offset)
    dur = state_mod.GAME_DATA.get_shield_duration(shield_type)
    base_ts = max(ts, int(state.get("shieldDate", 0)))
    state["shieldDate"] = base_ts + dur
    return offset, f"SHIELD(type={shield_type},+{dur}s)"


def _handle_skip_hero(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    hero_type, offset = decode_uintvar(payload, offset)
    generals = state.setdefault("generals", {})
    key = str(hero_type)
    if key in generals:
        lv = int(generals[key].get("level", 0))
        generals[key]["hp"] = state_mod.GAME_DATA.get_hero_max_hp(hero_type, lv)
        generals[key]["hpRecoverFinishTime"] = 0
    return offset, f"SKIP_HERO({hero_type})"


def _handle_boost(state: dict[str, Any], action: int, ts: int, payload: bytes, offset: int) -> tuple[int, str]:
    b_type_id, offset = decode_uintvar(payload, offset)
    _unit_type_id, offset = decode_uintvar(payload, offset)
    boost_type, offset = decode_uintvar(payload, offset)
    gd = state_mod.GAME_DATA
    boosts = state.setdefault("buildingBoost", {})
    b_entry = boosts.setdefault(str(b_type_id), {})
    cur_lv = int(b_entry.get(str(boost_type), 0))
    max_lv = gd.get_boost_max_level(b_type_id, boost_type)
    new_lv = min(cur_lv + 1, max_lv)
    if new_lv > cur_lv:
        b_entry[str(boost_type)] = new_lv
        inv = state.setdefault("inventoryItems", {})
        for cid, cnt in gd.get_boost_cost(b_type_id, boost_type, new_lv):
            key = str(cid)
            rem = max(0, int(inv.get(key, 0)) - cnt)
            if rem > 0:
                inv[key] = rem
            else:
                inv.pop(key, None)
    return offset, f"BOOST(type={b_type_id},bt={boost_type},lv={new_lv})"


ACTION_HANDLERS: dict[int, HandlerFn] = {
    1: _handle_place_unit,
    3: _handle_shield,
    4: _handle_battle_validation,
    7: _handle_move_building,
    20: _handle_research,
    26: _handle_reset_queue,
    32: _handle_mark_battle,
    35: _handle_nickname,
    44: _handle_store_list,
    50: _handle_skip_hero,
    51: _handle_boost,
}
for _a in (22, 23, 24, 38, 39, 40, 42, 43, 49):
    ACTION_HANDLERS[_a] = _handle_empty
for _a in (5, 41, 45):
    ACTION_HANDLERS[_a] = _handle_build_msg
for _a in (6, 8, 16, 17, 18, 21, 27, 28, 31):
    ACTION_HANDLERS[_a] = _handle_build_id
for _a in (9, 25):
    ACTION_HANDLERS[_a] = _handle_train
for _a in (19, 52):
    ACTION_HANDLERS[_a] = _handle_resource_msg
for _a in (29, 30):
    ACTION_HANDLERS[_a] = _handle_quest
for _a in (33, 34):
    ACTION_HANDLERS[_a] = _handle_int
for _a in (36, 37, 53):
    ACTION_HANDLERS[_a] = _handle_mail
for _a in (46, 48):
    ACTION_HANDLERS[_a] = _handle_bool


def apply_save_command(state: dict[str, Any], payload: bytes) -> None:
    offset = 0
    count, offset = decode_uintvar(payload, offset)
    applied: list[str] = []
    now_ts = int(time.time())

    for _ in range(count):
        action, offset = decode_uintvar(payload, offset)
        ts, offset = decode_uintvar(payload, offset)
        if ts == 0:
            ts = now_ts

        handler = ACTION_HANDLERS.get(action)
        if handler is None:
            raise ValueError(f"Unsupported AuditChange action: {action}")
        offset, label = handler(state, action, ts, payload, offset)
        applied.append(label)

    oil, offset = decode_uintvar(payload, offset)
    food, offset = decode_uintvar(payload, offset)
    mineral, offset = decode_uintvar(payload, offset)
    diamonds, offset = decode_uintvar(payload, offset)

    state["oil"] = oil
    state["food"] = food
    state["mineral"] = mineral
    state["diamonds"] = diamonds
    state_mod.save_state(state)

    print(
        f"  [SAVE OK] {applied} | min={mineral} food={food} oil={oil} "
        f"dia={diamonds} xp={state['xp']} | edif={len(state['constructions'])} "
        f"workers={len(state['workers'])}"
    )
