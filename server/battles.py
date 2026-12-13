"""Battle matchmaking, Single Player campaign, Training Missions, battle sync, and replays."""

from __future__ import annotations

import math
import time
from typing import Any

from server import clans as clans_mod
from server import state as state_mod
from server.codec import (
    decode_bool,
    decode_intvar,
    decode_string,
    decode_uid,
    decode_uintvar,
    encode_bool,
    encode_string,
    encode_uid,
    encode_uintvar,
)
from server.serializers import encode_city, encode_troops

FALLBACK_BOT_BASES = [
    {
        "levelNum": 1,
        "uid": "bot_outpost_1",
        "name": "Puesto de Avanzada",
        "clanName": "Bots Alfa",
        "ccLevel": 0,
        "medals": 80,
        "food": 1500,
        "minerals": 1500,
        "oil": 300,
        "winMedal": 25,
        "lostMedal": 10,
        "constructions": [
            {"id": 1, "typeId": 100, "unitType": 0, "level": 0, "x": 20, "y": 20, "state": 2},
            {"id": 2, "typeId": 102, "unitType": 2, "level": 0, "x": 16, "y": 20, "state": 2},
            {"id": 3, "typeId": 103, "unitType": 2, "level": 0, "x": 26, "y": 20, "state": 2},
            {"id": 4, "typeId": 112, "unitType": 1, "level": 0, "x": 20, "y": 15, "state": 2},
            {"id": 5, "typeId": 113, "unitType": 1, "level": 0, "x": 20, "y": 26, "state": 2},
            {"id": 6, "typeId": 109, "unitType": 8, "level": 0, "x": 15, "y": 15, "state": 2, "storedAmount": 400, "canStolenNumber": 400},
            {"id": 7, "typeId": 110, "unitType": 8, "level": 0, "x": 26, "y": 26, "state": 2, "storedAmount": 400, "canStolenNumber": 400},
        ],
        "traps": [],
    },
]

LAST_MATCH_LEVEL_NUM = 0
BATTLE_SEQ = 0
CURRENT_BATTLE: dict[str, Any] = {}


def _select_enemy_base(state: dict[str, Any], msg_type: int, payload: bytes) -> tuple[dict[str, Any], str]:
    global LAST_MATCH_LEVEL_NUM
    gd = state_mod.GAME_DATA

    if msg_type == 16:  # Training Mission / Single Player / Event
        is_event = False
        if payload:
            try:
                is_event, _ = decode_bool(payload, 0)
            except Exception:
                is_event = False
        if is_event:
            mission = gd.get_campaign_mission(int(state.get("currentEventMission", 0)))
            return (mission if mission is not None else FALLBACK_BOT_BASES[0]), "event"

        ffm = int(state.get("forceFightMap", 0))
        if ffm < 5:
            lvl_num = min(5, ffm + 1)
            base = dict(gd.official_maps.get(lvl_num, FALLBACK_BOT_BASES[0]))
            base["uid"] = f"training_{lvl_num}"
            base["name"] = f"Training Mission {lvl_num}"
            base["clanName"] = "Training"
            base["diamondReward"] = 5
            return base, "training"

        mission = gd.get_campaign_mission(int(state.get("currentSinglePlayMission", 0)))
        return (mission if mission is not None else FALLBACK_BOT_BASES[0]), "campaign"

    # msg_type == 5 (Matchmaking o Campaign con clanId=999999) or 64 (debugBattlePlayer)
    cc_level = state_mod.get_command_center_level(state)
    medals = int(state.get("medals", 100))
    clan_id = 0
    if msg_type == 5 and payload:
        try:
            cc_level, off = decode_uintvar(payload, 0)
            medals, off = decode_uintvar(payload, off)
            clan_id, off = decode_uintvar(payload, off)
        except Exception:
            pass
    if clan_id == 999999:
        mission = gd.get_campaign_mission(int(state.get("currentSinglePlayMission", 0)))
        return (mission if mission is not None else FALLBACK_BOT_BASES[0]), "campaign"

    base = gd.pick_matchmaking_base(cc_level, medals, LAST_MATCH_LEVEL_NUM)
    if base is not None:
        LAST_MATCH_LEVEL_NUM = int(base.get("levelNum", 0))
        return base, "matchmaking"
    return FALLBACK_BOT_BASES[0], "matchmaking"


