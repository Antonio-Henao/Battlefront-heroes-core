"""Persistent player state (save.json), timers, workers, XP, heroes, and research."""

from __future__ import annotations

import json
import os
import shutil
import time
from typing import Any

from game_data import GameData

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVE_PATH = os.environ.get("SAVE_PATH") or os.path.join(PROJECT_DIR, "data", "save.json")
BACKUP_DIR = os.environ.get("BACKUP_DIR") or os.path.join(PROJECT_DIR, "data", "backups")
MAX_BACKUPS = 15
PLAYER_NETWORK_ID = 7
PLAYER_UID = "local_player_1"
MAX_BATTLE_LOGS = 20
MAX_OBSTACLES = 16
OBSTACLE_RESPAWN_INTERVAL = 1800  # 30 minutos

GAME_DATA = GameData.load()


def make_default_state(skip_tutorial: bool | None = None) -> dict[str, Any]:
    if skip_tutorial is None:
        skip_tutorial = os.environ.get("SKIP_TUTORIAL", "0") == "1"
    now_ts = int(time.time())
    # Base inicial oficial de /test/level_start.xml (CC en 23,18; Campamento en 29,18; Mina en 27,14)
    constructions: list[dict[str, Any]] = [
        {
            "id": 1,
            "typeId": 100,
            "unitType": 0,
            "level": 0,
            "x": 23,
            "y": 18,
            "state": 2,
            "finishTime": 0,
            "upgrading": False,
        },
        {
            "id": 2,
            "typeId": 115,
            "unitType": 9,
            "level": 0,
            "x": 29,
            "y": 18,
            "state": 2,
            "finishTime": 0,
            "upgrading": False,
        },
        {
            "id": 3,
            "typeId": 109,
            "unitType": 8,
            "level": 0,
            "x": 27,
            "y": 14,
            "state": 2,
            "finishTime": 0,
            "lastCollectTime": now_ts,
            "storedAmount": 0,
            "canStolenNumber": 0,
            "upgrading": False,
        },
    ]
    next_id = 4
    for obs in GAME_DATA.starting_obstacles:
        constructions.append({
            "id": next_id,
            "typeId": obs["typeId"],
            "unitType": 7,
            "level": 0,
            "x": obs["x"],
            "y": obs["y"],
            "state": 2,
            "finishTime": 0,
            "diamond": obs.get("diamond", 1),
            "upgrading": False,
        })
        next_id += 1

    workers = (
        [{"id": 1, "buildingId": 0}, {"id": 2, "buildingId": 0}]
        if skip_tutorial
        else [{"id": 1, "buildingId": 0}]
    )

    return {
        "schemaVersion": 2,
        "nickName": "Commander" if skip_tutorial else "",
        "diamonds": 500,
        "mineral": 5000,
        "food": 5000,
        "oil": 0,
        "xp": 0,
        "medals": 0,
        "tutorial": 148 if skip_tutorial else 0,
        "forceFightMap": 0,
        "tournamentAmount": 0,
        "clanId": 0,
        "clanRole": 0,
        "troopsReceived": 0,
        "troopsDonated": 0,
        "setting": 0,
        "createTime": now_ts,
        "shieldDate": 0,
        "winCount3Star": 0,
        "battleTimesToday": 0,
        "hasClaimFaceBookLikeReward": False,
        "currentSinglePlayMission": 0,
        "currentEventMission": 0,
        "constructions": constructions,
        "workers": workers,
        "troops": {},
        "traps": {},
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
        "customClans": {},
        "clanMessages": {},
        "lastLoginDate": "",
        "loginDay": 0,
        "lastObstacleSpawnTime": 0,
        "mails": [],
        "welcomeMailSent": False,
        "devLetterVersion": 0,
        "pendingObstacles": {},
        "globalMessages": [],
        "privateMessages": {},
        "sentMails": [],
        "clanMemberGiftSentList": [],
        "initialDefenseSeeded": False,
    }


