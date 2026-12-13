#!/usr/bin/env python3
"""Layer 2 — Invariant Chaos Fuzzer for Battlefront Heroes Core.

Simulates thousands of randomized and adversarial actions against the in-memory RPC server
(without touching save.json) across multiple profiles (fresh, mid-game, and max CC Lv.10),
verifying strict invariants after every step:
  - Byte-exact AS3Reader binary decoding (assert_eof)
  - 0 out-of-range XML levels (buildings, troops, spells, traps, heroes, boosts)
  - 0 negative resource counts
  - 0 stuck workers
  - Outpost never exceeding armyCapacity or duplicating type==8 requests
  - JSON round-trip + normalize_state + reconcile_timers with zero corruption
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import io
import json
import os
import random
import sys
import time
from typing import Any

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(TESTS_DIR)
for _p in (PROJECT_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from server import app as app_mod
from server import audit as audit_mod
from server import battles as battles_mod
from server import bots as bots_mod
from server import clans as clans_mod
from server import codec as codec_mod
from server import serializers as ser_mod
from server import state as state_mod
from test_rpc_server import AS3Reader


def make_save_payload(
    changes: list[tuple[int, int, bytes]],
    state: dict[str, Any],
) -> bytes:
    b = bytearray()
    b += codec_mod.encode_uintvar(len(changes))
    for act, ts, data in changes:
        b += codec_mod.encode_uintvar(act) + codec_mod.encode_uintvar(ts) + data
    b += codec_mod.encode_uintvar(max(0, int(state.get("oil", 500))))
    b += codec_mod.encode_uintvar(max(0, int(state.get("food", 3000))))
    b += codec_mod.encode_uintvar(max(0, int(state.get("mineral", 3000))))
    b += codec_mod.encode_uintvar(max(0, int(state.get("diamonds", 5000))))
    return bytes(b)


def check_invariants(state: dict[str, Any], sim_now: int, step_label: str, full_decode: bool = False) -> None:
    gd = state_mod.GAME_DATA

    # 1. Recursos y contadores no negativos
    for field in ("diamonds", "mineral", "food", "oil", "xp", "medals", "tournamentAmount"):
        val = int(state.get(field, 0))
        if val < 0:
            raise AssertionError(f"[{step_label}] Campo negativo: {field}={val}")

    # 2. Constructions within XML limits and no duplicate IDs
    seen_ids: set[int] = set()
    active_ids: set[int] = set()
    for c in state.get("constructions", []):
        cid = int(c["id"])
        tid = int(c["typeId"])
        lv = int(c.get("level", 0))
        st = int(c.get("state", 2))
        ut = int(c.get("unitType", gd.get_unit_type(tid)))
        if cid in seen_ids:
            raise AssertionError(f"[{step_label}] Duplicate construction ID: {cid}")
        seen_ids.add(cid)
        if st != 2:
            active_ids.add(cid)
        if ut != 7 and gd.loaded:
            mx = gd.get_max_building_level(tid)
            if lv < 0 or lv > mx:
                raise AssertionError(f"[{step_label}] Edificio {tid} (id={cid}) nivel={lv} fuera de 0..{mx}")
        elif lv < 0:
            raise AssertionError(f"[{step_label}] Edificio {tid} (id={cid}) nivel negativo: {lv}")
        if ut == 6:  # Outpost
            cap = gd.get_building_army_capacity(tid, lv)
            used = sum(
                int(dt.get("count", 0)) * gd.get_actor_housing_space(int(dt.get("actorId", 11)))
                for dt in c.get("donatedTroops", [])
            )
            if used < 0 or used > cap:
                raise AssertionError(f"[{step_label}] Outpost id={cid} espacio={used} fuera de 0..{cap}")

    # 3. Consistent workers (never pointing to missing or idle buildings)
    for w in state.get("workers", []):
        bid = int(w.get("buildingId", 0))
        if bid != 0 and bid not in active_ids:
            raise AssertionError(f"[{step_label}] Obrero {w['id']} colgado en edificio inactivo/inexistente {bid}")

    # 4. Troops / Spells / Traps / Heroes / Boosts within XML bounds
    for k, t in state.get("troops", {}).items():
        tid = int(k)
        lv = int(t.get("level", 0))
        amt = int(t.get("amount", 0))
        mx = gd.get_max_research_level(tid)
        if amt < 0:
            raise AssertionError(f"[{step_label}] Tropa {tid} cantidad negativa: {amt}")
        if gd.loaded and (lv < 0 or lv > mx):
            raise AssertionError(f"[{step_label}] Tropa/hechizo {tid} nivel={lv} fuera de 0..{mx}")
        elif lv < 0:
            raise AssertionError(f"[{step_label}] Tropa/hechizo {tid} nivel negativo: {lv}")

    for k, lv in state.get("traps", {}).items():
        tid = int(k)
        mx = gd.get_max_research_level(tid)
        if gd.loaded and (int(lv) < 0 or int(lv) > mx):
            raise AssertionError(f"[{step_label}] Trampa {tid} nivel={lv} fuera de 0..{mx}")
        elif int(lv) < 0:
            raise AssertionError(f"[{step_label}] Trampa {tid} nivel negativo: {lv}")

    for k, g in state.get("generals", {}).items():
        hid = int(k)
        lv = int(g.get("level", 0))
        hp = int(g.get("hp", 0))
        mx = gd.get_max_research_level(hid)
        max_hp = gd.get_hero_max_hp(hid, min(lv, mx))
        if gd.loaded and (lv < 0 or lv > mx):
            raise AssertionError(f"[{step_label}] Hero {hid} level={lv} out of 0..{mx}")
        if hp < 0 or (gd.loaded and hp > max_hp):
            raise AssertionError(f"[{step_label}] Hero {hid} hp={hp} out of 0..{max_hp}")

    for bid_k, bmap in state.get("buildingBoost", {}).items():
        for bt_k, blv in bmap.items():
            mx = gd.get_boost_max_level(int(bid_k), int(bt_k))
            if int(blv) < 0 or int(blv) > mx:
                raise AssertionError(f"[{step_label}] Boost {bid_k}/{bt_k} nivel={blv} fuera de 0..{mx}")

    for cid_k, cnt in state.get("inventoryItems", {}).items():
        if int(cnt) < 0:
            raise AssertionError(f"[{step_label}] Coleccionable {cid_k} negativo: {cnt}")

    # 5. No duplicate type==8 requests for the same (player_uid, outpostId) in clan chat
    for clan_k, msgs in state.get("clanMessages", {}).items():
        seen_req: set[tuple[str, int]] = set()
        for m in msgs:
            if int(m.get("type", 0)) == 8 and str(m.get("uid", "")) == state_mod.PLAYER_UID:
                key = (str(m.get("uid", "")), int(m.get("outpostId", 0)))
                if key in seen_req:
                    raise AssertionError(f"[{step_label}] Duplicate Outpost type==8 request in clan {clan_k}: {key}")
                seen_req.add(key)

    # 6. Byte-exact binary decoding + JSON round-trip
    if full_decode:
        roundtrip = json.loads(json.dumps(state, ensure_ascii=False))
        with contextlib.redirect_stdout(io.StringIO()):
            body = ser_mod.build_user_body(roundtrip, now_ts=sim_now, include_trailing=True)
        r = AS3Reader(body)
        r.read_get_current_user(expect_trailing=True)
        r.assert_eof(f"fuzz:{step_label}")


def run_fuzz_session(
    profile_name: str,
    initial_state: dict[str, Any],
    steps: int,
    rng: random.Random,
) -> dict[str, int]:
    state = state_mod.normalize_state(copy.deepcopy(initial_state))
    state_mod.STATE = state
    gd = state_mod.GAME_DATA
    sim_now = int(time.time())
    history: list[str] = []
    op_counts: dict[str, int] = {}

    all_buildable = [101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 121, 122, 123, 150, 151, 152, 153, 200, 202, 203, 204]
    all_researchable = sorted(gd.troop_ids | gd.spell_ids | gd.trap_ids) or [10, 11, 12, 13, 15, 200, 300]
    all_boost_pairs = sorted(gd.boost_costs.keys()) or [(102, 1), (102, 2), (103, 1), (112, 4)]
    fallback_troops = sorted(gd.troop_ids) or [10, 11, 12, 13, 15]
    bot_uids = [b["uid"] for b in bots_mod.BOT_PROFILES]
    note_samples = ["tanks", "marines", "air", "robots", "cyborgs", "fast reinforcements!", "🔥 choppers", ""]

    def next_cid() -> int:
        return max((int(c["id"]) for c in state["constructions"]), default=0) + 1

    # Ensure at least 1 Outpost + Lab + Barracks to exercise all paths
    if not any(int(c.get("unitType", 0)) == 6 for c in state["constructions"]):
        state["constructions"].append({
            "id": next_cid(), "typeId": 121, "unitType": 6, "level": 2,
            "x": 28, "y": 20, "state": 2, "finishTime": 0, "donatedTroops": [], "lastTroopRequestTime": 0, "upgrading": False,
        })

    check_invariants(state, sim_now, f"{profile_name}:init", full_decode=True)

    for step in range(1, steps + 1):
        sim_now += rng.choice([1, 5, 30, 300, 3600])
        op = rng.choices(
            [
                "build", "upgrade_and_finish", "cancel_build", "move",
                "research", "train_cycle", "boost", "outpost_cycle",
                "clan_cycle", "chat_cycle", "battle_cycle", "revenge_cycle",
                "mail_cycle", "time_rollover", "visit_bot", "secondary_rpcs",
            ],
            weights=[8, 12, 5, 5, 10, 9, 10, 10, 8, 8, 10, 4, 5, 5, 4, 4],
            k=1,
        )[0]
        op_counts[op] = op_counts.get(op, 0) + 1
        label = f"{profile_name}#{step}:{op}"
        history.append(label)
        if len(history) > 20:
            history.pop(0)

        try:
            with contextlib.redirect_stdout(io.StringIO()):
                if op == "build":
                    if len(state["constructions"]) < 360:
                        tid = rng.choice(all_buildable)
                        ut = gd.get_unit_type(tid)
                        cid = next_cid()
                        x, y = rng.randint(5, 44), rng.randint(5, 36)
                        p = make_save_payload(
                            [(5, sim_now, codec_mod.encode_uintvar(cid) + codec_mod.encode_uintvar(tid) + codec_mod.encode_uintvar(ut) + codec_mod.encode_uintvar(x) + codec_mod.encode_uintvar(y))],
                            state,
                        )
                        app_mod.handle_command(2, p)
                        if rng.random() < 0.7:
                            p2 = make_save_payload([(rng.choice([16, 18]), sim_now + 1, codec_mod.encode_uintvar(cid))], state)
                            app_mod.handle_command(2, p2)

                elif op == "upgrade_and_finish":
                    cands = [c for c in state["constructions"] if int(c.get("unitType", 0)) not in (7, 5000, 5001, 5002)]
                    if cands:
                        c = rng.choice(cands)
                        cid = int(c["id"])
                        changes = [(6, sim_now, codec_mod.encode_uintvar(cid))]
                        if rng.random() < 0.8:
                            # Incluye pruebas adversariales de doble COMPLETE_BUILDING (16 + 18)
                            changes.append((16, sim_now + 1, codec_mod.encode_uintvar(cid)))
                            if rng.random() < 0.35:
                                changes.append((18, sim_now + 2, codec_mod.encode_uintvar(cid)))
                        app_mod.handle_command(2, make_save_payload(changes, state))

                elif op == "cancel_build":
                    busy = [c for c in state["constructions"] if int(c.get("state", 2)) != 2]
                    if busy:
                        cid = int(rng.choice(busy)["id"])
                        app_mod.handle_command(2, make_save_payload([(17, sim_now, codec_mod.encode_uintvar(cid))], state))

                elif op == "move":
                    if state["constructions"]:
                        c = rng.choice(state["constructions"])
                        mv = (
                            codec_mod.encode_uintvar(1)
                            + codec_mod.encode_uintvar(int(c["id"]))
                            + codec_mod.encode_uintvar(rng.randint(5, 42))
                            + codec_mod.encode_uintvar(rng.randint(5, 34))
                        )
                        app_mod.handle_command(2, make_save_payload([(7, sim_now, mv)], state))

                elif op == "research":
                    tid = rng.choice(all_researchable)
                    p = make_save_payload([(20, sim_now, codec_mod.encode_uintvar(1) + codec_mod.encode_uintvar(tid))], state)
                    app_mod.handle_command(2, p)
                    fin = rng.choice([22, 39, 23])
                    app_mod.handle_command(2, make_save_payload([(fin, sim_now + 1, b"")], state))

                elif op == "train_cycle":
                    tid = rng.choice(fallback_troops)
                    amt = rng.randint(1, 5)
                    add_p = codec_mod.encode_uintvar(10) + codec_mod.encode_bool(False) + codec_mod.encode_uintvar(1) + codec_mod.encode_uintvar(tid) + codec_mod.encode_uintvar(amt)
                    app_mod.handle_command(2, make_save_payload([(9, sim_now, add_p)], state))
                    act2 = rng.choice(["finish", "skip", "remove", "reset"])
                    if act2 == "finish":
                        fin_p = codec_mod.encode_uintvar(10) + codec_mod.encode_bool(False) + codec_mod.encode_uintvar(1) + codec_mod.encode_uintvar(tid) + codec_mod.encode_uintvar(amt)
                        app_mod.handle_command(2, make_save_payload([(25, sim_now + 2, fin_p)], state))
                    elif act2 == "skip":
                        app_mod.handle_command(2, make_save_payload([(21, sim_now + 2, codec_mod.encode_uintvar(10))], state))
                    elif act2 == "remove":
                        rem_p = codec_mod.encode_uintvar(10) + codec_mod.encode_bool(True) + codec_mod.encode_uintvar(1) + codec_mod.encode_uintvar(tid) + codec_mod.encode_uintvar(1)
                        app_mod.handle_command(2, make_save_payload([(9, sim_now + 2, rem_p)], state))
                    else:
                        rst_p = codec_mod.encode_uintvar(10) + codec_mod.encode_uintvar(sim_now + 2)
                        app_mod.handle_command(2, make_save_payload([(26, sim_now + 2, rst_p)], state))

                elif op == "boost":
                    bid, btype = rng.choice(all_boost_pairs)
                    # Garantizar coleccionables aleatorios (a veces 0, a veces suficientes)
                    if rng.random() < 0.7:
                        for cid, _ in gd.collectibles:
                            state.setdefault("inventoryItems", {})[str(cid)] = rng.randint(10, 100)
                    bp_data = codec_mod.encode_uintvar(bid) + codec_mod.encode_uintvar(2) + codec_mod.encode_uintvar(btype)
                    # A veces mandar 2 boosts seguidos (prueba adversarial sobre tope Lv.5)
                    changes = [(51, sim_now, bp_data)]
                    if rng.random() < 0.4:
                        changes.append((51, sim_now + 1, bp_data))
                    app_mod.handle_command(2, make_save_payload(changes, state))

                elif op == "outpost_cycle":
                    if int(state.get("clanId", 0)) == 0:
                        app_mod.handle_command(157, codec_mod.encode_uintvar(101))
                    outposts = [c for c in state["constructions"] if int(c.get("unitType", 0)) == 6]
                    if outposts:
                        op_bld = outposts[0]
                        oid = int(op_bld["id"])
                        clans_mod.handle_set_request_note(state, rng.choice(note_samples))
                        app_mod.handle_command(145, codec_mod.encode_uintvar(oid) + codec_mod.encode_uintvar(0))
                        app_mod.handle_command(143, b"")  # notificaciones live
                        if op_bld.get("donatedTroops") and rng.random() < 0.5:
                            aid = int(op_bld["donatedTroops"][0]["actorId"])
                            clans_mod.handle_remove_outpost_troop(state, oid, aid)
                        # Request again to test clean replacement of type==8
                        if rng.random() < 0.5:
                            app_mod.handle_command(145, codec_mod.encode_uintvar(oid) + codec_mod.encode_uintvar(0))

                elif op == "clan_cycle":
                    sub = rng.choice(["create", "join", "invite", "promote", "demote", "kick", "gift", "leave", "list"])
                    if sub == "create" and int(state.get("clanId", 0)) == 0:
                        pl = (
                            codec_mod.encode_string(f"Squad_{rng.randint(1,99)}")
                            + codec_mod.encode_string("Fuzz clan")
                            + codec_mod.encode_uintvar(10100)
                            + bytes([1])
                            + codec_mod.encode_uintvar(0)
                        )
                        app_mod.handle_command(154, pl)
                    elif sub == "join" and int(state.get("clanId", 0)) == 0:
                        app_mod.handle_command(157, codec_mod.encode_uintvar(rng.choice([101, 102, 103, 104, 105])))
                    elif sub == "invite" and int(state.get("clanId", 0)) >= 1000:
                        buid = rng.choice(bot_uids)
                        cid = int(state["clanId"])
                        app_mod.handle_command(139, codec_mod.encode_uintvar(cid) + codec_mod.encode_uid(7, buid))
                    elif sub in ("promote", "demote", "kick", "gift") and int(state.get("clanId", 0)) > 0:
                        buid = rng.choice(bot_uids)
                        cid = int(state["clanId"])
                        if sub in ("promote", "demote"):
                            cmd = 150 if sub == "promote" else 151
                            app_mod.handle_command(cmd, codec_mod.encode_uintvar(cid) + codec_mod.encode_uid(7, buid))
                        else:
                            cmd = 155 if sub == "kick" else 32
                            app_mod.handle_command(cmd, codec_mod.encode_uid(7, buid))
                    elif sub == "leave" and int(state.get("clanId", 0)) > 0 and rng.random() < 0.35:
                        app_mod.handle_command(156, b"")
                    else:
                        app_mod.handle_command(rng.choice([134, 135, 148, 159]), codec_mod.encode_uintvar(0))
                        app_mod.handle_command(rng.choice([136, 149]), codec_mod.encode_string("Iron"))

                elif op == "chat_cycle":
                    cid = int(state.get("clanId", 0))
                    target_chat = rng.choice([clans_mod.GLOBAL_CHAT_ID, cid if cid > 0 else clans_mod.GLOBAL_CHAT_ID])
                    msg = rng.choice(["Hello team!", "Attack ready!", "/w Ironclad Ready for tournament", "UTF-8 test ñ áéíóú"])
                    app_mod.handle_command(146, codec_mod.encode_uintvar(target_chat) + codec_mod.encode_uintvar(0) + codec_mod.encode_string(msg))
                    app_mod.handle_command(147, codec_mod.encode_uintvar(target_chat) + codec_mod.encode_uintvar(0))

                elif op == "battle_cycle":
                    mode_pick = rng.choice(["training", "campaign", "matchmaking"])
                    if mode_pick == "training":
                        app_mod.handle_command(16, codec_mod.encode_bool(False))
                    elif mode_pick == "campaign":
                        pl = codec_mod.encode_uintvar(state_mod.get_command_center_level(state)) + codec_mod.encode_uintvar(int(state.get("medals", 100))) + codec_mod.encode_uintvar(999999)
                        app_mod.handle_command(5, pl)
                    else:
                        pl = codec_mod.encode_uintvar(state_mod.get_command_center_level(state)) + codec_mod.encode_uintvar(int(state.get("medals", 100))) + codec_mod.encode_uintvar(0)
                        app_mod.handle_command(5, pl)

                    bid = battles_mod.CURRENT_BATTLE.get("battleId", "")
                    if bid:
                        # Deploy own or Outpost troops
                        outposts = [c for c in state["constructions"] if int(c.get("unitType", 0)) == 6 and c.get("donatedTroops")]
                        donate_bid = int(outposts[0]["id"]) if (outposts and rng.random() < 0.5) else 0
                        uid_place = int(outposts[0]["donatedTroops"][0]["actorId"]) if donate_bid else 11
                        p_unit = (
                            codec_mod.encode_string(bid)
                            + codec_mod.encode_uintvar(donate_bid)
                            + codec_mod.encode_uintvar(1)
                            + codec_mod.encode_uintvar(1001)
                            + codec_mod.encode_uintvar(5)
                            + codec_mod.encode_uintvar(5)
                            + codec_mod.encode_uintvar(uid_place)
                            + codec_mod.encode_uintvar(10)
                            + codec_mod.encode_uintvar(0)
                            + codec_mod.encode_bool(False)
                        )
                        app_mod.handle_command(2, make_save_payload([(1, sim_now, p_unit)], state))
                        # battleSync with hero damage
                        gens = list(state.get("generals", {}).values())
                        sync_p = bytearray()
                        sync_p += codec_mod.encode_string(bid)
                        sync_p += codec_mod.encode_uintvar(80)
                        sync_p += codec_mod.encode_uintvar(0)
                        sync_p += codec_mod.encode_intvar(0)
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 300))
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 5000))
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 5000))
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 3))
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 100))
                        sync_p += codec_mod.encode_uintvar(0)  # rd
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 15))  # bd
                        for idx_b in range(0):
                            pass
                        # reconstruir bd exacto
                        sync_p = bytearray()
                        bd_cnt = rng.randint(0, 8)
                        sync_p += codec_mod.encode_string(bid)
                        sync_p += codec_mod.encode_uintvar(80) + codec_mod.encode_uintvar(0) + codec_mod.encode_intvar(0)
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 300)) + codec_mod.encode_uintvar(rng.randint(0, 5000)) + codec_mod.encode_uintvar(rng.randint(0, 5000))
                        sync_p += codec_mod.encode_uintvar(rng.randint(0, 3)) + codec_mod.encode_uintvar(rng.randint(0, 100))
                        sync_p += codec_mod.encode_uintvar(0)  # rd_cnt
                        sync_p += codec_mod.encode_uintvar(bd_cnt)
                        for b_idx in range(bd_cnt):
                            sync_p += codec_mod.encode_uintvar(b_idx + 1)
                        sync_p += codec_mod.encode_uintvar(0)  # op_cnt
                        sync_p += codec_mod.encode_uid(7, "bot_cmdr_1")
                        sync_p += codec_mod.encode_bool(False)
                        sync_p += codec_mod.encode_uintvar(len(gens))
                        for g in gens:
                            sync_p += codec_mod.encode_uintvar(int(g["typeId"]))
                            sync_p += codec_mod.encode_uintvar(rng.randint(0, int(g.get("hp", 100))))
                        app_mod.handle_command(6, bytes(sync_p))
                        app_mod.handle_command(4, b"")
                        app_mod.handle_command(3, codec_mod.encode_string(bid))

                elif op == "revenge_cycle":
                    # Probar venganza tanto contra bot conocido como contra atacante desconocido
                    opp_uid = rng.choice([rng.choice(bot_uids), "unknown_raider_99"])
                    app_mod.handle_command(8, codec_mod.encode_uid(7, opp_uid) + codec_mod.encode_string("nonexistent_log_id"))

                elif op == "mail_cycle":
                    # Probar sendMail (cmd 26) + leer/reclamar/borrar correos
                    app_mod.handle_command(26, codec_mod.encode_string("Greetings commander!") + codec_mod.encode_uid(7, rng.choice(bot_uids)))
                    if state.get("mails"):
                        mid = int(state["mails"][0]["id"])
                        act_m = rng.choice([36, 37, 53])
                        app_mod.handle_command(2, make_save_payload([(act_m, sim_now, codec_mod.encode_uintvar(mid))], state))

                elif op == "time_rollover":
                    sim_now += 86400  # advance 1 full day (daily bonus + obstacles + timers)
                    ser_mod.build_user_body(state, now_ts=sim_now, include_trailing=True)

                elif op == "visit_bot":
                    buid = rng.choice(bot_uids)
                    pl = codec_mod.encode_uintvar(0) + codec_mod.encode_uid(7, buid)
                    _, vbody = app_mod.handle_command(27, pl)
                    rv = AS3Reader(vbody)
                    rv.read_get_current_user(expect_trailing=False)
                    rv.assert_eof(f"visit:{buid}")

                elif op == "secondary_rpcs":
                    app_mod.handle_command(31, codec_mod.encode_uintvar(rng.choice([0, 1])))
                    app_mod.handle_command(254, b"")
                    app_mod.handle_command(35, b"")
                    app_mod.handle_command(143, b"")

            check_invariants(state, sim_now, label, full_decode=(step % 25 == 0 or step == steps))
        except Exception as exc:
            print(f"\n[FUZZ FAIL] Fallo en {label}: {exc}")
            print("Last actions before failure:")
            for h in history:
                print(f"  -> {h}")
            raise

    return op_counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Capa 2 — Fuzzer de estado y protocolo RPC")
    parser.add_argument("--steps", type=int, default=600, help="Steps per profile (total = steps * 3)")
    parser.add_argument("--seed", type=int, default=20261208, help="Semilla aleatoria determinista")
    args = parser.parse_args()

    print(f"=== LAYER 2: INVARIANT FUZZER (seed={args.seed}, {args.steps} steps x 3 profiles = {args.steps * 3} actions) ===")

    orig_save = state_mod.save_state
    orig_state = state_mod.STATE
    state_mod.save_state = lambda _s: None
    t0 = time.time()

    try:
        rng = random.Random(args.seed)

        # Profile 1: Fresh CC Lv.1 save
        p1 = state_mod.make_default_state()
        # Profile 2: Mid-game CC Lv.5 with heroes and clan
        p2 = state_mod.make_default_state()
        p2["constructions"][0]["level"] = 4
        p2["clanId"] = 101
        p2["diamonds"] = 25000
        # Profile 3: Maxed CC Lv.10 save
        p3 = copy.deepcopy(orig_state)

        totals: dict[str, int] = {}
        for pname, pstate in [("CC1_Fresh", p1), ("CC5_Mid", p2), ("CC10_LiveSave", p3)]:
            counts = run_fuzz_session(pname, pstate, args.steps, rng)
            for k, v in counts.items():
                totals[k] = totals.get(k, 0) + v
            print(f"  [PASS] Profile {pname}: {args.steps} random actions + invariants + AS3Reader byte-exact OK")

        elapsed = time.time() - t0
        total_ops = sum(totals.values())
        print(f"\nLayer 2 Summary: {total_ops} actions executed in {elapsed:.2f}s | 0 invariant violations | PASS")
        return 0
    finally:
        state_mod.save_state = orig_save
        state_mod.STATE = orig_state


if __name__ == "__main__":
    sys.exit(main())