def build_battle_info_body(state: dict[str, Any], msg_type: int, payload: bytes) -> bytes:
    global BATTLE_SEQ
    BATTLE_SEQ += 1
    now_ts = int(time.time())
    bot, mode = _select_enemy_base(state, msg_type, payload)
    battle_id = f"battle_{now_ts}_{BATTLE_SEQ}"

    if mode == "matchmaking":
        state["battleTimesToday"] = int(state.get("battleTimesToday", 0)) + 1

    CURRENT_BATTLE.clear()
    CURRENT_BATTLE.update({
        "battleId": battle_id,
        "mode": mode,
        "botUid": bot["uid"],
        "botName": bot["name"],
        "botClanName": bot.get("clanName", ""),
        "botMedals": int(bot.get("medals", 100)),
        "foodTotal": int(bot.get("food", 1000)),
        "mineralsTotal": int(bot.get("minerals", 1000)),
        "oilTotal": int(bot.get("oil", 0)),
        "winMedal": int(bot.get("winMedal", 20)),
        "lostMedal": int(bot.get("lostMedal", 10)),
        "diamondReward": int(bot.get("diamondReward", 0)),
        "constructions": bot["constructions"],
        "traps": bot.get("traps", []),
        "oil": 0,
        "food": 0,
        "minerals": 0,
        "star": 0,
        "damagePercent": 0,
        "totalTickCount": 0,
        "destroyedCount": 0,
        "placements": [],
        "startTime": now_ts,
    })

    buf = bytearray(_encode_battle_header(state, bot, battle_id, now_ts))
    buf += encode_troops(state, include_zero_leveled=False)
    # donateTroops [] desde Outposts con refuerzos del clan
    outpost_donates = [
        (int(c["id"]), c.get("donatedTroops", []))
        for c in state.get("constructions", [])
        if int(c.get("unitType", 0)) == 6 and c.get("donatedTroops")
    ]
    buf += encode_uintvar(len(outpost_donates))
    for oid, dt_list in outpost_donates:
        buf += encode_uintvar(oid)
        buf += encode_uintvar(len(dt_list))
        for dt in dt_list:
            buf += encode_uintvar(int(dt["actorId"]))
            buf += encode_uintvar(int(dt["count"]))

    print(
        f"  [BATTLE {mode.upper()}] Rival '{bot['name']}' (id={battle_id}, "
        f"edif={len(bot['constructions'])}, food={bot['food']}, min={bot['minerals']}, oil={bot['oil']})"
    )
    return bytes(buf)


def _encode_battle_header(
    state: dict[str, Any],
    bot: dict[str, Any],
    battle_id: str,
    now_ts: int,
) -> bytes:
    """Encode BeanBattleHeader matching RpcResponse.readNormalBattleInfo."""
    player_clan = clans_mod.get_player_clan(state)
    att_clan_name = str(player_clan["clanName"]) if player_clan else ""
    att_clan_logo = int(player_clan["clanLogo"]) if player_clan else 0

    buf = bytearray()
    buf += encode_uid(7, bot["uid"])
    buf += encode_string(battle_id)
    buf += encode_uintvar(int(bot["food"]))
    buf += encode_uintvar(int(bot["minerals"]))
    buf += encode_uintvar(int(bot["oil"]))
    buf += encode_uintvar(int(bot["lostMedal"]))
    buf += encode_uintvar(int(bot["winMedal"]))
    buf += encode_string(bot.get("clanName", ""))
    buf += encode_string(bot["name"])
    buf += encode_uintvar(int(bot.get("clanLogo", 0)))
    buf += encode_uintvar(int(bot["medals"]))
    buf += encode_string(att_clan_name)
    buf += encode_string(str(state.get("nickName", "Tester")))
    buf += encode_uintvar(att_clan_logo)
    buf += encode_uintvar(int(state.get("medals", 100)))
    buf += encode_bool(False)  # isAttackElite
    buf += encode_bool(False)  # isOpponentElite
    buf += encode_city(bot["constructions"], now_ts, traps=bot.get("traps", []))
    buf += encode_uintvar(0)  # opponentTroopLevels []
    buf += encode_uintvar(0)  # attackerDecorations []
    buf += encode_uintvar(0)  # opponentGenerals []
    return bytes(buf)