def get_max_barracks_level(state: dict[str, Any]) -> int:
    max_lv = 0
    for c in state.get("constructions", []):
        if int(c.get("typeId", 0)) == 116:
            max_lv = max(max_lv, int(c.get("level", 0)))
    return max_lv


def find_construction(state: dict[str, Any], cid: int) -> dict[str, Any] | None:
    for c in state["constructions"]:
        if int(c["id"]) == cid:
            return c
    return None


def get_command_center_level(state: dict[str, Any]) -> int:
    for c in state.get("constructions", []):
        if int(c.get("typeId", 0)) == 100:
            return int(c.get("level", 0))
    return 0


def assign_worker(state: dict[str, Any], building_id: int) -> None:
    for w in state.get("workers", []):
        if int(w.get("buildingId", 0)) == building_id:
            return
    for w in state.get("workers", []):
        if int(w.get("buildingId", 0)) == 0:
            w["buildingId"] = building_id
            return


def free_worker(state: dict[str, Any], building_id: int) -> None:
    for w in state.get("workers", []):
        if int(w.get("buildingId", 0)) == building_id:
            w["buildingId"] = 0


def add_xp(state: dict[str, Any], amount: int) -> None:
    if amount > 0:
        state["xp"] = int(state.get("xp", 0)) + int(amount)


def sync_heroes_with_buildings(state: dict[str, Any], now_ts: int) -> None:
    """Ensure every constructed hero building (state != 0) has its corresponding hero in generals."""
    generals = state.setdefault("generals", {})
    for c in state.get("constructions", []):
        hero_id = GAME_DATA.get_hero_id_for_building(int(c["typeId"]))
        if hero_id is not None and int(c.get("state", 2)) != 0:
            lv = int(c.get("level", 0))
            key = str(hero_id)
            max_hp = GAME_DATA.get_hero_max_hp(hero_id, lv)
            if key not in generals:
                generals[key] = {
                    "typeId": hero_id,
                    "level": lv,
                    "hp": max_hp,
                    "hpRecoverFinishTime": 0,
                }
            else:
                generals[key]["level"] = lv
                if int(generals[key].get("hpRecoverFinishTime", 0)) <= now_ts:
                    generals[key]["hp"] = max_hp
                    generals[key]["hpRecoverFinishTime"] = 0


def complete_construction(state: dict[str, Any], c: dict[str, Any], now_ts: int) -> bool:
    """Finish construction, upgrade, or obstacle removal. Returns True if Command Center leveled up."""
    cid = int(c["id"])
    type_id = int(c["typeId"])
    unit_type = int(c.get("unitType", GAME_DATA.get_unit_type(type_id)))
    b_state = int(c.get("state", 2))
    cc_leveled = False

    if unit_type == 7:
        add_xp(state, GAME_DATA.get_build_xp(type_id, 0))
        state["constructions"] = [b for b in state["constructions"] if int(b["id"]) != cid]
        free_worker(state, cid)
        return False

    if b_state == 1 or c.get("upgrading"):
        cur_lv = int(c.get("level", 0))
        new_lv = min(cur_lv + 1, GAME_DATA.get_max_building_level(type_id)) if GAME_DATA.loaded else (cur_lv + 1)
        c["level"] = new_lv
        c["upgrading"] = False
        add_xp(state, GAME_DATA.get_build_xp(type_id, new_lv))
        if type_id == 100:
            cc_leveled = True
    elif b_state == 0:
        add_xp(state, GAME_DATA.get_build_xp(type_id, int(c.get("level", 0))))

    c["state"] = 2
    c["finishTime"] = 0
    free_worker(state, cid)

    if GAME_DATA.get_hero_id_for_building(type_id) is not None:
        sync_heroes_with_buildings(state, now_ts)
    return cc_leveled


