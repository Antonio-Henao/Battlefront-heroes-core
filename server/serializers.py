"""Binary serializers for City, Army, BattleLog, User (getCurrentUser), and Leaderboards."""

from __future__ import annotations

import time
from typing import Any

from server import bots as bots_mod
from server import clans as clans_mod
from server import state as state_mod
from server.codec import (
    decode_bool,
    encode_bool,
    encode_intvar,
    encode_string,
    encode_uid,
    encode_uintvar,
)

TOURNAMENT_RANKS = [
    (0, 2000, 1, 1),
    (1, 1000, 2, 2),
    (2, 500, 3, 3),
    (3, 200, 4, 10),
    (4, 100, 11, 50),
    (5, 50, 51, 100),
    (6, 25, 101, 250),
]


def encode_city(
    constructions: list[dict[str, Any]],
    now_ts: int,
    traps: dict[str, int] | list[dict[str, Any]] | None = None,
    building_boost: dict[str, dict[str, int]] | None = None,
) -> bytes:
    buf = bytearray()
    buf += encode_uintvar(len(constructions))
    for c in constructions:
        unit_type = int(c.get("unitType", state_mod.GAME_DATA.get_unit_type(int(c["typeId"]))))
        b_state = int(c.get("state", 2))
        buf += encode_uintvar(int(c["id"]))
        buf += encode_uintvar(int(c["typeId"]))
        buf += encode_uintvar(unit_type)
        buf += encode_uintvar(int(c.get("level", 0)))
        buf += encode_uintvar(int(c["x"]))
        buf += encode_uintvar(int(c["y"]))
        buf += encode_uintvar(b_state)
        if b_state != 2:
            buf += encode_uintvar(int(c.get("finishTime", 0)))
        if unit_type == 8:  # RESOURCE_BUILDING_TYPE_ID
            buf += encode_uintvar(int(c.get("lastCollectTime", now_ts)))
            buf += encode_intvar(int(c.get("storedAmount", 0)))
            buf += encode_uintvar(int(c.get("canStolenNumber", 0)))
        elif unit_type == 7:  # OBSTACLES_TYPE_ID
            buf += encode_uintvar(int(c.get("diamond", 0)))
            buf += encode_uintvar(int(c.get("finishTime", 0)))
        elif unit_type == 6:  # TROOP_OUTPOST_TYPE_ID
            donated = c.get("donatedTroops", [])
            buf += encode_uintvar(len(donated))
            for dt in donated:
                buf += encode_uintvar(int(dt["actorId"]))
                buf += encode_uintvar(int(dt["count"]))
            buf += encode_uintvar(int(c.get("lastTroopRequestTime", 0)))

    # RpcResponse.readTrapsLevel(): level FIRST, then typeId
    trap_entries: list[tuple[int, int]] = []
    if isinstance(traps, dict):
        for tid_k, lv in traps.items():
            if int(lv) > 0:
                trap_entries.append((int(lv), int(tid_k)))
    elif isinstance(traps, list):
        for t in traps:
            trap_entries.append((int(t.get("level", 0)), int(t["typeId"])))
    buf += encode_uintvar(len(trap_entries))
    for lv, tid in trap_entries:
        buf += encode_uintvar(lv)
        buf += encode_uintvar(tid)

    # buildingBoost [] -> typeId + array(boostType, boostLevel)
    boost_items = []
    if isinstance(building_boost, dict):
        for tid_k, bmap in building_boost.items():
            if isinstance(bmap, dict) and bmap:
                lst = [(int(bt), int(blv)) for bt, blv in bmap.items() if int(blv) > 0]
                if lst:
                    boost_items.append((int(tid_k), lst))
    buf += encode_uintvar(len(boost_items))
    for tid, blist in boost_items:
        buf += encode_uintvar(tid)
        buf += encode_uintvar(len(blist))
        for btype, blv in blist:
            buf += encode_uintvar(btype)
            buf += encode_uintvar(blv)

    return bytes(buf)


