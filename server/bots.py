"""Believable bot commander profiles, unique official bases for visits, and bot clans."""

from __future__ import annotations

import time
from typing import Any

from server import state as state_mod

# 5 pre-populated bot clans covering beginner to Elite League
BOT_CLANS_TEMPLATE: list[dict[str, Any]] = [
    {
        "id": 101,
        "clanName": "Iron Vanguard",
        "clanDesc": "Open squad for new commanders. Active donations!",
        "clanLogo": 20104,  # bg_2 + s_104
        "permission": 1,  # OPEN
        "medalReq": 0,
        "welcomeMsg": "Welcome to Iron Vanguard! Request reinforcements whenever you need.",
    },
    {
        "id": 102,
        "clanName": "Red Battalion",
        "clanDesc": "Daily attacks and coordinated defense. Everyone welcome.",
        "clanLogo": 40112,  # bg_4 + s_112
        "permission": 1,  # OPEN
        "medalReq": 100,
        "welcomeMsg": "Fall in! Prepare your troops for the weekly tournament.",
    },
    {
        "id": 103,
        "clanName": "Steel Division",
        "clanDesc": "Division blindada de veteranos. Minimo 300 medallas.",
        "clanLogo": 60118,  # bg_6 + s_118
        "permission": 1,  # OPEN
        "medalReq": 300,
        "welcomeMsg": "Steel Division ready for deployment.",
    },
    {
        "id": 104,
        "clanName": "Apex Legion",
        "clanDesc": "Jugadores avanzados buscando subir a la Liga Elite.",
        "clanLogo": 90124,  # bg_9 + s_124
        "permission": 1,  # OPEN
        "medalReq": 1000,
        "welcomeMsg": "Honor y disciplina en Apex Legion.",
    },
    {
        "id": 105,
        "clanName": "Titan Guard",
        "clanDesc": "Top mundial - Solo comandantes de la Liga de la Elite.",
        "clanLogo": 121005,  # bg_12 + s_1005
        "permission": 1,  # OPEN
        "medalReq": 2000,
        "welcomeMsg": "Solo los mejores comandantes resisten en Titan Guard.",
    },
]

