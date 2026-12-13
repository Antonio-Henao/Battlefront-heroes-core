"""Loader for Battlefront Heroes official XML game data (xml.cfg + xml.pkg)."""

from __future__ import annotations

import os
import random
import re
import xml.etree.ElementTree as ET
import zlib
from typing import Any

_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_XML_DIRS = [
    p for p in (
        os.environ.get("CLIENT_ASSETS_DIR", "").strip(),
        os.path.join(_PROJECT_ROOT, "client_assets"),
        os.path.join(_PROJECT_ROOT, "client_assets", "xml"),
    )
    if p
]

BOT_COMMANDER_NAMES = [
    "Cmdr. Vance", "Col. Richter", "Gen. Kestrel", "Maj. Navarro", "Capt. Mercer",
    "Cmdr. Volkov", "Gen. Takeda", "Col. Alvarez", "Maj. Kovacs", "Capt. Sterling",
    "Gen. Moreau", "Col. Lindqvist", "Cmdr. Reyes", "Maj. Dragunov", "Capt. Hayes",
    "Gen. Ironclad", "Col. Falk", "Cmdr. Solis", "Maj. Thorne", "Capt. Ortiz",
]

BOT_CLAN_NAMES = [
    "Iron Vanguard", "Red Battalion", "Steel Division", "Apex Legion",
    "Shadow Ops", "Valkyrie Corps", "Titan Guard", "Crimson Front",
    "Storm Breakers", "Omega Force",
]

CAMPAIGN_TITLES = [
    "Outpost Recon", "Supply Line", "Border Bunker", "Desert Watch", "Iron Gate",
    "Forward Camp", "Canyon Battery", "Fuel Depot", "Radar Ridge", "Armored Depot",
    "Redoubt Alpha", "Artillery Hill", "Bastion North", "Oil Refinery", "Command Bunker",
    "Steel Citadel", "Missile Silo", "Twin Fortresses", "Airfield Strike", "Railgun Stronghold",
    "Laser Perimeter", "Heavy Garrison", "Imperial Core", "Titan Fortress", "Final Citadel",
]

# 25 official levels from level1.xml..level99.xml covering CC L1..L10 smoothly
CAMPAIGN_LEVEL_NUMS = [
    1, 2, 4, 6, 9,
    10, 14, 18,
    20, 24, 28,
    30, 35,
    40, 45,
    50, 55,
    60, 65,
    70, 75,
    80, 85,
    90, 99,
]

CAMPAIGN_DIAMOND_REWARDS = [
    5, 5, 5, 10, 10,
    10, 15, 15,
    15, 20, 20,
    25, 25,
    30, 30,
    35, 40,
    45, 50,
    55, 60,
    70, 80,
    90, 100,
]


def _int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