def complete_active_research(state: dict[str, Any]) -> None:
    res = state.get("troopsResearch")
    if not res or int(res.get("typeId", 0)) <= 0:
        return
    tid = int(res["typeId"])
    max_lv = GAME_DATA.get_max_research_level(tid)
    if tid in GAME_DATA.trap_ids:
        traps = state.setdefault("traps", {})
        cur_lv = int(traps.get(str(tid), 0))
        next_lv = min(cur_lv + 1, max_lv) if GAME_DATA.loaded else (cur_lv + 1)
        traps[str(tid)] = next_lv
    else:
        troops = state.setdefault("troops", {})
        cur = troops.get(str(tid), {"typeId": tid, "amount": 0, "level": 0})
        cur_lv = int(cur.get("level", 0))
        next_lv = min(cur_lv + 1, max_lv) if GAME_DATA.loaded else (cur_lv + 1)
        cur["level"] = next_lv
        troops[str(tid)] = cur
    add_xp(state, GAME_DATA.get_research_xp(tid, next_lv))
    state["troopsResearch"] = {"typeId": 0, "finishTime": 0, "labId": 0}


def normalize_state(state: dict[str, Any]) -> dict[str, Any]:
    """Migrate and normalize older save files without losing buildings or progress."""
    now_ts = int(time.time())
    defaults = {
        "schemaVersion": 2,
        "nickName": "Tester",
        "diamonds": 5000,
        "mineral": 1000,
        "food": 1000,
        "oil": 0,
        "xp": 0,
        "medals": 0,
        "tutorial": 0,
        "forceFightMap": 0,
        "tournamentAmount": 0,
        "clanId": 0,
        "clanRole": 0,
        "troopsReceived": 0,
        "troopsDonated": 0,
        "setting": 0,
        "createTime": now_ts,
        "shieldDate": 0,
        "winCount3Star": 0,
        "battleTimesToday": 0,
        "hasClaimFaceBookLikeReward": False,
        "currentSinglePlayMission": 0,
        "currentEventMission": 0,
    }
    for key, val in defaults.items():
        state.setdefault(key, val)

    state.setdefault("constructions", [])
    state.setdefault("workers", [{"id": 1, "buildingId": 0}, {"id": 2, "buildingId": 0}])
    state.setdefault("troops", {})
    state.setdefault("traps", {})
    state.setdefault("generals", {})
    state.setdefault("trainingQueues", {})
    state.setdefault("troopsResearch", {"typeId": 0, "finishTime": 0, "labId": 0})
    state.setdefault("buildingBoost", {})
    state.setdefault("quests", {})
    state.setdefault("achievementDatas", {})
    state.setdefault("achievementIds", [])
    state.setdefault("inventoryItems", {})
    state.setdefault("shownList", [])
    state.setdefault("battleLogs", [])
    state.setdefault("customClans", {})
    state.setdefault("clanMessages", {})
    state.setdefault("lastLoginDate", "")
    state.setdefault("loginDay", 0)
    state.setdefault("lastObstacleSpawnTime", 0)
    state.setdefault("mails", [])
    state.setdefault("welcomeMailSent", False)
    state.setdefault("devLetterVersion", 0)
    state.setdefault("pendingObstacles", {})
    state.setdefault("globalMessages", [])
    state.setdefault("privateMessages", {})
    state.setdefault("sentMails", [])
    state.setdefault("clanMemberGiftSentList", [])
    state.setdefault("initialDefenseSeeded", False)

    active_building_ids: set[int] = set()
    for c in state["constructions"]:
        cid = int(c["id"])
        tid = int(c["typeId"])
        st = int(c.get("state", 2))
        ft = int(c.get("finishTime", 0))
        if st == 2 and ft == 0 and c.get("upgrading"):
            c["upgrading"] = False
        if st != 2 and ft > 0:
            active_building_ids.add(cid)
        if "unitType" not in c:
            c["unitType"] = GAME_DATA.get_unit_type(tid)
        if GAME_DATA.loaded and int(c.get("unitType", 0)) != 7:
            c["level"] = max(0, min(int(c.get("level", 0)), GAME_DATA.get_max_building_level(tid)))

    if GAME_DATA.loaded:
        for tid_k, lv in list(state.get("traps", {}).items()):
            if str(tid_k).isdigit():
                state["traps"][tid_k] = max(0, min(int(lv), GAME_DATA.get_max_research_level(int(tid_k))))
        for tid_k, t_obj in list(state.get("troops", {}).items()):
            if str(tid_k).isdigit() and isinstance(t_obj, dict):
                t_obj["level"] = max(0, min(int(t_obj.get("level", 0)), GAME_DATA.get_max_research_level(int(tid_k))))
        for bid_k, bmap in list(state.get("buildingBoost", {}).items()):
            if str(bid_k).isdigit() and isinstance(bmap, dict):
                for bt_k, blv in list(bmap.items()):
                    if str(bt_k).isdigit():
                        bmap[bt_k] = max(0, min(int(blv), GAME_DATA.get_boost_max_level(int(bid_k), int(bt_k))))

    for w in state["workers"]:
        bid = int(w.get("buildingId", 0))
        if bid != 0 and bid not in active_building_ids:
            w["buildingId"] = 0

    migrated_queues: dict[str, Any] = {}
    for bid_key, q_val in state.get("trainingQueues", {}).items():
        if isinstance(q_val, dict) and "items" in q_val:
            items = [it for it in q_val.get("items", []) if int(it.get("amount", 0)) > 0]
            if items:
                migrated_queues[str(bid_key)] = {
                    "startTime": int(q_val.get("startTime", now_ts)),
                    "items": items,
                }
        elif isinstance(q_val, dict):
            items = [
                {"typeId": int(k), "amount": int(v)}
                for k, v in q_val.items()
                if str(k).isdigit() and int(v) > 0
            ]
            if items:
                migrated_queues[str(bid_key)] = {"startTime": now_ts, "items": items}
    state["trainingQueues"] = migrated_queues

    sync_heroes_with_buildings(state, now_ts)
    return state