# 24 believable bot commanders mapped to unique official xml.pkg maps (level12..level99)
# (uid, nick, clan_id, role, medals, xp, tournament_score, map_level_num, donated, received, wins, defs, losses)
_RAW_BOTS: list[tuple[Any, ...]] = [
    # Clan 105: Titan Guard (Elite League, CC L9-L10)
    ("bot_cmdr_1",  "Gen. Ironclad",   105, 2, 2940, 29800, 640, 99, 820, 410, 312, 148, 42),
    ("bot_cmdr_2",  "Col. Richter",    105, 1, 2680, 26400, 585, 96, 690, 380, 284, 129, 51),
    ("bot_cmdr_3",  "Gen. Moreau",     105, 1, 2410, 23900, 510, 93, 540, 320, 246, 112, 48),
    ("bot_cmdr_4",  "Cmdr. Takeda",    105, 0, 2190, 21200, 470, 90, 430, 290, 218, 96,  55),
    ("bot_cmdr_5",  "Maj. Dragunov",   105, 0, 2050, 19400, 425, 86, 390, 310, 195, 88,  60),

    # Clan 104: Apex Legion (CC L7-L8)
    ("bot_cmdr_6",  "Cmdr. Volkov",    104, 2, 1890, 16800, 390, 82, 510, 260, 182, 79,  44),
    ("bot_cmdr_7",  "Col. Lindqvist",  104, 1, 1670, 14900, 345, 77, 420, 240, 164, 71,  49),
    ("bot_cmdr_8",  "Maj. Kovacs",     104, 1, 1490, 13100, 310, 73, 310, 225, 148, 63,  53),
    ("bot_cmdr_9",  "Capt. Sterling",  104, 0, 1310, 11200, 275, 68, 280, 190, 131, 58,  58),
    ("bot_cmdr_10", "Cmdr. Solis",     104, 0, 1150, 9600,  240, 64, 215, 180, 116, 49,  62),

    # Clan 103: Steel Division (CC L5-L6)
    ("bot_cmdr_11", "Col. Alvarez",    103, 2, 1020, 8200,  215, 58, 340, 175, 104, 44,  39),
    ("bot_cmdr_12", "Maj. Navarro",    103, 1, 890,  6900,  190, 54, 260, 150, 92,  38,  41),
    ("bot_cmdr_13", "Maj. Thorne",     103, 1, 760,  5800,  165, 49, 195, 140, 81,  33,  45),
    ("bot_cmdr_14", "Capt. Hayes",     103, 0, 640,  4700,  140, 44, 150, 120, 70,  29,  47),
    ("bot_cmdr_15", "Lt. Reyes",       103, 0, 520,  3900,  120, 41, 110, 105, 59,  24,  50),

    # Clan 102: Red Battalion (CC L3-L4)
    ("bot_cmdr_16", "Cmdr. Falk",      102, 2, 460,  3200,  105, 36, 220, 95,  54,  22,  31),
    ("bot_cmdr_17", "Capt. Mercer",    102, 1, 390,  2600,  90,  32, 165, 85,  46,  19,  34),
    ("bot_cmdr_18", "Capt. Ortiz",     102, 1, 330,  2100,  78,  28, 120, 75,  39,  16,  36),
    ("bot_cmdr_19", "Lt. Novak",       102, 0, 270,  1700,  64,  24, 85,  70,  32,  13,  38),
    ("bot_cmdr_20", "Sgt. Varga",      102, 0, 220,  1350,  52,  21, 60,  65,  26,  11,  40),

    # Clan 101: Iron Vanguard (CC L2-L3, beginner-friendly)
    ("bot_cmdr_21", "Gen. Kestrel",    101, 2, 260,  1650,  60,  25, 190, 60,  34,  15,  20),
    ("bot_cmdr_22", "Lt. Vance",       101, 1, 195,  1150,  46,  18, 130, 55,  24,  10,  22),
    ("bot_cmdr_23", "Sgt. Morales",    101, 0, 145,  820,   35,  15, 75,  45,  18,  8,   25),
    ("bot_cmdr_24", "Sgt. Cruz",       101, 0, 110,  580,   24,  12, 45,  40,  13,  5,   28),
]


def _build_bot_profiles() -> list[dict[str, Any]]:
    clan_lookup = {c["id"]: c for c in BOT_CLANS_TEMPLATE}
    profiles: list[dict[str, Any]] = []
    for row in _RAW_BOTS:
        uid, nick, cid, role, medals, xp, t_score, map_lv, donated, recv, wins, defs, losses = row
        clan_info = clan_lookup[cid]
        profiles.append({
            "uid": uid,
            "networkId": 7,
            "nickName": nick,
            "clanId": cid,
            "clanName": clan_info["clanName"],
            "clanLogo": clan_info["clanLogo"],
            "role": role,
            "medals": medals,
            "maxMedals": medals + 85,
            "xp": xp,
            "tournamentAmount": t_score,
            "mapLevelNum": map_lv,
            "troopsDonated": donated,
            "troopsReceived": recv,
            "attacksWon": wins,
            "defencesWon": defs,
            "losses": losses,
        })
    return profiles


BOT_PROFILES: list[dict[str, Any]] = _build_bot_profiles()
BOT_BY_UID: dict[str, dict[str, Any]] = {b["uid"]: b for b in BOT_PROFILES}