def encode_troops(state: dict[str, Any], include_zero_leveled: bool = True) -> bytes:
    troops_list = []
    for t in state.get("troops", {}).values():
        amt = int(t.get("amount", 0))
        lv = int(t.get("level", 0))
        if amt > 0 or (include_zero_leveled and lv > 0):
            troops_list.append((amt, int(t["typeId"]), lv))
    buf = bytearray()
    buf += encode_uintvar(len(troops_list))
    for amt, tid, lv in troops_list:
        buf += encode_uintvar(amt)
        buf += encode_uintvar(tid)
        buf += encode_uintvar(lv)
    return bytes(buf)


def encode_generals(state: dict[str, Any]) -> bytes:
    gens = list(state.get("generals", {}).values())
    buf = bytearray()
    buf += encode_uintvar(len(gens))
    for g in gens:
        buf += encode_uintvar(int(g["typeId"]))
        buf += encode_uintvar(int(g.get("level", 0)))
        buf += encode_uintvar(int(g.get("hpRecoverFinishTime", 0)))
        buf += encode_uintvar(int(g.get("hp", 100)))
    return bytes(buf)


def encode_training_queues(state: dict[str, Any]) -> bytes:
    queues = []
    for bid_k, q in state.get("trainingQueues", {}).items():
        items = [it for it in q.get("items", []) if int(it.get("amount", 0)) > 0]
        if items:
            queues.append((int(q.get("startTime", int(time.time()))), int(bid_k), items))
    troops_state = state.get("troops", {})
    buf = bytearray()
    buf += encode_uintvar(len(queues))
    for start_ts, bid, items in queues:
        buf += encode_uintvar(start_ts)
        buf += encode_uintvar(bid)
        buf += encode_uintvar(len(items))
        for it in items:
            tid = int(it["typeId"])
            lv = int(troops_state.get(str(tid), {}).get("level", 0))
            buf += encode_uintvar(int(it["amount"]))
            buf += encode_uintvar(tid)
            buf += encode_uintvar(lv)
    return bytes(buf)


def encode_battle_log_entry(log: dict[str, Any]) -> bytes:
    """Serialize BeanBattleInfo matching RpcResponse.readBattleInfoLog."""
    buf = bytearray()
    buf += encode_string(log["battleId"])
    buf += encode_uid(int(log.get("opponentNetId", 7)), str(log.get("opponentUid", "bot")))
    buf += encode_uid(
        int(log.get("attackerNetId", state_mod.PLAYER_NETWORK_ID)),
        str(log.get("attackerUid", state_mod.PLAYER_UID)),
    )
    buf += encode_uintvar(int(log.get("food", 0)))
    buf += encode_uintvar(int(log.get("minerals", 0)))
    buf += encode_uintvar(int(log.get("oil", 0)))
    buf += encode_uintvar(int(log.get("foodGrab", 0)))
    buf += encode_uintvar(int(log.get("mineralsGrab", 0)))
    buf += encode_uintvar(int(log.get("oilGrab", 0)))
    buf += encode_uintvar(max(1, int(log.get("totalTickCount", 1))))
    buf += encode_uintvar(int(log.get("lostMedal", 0)))
    buf += encode_uintvar(int(log.get("winMedal", 0)))
    buf += encode_uintvar(int(log.get("opponentLostMedal", 0)))
    buf += encode_uintvar(int(log.get("opponentWinMedal", 0)))

    placements = log.get("placements", [])
    buf += encode_uintvar(len(placements))
    for p in placements:
        # RpcResponse.readBeanBattleUnitPlacementInfo lee tickCount ANTES de id
        buf += encode_uintvar(int(p["instanceId"]))
        buf += encode_uintvar(int(p["tileX"]))
        buf += encode_uintvar(int(p["tileY"]))
        buf += encode_uintvar(int(p["tickCount"]))
        buf += encode_uintvar(int(p["id"]))
        buf += encode_uintvar(int(p["level"]))

    buf += encode_uintvar(int(log.get("star", 0)))
    buf += encode_uintvar(int(log.get("damagePercent", 0)))
    buf += encode_bool(bool(log.get("readed", True)))
    buf += encode_string(str(log.get("opponentClanName", "")))
    buf += encode_string(str(log.get("opponentNickName", "Bot")))
    buf += encode_uintvar(int(log.get("opponentClanLogo", 0)))
    buf += encode_uintvar(int(log.get("opponentMedal", 100)))
    buf += encode_string(str(log.get("attackerClanName", "")))
    buf += encode_string(str(log.get("attackerNickName", "Tester")))
    buf += encode_uintvar(int(log.get("attackerClanLogo", 0)))
    buf += encode_uintvar(int(log.get("attackerMedal", 100)))
    buf += encode_bool(False)  # isAttackElite
    buf += encode_bool(False)  # isOpponentElite
    buf += encode_uintvar(int(log.get("date", int(time.time()))))
    buf += encode_bool(bool(log.get("replayInvalid", False)))
    buf += encode_bool(bool(log.get("haveRevenged", False)))
    return bytes(buf)