def backup_save_file(prefix: str = "save") -> str | None:
    """Save a rolling backup copy of save.json in BACKUP_DIR (keeps the last MAX_BACKUPS)."""
    if not os.path.exists(SAVE_PATH):
        return None
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        dest = os.path.join(BACKUP_DIR, f"{prefix}_{stamp}.json")
        shutil.copy2(SAVE_PATH, dest)
        existing = sorted(
            f for f in os.listdir(BACKUP_DIR)
            if f.startswith(f"{prefix}_") and f.endswith(".json")
        )
        while len(existing) > MAX_BACKUPS:
            old_file = existing.pop(0)
            try:
                os.remove(os.path.join(BACKUP_DIR, old_file))
            except OSError:
                pass
        return dest
    except Exception as exc:
        print(f"  [WARN] Could not create save.json backup: {exc}")
        return None


def save_state(state: dict[str, Any]) -> None:
    save_dir = os.path.dirname(SAVE_PATH)
    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
    tmp_path = SAVE_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, SAVE_PATH)


def load_state() -> dict[str, Any]:
    if os.path.exists(SAVE_PATH):
        try:
            with open(SAVE_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            return normalize_state(loaded)
        except Exception as exc:
            print(f"  [WARN] Could not read {SAVE_PATH} ({exc}), using default state.")
    state = make_default_state()
    save_state(state)
    return state


def prepare_login_events(state: dict[str, Any], now_ts: int) -> dict[str, Any]:
    """Handle login events: welcome mail, daily login bonus, and obstacle respawn."""
    changed = False

    # 1. Welcome mail + Developer Announcement (10 years later)
    mails = state.setdefault("mails", [])
    welcome_reward_json = json.dumps({
        "sender": "Developer Message",
        "title": (
            "Welcome back, Commander! Ten years after the original servers shut down, "
            "Battlefront Heroes is preserved for the community to enjoy locally."
        ),
        "Diamond": 25,
    }, ensure_ascii=False)
    dev_letter_json = json.dumps({
        "sender": "Developer Announcement",
        "subtitle": "The Return of Battlefront Heroes — 10 Years Later",
        "body": (
            "Ten years after the original servers went offline, this classic strategy game "
            "runs again locally for preservation and nostalgia. Welcome back to the front, Commander!"
        ),
    }, ensure_ascii=False)

    if not state.get("welcomeMailSent", False):
        next_mid = max((int(m.get("id", 0)) for m in mails), default=0) + 1
        mails.append({
            "id": next_mid,
            "mailType": 2,
            "mailStatus": 1,
            "message": welcome_reward_json,
            "senderNetId": PLAYER_NETWORK_ID,
            "senderUid": "system",
            "sendDate": now_ts,
            "readDate": 0,
        })
        state["welcomeMailSent"] = True
        changed = True

    if int(state.get("devLetterVersion", 0)) < 1:
        # Update legacy unclaimed welcome mail text if present
        for m in mails:
            if m.get("mailType") == 2 and "Gracias por jugar!" in str(m.get("message", "")):
                m["message"] = welcome_reward_json
        next_mid = max((int(m.get("id", 0)) for m in mails), default=0) + 1
        mails.append({
            "id": next_mid,
            "mailType": 0,
            "mailStatus": 1,
            "message": dev_letter_json,
            "senderNetId": PLAYER_NETWORK_ID,
            "senderUid": "developer",
            "sendDate": now_ts,
            "readDate": 0,
        })
        state["devLetterVersion"] = 1
        changed = True

    tutorial_done = int(state.get("tutorial", 0)) >= 20
    num_days = max(1, len(GAME_DATA.daily_bonuses))
    cur_login_day = int(state.get("loginDay", 0)) % num_days
    today_str = time.strftime("%Y-%m-%d", time.localtime(now_ts))

    is_first_login = False
    daily_bonus_type = 0
    daily_bonus_num = max(1, int(state.get("lastDailyBonusNum", 1)))
    day_shown = (cur_login_day - 1) % num_days if state.get("lastLoginDate") else 0

    # 2. Daily login bonus (only after completing tutorial)
    if tutorial_done and state.get("lastLoginDate", "") != today_str:
        day_shown = cur_login_day
        unit_id, amount = GAME_DATA.get_daily_bonus(day_shown, get_max_barracks_level(state))
        troops = state.setdefault("troops", {})
        t_key = str(unit_id)
        cur_t = troops.get(t_key, {"typeId": unit_id, "amount": 0, "level": 0})
        cur_t["amount"] = int(cur_t.get("amount", 0)) + amount
        troops[t_key] = cur_t

        state["lastLoginDate"] = today_str
        state["loginDay"] = (day_shown + 1) % num_days
        state["lastDailyBonusNum"] = amount
        state["clanMemberGiftSentList"] = []
        is_first_login = True
        daily_bonus_type = unit_id
        daily_bonus_num = amount
        changed = True
        print(f"  [DAILY BONUS] Day {day_shown + 1}: +{amount}x unit {unit_id}")

    # 3. Periodic obstacle respawn (trees, rocks, meteorites with diamond drops)
    new_obstacles: list[dict[str, int]] = []
    if tutorial_done:
        obs_count = sum(
            1
            for c in state.get("constructions", [])
            if int(c.get("unitType", GAME_DATA.get_unit_type(int(c["typeId"])))) == 7
        )
        last_spawn = int(state.get("lastObstacleSpawnTime", 0))
        if obs_count < MAX_OBSTACLES and (last_spawn == 0 or now_ts - last_spawn >= OBSTACLE_RESPAWN_INTERVAL):
            to_spawn = min(3, MAX_OBSTACLES - obs_count)
            pending = state.setdefault("pendingObstacles", {})
            max_cid = max((int(c.get("id", 0)) for c in state.get("constructions", [])), default=0)
            max_pid = max((int(k) for k in pending.keys() if str(k).isdigit()), default=0)
            next_id = max(max_cid, max_pid) + 1
            for _ in range(to_spawn):
                otype = GAME_DATA.pick_random_obstacle_type()
                dia = GAME_DATA.roll_obstacle_diamond(otype)
                new_obstacles.append({
                    "instanceId": next_id,
                    "typeId": otype,
                    "diamond": dia,
                })
                pending[str(next_id)] = dia
                next_id += 1
            state["lastObstacleSpawnTime"] = now_ts
            changed = True
            print(f"  [OBSTACLES] Spawning {len(new_obstacles)} new obstacles on the map.")

    # 4. Initial defense log entry (recon skirmish with zero resource loss) to enable Revenge
    if tutorial_done and not state.get("initialDefenseSeeded", False):
        has_defense = any(
            str(log.get("opponentUid")) == PLAYER_UID
            for log in state.get("battleLogs", [])
        )
        if not has_defense:
            state.setdefault("battleLogs", []).append({
                "battleId": f"defense_seed_{now_ts}",
                "opponentNetId": PLAYER_NETWORK_ID,
                "opponentUid": PLAYER_UID,
                "attackerNetId": 7,
                "attackerUid": "bot_cmdr_22",
                "food": 1000,
                "minerals": 1000,
                "oil": 0,
                "foodGrab": 0,
                "mineralsGrab": 0,
                "oilGrab": 0,
                "totalTickCount": 40,
                "lostMedal": 0,
                "winMedal": 15,
                "opponentLostMedal": 0,
                "opponentWinMedal": 15,
                "placements": [
                    {"instanceId": 9001, "tileX": 2, "tileY": 2, "tickCount": 10, "id": 11, "level": 0},
                ],
                "star": 0,
                "damagePercent": 12,
                "readed": False,
                "opponentClanName": "",
                "opponentNickName": str(state.get("nickName", "Tester")),
                "opponentClanLogo": 0,
                "opponentMedal": int(state.get("medals", 100)),
                "attackerClanName": "Iron Vanguard",
                "attackerNickName": "Lt. Vance",
                "attackerClanLogo": 20104,
                "attackerMedal": 180,
                "date": now_ts - 1800,
                "replayInvalid": True,
                "haveRevenged": False,
            })
        state["initialDefenseSeeded"] = True
        changed = True

    if changed:
        save_state(state)

    return {
        "day": day_shown,
        "is_first_login": is_first_login,
        "daily_bonus_type": daily_bonus_type,
        "daily_bonus_num": daily_bonus_num,
        "new_obstacles": new_obstacles,
    }


def reconcile_timers(state: dict[str, Any], now_ts: int) -> bool:
    """Complete timers/research that finished while the player was offline."""
    changed = False
    cc_leveled_offline = False

    for c in list(state.get("constructions", [])):
        st = int(c.get("state", 2))
        ft = int(c.get("finishTime", 0))
        if st != 2 and ft > 0 and now_ts >= ft:
            if complete_construction(state, c, now_ts):
                cc_leveled_offline = True
            changed = True

    res = state.get("troopsResearch", {})
    if int(res.get("typeId", 0)) > 0 and int(res.get("finishTime", 0)) > 0 and now_ts >= int(res["finishTime"]):
        complete_active_research(state)
        changed = True

    if int(state.get("shieldDate", 0)) > 0 and now_ts >= int(state["shieldDate"]):
        state["shieldDate"] = 0
        changed = True

    sync_heroes_with_buildings(state, now_ts)
    if changed:
        save_state(state)
    return cc_leveled_offline


STATE: dict[str, Any] = load_state()