def handle_revenge_battle(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 8: revengeBattle — launch a real revenge battle against an attacker from the Defense Log."""
    from server import bots as bots_mod

    now_ts = int(time.time())
    try:
        (_opp_net, opp_uid), off = decode_uid(payload, 0)
        orig_battle_id, _ = decode_string(payload, off)
    except Exception:
        return encode_bool(False) + encode_uintvar(1)

    target_log = None
    for log in state.get("battleLogs", []):
        if log.get("battleId") == orig_battle_id:
            target_log = log
            break

    if target_log is not None and target_log.get("haveRevenged", False):
        return encode_bool(False) + encode_uintvar(1)

    bot_visit = bots_mod.build_bot_visit_state(opp_uid)
    if bot_visit is not None:
        bot = {
            "uid": opp_uid,
            "name": str(bot_visit["nickName"]),
            "clanName": str(bot_visit.get("clanName", "")),
            "clanLogo": int(bot_visit.get("clanLogo", 0)),
            "medals": int(bot_visit.get("medals", 100)),
            "food": max(3000, int(bot_visit.get("food", 8000)) // 4),
            "minerals": max(3000, int(bot_visit.get("mineral", 8000)) // 4),
            "oil": max(0, int(bot_visit.get("oil", 500)) // 4),
            "winMedal": 25,
            "lostMedal": 10,
            "constructions": bot_visit["constructions"],
            "traps": [
                {"typeId": int(tid), "level": int(lv)}
                for tid, lv in bot_visit.get("traps", {}).items()
            ],
        }
    else:
        bot, _ = _select_enemy_base(state, 5, b"")
        bot = dict(bot)
        bot["uid"] = opp_uid

    revenge_bid = f"revenge_{now_ts}_{len(state.get('battleLogs', [])) + 1}"
    CURRENT_BATTLE.clear()
    CURRENT_BATTLE.update({
        "battleId": revenge_bid,
        "mode": "revenge",
        "botUid": bot["uid"],
        "botName": bot["name"],
        "botClanName": bot.get("clanName", ""),
        "botMedals": int(bot.get("medals", 100)),
        "foodTotal": int(bot["food"]),
        "mineralsTotal": int(bot["minerals"]),
        "oilTotal": int(bot["oil"]),
        "winMedal": int(bot["winMedal"]),
        "lostMedal": int(bot["lostMedal"]),
        "diamondReward": 0,
        "constructions": bot["constructions"],
        "traps": bot.get("traps", []),
        "oil": 0,
        "food": 0,
        "minerals": 0,
        "star": 0,
        "damagePercent": 0,
        "totalTickCount": 0,
        "destroyedCount": 0,
        "placements": [],
        "startTime": now_ts,
    })

    if target_log is not None:
        target_log["haveRevenged"] = True
        state_mod.save_state(state)

    print(f"  [BATTLE REVENGE] Revenge against '{bot['name']}' (id={revenge_bid}, buildings={len(bot['constructions'])})")
    return encode_bool(True) + _encode_battle_header(state, bot, revenge_bid, now_ts)


def handle_battle_sync(state: dict[str, Any], payload: bytes) -> None:
    try:
        offset = 0
        battle_id, offset = decode_string(payload, offset)
        tick_cnt, offset = decode_uintvar(payload, offset)
        _tower1, offset = decode_uintvar(payload, offset)
        _tower2, offset = decode_intvar(payload, offset)
        oil, offset = decode_uintvar(payload, offset)
        food, offset = decode_uintvar(payload, offset)
        minerals, offset = decode_uintvar(payload, offset)
        star, offset = decode_uintvar(payload, offset)
        dmg, offset = decode_uintvar(payload, offset)

        CURRENT_BATTLE["battleId"] = battle_id
        CURRENT_BATTLE["totalTickCount"] = max(int(CURRENT_BATTLE.get("totalTickCount", 0)), tick_cnt)
        CURRENT_BATTLE["oil"] = max(int(CURRENT_BATTLE.get("oil", 0)), oil)
        CURRENT_BATTLE["food"] = max(int(CURRENT_BATTLE.get("food", 0)), food)
        CURRENT_BATTLE["minerals"] = max(int(CURRENT_BATTLE.get("minerals", 0)), minerals)
        CURRENT_BATTLE["star"] = max(int(CURRENT_BATTLE.get("star", 0)), star)
        CURRENT_BATTLE["damagePercent"] = max(int(CURRENT_BATTLE.get("damagePercent", 0)), dmg)

        if offset < len(payload):
            rd_cnt, offset = decode_uintvar(payload, offset)
            for _ in range(rd_cnt):
                for _ in range(4):
                    _, offset = decode_uintvar(payload, offset)
            bd_cnt, offset = decode_uintvar(payload, offset)
            for _ in range(bd_cnt):
                _, offset = decode_uintvar(payload, offset)
            CURRENT_BATTLE["destroyedCount"] = max(int(CURRENT_BATTLE.get("destroyedCount", 0)), bd_cnt)

            op_cnt, offset = decode_uintvar(payload, offset)
            for _ in range(op_cnt):
                _, offset = decode_uintvar(payload, offset)
            _, offset = decode_uid(payload, offset)
            _, offset = decode_bool(payload, offset)

            gd_cnt, offset = decode_uintvar(payload, offset)
            now_ts = int(time.time())
            generals = state.setdefault("generals", {})
            gd = state_mod.GAME_DATA
            for _ in range(gd_cnt):
                h_type, offset = decode_uintvar(payload, offset)
                h_hp, offset = decode_uintvar(payload, offset)
                key = str(h_type)
                if key in generals:
                    lv = int(generals[key].get("level", 0))
                    max_hp = gd.get_hero_max_hp(h_type, lv)
                    regen = gd.get_hero_regen_per_sec(h_type, lv)
                    missing_hp = max(0, max_hp - h_hp)
                    generals[key]["hp"] = min(max_hp, h_hp)
                    generals[key]["hpRecoverFinishTime"] = (
                        now_ts + math.ceil(missing_hp / regen) if missing_hp > 0 else 0
                    )

        print(
            f"  [BATTLE SYNC] {battle_id} tick={tick_cnt} | dmg={dmg}% stars={star} "
            f"loot=(min={minerals}, food={food}, oil={oil})"
        )
    except Exception as exc:
        print(f"  [BATTLE SYNC WARN] {exc}")


def handle_battle_end(state: dict[str, Any]) -> bytes:
    if not CURRENT_BATTLE:
        return encode_uintvar(0)

    now_ts = int(time.time())
    mode = CURRENT_BATTLE.get("mode", "matchmaking")
    oil = int(CURRENT_BATTLE.get("oil", 0))
    food = int(CURRENT_BATTLE.get("food", 0))
    minerals = int(CURRENT_BATTLE.get("minerals", 0))
    star = int(CURRENT_BATTLE.get("star", 0))
    dmg = int(CURRENT_BATTLE.get("damagePercent", 0))
    win_medal = int(CURRENT_BATTLE.get("winMedal", 20))
    lost_medal = int(CURRENT_BATTLE.get("lostMedal", 10))
    attacker_medals_before = int(state.get("medals", 100))

    state["oil"] = int(state.get("oil", 0)) + oil
    state["food"] = int(state.get("food", 0)) + food
    state["mineral"] = int(state.get("mineral", 0)) + minerals

    destroyed_cnt = int(CURRENT_BATTLE.get("destroyedCount", 0))
    if destroyed_cnt > 0:
        state["tournamentAmount"] = int(state.get("tournamentAmount", 0)) + destroyed_cnt

    extra_msg = ""
    if mode == "training":
        if star > 0:
            ffm = int(state.get("forceFightMap", 0))
            if ffm < 5:
                state["forceFightMap"] = ffm + 1
                state["diamonds"] = int(state.get("diamonds", 0)) + 5
                extra_msg = f" | TRAINING {ffm + 1}/5 (+5 diamonds)"
    elif mode == "campaign":
        if star > 0:
            cur_m = int(state.get("currentSinglePlayMission", 0))
            total_m = len(state_mod.GAME_DATA.campaign_missions)
            if cur_m < total_m:
                dia_rew = int(CURRENT_BATTLE.get("diamondReward", 0))
                state["diamonds"] = int(state.get("diamonds", 0)) + dia_rew
                state["currentSinglePlayMission"] = cur_m + 1
                extra_msg = f" | CAMPAIGN {cur_m + 1}/{total_m} (+{dia_rew} diamonds)"
    elif mode == "event":
        if star > 0:
            state["currentEventMission"] = int(state.get("currentEventMission", 0)) + 1
    else:
        if star > 0:
            state["medals"] = attacker_medals_before + win_medal
        elif CURRENT_BATTLE.get("placements"):
            state["medals"] = max(0, attacker_medals_before - lost_medal)

    if star >= 3:
        state["winCount3Star"] = int(state.get("winCount3Star", 0)) + 1

    # Collectible drops for Building Boosts on battle victory (matchmaking, campaign, or revenge)
    drops: list[tuple[int, int]] = []
    if star > 0 and mode in ("matchmaking", "campaign", "revenge"):
        drops = state_mod.GAME_DATA.roll_collectible_drops(star)
        if drops:
            inv = state.setdefault("inventoryItems", {})
            for cid, cnt in drops:
                inv[str(cid)] = int(inv.get(str(cid), 0)) + cnt
            extra_msg += f" | drops={drops}"

    if CURRENT_BATTLE.get("placements"):
        log_entry = {
            "battleId": CURRENT_BATTLE["battleId"],
            "opponentNetId": 7,
            "opponentUid": CURRENT_BATTLE.get("botUid", "bot"),
            "attackerNetId": state_mod.PLAYER_NETWORK_ID,
            "attackerUid": state_mod.PLAYER_UID,
            "food": CURRENT_BATTLE.get("foodTotal", 0),
            "minerals": CURRENT_BATTLE.get("mineralsTotal", 0),
            "oil": CURRENT_BATTLE.get("oilTotal", 0),
            "foodGrab": food,
            "mineralsGrab": minerals,
            "oilGrab": oil,
            "totalTickCount": max(1, int(CURRENT_BATTLE.get("totalTickCount", 1))),
            "lostMedal": lost_medal,
            "winMedal": win_medal,
            "opponentLostMedal": win_medal,
            "opponentWinMedal": lost_medal,
            "placements": CURRENT_BATTLE.get("placements", []),
            "star": star,
            "damagePercent": dmg,
            "readed": True,
            "opponentClanName": CURRENT_BATTLE.get("botClanName", ""),
            "opponentNickName": CURRENT_BATTLE.get("botName", "Bot"),
            "opponentClanLogo": 0,
            "opponentMedal": int(CURRENT_BATTLE.get("botMedals", 100)),
            "attackerClanName": "",
            "attackerNickName": str(state.get("nickName", "Tester")),
            "attackerClanLogo": 0,
            "attackerMedal": attacker_medals_before,
            "date": now_ts,
            "replayInvalid": False,
            "haveRevenged": False,
            "constructions": CURRENT_BATTLE.get("constructions", []),
            "traps": CURRENT_BATTLE.get("traps", []),
        }
        logs = state.setdefault("battleLogs", [])
        logs.insert(0, log_entry)
        del logs[state_mod.MAX_BATTLE_LOGS :]

    state_mod.save_state(state)
    print(
        f"  [BATTLE END] '{CURRENT_BATTLE.get('botName', '?')}' | stars={star} dmg={dmg}% | "
        f"loot: +{minerals} min, +{food} food, +{oil} oil | medals={state['medals']}{extra_msg}"
    )
    CURRENT_BATTLE.clear()

    resp = bytearray()
    resp += encode_uintvar(len(drops))
    for cid, cnt in drops:
        resp += encode_uintvar(cid)
        resp += encode_uintvar(cnt)
    return bytes(resp)


def handle_get_battle_log(state: dict[str, Any], payload: bytes) -> bytes:
    """Handle msg_type == 3 (getBattleLog) to serve battle replays."""
    now_ts = int(time.time())
    battle_id = ""
    try:
        battle_id, _ = decode_string(payload, 0)
    except Exception:
        pass

    constructions = FALLBACK_BOT_BASES[0]["constructions"]
    traps: list[dict[str, Any]] = []
    for log in state.get("battleLogs", []):
        if log.get("battleId") == battle_id and log.get("constructions"):
            constructions = log["constructions"]
            traps = log.get("traps", [])
            break

    buf = bytearray()
    buf += encode_city(constructions, now_ts, traps=traps)
    buf += encode_uintvar(0)  # donateTroopsLevel []
    buf += encode_uintvar(0)  # decorations []
    buf += encode_uintvar(0)  # opponentHeros []
    print(f"  [REPLAY] Serving map for battleId={battle_id} (buildings={len(constructions)})")
    return bytes(buf)