class GameData:
    def __init__(self) -> None:
        self.loaded: bool = False
        self.source_dir: str = ""

        # typeId -> unitType
        self.unit_types: dict[int, int] = {}
        # typeId -> {level: {buildTime, xpEarned, hp, ...}}
        self.building_levels: dict[int, dict[int, dict[str, Any]]] = {}
        # typeId -> {level: {researchTime, xpResearch, hp, regenPerSec, ...}}
        self.actor_levels: dict[int, dict[int, dict[str, Any]]] = {}
        self.actor_housing_space: dict[int, int] = {}
        # typeId -> {level: {researchTime, xpResearch, buildTime, ...}}
        self.trap_levels: dict[int, dict[int, dict[str, Any]]] = {}
        # typeId -> {level: {researchTime, xpResearch, ...}}
        self.spell_levels: dict[int, dict[int, dict[str, Any]]] = {}
        # typeId -> {level: {buildTime, xpEarned, ...}}
        self.decoration_levels: dict[int, dict[int, dict[str, Any]]] = {}
        # typeId -> obstacle info
        self.obstacles: dict[int, dict[str, Any]] = {}
        # building_type_id (150..153) -> hero_id (50..53)
        self.hero_building_to_hero: dict[int, int] = {}
        self.hero_ids: set[int] = set()
        self.trap_ids: set[int] = set()
        self.spell_ids: set[int] = set()
        self.troop_ids: set[int] = set()
        # shield item typeId -> duration seconds
        self.shield_durations: dict[int, int] = {}
        # questId / achId -> diamondReward
        self.quest_rewards: dict[int, int] = {}
        self.achievement_rewards: dict[int, int] = {}
        # Collectibles: list of (id, dropRate)
        self.collectibles: list[tuple[int, float]] = []
        # Building Boosts: (building_id, boost_type) -> {level (1..5): [(collectible_id, count), ...]}
        self.boost_costs: dict[tuple[int, int], dict[int, list[tuple[int, int]]]] = {}
        # Daily bonus: day -> {barracks_level: (unitID, minNum, maxNum)}
        self.daily_bonuses: dict[int, dict[int, tuple[int, int, int]]] = {}
        # Official enemy maps: level_num (1..99) -> map dict
        self.official_maps: dict[int, dict[str, Any]] = {}
        # cc_level (0..9) -> list[int] of level_nums
        self.maps_by_cc: dict[int, list[int]] = {}
        # Curated campaign missions
        self.campaign_missions: list[dict[str, Any]] = []
        # Starting obstacles from level_start.xml
        self.starting_obstacles: list[dict[str, Any]] = []

    @classmethod
    def load(cls, xml_dir: str | None = None) -> "GameData":
        gd = cls()
        dirs = [xml_dir] if xml_dir else DEFAULT_XML_DIRS
        chosen = None
        for d in dirs:
            if d and os.path.exists(os.path.join(d, "xml.cfg")) and os.path.exists(os.path.join(d, "xml.pkg")):
                chosen = d
                break
        if not chosen:
            print("  [WARN] xml.cfg/xml.pkg not found; using minimal fallback data.")
            return gd

        gd.source_dir = chosen
        raw_pkg = open(os.path.join(chosen, "xml.pkg"), "rb").read()
        data = zlib.decompress(raw_pkg, 15)
        cfg_root = ET.parse(os.path.join(chosen, "xml.cfg")).getroot()
        files: dict[str, tuple[int, int]] = {
            el.attrib["local"]: (int(el.attrib["position"]), int(el.attrib["length"]))
            for el in cfg_root.findall("File")
        }

        def parse_xml(name: str) -> ET.Element | None:
            entry = files.get(name)
            if not entry:
                return None
            pos, ln = entry
            return ET.fromstring(data[pos : pos + ln])

        # 1. Buildings
        bld_root = parse_xml("/test/propertyBattleBuildings.xml")
        if bld_root is not None:
            for a in bld_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                ut = _int(a.attrib.get("unitType"))
                gd.unit_types[aid] = ut
                gd.actor_housing_space[aid] = max(1, _int(a.attrib.get("housingSpace"), 1))

        bld_lv_root = parse_xml("/test/propertyBattleBuildingsLevel.xml")
        if bld_lv_root is not None:
            for a in bld_lv_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                lmap: dict[int, dict[str, Any]] = {}
                for lv in a.findall("level"):
                    lnum = _int(lv.attrib.get("level"))
                    lmap[lnum] = {
                        "buildTime": _int(lv.attrib.get("buildTime"), 0),
                        "xpEarned": _int(lv.attrib.get("xpEarned"), 0),
                        "productionRate": _float(lv.attrib.get("productionRate"), 0.0),
                        "resourceCapacity": _int(lv.attrib.get("resourceCapacity"), 0),
                        "armyCapacity": _int(lv.attrib.get("armyCapacity"), 0),
                    }
                gd.building_levels[aid] = lmap

        # 2. Troops & Heroes
        act_root = parse_xml("/test/propertyBattleActors.xml")
        if act_root is not None:
            for a in act_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                ut = _int(a.attrib.get("unitType"))
                gd.unit_types[aid] = ut
                gd.actor_housing_space[aid] = max(1, _int(a.attrib.get("housingSpace"), 1))
                if _int(a.attrib.get("isHero"), 0) == 1:
                    gd.hero_ids.add(aid)
                    bid = _int(a.attrib.get("barracksID"), 0)
                    if bid > 0:
                        gd.hero_building_to_hero[bid] = aid
                elif _int(a.attrib.get("barracksLevel"), -1) >= 0:
                    gd.troop_ids.add(aid)

        act_lv_root = parse_xml("/test/propertyBattleActorsLevel.xml")
        if act_lv_root is not None:
            for a in act_lv_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                lmap = {}
                for lv in a.findall("level"):
                    lnum = _int(lv.attrib.get("level"))
                    lmap[lnum] = {
                        "hp": _int(lv.attrib.get("hp"), 100),
                        "researchTime": _int(lv.attrib.get("researchTime"), 0),
                        "xpResearch": _int(lv.attrib.get("xpResearch"), 0),
                        "regenPerSec": _float(lv.attrib.get("regenerationHpPerSecond"), 1.0),
                    }
                gd.actor_levels[aid] = lmap

        # 3. Spells
        sp_root = parse_xml("/test/propertyBattleSpells.xml")
        if sp_root is not None:
            for a in sp_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                gd.unit_types[aid] = _int(a.attrib.get("unitType"), 7000)
                gd.spell_ids.add(aid)

        sp_lv_root = parse_xml("/test/propertyBattleSpellLevels.xml")
        if sp_lv_root is not None:
            for a in sp_lv_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                lmap = {}
                for lv in a.findall("level"):
                    lnum = _int(lv.attrib.get("level"))
                    lmap[lnum] = {
                        "researchTime": _int(lv.attrib.get("researchTime"), 0),
                        "xpResearch": _int(lv.attrib.get("xpResearch"), 0),
                    }
                gd.spell_levels[aid] = lmap

        # 4. Traps
        tr_root = parse_xml("/test/propertyBattleTraps.xml")
        if tr_root is not None:
            for a in tr_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                gd.unit_types[aid] = _int(a.attrib.get("unitType"), 5000)
                gd.trap_ids.add(aid)

        tr_lv_root = parse_xml("/test/propertyBattleTrapLevels.xml")
        if tr_lv_root is not None:
            for a in tr_lv_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                lmap = {}
                for lv in a.findall("level"):
                    lnum = _int(lv.attrib.get("level"))
                    lmap[lnum] = {
                        "buildTime": _int(lv.attrib.get("buildTime"), 0),
                        "xpEarned": _int(lv.attrib.get("xpEarned"), 0),
                        "researchTime": _int(lv.attrib.get("researchTime"), 0),
                        "xpResearch": _int(lv.attrib.get("xpResearch"), 0),
                    }
                gd.trap_levels[aid] = lmap

        # 5. Decorations
        dec_root = parse_xml("/test/propertyDecorations.xml")
        if dec_root is not None:
            for a in dec_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                gd.unit_types[aid] = _int(a.attrib.get("unitType"), 11)

        dec_lv_root = parse_xml("/test/propertyDecorationLevel.xml")
        if dec_lv_root is not None:
            for a in dec_lv_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                lmap = {}
                for lv in a.findall("level"):
                    lnum = _int(lv.attrib.get("level"))
                    lmap[lnum] = {
                        "buildTime": _int(lv.attrib.get("buildTime"), 0),
                        "xpEarned": _int(lv.attrib.get("xpEarned"), 0),
                    }
                gd.decoration_levels[aid] = lmap

        # 6. Obstacles
        obs_root = parse_xml("/test/propertyObstacles.xml")
        if obs_root is not None:
            for a in obs_root.findall("actors"):
                aid = _int(a.attrib.get("id"))
                gd.unit_types[aid] = _int(a.attrib.get("unitType"), 7)
                gd.obstacles[aid] = {
                    "buildTime": _int(a.attrib.get("buildTime"), 10),
                    "xpEarned": _int(a.attrib.get("xpEarned"), 1),
                    "respawnWeight": _int(a.attrib.get("respawnWeight"), 10),
                    "chanceFor1": _int(a.attrib.get("chanceFor1"), 0),
                    "chanceFor2": _int(a.attrib.get("chanceFor2"), 0),
                    "chanceFor3": _int(a.attrib.get("chanceFor3"), 0),
                    "chanceFor10": _int(a.attrib.get("chanceFor10"), 0),
                }

        # 7. Diamond items (shields)
        di_root = parse_xml("/test/propertyDiamondItems.xml")
        if di_root is not None:
            for a in di_root.findall("actors"):
                if _int(a.attrib.get("unitType")) == 8004:
                    gd.shield_durations[_int(a.attrib.get("id"))] = _int(a.attrib.get("amount"), 43200)

        # 8. Quests & Achievements
        q_root = parse_xml("/test/propertyQuests.xml")
        if q_root is not None:
            for q in q_root.findall("quest"):
                gd.quest_rewards[_int(q.attrib.get("id"))] = _int(q.attrib.get("diamondReward"), 0)

        ach_root = parse_xml("/test/propertyAchievements.xml")
        if ach_root is not None:
            for a in ach_root.findall("achievement"):
                gd.achievement_rewards[_int(a.attrib.get("id"))] = _int(a.attrib.get("diamondReward"), 0)

        # 8b. Collectibles (boost items dropped after battle) & Building Boost costs
        col_root = parse_xml("/test/propertyCollectibles.xml")
        if col_root is not None:
            for c in col_root.findall("collectible"):
                cid = _int(c.attrib.get("id"))
                rate = _float(c.attrib.get("dropRate"), 0.01)
                if cid > 0 and rate > 0:
                    gd.collectibles.append((cid, rate))

        boost_type_map = {
            "hpAdd": 1,
            "attackAdd": 2,
            "productionAdd": 3,
            "storageAdd": 4,
        }
        boost_root = parse_xml("/test/propertyCollectibleBoosts.xml")
        if boost_root is not None:
            for b in boost_root.findall("boost"):
                bid = _int(b.attrib.get("buildingID"))
                btype = boost_type_map.get(str(b.attrib.get("type", "")), 0)
                if bid <= 0 or btype <= 0:
                    continue
                lvl_costs: dict[int, list[tuple[int, int]]] = {}
                for lv_el in b.findall("level"):
                    lv_num = _int(lv_el.attrib.get("level"))
                    req: list[tuple[int, int]] = []
                    for idx in range(1, 10):
                        cid = _int(lv_el.attrib.get(f"c{idx}ID"), 0)
                        cnt = _int(lv_el.attrib.get(f"c{idx}Count"), 0)
                        if cid <= 0:
                            break
                        if cnt > 0:
                            req.append((cid, cnt))
                    if lv_num > 0:
                        lvl_costs[lv_num] = req
                gd.boost_costs[(bid, btype)] = lvl_costs

        # 8c. Daily Login Bonuses
        db_root = parse_xml("/test/propertyDailyBonus.xml")
        if db_root is not None:
            for day_el in db_root.findall("daily"):
                d_num = _int(day_el.attrib.get("day"))
                bmap: dict[int, tuple[int, int, int]] = {}
                for b in day_el.findall("barracks"):
                    blv = _int(b.attrib.get("level"))
                    uid = _int(b.attrib.get("unitID"), 11)
                    mn = _int(b.attrib.get("minNum"), 1)
                    mx = _int(b.attrib.get("maxNum"), mn)
                    bmap[blv] = (uid, mn, mx)
                gd.daily_bonuses[d_num] = bmap

        # 9. Starting obstacles from level_start.xml
        start_root = parse_xml("/test/level_start.xml")
        if start_root is not None:
            for a in start_root.findall("actors"):
                aid = _int(a.attrib.get("actorID"))
                if gd.unit_types.get(aid) == 7:
                    gd.starting_obstacles.append({
                        "typeId": aid,
                        "x": _int(a.attrib.get("tileX")),
                        "y": _int(a.attrib.get("tileY")),
                        "diamond": gd.roll_obstacle_diamond(aid),
                    })

        # 10. Official enemy maps (/test/level1.xml .. /test/level99.xml)
        for fname in sorted(files):
            m = re.fullmatch(r"/test/level(\d+)\.xml", fname)
            if not m:
                continue
            lvl_num = int(m.group(1))
            root = parse_xml(fname)
            if root is None:
                continue
            ts_el = root.find("totalStorage")
            food = _int(ts_el.attrib.get("food"), 1500) if ts_el is not None else 1500
            minerals = _int(ts_el.attrib.get("minerals"), 1500) if ts_el is not None else 1500
            oil = _int(ts_el.attrib.get("oil"), 0) if ts_el is not None else 0

            constructions: list[dict[str, Any]] = []
            cc_level = 0
            cid = 1
            for a in root.findall("actors"):
                aid = _int(a.attrib.get("actorID"))
                lv = max(0, min(_int(a.attrib.get("level"), 0), gd.get_max_building_level(aid)))
                tx = _int(a.attrib.get("tileX"), 20)
                ty = _int(a.attrib.get("tileY"), 20)
                ut = gd.unit_types.get(aid, 0)
                if aid == 100:
                    cc_level = lv
                entry: dict[str, Any] = {
                    "id": cid,
                    "typeId": aid,
                    "unitType": ut,
                    "level": lv,
                    "x": tx,
                    "y": ty,
                    "state": 2,
                }
                if ut == 8:
                    loot = _int(a.attrib.get("lootAmount"), 200)
                    entry["storedAmount"] = loot
                    entry["canStolenNumber"] = loot
                constructions.append(entry)
                cid += 1

            # Ensure storages/mines have fair raidable resources
            base_medals = 60 + lvl_num * 18
            win_medal = min(35, 18 + cc_level * 2)
            lost_medal = min(20, 8 + cc_level)
            bot_name = BOT_COMMANDER_NAMES[(lvl_num - 1) % len(BOT_COMMANDER_NAMES)]
            clan_name = BOT_CLAN_NAMES[(lvl_num - 1) % len(BOT_CLAN_NAMES)]

            # Scale trap levels with cc_level, clamped strictly to each trap's XML max level (e.g. Freeze Bomb 204 max=2)
            enemy_traps = [
                {"typeId": tid, "level": min(cc_level, gd.get_max_research_level(tid))}
                for tid in sorted(gd.trap_ids)
            ]

            map_obj = {
                "levelNum": lvl_num,
                "uid": f"bot_lvl_{lvl_num}",
                "name": f"{bot_name} (Lv.{lvl_num})",
                "clanName": clan_name,
                "ccLevel": cc_level,
                "medals": base_medals,
                "food": max(500, food),
                "minerals": max(500, minerals),
                "oil": max(0, oil),
                "winMedal": win_medal,
                "lostMedal": lost_medal,
                "constructions": constructions,
                "traps": enemy_traps,
            }
            gd.official_maps[lvl_num] = map_obj
            gd.maps_by_cc.setdefault(cc_level, []).append(lvl_num)

        # Build curated 25-mission Single Player campaign from official maps
        for idx, lvl_num in enumerate(CAMPAIGN_LEVEL_NUMS):
            base = gd.official_maps.get(lvl_num)
            if base is None:
                continue
            mission = dict(base)
            title = CAMPAIGN_TITLES[idx] if idx < len(CAMPAIGN_TITLES) else f"Mission {idx + 1}"
            mission["uid"] = f"campaign_{idx + 1}"
            mission["name"] = f"{idx + 1}. {title}"
            mission["clanName"] = "Campaign"
            mission["diamondReward"] = (
                CAMPAIGN_DIAMOND_REWARDS[idx] if idx < len(CAMPAIGN_DIAMOND_REWARDS) else 25
            )
            gd.campaign_missions.append(mission)

        gd.loaded = True
        print(
            f"  [GAME DATA] Loaded xml.pkg from {chosen}: "
            f"{len(gd.building_levels)} buildings, {len(gd.actor_levels)} troops/heroes, "
            f"{len(gd.official_maps)} official maps, {len(gd.campaign_missions)} campaign missions."
        )
        return gd

    def get_unit_type(self, type_id: int) -> int:
        return self.unit_types.get(type_id, 0)

    def get_max_building_level(self, type_id: int) -> int:
        if type_id in self.building_levels and self.building_levels[type_id]:
            return max(self.building_levels[type_id].keys())
        if type_id in self.trap_levels and self.trap_levels[type_id]:
            return max(self.trap_levels[type_id].keys())
        if type_id in self.decoration_levels and self.decoration_levels[type_id]:
            return max(self.decoration_levels[type_id].keys())
        return 0

    def get_max_research_level(self, type_id: int) -> int:
        if type_id in self.actor_levels and self.actor_levels[type_id]:
            return max(self.actor_levels[type_id].keys())
        if type_id in self.spell_levels and self.spell_levels[type_id]:
            return max(self.spell_levels[type_id].keys())
        if type_id in self.trap_levels and self.trap_levels[type_id]:
            return max(self.trap_levels[type_id].keys())
        return 0

    def get_boost_max_level(self, building_id: int, boost_type: int) -> int:
        lvs = self.boost_costs.get((building_id, boost_type), {})
        return max(lvs.keys()) if lvs else 5

    def get_boost_cost(self, building_id: int, boost_type: int, level: int) -> list[tuple[int, int]]:
        return list(self.boost_costs.get((building_id, boost_type), {}).get(level, []))

    def get_build_time(self, type_id: int, level: int) -> int:
        if type_id in self.building_levels:
            return self.building_levels[type_id].get(level, {}).get("buildTime", 0)
        if type_id in self.trap_levels:
            return self.trap_levels[type_id].get(level, {}).get("buildTime", 0)
        if type_id in self.decoration_levels:
            return self.decoration_levels[type_id].get(level, {}).get("buildTime", 0)
        if type_id in self.obstacles:
            return self.obstacles[type_id].get("buildTime", 10)
        return 0

    def get_build_xp(self, type_id: int, level: int) -> int:
        if type_id in self.building_levels:
            return self.building_levels[type_id].get(level, {}).get("xpEarned", 0)
        if type_id in self.trap_levels:
            return self.trap_levels[type_id].get(level, {}).get("xpEarned", 0)
        if type_id in self.decoration_levels:
            return self.decoration_levels[type_id].get(level, {}).get("xpEarned", 0)
        if type_id in self.obstacles:
            return self.obstacles[type_id].get("xpEarned", 1)
        return 0

    def get_building_army_capacity(self, type_id: int, level: int) -> int:
        cap = self.building_levels.get(type_id, {}).get(level, {}).get("armyCapacity", 0)
        return cap if cap > 0 else 10 + max(0, level) * 5

    def get_actor_housing_space(self, actor_id: int) -> int:
        return self.actor_housing_space.get(actor_id, 1)

    def needs_worker(self, type_id: int, unit_type: int) -> bool:
        if unit_type in (5000, 5001, 5002) or type_id in self.trap_ids:
            return False
        if type_id == 122:  # Diamond Mine
            return False
        return True

    def get_research_time(self, type_id: int, next_level: int) -> int:
        if type_id in self.actor_levels:
            return self.actor_levels[type_id].get(next_level, {}).get("researchTime", 0)
        if type_id in self.spell_levels:
            return self.spell_levels[type_id].get(next_level, {}).get("researchTime", 0)
        if type_id in self.trap_levels:
            return self.trap_levels[type_id].get(next_level, {}).get("researchTime", 0)
        return 0

    def get_research_xp(self, type_id: int, next_level: int) -> int:
        if type_id in self.actor_levels:
            return self.actor_levels[type_id].get(next_level, {}).get("xpResearch", 0)
        if type_id in self.spell_levels:
            return self.spell_levels[type_id].get(next_level, {}).get("xpResearch", 0)
        if type_id in self.trap_levels:
            return self.trap_levels[type_id].get(next_level, {}).get("xpResearch", 0)
        return 0

    def get_hero_id_for_building(self, building_type_id: int) -> int | None:
        return self.hero_building_to_hero.get(building_type_id)

    def get_hero_max_hp(self, hero_id: int, level: int) -> int:
        return self.actor_levels.get(hero_id, {}).get(level, {}).get("hp", 500)

    def get_hero_regen_per_sec(self, hero_id: int, level: int) -> float:
        r = self.actor_levels.get(hero_id, {}).get(level, {}).get("regenPerSec", 1.0)
        return r if r > 0 else 1.0

    def roll_obstacle_diamond(self, type_id: int) -> int:
        obs = self.obstacles.get(type_id)
        if not obs:
            return 1
        if obs.get("chanceFor10", 0) > 0:
            return 10
        roll = random.randint(1, 100)
        c3 = obs.get("chanceFor3", 0)
        c2 = obs.get("chanceFor2", 0)
        c1 = obs.get("chanceFor1", 0)
        if roll <= c3:
            return 3
        if roll <= c3 + c2:
            return 2
        if roll <= c3 + c2 + c1:
            return 1
        return 0

    def get_shield_duration(self, type_id: int) -> int:
        return self.shield_durations.get(type_id, 43200)

    def roll_collectible_drops(self, stars: int) -> list[tuple[int, int]]:
        """Roll collectible drops for Building Boosts upon winning a battle."""
        if stars <= 0 or not self.collectibles:
            return []
        ids = [c[0] for c in self.collectibles]
        weights = [c[1] for c in self.collectibles]
        num_drops = 1 if stars == 1 else (2 if stars == 2 else 3)
        chosen = random.choices(ids, weights=weights, k=num_drops)
        counts: dict[int, int] = {}
        for cid in chosen:
            counts[cid] = counts.get(cid, 0) + 1
        return list(counts.items())

    def get_daily_bonus(self, day_index: int, max_barracks_lv: int) -> tuple[int, int]:
        """Return (unit_id, amount) for the daily login bonus."""
        if not self.daily_bonuses:
            return (11, 5)
        days = sorted(self.daily_bonuses.keys())
        d_key = days[day_index % len(days)]
        bmap = self.daily_bonuses[d_key]
        clamped_lv = max(0, min(max_barracks_lv, max(bmap.keys()))) if bmap else 0
        uid, mn, mx = bmap.get(clamped_lv, (11, 3, 5))
        return uid, random.randint(min(mn, mx), max(mn, mx))

    def pick_random_obstacle_type(self) -> int:
        if not self.obstacles:
            return 403
        ids = list(self.obstacles.keys())
        weights = [max(1, int(self.obstacles[i].get("respawnWeight", 10))) for i in ids]
        return random.choices(ids, weights=weights, k=1)[0]

    def get_campaign_mission(self, mission_index: int) -> dict[str, Any] | None:
        if not self.campaign_missions:
            return None
        idx = max(0, min(mission_index, len(self.campaign_missions) - 1))
        return self.campaign_missions[idx]

    def get_campaign_rewards(self) -> list[int]:
        return [int(m.get("diamondReward", 5)) for m in self.campaign_missions]

    def pick_matchmaking_base(
        self, cc_level: int, medals: int, last_level_num: int = 0
    ) -> dict[str, Any] | None:
        if not self.official_maps:
            return None
        # Gather candidates around player's CC level (cc_level, cc_level-1, cc_level+1)
        candidates: list[int] = []
        for delta in (0, -1, 1):
            candidates.extend(self.maps_by_cc.get(cc_level + delta, []))
        if not candidates:
            candidates = sorted(self.official_maps.keys())
        # Avoid repeating exact same base back-to-back
        filtered = [n for n in candidates if n != last_level_num]
        pool = filtered if filtered else candidates
        chosen_num = random.choice(pool)
        base = dict(self.official_maps[chosen_num])
        # Adjust medal delta fairly relative to player's medals
        diff = base["medals"] - medals
        base["winMedal"] = max(10, min(40, 22 + diff // 40))
        base["lostMedal"] = max(5, min(25, 12 - diff // 60))
        return base