def encode_mail(mail: dict[str, Any]) -> bytes:
    """Serialize Mail matching RpcResponse.readMail."""
    mtype = int(mail.get("mailType", 0))
    buf = bytearray()
    buf += encode_uintvar(mtype)
    if mtype == 1:
        buf += encode_uintvar(int(mail.get("clanId", 0)))
    elif mtype == 6:
        buf += encode_uintvar(int(mail.get("rewardDiamond", 0)))
    buf += encode_uintvar(int(mail.get("id", 1)))
    buf += encode_uintvar(int(mail.get("mailStatus", 1)))
    buf += encode_string(str(mail.get("message", "")))
    buf += encode_uid(
        int(mail.get("senderNetId", state_mod.PLAYER_NETWORK_ID)),
        str(mail.get("senderUid", "system")),
    )
    buf += encode_uintvar(int(mail.get("sendDate", int(time.time()))))
    buf += encode_uintvar(int(mail.get("readDate", 0)))
    return bytes(buf)


def build_user_body(
    state: dict[str, Any],
    now_ts: int | None = None,
    include_trailing: bool = True,
    is_visit: bool = False,
    clan_obj_override: dict[str, Any] | None = None,
) -> bytes:
    if now_ts is None:
        now_ts = int(time.time())

    cc_leveled_offline = False if is_visit else state_mod.reconcile_timers(state, now_ts)
    if not is_visit and include_trailing:
        login_events = state_mod.prepare_login_events(state, now_ts)
    else:
        login_events = {
            "day": 0,
            "is_first_login": False,
            "daily_bonus_type": 0,
            "daily_bonus_num": 0,
            "new_obstacles": [],
        }

    uid_net = int(state.get("networkId", state_mod.PLAYER_NETWORK_ID))
    uid_str = str(state.get("uid", state_mod.PLAYER_UID))

    # Resolver clan actual del usuario o bot visitado
    clan_obj = None
    clan_id = int(state.get("clanId", 0))
    clan_logo = int(state.get("clanLogo", 0))
    clan_name = str(state.get("clanName", ""))
    if not is_visit and clan_id > 0:
        clan_obj = clan_obj_override if clan_obj_override is not None else clans_mod.get_player_clan(state)
        if clan_obj is not None:
            clan_logo = int(clan_obj.get("clanLogo", 0))
            clan_name = str(clan_obj.get("clanName", ""))
        else:
            clan_id = 0
            state["clanId"] = 0

    buf = bytearray()
    mask = 7 if is_visit else 47  # Visits: COMMON|CITY|RESOURCE; Player: + BATTLES(8) + MAILS(32)
    buf += encode_uintvar(mask)

    # --- COMMON_INFO (1) ---
    buf += encode_uid(uid_net, uid_str)
    buf += encode_uintvar(int(state.get("diamonds", 5000)))
    buf += encode_bool(False)  # isSpender
    buf += encode_uintvar(int(state.get("mineral", 1000)))
    buf += encode_uintvar(int(state.get("food", 1000)))
    buf += encode_uintvar(int(state.get("oil", 500)))
    buf += encode_uintvar(int(state.get("xp", 10)))
    buf += encode_uintvar(int(state.get("medals", 100)))
    buf += encode_uintvar(int(state.get("tournamentAmount", 0)))
    buf += encode_uintvar(clan_id)
    buf += encode_uintvar(clan_logo)
    buf += encode_uintvar(0)  # dateCanLogIn
    buf += encode_uintvar(int(state.get("shieldDate", 0)))
    buf += encode_uintvar(int(state.get("createTime", now_ts)))
    buf += encode_string(str(state.get("nickName", "Tester")))
    if clan_id > 0:
        buf += encode_string(clan_name)
    buf += encode_bool(int(state.get("medals", 100)) >= 2000)  # isEliteMedal

    # --- CITY (2) ---
    buf += encode_city(
        state.get("constructions", []),
        now_ts,
        traps=state.get("traps", {}),
        building_boost=state.get("buildingBoost", {}),
    )

    # --- RESOURCE (4) ---
    buf += encode_generals(state)
    buf += encode_troops(state, include_zero_leveled=True)
    buf += encode_training_queues(state)

    res = state.get("troopsResearch", {})
    buf += encode_uintvar(int(res.get("finishTime", 0)))
    buf += encode_uintvar(int(res.get("typeId", 0)))
    buf += encode_uintvar(0)  # rewardUnlockTroops []

    workers = state.get("workers", [])
    buf += encode_uintvar(len(workers))
    for w in workers:
        buf += encode_uintvar(int(w["id"]))
        buf += encode_uintvar(int(w.get("buildingId", 0)))

    buf += encode_uintvar(0)  # storeItemColldownDates []

    quests = list(state.get("quests", {}).values())
    buf += encode_uintvar(len(quests))
    for q in quests:
        rewarded = bool(q.get("rewarded", False))
        buf += encode_uintvar(int(q["questId"]))
        buf += encode_bool(rewarded)
        if not rewarded:
            buf += encode_uintvar(int(q.get("startAmount", 0)))

    ach_datas = state.get("achievementDatas", {})
    buf += encode_uintvar(len(ach_datas))
    for aid_k, amt in ach_datas.items():
        buf += encode_uintvar(int(aid_k))
        buf += encode_uintvar(int(amt))

    ach_ids = state.get("achievementIds", [])
    buf += encode_uintvar(len(ach_ids))
    for aid in ach_ids:
        buf += encode_uintvar(int(aid))

    new_obstacles = login_events["new_obstacles"]
    buf += encode_uintvar(len(new_obstacles))
    for obs in new_obstacles:
        buf += encode_uintvar(int(obs["instanceId"]))
        buf += encode_uintvar(int(obs["typeId"]))
        buf += encode_uintvar(int(obs["diamond"]))
    buf += encode_uintvar(int(state.get("setting", 0)))
    buf += encode_uintvar(int(state.get("tutorial", 148)))
    buf += encode_uintvar(int(state.get("forceFightMap", 0)))
    buf += encode_uintvar(0)  # challengeLogList []

    inv_items = [(int(k), int(v)) for k, v in state.get("inventoryItems", {}).items() if int(v) > 0]
    buf += encode_uintvar(len(inv_items))
    for tid, cnt in inv_items:
        buf += encode_uintvar(tid)
        buf += encode_uintvar(cnt)

    buf += encode_uintvar(0)  # purchaseedIds []
    buf += encode_uintvar(0)  # openPannelDate (Date)

    shown_list = state.get("shownList", [])
    buf += encode_uintvar(len(shown_list))
    for sid in shown_list:
        buf += encode_uintvar(int(sid))

    buf += encode_bool(bool(state.get("hasClaimFaceBookLikeReward", False)))
    buf += encode_uintvar(int(login_events["day"]))  # day (0-indexed en PropertyDailyBonus)
    buf += encode_uintvar(int(state.get("winCount3Star", 0)))
    gifts = state.get("clanMemberGiftSentList", [])
    buf += encode_uintvar(len(gifts))
    for g in gifts:
        buf += encode_uid(int(g.get("networkId", state_mod.PLAYER_NETWORK_ID)), str(g.get("uid", "")))
    buf += encode_uintvar(int(state.get("battleTimesToday", 0)))
    buf += encode_uintvar(0)  # friendRewardedCount
    buf += encode_uintvar(0)  # diamondFlashSaleFinishDate (Date)

    # --- BATTLES (8) ---
    if mask & 8:
        buf += encode_uintvar(0)  # buildingDestroyed []
        logs = state.get("battleLogs", [])
        buf += encode_uintvar(len(logs))
        for log in logs:
            buf += encode_battle_log_entry(log)
        buf += encode_uintvar(0)  # challengeLogHeaders []

    # --- MAILS (32) ---
    if mask & 32:
        mails = state.get("mails", [])
        buf += encode_uintvar(len(mails))
        for mail in mails:
            buf += encode_mail(mail)

    if not include_trailing:
        return bytes(buf)

    # RpcClient.getCurrentUserResponseHandler: if (user.hasClan()) user.clan = response.readClan();
    if clan_id > 0 and clan_obj is not None:
        buf += clans_mod.encode_clan(clan_obj)

    # --- getCurrentUserResponseHandler trailing fields ---
    campaign_rewards = state_mod.GAME_DATA.get_campaign_rewards()
    week_end_ts = now_ts + 7 * 86400
    buf += encode_bool(cc_leveled_offline)
    buf += encode_uintvar(int(login_events["daily_bonus_type"]))   # dailyBonusType
    buf += encode_uintvar(int(login_events["daily_bonus_num"]))    # dailyBonusNumber
    buf += encode_uintvar(week_end_ts)  # topPlayerFinishDate
    buf += encode_uintvar(0)            # clanMemberReward
    buf += encode_uintvar(0)            # dateToMaintanance
    buf += encode_bool(bool(login_events["is_first_login"]))       # isFirstLogInToday
    buf += encode_uintvar(len(campaign_rewards))
    buf += encode_uintvar(len(campaign_rewards))
    for rw in campaign_rewards:
        buf += encode_uintvar(int(rw))
    buf += encode_uintvar(int(state.get("currentSinglePlayMission", 0)))
    buf += encode_uintvar(int(state.get("currentEventMission", 0)))
    buf += encode_uintvar(8000)         # tournamentType = TYPE_DESTORY_BUILDING
    buf += encode_uintvar(week_end_ts)  # tournamentEndDate

    buf += encode_uintvar(len(TOURNAMENT_RANKS))
    for rid, dia_rew, r_start, r_end in TOURNAMENT_RANKS:
        buf += encode_uintvar(rid)
        buf += encode_uintvar(dia_rew)
        buf += encode_uintvar(r_start)
        buf += encode_uintvar(r_end)
    buf += encode_bool(False)           # shouldPopCrossPromotion
    return bytes(buf)