def build_bot_visit_state(uid: str) -> dict[str, Any] | None:
    """Build a complete unique base state (from xml.pkg) for visiting a bot."""
    bot = BOT_BY_UID.get(uid)
    if bot is None:
        return None

    now_ts = int(time.time())
    gd = state_mod.GAME_DATA
    map_num = int(bot["mapLevelNum"])
    official = gd.official_maps.get(map_num)
    if official is None and gd.official_maps:
        official = next(iter(gd.official_maps.values()))

    constructions = []
    if official:
        for raw_c in official["constructions"]:
            c = dict(raw_c)
            tid = int(c["typeId"])
            lv = int(c.get("level", 0))
            if tid in gd.building_levels and gd.building_levels[tid]:
                lv = max(0, min(lv, max(gd.building_levels[tid].keys())))
            elif tid in gd.trap_levels and gd.trap_levels[tid]:
                lv = max(0, min(lv, max(gd.trap_levels[tid].keys())))
            elif tid in gd.decoration_levels and gd.decoration_levels[tid]:
                lv = max(0, min(lv, max(gd.decoration_levels[tid].keys())))
            else:
                lv = 0
            c["level"] = lv
            constructions.append(c)
    cc_level = int(official.get("ccLevel", 0)) if official else 0
    if not any(int(c.get("typeId", 0)) == 100 for c in constructions):
        constructions.insert(0, {"id": 1, "typeId": 100, "unitType": 0, "level": cc_level, "x": 19, "y": 16, "state": 2})

    def _clamped_actor_lv(actor_id: int, desired: int) -> int:
        lvs = gd.actor_levels.get(actor_id, {})
        max_lv = max(lvs.keys()) if lvs else 0
        return max(0, min(desired, max_lv))

    def _clamped_trap_lv(trap_id: int, desired: int) -> int:
        lvs = gd.trap_levels.get(trap_id, {})
        max_lv = max(lvs.keys()) if lvs else 0
        return max(0, min(desired, max_lv))

    # Realistic garrison troops with levels validated against xml.pkg (avoids RangeError #1125)
    troops: dict[str, dict[str, Any]] = {
        "11": {"typeId": 11, "amount": 10 + cc_level * 2, "level": _clamped_actor_lv(11, cc_level)},
        "10": {"typeId": 10, "amount": 6 + cc_level, "level": _clamped_actor_lv(10, cc_level)},
    }
    if cc_level >= 2:
        troops["15"] = {"typeId": 15, "amount": 2 + cc_level // 2, "level": _clamped_actor_lv(15, cc_level - 1)}
    if cc_level >= 4:
        troops["13"] = {"typeId": 13, "amount": 2 + cc_level // 3, "level": _clamped_actor_lv(13, cc_level - 2)}
    if cc_level >= 6:
        troops["18"] = {"typeId": 18, "amount": 1 + cc_level // 4, "level": _clamped_actor_lv(18, cc_level - 3)}

    traps = {str(tid): _clamped_trap_lv(tid, cc_level) for tid in gd.trap_ids}

    visit_state: dict[str, Any] = {
        "uid": bot["uid"],
        "networkId": bot["networkId"],
        "nickName": bot["nickName"],
        "diamonds": 250,
        "mineral": int(official["minerals"]) if official else 5000,
        "food": int(official["food"]) if official else 5000,
        "oil": int(official["oil"]) if official else 500,
        "xp": bot["xp"],
        "medals": bot["medals"],
        "tournamentAmount": bot["tournamentAmount"],
        "clanId": bot["clanId"],
        "clanLogo": bot["clanLogo"],
        "clanName": bot["clanName"],
        "tutorial": 148,
        "forceFightMap": 5,
        "setting": 0,
        "createTime": now_ts - 86400 * 90,
        "shieldDate": 0,
        "winCount3Star": bot["attacksWon"] // 2,
        "battleTimesToday": 0,
        "hasClaimFaceBookLikeReward": True,
        "currentSinglePlayMission": 25,
        "currentEventMission": 0,
        "constructions": constructions,
        "workers": [{"id": 1, "buildingId": 0}, {"id": 2, "buildingId": 0}],
        "troops": troops,
        "traps": traps,
        "generals": {},
        "trainingQueues": {},
        "troopsResearch": {"typeId": 0, "finishTime": 0, "labId": 0},
        "buildingBoost": {},
        "quests": {},
        "achievementDatas": {},
        "achievementIds": [],
        "inventoryItems": {},
        "shownList": [],
        "battleLogs": [],
    }
    state_mod.sync_heroes_with_buildings(visit_state, now_ts)
    return visit_state