def build_top_players_body(state: dict[str, Any], payload: bytes = b"") -> bytes:
    """Build the local leaderboard with 24 bot commanders (each with a unique base) + the player."""
    is_medal = True
    if payload:
        try:
            is_medal, _ = decode_bool(payload, 0)
        except Exception:
            is_medal = True

    nick = str(state.get("nickName", "Tester"))
    xp = int(state.get("xp", 10))
    player_score = int(state.get("medals", 100)) if is_medal else int(state.get("tournamentAmount", 0))
    entries = [
        (state_mod.PLAYER_NETWORK_ID, state_mod.PLAYER_UID, player_score, xp, nick),
    ]
    for bot in bots_mod.BOT_PROFILES:
        score = int(bot["medals"]) if is_medal else int(bot["tournamentAmount"])
        entries.append((int(bot["networkId"]), str(bot["uid"]), score, int(bot["xp"]), str(bot["nickName"])))

    entries.sort(key=lambda e: e[2], reverse=True)
    buf = bytearray()
    buf += encode_uintvar(len(entries))
    for net_id, uid, score, p_xp, name in entries:
        buf += encode_uid(net_id, uid)
        buf += encode_uintvar(score)
        buf += encode_uintvar(score)
        buf += encode_uintvar(p_xp)
        buf += encode_string(name)
    return bytes(buf)
