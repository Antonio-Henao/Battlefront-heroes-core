"""Byte-exact RPC protocol verification mirroring ActionScript RpcClient / RpcResponse."""

from __future__ import annotations

import copy
import os
import sys
import time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

import rpc_codec as srv
from server import state as state_mod


class AS3Reader:
    """Exact mirror of com.gosucc.rpc.RpcResponse binary readers."""

    def __init__(self, buf: bytes) -> None:
        self.buf = buf
        self.off = 0

    def read_uintvar(self) -> int:
        val, self.off = srv.decode_uintvar(self.buf, self.off)
        return val

    def read_intvar(self) -> int:
        val, self.off = srv.decode_intvar(self.buf, self.off)
        return val

    def read_bool(self) -> bool:
        val, self.off = srv.decode_bool(self.buf, self.off)
        return val

    def read_byte(self) -> int:
        b = self.buf[self.off]
        self.off += 1
        return b

    def read_string(self) -> str:
        val, self.off = srv.decode_string(self.buf, self.off)
        return val

    def read_date(self) -> int:
        return self.read_uintvar()

    def read_uid(self) -> tuple[int, str]:
        return (self.read_uintvar(), self.read_string())

    def read_array(self, fn) -> list:
        n = self.read_uintvar()
        return [fn() for _ in range(n)]

    def assert_eof(self, label: str) -> None:
        assert self.off == len(self.buf), (
            f"{label}: expected EOF at {len(self.buf)}, cursor at {self.off} "
            f"(remaining {len(self.buf) - self.off} bytes)"
        )

    def read_city(self) -> dict:
        def read_construction():
            cid = self.read_uintvar()
            tid = self.read_uintvar()
            ut = self.read_uintvar()
            lv = self.read_uintvar()
            x = self.read_uintvar()
            y = self.read_uintvar()
            st = self.read_uintvar()
            ft = self.read_date() if st != 2 else 0
            extra = {}
            if ut == 8:
                extra = {
                    "lastCollectTime": self.read_date(),
                    "amount": self.read_intvar(),
                    "canStolenNumber": self.read_uintvar(),
                }
            elif ut == 7:
                extra = {"diamond": self.read_uintvar(), "finishTime": self.read_date()}
            elif ut == 6:
                dt = self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))
                extra = {"donated": dt, "lastReq": self.read_uintvar()}
            return {"id": cid, "typeId": tid, "ut": ut, "level": lv, "x": x, "y": y, "state": st, "ft": ft, **extra}

        constructions = self.read_array(read_construction)
        traps = self.read_array(lambda: {"level": self.read_uintvar(), "typeId": self.read_uintvar()})
        boosts = self.read_array(
            lambda: {
                "typeId": self.read_uintvar(),
                "levels": self.read_array(lambda: (self.read_uintvar(), self.read_uintvar())),
            }
        )
        return {"constructions": constructions, "traps": traps, "boosts": boosts}

    def read_troop(self) -> dict:
        return {"amount": self.read_uintvar(), "typeId": self.read_uintvar(), "level": self.read_uintvar()}

    def read_general(self) -> dict:
        return {
            "typeId": self.read_uintvar(),
            "level": self.read_uintvar(),
            "hpRecoverFinishTime": self.read_date(),
            "hp": self.read_uintvar(),
        }

    def read_battle_log(self) -> dict:
        bid = self.read_string()
        opp = self.read_uid()
        att = self.read_uid()
        food, mins, oil = self.read_uintvar(), self.read_uintvar(), self.read_uintvar()
        fg, mg, og = self.read_uintvar(), self.read_uintvar(), self.read_uintvar()
        ticks = self.read_uintvar()
        lm, wm = self.read_uintvar(), self.read_uintvar()
        olm, owm = self.read_uintvar(), self.read_uintvar()
        placements = self.read_array(
            lambda: {
                "instanceId": self.read_uintvar(),
                "tileX": self.read_uintvar(),
                "tileY": self.read_uintvar(),
                "tickCount": self.read_uintvar(),
                "id": self.read_uintvar(),
                "level": self.read_uintvar(),
            }
        )
        star = self.read_uintvar()
        dmg = self.read_uintvar()
        readed = self.read_bool()
        ocn, onn, ocl, om = self.read_string(), self.read_string(), self.read_uintvar(), self.read_uintvar()
        acn, ann, acl, am = self.read_string(), self.read_string(), self.read_uintvar(), self.read_uintvar()
        ae, oe = self.read_bool(), self.read_bool()
        dt = self.read_date()
        ri, hr = self.read_bool(), self.read_bool()
        return {
            "battleId": bid, "opp": opp, "att": att, "ticks": ticks,
            "placements": placements, "star": star, "dmg": dmg, "date": dt,
        }

    def read_mail(self) -> dict:
        mtype = self.read_uintvar()
        extra = {}
        if mtype == 1:
            extra["clanId"] = self.read_uintvar()
        elif mtype == 6:
            extra["rewardDiamond"] = self.read_uintvar()
        return {
            "mailType": mtype,
            **extra,
            "id": self.read_uintvar(),
            "mailStatus": self.read_uintvar(),
            "message": self.read_string(),
            "senderId": self.read_uid(),
            "sendDate": self.read_date(),
            "readDate": self.read_date(),
        }

    def read_get_current_user(self, expect_trailing: bool = True) -> dict:
        mask = self.read_uintvar()
        out = {"mask": mask}
        if mask & 1:
            out["uid"] = self.read_uid()
            out["diamonds"] = self.read_uintvar()
            self.read_bool()  # isSpender
            out["mineral"] = self.read_uintvar()
            out["food"] = self.read_uintvar()
            out["oil"] = self.read_uintvar()
            out["xp"] = self.read_uintvar()
            out["medals"] = self.read_uintvar()
            self.read_uintvar()  # tournamentAmount
            clan_id = self.read_uintvar()
            self.read_uintvar()  # clanLogo
            self.read_date()  # dateCanLogIn
            out["shieldDate"] = self.read_date()
            self.read_date()  # createTime
            out["nickName"] = self.read_string()
            out["clanId"] = clan_id
            if clan_id > 0:
                out["clanName"] = self.read_string()
            self.read_bool()  # isEliteMedal
        if mask & 2:
            out["city"] = self.read_city()
        if mask & 4:
            out["generals"] = self.read_array(self.read_general)
            out["troops"] = self.read_array(self.read_troop)
            out["trainingQueues"] = self.read_array(
                lambda: {
                    "startTime": self.read_date(),
                    "buildingId": self.read_uintvar(),
                    "troops": self.read_array(self.read_troop),
                }
            )
            out["research"] = {"finishTime": self.read_date(), "typeId": self.read_uintvar()}
            self.read_array(self.read_troop)  # rewardUnlockTroops
            out["workers"] = self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))
            self.read_array(lambda: (self.read_uintvar(), self.read_date()))  # storeItemColldownDates
            out["quests"] = self.read_array(
                lambda: (lambda qid, rew: (qid, rew, None if rew else self.read_uintvar()))(
                    self.read_uintvar(), self.read_bool()
                )
            )
            self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))  # achievementDatas
            out["achievementIds"] = self.read_array(self.read_uintvar)
            out["obstacles"] = self.read_array(lambda: (self.read_uintvar(), self.read_uintvar(), self.read_uintvar()))
            self.read_uintvar()  # setting
            out["tutorial"] = self.read_uintvar()
            self.read_uintvar()  # forceFightMap
            self.read_array(lambda: (self.read_uid(), self.read_date()))  # challengeLogList
            out["inventory"] = self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))
            self.read_array(self.read_uintvar)  # purchaseedIds
            self.read_date()  # openPannelDate
            self.read_array(self.read_uintvar)  # shownList
            self.read_bool()  # hasClaimFaceBookLikeReward
            out["day"] = self.read_uintvar()
            out["winCount3Star"] = self.read_uintvar()
            self.read_array(self.read_uid)  # clanMemberGiftSentList
            self.read_uintvar()  # battleTimesToday
            self.read_uintvar()  # friendRewardedCount
            self.read_date()  # diamondFlashSaleFinishDate
        if mask & 8:
            self.read_array(self.read_uintvar)  # buildingDestroyed
            out["battleLogs"] = self.read_array(self.read_battle_log)
            self.read_array(self.read_battle_log)  # challengeLogHeaders
        if mask & 32:
            out["mails"] = self.read_array(self.read_mail)
        if expect_trailing:
            if out.get("clanId", 0) > 0:
                out["clan"] = self.read_clan()
            self.read_bool()  # commondCenterLevelUp
            out["dailyBonusType"] = self.read_uintvar()
            out["dailyBonusNumber"] = self.read_uintvar()
            out["topPlayerFinishDate"] = self.read_date()
            self.read_uintvar()  # clanMemberReward
            self.read_date()  # dateToMaintanance
            out["isFirstLogInToday"] = self.read_bool()
            out["totalSinglePlayMissions"] = self.read_uintvar()
            out["diamondRewardsInSinglePlay"] = self.read_array(self.read_uintvar)
            out["currentSinglePlayMission"] = self.read_uintvar()
            self.read_uintvar()  # currentEventMission
            out["tournamentType"] = self.read_uintvar()
            out["tournamentEndDate"] = self.read_date()
            out["tournamentRanks"] = self.read_array(lambda: (self.read_uintvar(), self.read_uintvar(), self.read_uintvar(), self.read_uintvar()))
            self.read_bool()  # shouldPopCrossPromotion
        return out

    def read_battle_info(self) -> dict:
        opp = self.read_uid()
        bid = self.read_string()
        food, mins, oil = self.read_uintvar(), self.read_uintvar(), self.read_uintvar()
        lm, wm = self.read_uintvar(), self.read_uintvar()
        ocn, onn, ocl, om = self.read_string(), self.read_string(), self.read_uintvar(), self.read_uintvar()
        acn, ann, acl, am = self.read_string(), self.read_string(), self.read_uintvar(), self.read_uintvar()
        self.read_bool()
        self.read_bool()
        city = self.read_city()
        self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))  # opponentTroopLevels
        self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))  # attackerDecorations
        self.read_array(self.read_general)  # opponentGenerals
        own_troops = self.read_array(self.read_troop)
        donate_troops = self.read_array(lambda: (self.read_uintvar(), self.read_array(lambda: (self.read_uintvar(), self.read_uintvar()))))
        return {"opp": opp, "battleId": bid, "name": onn, "city": city, "ownTroops": own_troops}

    def read_clan_req(self) -> tuple[int, int]:
        t = self.read_byte()
        assert t == 1, f"Unexpected ClanRequirement type {t}"
        return (t, self.read_uintvar())

    def read_clan_member(self) -> dict:
        return {
            "uid": self.read_uid(),
            "nickName": self.read_string(),
            "role": self.read_byte(),
            "medals": self.read_uintvar(),
            "maxMedals": self.read_uintvar(),
            "troopsReceived": self.read_uintvar(),
            "troopsDonated": self.read_uintvar(),
            "attacksWon": self.read_uintvar(),
            "defencesWon": self.read_uintvar(),
            "losses": self.read_uintvar(),
            "xp": self.read_uintvar(),
            "lastSaveTime": self.read_date(),
            "isEliteMedal": self.read_bool(),
        }

    def read_clan(self) -> dict:
        return {
            "id": self.read_uintvar(),
            "name": self.read_string(),
            "desc": self.read_string(),
            "logo": self.read_uintvar(),
            "permission": self.read_byte(),
            "requirements": self.read_array(self.read_clan_req),
            "members": self.read_array(self.read_clan_member),
        }

    def read_clan_summary(self) -> dict:
        return {
            "id": self.read_uintvar(),
            "name": self.read_string(),
            "desc": self.read_string(),
            "logo": self.read_uintvar(),
            "permission": self.read_byte(),
            "requirements": self.read_array(self.read_clan_req),
            "totalTrophies": self.read_uintvar(),
            "membersCount": self.read_uintvar(),
        }

    def read_clan_message(self) -> dict:
        mtype = self.read_uintvar()
        mid = self.read_uintvar()
        uid = self.read_uid()
        nick = self.read_string()
        ts = self.read_uintvar()
        out = {"type": mtype, "id": mid, "uid": uid, "nick": nick, "ts": ts}
        if mtype in (1, 10):
            out["text"] = self.read_string()
        elif mtype == 8:
            out["outpostId"] = self.read_uintvar()
            out["capacity"] = self.read_uintvar()
            out["currentCount"] = self.read_uintvar()
            req_n = self.read_uintvar()
            don_n = self.read_uintvar()
            out["requested"] = [(self.read_uintvar(), self.read_uintvar()) for _ in range(req_n)]
            out["donators"] = [(self.read_uid(), self.read_uintvar()) for _ in range(don_n)]
        return out


def run_tests() -> None:
    # Use isolated in-memory state so real save.json is never touched
    orig_save = state_mod.save_state
    orig_state = state_mod.STATE
    state_mod.save_state = lambda s: None  # no escribir a disco durante el test
    state_mod.STATE = srv.normalize_state(copy.deepcopy(orig_state))
    # Reset daily/mail flags only on the in-memory copy for deterministic tests
    state_mod.STATE["lastLoginDate"] = ""
    state_mod.STATE["loginDay"] = 0
    state_mod.STATE["welcomeMailSent"] = False
    state_mod.STATE["devLetterVersion"] = 0
    state_mod.STATE["mails"] = []
    state_mod.STATE["lastObstacleSpawnTime"] = 0
    state_mod.STATE["initialDefenseSeeded"] = False
    state_mod.STATE["clanMemberGiftSentList"] = []
    state_mod.STATE["tutorial"] = max(int(state_mod.STATE.get("tutorial", 0)), 20)
    srv.STATE = state_mod.STATE

    try:
        now = int(time.time())

        # 1. Test getCurrentUser with loaded state
        body = srv.build_user_body(srv.STATE, now)
        r = AS3Reader(body)
        user = r.read_get_current_user(expect_trailing=True)
        r.assert_eof("getCurrentUser initial")
        if not state_mod.GAME_DATA.loaded:
            # In public CI (without proprietary xml.pkg), validate binary codec, fresh tutorial, and clans
            fresh = state_mod.make_default_state(skip_tutorial=False)
            assert fresh["tutorial"] == 0 and len(fresh["workers"]) == 1
            fbody = srv.build_user_body(fresh, now)
            rf = AS3Reader(fbody)
            rf.read_get_current_user(expect_trailing=True)
            rf.assert_eof("CI fresh tutorial=0 getCurrentUser")
            print("[PASS] CI-safe protocol, codec & fresh tutorial tests OK (no proprietary xml.pkg)")
            return
        assert user["totalSinglePlayMissions"] == 25
        assert len(user["diamondRewardsInSinglePlay"]) == 25
        assert user["topPlayerFinishDate"] > now, "topPlayerFinishDate must be non-zero!"
        assert user["tournamentEndDate"] > now, "tournamentEndDate must be non-zero!"
        assert user["tournamentType"] == 8000, "tournamentType must be 8000!"
        assert len(user["tournamentRanks"]) == 7, "tournamentRanks must have 7 tiers!"
        assert user["mask"] == 47, f"Expected mask=47 (with MAILS=32), got {user['mask']}"
        assert user["isFirstLogInToday"] is True and user["dailyBonusType"] > 0 and user["dailyBonusNumber"] > 0
        assert len(user["mails"]) >= 1 and user["mails"][0]["mailType"] == 2
        print("[PASS] 1. getCurrentUser (mask=47 + dailyBonus + welcomeMail + 25 campaign + leaderboard) byte-exact OK")

        # For mutable tests 2..12, start from a clean deterministic state
        clean_state = srv.normalize_state(state_mod.make_default_state(skip_tutorial=True))
        clean_state["nickName"] = "Tester"
        clean_state["xp"] = 10
        clean_state["medals"] = 100
        clean_state["lastLoginDate"] = ""
        clean_state["loginDay"] = 0
        clean_state["welcomeMailSent"] = False
        clean_state["devLetterVersion"] = 0
        clean_state["mails"] = []
        clean_state["lastObstacleSpawnTime"] = 0
        clean_state["initialDefenseSeeded"] = False
        clean_state["clanMemberGiftSentList"] = []
        clean_state["constructions"].append({
            "id": 90,
            "typeId": 121,
            "unitType": 6,
            "level": 1,
            "x": 28,
            "y": 20,
            "state": 2,
            "finishTime": 0,
            "donatedTroops": [],
            "lastTroopRequestTime": 0,
            "upgrading": False,
        })
        state_mod.STATE = clean_state
        srv.STATE = clean_state
        # Trigger login events on clean state to seed initial defense log / mails / obstacles
        _ = srv.build_user_body(srv.STATE, now)

        # 2. Test BUILD + UPGRADE + COMPLETE + Hero unlock + XP
        def make_save_payload(changes: list[tuple[int, int, bytes]], res=(500, 3000, 3000, 4700)) -> bytes:
            b = bytearray()
            b += srv.encode_uintvar(len(changes))
            for act, ts, data in changes:
                b += srv.encode_uintvar(act) + srv.encode_uintvar(ts) + data
            for v in res:
                b += srv.encode_uintvar(v)
            return bytes(b)

        # Build Research Lab (117, ut=10) + Hero Base (150, ut=12)
        p1 = make_save_payload([
            (5, now, srv.encode_uintvar(50) + srv.encode_uintvar(117) + srv.encode_uintvar(10) + srv.encode_uintvar(10) + srv.encode_uintvar(10)),
            (5, now, srv.encode_uintvar(51) + srv.encode_uintvar(150) + srv.encode_uintvar(12) + srv.encode_uintvar(15) + srv.encode_uintvar(15)),
        ])
        srv.apply_save_command(srv.STATE, p1)
        c50 = srv.find_construction(srv.STATE, 50)
        c51 = srv.find_construction(srv.STATE, 51)
        assert c50["level"] == 0 and c50["state"] == 0 and c50["finishTime"] > now
        assert c51["level"] == 0
        # Complete both
        xp_before = srv.STATE["xp"]
        p2 = make_save_payload([
            (16, now + 100, srv.encode_uintvar(50)),
            (18, now + 100, srv.encode_uintvar(51)),
        ])
        srv.apply_save_command(srv.STATE, p2)
        assert c50["state"] == 2 and c51["state"] == 2
        assert "50" in srv.STATE["generals"], "Mercenary hero should auto-unlock when Marine Base completes!"
        assert srv.STATE["xp"] > xp_before
        print(f"[PASS] 2. BUILD/COMPLETE + worker/timer + Hero auto-unlock + XP (+{srv.STATE['xp']-xp_before}) OK")

        # 3. Test Research Lab (troop level persists even at amount=0!)
        p3 = make_save_payload([
            (20, now, srv.encode_uintvar(50) + srv.encode_uintvar(11)),  # research Marine (11)
        ])
        srv.apply_save_command(srv.STATE, p3)
        assert srv.STATE["troopsResearch"]["typeId"] == 11
        p4 = make_save_payload([(39, now + 99999, b"")])  # FINISH_RESEARCH
        srv.apply_save_command(srv.STATE, p4)
        assert srv.STATE["troops"]["11"]["level"] == 1
        assert srv.STATE["troopsResearch"]["typeId"] == 0

        # 4. Test Training Queue encode/decode + Boost + Shield + Quest
        srv.STATE["trainingQueues"].pop("10", None)
        p5 = make_save_payload([
            (9, now, srv.encode_uintvar(10) + srv.encode_bool(False) + srv.encode_uintvar(1) + srv.encode_uintvar(11) + srv.encode_uintvar(4)),
            (51, now, srv.encode_uintvar(102) + srv.encode_uintvar(2) + srv.encode_uintvar(2)),  # boost Bunker attack
            (3, now, srv.encode_uintvar(507) + srv.encode_bool(False)),  # 12h shield
            (29, now, srv.encode_uintvar(1) + srv.encode_bool(False)),  # start quest 1
            (30, now, srv.encode_uintvar(1) + srv.encode_bool(False)),  # finish quest 1
            (30, now, srv.encode_uintvar(17) + srv.encode_bool(True)),  # finish achievement 17
        ])
        srv.apply_save_command(srv.STATE, p5)
        assert len(srv.STATE["trainingQueues"]["10"]["items"]) == 1
        assert srv.STATE["buildingBoost"]["102"]["2"] == 1
        assert srv.STATE["shieldDate"] == now + 43200
        assert 17 in srv.STATE["achievementIds"]
        print("[PASS] 3-4. Research Lab, Training Queue, Boost, Shield, Quests & Achievements OK")

        # 5. Test Full Battle Cycle: Training (16) AND Campaign (5, clanId=999999) + PLACE_UNIT (1) -> SYNC (6) -> END (4) -> REPLAY (3)
        srv.STATE["troops"]["11"]["amount"] = 6
        srv.STATE["forceFightMap"] = 3
        srv.STATE["currentSinglePlayMission"] = 0
        # 5a. Training Mission 4/5 via cmd 16
        _, tbody = srv.handle_command(16, srv.encode_bool(False))
        rtb = AS3Reader(tbody)
        tbinfo = rtb.read_battle_info()
        rtb.assert_eof("getTutorialBattleInfo (Training)")
        assert "Training Mission 4" in tbinfo["name"]
        srv.CURRENT_BATTLE["star"] = 3
        srv.CURRENT_BATTLE["placements"] = [{"instanceId": 1, "tileX": 5, "tileY": 5, "id": 11, "tickCount": 10, "level": 0}]
        srv.handle_command(4, b"")
        assert srv.STATE["forceFightMap"] == 4, "Training win should advance forceFightMap 3->4"
        assert srv.STATE["currentSinglePlayMission"] == 0, "Training win must NOT advance campaign!"

        # 5b. Campaign Mission 1/25 via cmd 5 with clanId=999999 (while forceFightMap still < 5!)
        _, bbody = srv.handle_command(5, srv.encode_uintvar(0) + srv.encode_uintvar(0) + srv.encode_uintvar(999999))
        rb = AS3Reader(bbody)
        binfo = rb.read_battle_info()
        rb.assert_eof("getBattleInfo (Campaign clanId=999999)")
        bid = binfo["battleId"]
        assert len(binfo["city"]["constructions"]) >= 10

        # Place 2 Marines (id=11) + 1 Hero (id=50) via AuditChange action=1 (PLACE_UNIT)
        place_msg = (
            srv.encode_string(bid)
            + srv.encode_uintvar(0)  # buildingId=0 (own troops)
            + srv.encode_uintvar(3)  # 3 placements
            + srv.encode_uintvar(1001) + srv.encode_uintvar(5) + srv.encode_uintvar(5) + srv.encode_uintvar(11) + srv.encode_uintvar(10) + srv.encode_uintvar(1)
            + srv.encode_uintvar(1002) + srv.encode_uintvar(6) + srv.encode_uintvar(5) + srv.encode_uintvar(11) + srv.encode_uintvar(15) + srv.encode_uintvar(1)
            + srv.encode_uintvar(1003) + srv.encode_uintvar(7) + srv.encode_uintvar(5) + srv.encode_uintvar(50) + srv.encode_uintvar(20) + srv.encode_uintvar(0)
            + srv.encode_bool(False)
        )
        srv.apply_save_command(srv.STATE, make_save_payload([(1, now + 5, place_msg)]))
        assert srv.STATE["troops"]["11"]["amount"] == 4, f"Expected 4 Marines left, got {srv.STATE['troops']['11']['amount']}"

        # Sync battle with loot + hero damage
        sync_payload = (
            srv.encode_string(bid)
            + srv.encode_uintvar(120)  # tickCount
            + srv.encode_uintvar(120)  # towerTickCount
            + srv.encode_intvar(0)     # towerTickCount2
            + srv.encode_uintvar(100)  # oil
            + srv.encode_uintvar(800)  # food
            + srv.encode_uintvar(900)  # minerals
            + srv.encode_uintvar(3)    # star
            + srv.encode_uintvar(100)  # damagePercent
            + srv.encode_uintvar(0)    # buildingDmgs
            + srv.encode_uintvar(0)    # buildingDestroyed
            + srv.encode_uintvar(0)    # outpostIds
            + srv.encode_uid(7, "campaign_1")
            + srv.encode_bool(False)
            + srv.encode_uintvar(1) + srv.encode_uintvar(50) + srv.encode_uintvar(50)  # generalDmgs: hero 50 hp=50
        )
        _, sresp = srv.handle_command(6, sync_payload)
        assert sresp == b"\x00"
        assert srv.STATE["generals"]["50"]["hp"] == 50
        assert srv.STATE["generals"]["50"]["hpRecoverFinishTime"] > now

        # End battle -> advances campaign mission + awards diamonds + collectible drops + records BattleLog!
        dia_before = srv.STATE["diamonds"]
        inv_before = sum(int(v) for v in srv.STATE.get("inventoryItems", {}).values())
        _, eresp = srv.handle_command(4, b"")
        re_end = AS3Reader(eresp)
        drops = re_end.read_array(lambda: (re_end.read_uintvar(), re_end.read_uintvar()))
        re_end.assert_eof("endBattle collectible drops")
        assert len(drops) >= 1 and sum(cnt for _, cnt in drops) == 3, f"Expected 3-star collectible drops, got {drops}"
        inv_after = sum(int(v) for v in srv.STATE.get("inventoryItems", {}).values())
        assert inv_after == inv_before + 3, "Drops should be persisted in inventoryItems!"
        assert srv.STATE["currentSinglePlayMission"] == 1
        assert srv.STATE["diamonds"] == dia_before + 5
        assert srv.STATE["winCount3Star"] >= 1
        assert len(srv.STATE["battleLogs"]) >= 2

        # Verify getCurrentUser STILL decodes byte-exact with battleLogs + generals + queues + boosts + quests!
        body2 = srv.build_user_body(srv.STATE, now + 10)
        r2 = AS3Reader(body2)
        u2 = r2.read_get_current_user(expect_trailing=True)
        r2.assert_eof("getCurrentUser after full cycle")
        assert len(u2["battleLogs"]) >= 2
        assert len(u2["battleLogs"][0]["placements"]) == 3
        assert u2["battleLogs"][0]["placements"][0]["tickCount"] == 10
        assert u2["battleLogs"][0]["placements"][0]["id"] == 11
        assert len(u2["generals"]) == 1
        assert len(u2["trainingQueues"]) == 1
        assert u2["currentSinglePlayMission"] == 1

        # Verify getBattleLog (Replay cmd 3) decodes byte-exact
        _, rep_body = srv.handle_command(3, srv.encode_string(bid) + srv.encode_bool(False))
        rr = AS3Reader(rep_body)
        rep_city = rr.read_city()
        rr.read_array(lambda: (rr.read_uintvar(), rr.read_uintvar()))
        rr.read_array(lambda: (rr.read_uintvar(), rr.read_uintvar()))
        rr.read_array(rr.read_general)
        rr.assert_eof("getBattleLog replay")
        assert len(rep_city["constructions"]) >= 10
        print("[PASS] 5. Campaign Battle + PLACE_UNIT deduction + Hero dmg + BattleLog + Replay OK")

        # 6. Test Matchmaking (cmd 5) + all secondary RPCs byte-exact
        _, mm_body = srv.handle_command(5, srv.encode_uintvar(2) + srv.encode_uintvar(300) + srv.encode_uintvar(0))
        rmm = AS3Reader(mm_body)
        mm_info = rmm.read_battle_info()
        rmm.assert_eof("getBattleInfo matchmaking")
        assert len(mm_info["city"]["constructions"]) > 5

        # Top players (31): both Medal (True) and Tournament (False) -> 24 bots + player = 25!
        for is_medal in (True, False):
            _, tp_body = srv.handle_command(31, srv.encode_bool(is_medal))
            rtp = AS3Reader(tp_body)
            top_list = rtp.read_array(lambda: (rtp.read_uid(), rtp.read_uintvar(), rtp.read_uintvar(), rtp.read_uintvar(), rtp.read_string()))
            rtp.assert_eof(f"getTopPlayers(is_medal={is_medal})")
            assert len(top_list) == 25, f"Expected 25 entries, got {len(top_list)}"

        # 7. Test Visiting ALL 24 unique Bot bases via getUserInfo (cmd 27) & validate XML level bounds!
        from server import bots as bots_mod
        gd = state_mod.GAME_DATA
        base_counts = set()
        for bot in bots_mod.BOT_PROFILES:
            _, v_body = srv.handle_command(27, srv.encode_uintvar(7) + srv.encode_uid(7, bot["uid"]))
            rv = AS3Reader(v_body)
            v = rv.read_get_current_user(expect_trailing=False)
            rv.assert_eof(f"visit {bot['uid']}")
            assert v["nickName"] == bot["nickName"]
            base_counts.add(len(v["city"]["constructions"]))
            for tr in v["troops"]:
                max_lv = max(gd.actor_levels[tr["typeId"]].keys())
                assert 0 <= tr["level"] <= max_lv, f"{bot['uid']} troop {tr['typeId']} level {tr['level']} > max {max_lv}"
            for tp in v["city"]["traps"]:
                max_lv = max(gd.trap_levels[tp["typeId"]].keys())
                assert 0 <= tp["level"] <= max_lv, f"{bot['uid']} trap {tp['typeId']} level {tp['level']} > max {max_lv}"
            for gn in v["generals"]:
                max_lv = max(gd.actor_levels[gn["typeId"]].keys())
                assert 0 <= gn["level"] <= max_lv, f"{bot['uid']} hero {gn['typeId']} level {gn['level']} > max {max_lv}"
        assert len(base_counts) >= 15, f"Expected diverse bot bases, got {len(base_counts)} distinct sizes"
        print(f"[PASS] 7. All 24 Bot Visits decoded & level-validated ({len(base_counts)} distinct base layouts)")

        # 8. Test Full Clan Lifecycle + valid shield logo format (bg*10000 + symbol)
        _, ls_body = srv.handle_command(135, srv.encode_uintvar(50))
        rls = AS3Reader(ls_body)
        assert rls.read_bool() is True
        summaries = rls.read_array(rls.read_clan_summary)
        rls.assert_eof("listClansSummary")
        assert len(summaries) >= 5
        for s in summaries:
            bg, sym = s["logo"] // 10000, s["logo"] % 10000
            assert 1 <= bg <= 12 and (100 <= sym <= 131 or 1000 <= sym <= 1009), f"Invalid clan logo {s['logo']}"

        # Create custom clan (cmd 154)
        create_payload = (
            srv.encode_string("Test Squad")
            + srv.encode_string("Clan de prueba local")
            + srv.encode_uintvar(2)
            + b"\x01"  # OPEN
            + srv.encode_uintvar(1) + b"\x01" + srv.encode_uintvar(0)
        )
        _, cc_body = srv.handle_command(154, create_payload)
        rcc = AS3Reader(cc_body)
        assert rcc.read_bool() is True
        my_clan = rcc.read_clan()
        rcc.assert_eof("createClan")
        assert my_clan["name"] == "Test Squad" and len(my_clan["members"]) == 1

        # Verify getCurrentUser WITH clan decodes byte-exact!
        cu_clan_body = srv.build_user_body(srv.STATE, now + 20)
        rcu = AS3Reader(cu_clan_body)
        u_clan = rcu.read_get_current_user(expect_trailing=True)
        rcu.assert_eof("getCurrentUser with clan")
        assert u_clan["clan"]["name"] == "Test Squad"

        # Invite bot_cmdr_21 into custom clan (139) -> promote (150) -> demote (151) -> gift (32) -> kick (155)
        _, inv_b = srv.handle_command(139, srv.encode_uintvar(my_clan["id"]) + srv.encode_uid(7, "bot_cmdr_21"))
        assert inv_b == b"\x00"
        _, pr_b = srv.handle_command(150, srv.encode_uintvar(my_clan["id"]) + srv.encode_uid(7, "bot_cmdr_21"))
        rpr = AS3Reader(pr_b)
        assert rpr.read_byte() == 0
        pr_clan = rpr.read_clan()
        rpr.assert_eof("promoteClanMember")
        assert any(m["uid"] == (7, "bot_cmdr_21") and m["role"] == 1 for m in pr_clan["members"])

        _, dm_b = srv.handle_command(151, srv.encode_uintvar(my_clan["id"]) + srv.encode_uid(7, "bot_cmdr_21"))
        rdm = AS3Reader(dm_b)
        assert rdm.read_byte() == 0
        dm_clan = rdm.read_clan()
        rdm.assert_eof("demoteClanMember")
        assert any(m["uid"] == (7, "bot_cmdr_21") and m["role"] == 0 for m in dm_clan["members"])

        _, gf_b = srv.handle_command(32, srv.encode_uid(7, "bot_cmdr_21"))
        assert gf_b == b"" and any(g["uid"] == "bot_cmdr_21" for g in srv.STATE["clanMemberGiftSentList"])

        _, kk_b = srv.handle_command(155, srv.encode_uid(7, "bot_cmdr_21"))
        rkk = AS3Reader(kk_b)
        assert rkk.read_byte() == 0
        kk_clan = rkk.read_clan()
        rkk.assert_eof("kickFromClan")
        assert all(m["uid"] != (7, "bot_cmdr_21") for m in kk_clan["members"])

        # Chat (cmd 146) + Leave (cmd 156) -> closes empty custom clan with code 20
        _, ch_body = srv.handle_command(146, srv.encode_uintvar(my_clan["id"]) + srv.encode_uintvar(0) + srv.encode_string("Hello team!"))
        rch = AS3Reader(ch_body)
        msgs = rch.read_array(rch.read_clan_message)
        rch.assert_eof("addClanMessage")
        assert any(m.get("text") == "Hello team!" for m in msgs)

        _, lv_body = srv.handle_command(156, b"")
        assert lv_body == b"\x14" and srv.STATE["clanId"] == 0

        # Join Bot Clan 101 (Iron Vanguard, req=0) + Search + Request Troops
        _, jc_body = srv.handle_command(157, srv.encode_uintvar(101))
        rjc = AS3Reader(jc_body)
        assert rjc.read_byte() == 0
        joined = rjc.read_clan()
        rjc.assert_eof("joinClan 101")
        assert joined["name"] == "Iron Vanguard" and len(joined["members"]) == 5

        _, sc_body = srv.handle_command(136, srv.encode_string("titan") + srv.encode_uintvar(10))
        rsc = AS3Reader(sc_body)
        assert rsc.read_bool() is True
        found = rsc.read_array(rsc.read_clan_summary)
        rsc.assert_eof("searchClanSummary")
        assert len(found) == 1 and found[0]["name"] == "Titan Guard"

        # Send troop request note ("tanques") -> requestTroops donates Tank (actorId=16, housingSpace=5) + queues ReceiveTroopNotification!
        from server import clans as clans_mod
        outpost = next(c for c in srv.STATE["constructions"] if int(c.get("unitType", 0)) == 6)
        outpost_id = int(outpost["id"])
        outpost["donatedTroops"] = [{"actorId": 11, "count": 5}]  # 5/15 used
        clans_mod.handle_set_request_note(srv.STATE, "tanques")
        _, rq_body = srv.handle_command(145, srv.encode_uintvar(outpost_id) + srv.encode_uintvar(0))
        rrq = AS3Reader(rq_body)
        assert rrq.read_uintvar() == 0
        rq_msgs = rrq.read_array(rrq.read_clan_message)
        rrq.assert_eof("requestTroops")
        req_entry = [m for m in rq_msgs if m["type"] == 8][-1]
        assert req_entry["requested"] == [(16, 1)], f"Expected Tank (16, 1) donation, got {req_entry['requested']}"
        outpost_cap = state_mod.GAME_DATA.get_building_army_capacity(int(outpost["typeId"]), int(outpost["level"]))
        # ClanMessageRequest: capacity(freeSpace) + currentCount(usedSpace) == outpost_cap!
        assert req_entry["currentCount"] == 10 and req_entry["capacity"] == outpost_cap - 10, (
            f"Expected 10/{outpost_cap} (free={outpost_cap - 10}), got {req_entry}"
        )

        # Verify cmd 143 (getNotifications) delivers ReceiveTroopNotification byte-exact!
        _, n_body = srv.handle_command(143, b"")
        rn = AS3Reader(n_body)
        notifs = rn.read_array(lambda: (
            rn.read_uintvar(),  # type == 1
            rn.read_uintvar(),  # requestId
            rn.read_uintvar(),  # outpostId
            rn.read_date(),     # donationTime
            rn.read_uid(),      # donor
            rn.read_array(lambda: (rn.read_uintvar(), rn.read_uintvar())),  # troops
        ))
        rn.assert_eof("getNotifications ReceiveTroopNotification")
        assert len(notifs) == 1 and notifs[0][0] == 1 and notifs[0][2] == outpost_id and notifs[0][5] == [(16, 1)]

        # Verify removing 1 troop from Outpost works cleanly!
        rem = clans_mod.handle_remove_outpost_troop(srv.STATE, outpost_id, 16)
        assert rem["ok"] is True and all(d["actorId"] != 16 for d in outpost["donatedTroops"])

        # Verify deploying Outpost troops in battle (PLACE_UNIT with donate_bid > 0) deducts from donatedTroops!
        dep_msg = (
            srv.encode_string("battle_dep_test")
            + srv.encode_uintvar(outpost_id)
            + srv.encode_uintvar(2)
            + srv.encode_uintvar(2001) + srv.encode_uintvar(5) + srv.encode_uintvar(5) + srv.encode_uintvar(11) + srv.encode_uintvar(10) + srv.encode_uintvar(0)
            + srv.encode_uintvar(2002) + srv.encode_uintvar(6) + srv.encode_uintvar(5) + srv.encode_uintvar(11) + srv.encode_uintvar(12) + srv.encode_uintvar(0)
            + srv.encode_bool(False)
        )
        srv.apply_save_command(srv.STATE, make_save_payload([(1, now + 30, dep_msg)]))
        assert outpost["donatedTroops"] == [{"actorId": 11, "count": 3}], f"Expected 3 Marines left, got {outpost['donatedTroops']}"

        # Verify a second troop request replaces the previous type=8 request for the same outpost (no duplicates!)
        clans_mod.handle_set_request_note(srv.STATE, "tanques")
        srv.handle_command(145, srv.encode_uintvar(outpost_id) + srv.encode_uintvar(0))
        srv.handle_command(143, b"")  # pop queued ReceiveTroopNotification
        req_msgs_in_clan = [
            m for m in srv.STATE["clanMessages"]["101"]
            if int(m.get("type", 0)) == 8 and int(m.get("outpostId", 0)) == outpost_id
        ]
        assert len(req_msgs_in_clan) == 1, f"Old troop request should be replaced, got {len(req_msgs_in_clan)}"
        print("[PASS] 8. Full Clan Lifecycle (invite/ranks/gifts, real Outpost space, battle deduct, request replace) OK")

        # 9. Test Daily Login Bonus (2nd login same day vs next day), Mailbox (READ/REWARD/DELETE), Periodic Obstacles
        # 9a. Second login on same day -> no auto-popup (dailyBonusType == 0), keeps dailyBonusNumber > 0 for manual view
        body_same_day = srv.build_user_body(srv.STATE, now + 60)
        rsd = AS3Reader(body_same_day)
        u_sd = rsd.read_get_current_user(expect_trailing=True)
        rsd.assert_eof("getCurrentUser same day")
        assert u_sd["isFirstLogInToday"] is False and u_sd["dailyBonusType"] == 0 and u_sd["dailyBonusNumber"] >= 1

        # 9b. Next day (+86400s) -> triggers Day 2 bonus + new periodic obstacles
        srv.STATE["constructions"] = [c for c in srv.STATE["constructions"] if int(c.get("unitType", 0)) != 7]
        body_next_day = srv.build_user_body(srv.STATE, now + 90000)
        rnd = AS3Reader(body_next_day)
        u_nd = rnd.read_get_current_user(expect_trailing=True)
        rnd.assert_eof("getCurrentUser next day")
        assert u_nd["isFirstLogInToday"] is True and u_nd["dailyBonusType"] > 0 and u_nd["dailyBonusNumber"] > 0
        assert u_nd["day"] == 1, f"Expected day=1 on 2nd login day, got {u_nd['day']}"
        assert len(u_nd["obstacles"]) == 3, f"Expected 3 newly spawned obstacles, got {len(u_nd['obstacles'])}"

        # 9c. Client places spawned obstacle via BUILD (action=5, unitType=7) -> state=2, diamond preserved, no worker
        obs_id, obs_type, obs_dia = u_nd["obstacles"][0]
        free_workers_before = sum(1 for w in srv.STATE["workers"] if int(w.get("buildingId", 0)) == 0)
        p_obs = make_save_payload([
            (5, now + 90001, srv.encode_uintvar(obs_id) + srv.encode_uintvar(obs_type) + srv.encode_uintvar(7) + srv.encode_uintvar(3) + srv.encode_uintvar(4)),
        ])
        srv.apply_save_command(srv.STATE, p_obs)
        placed_obs = srv.find_construction(srv.STATE, obs_id)
        assert placed_obs is not None and placed_obs["state"] == 2 and placed_obs["finishTime"] == 0
        assert placed_obs["diamond"] == obs_dia
        free_workers_after = sum(1 for w in srv.STATE["workers"] if int(w.get("buildingId", 0)) == 0)
        assert free_workers_after == free_workers_before, "Obstacle placement must NOT occupy a worker!"

        # 9d. Mailbox: READ_MAIL (36), REWARD_MAIL (37), DELETE_MAIL (53)
        assert len(u_nd["mails"]) >= 2, f"Expected welcome reward + developer letter mails, got {len(u_nd['mails'])}"
        reward_mail = next(m for m in u_nd["mails"] if m["mailType"] == 2)
        dev_letter = next(m for m in u_nd["mails"] if m["mailType"] == 0)
        assert "10 Years" in dev_letter["message"] and "Developer Announcement" in dev_letter["message"]
        welcome_id = reward_mail["id"]
        dev_letter_id = dev_letter["id"]
        srv.apply_save_command(srv.STATE, make_save_payload([(36, now + 90005, srv.encode_uintvar(welcome_id))]))
        wmail = next(m for m in srv.STATE["mails"] if m["id"] == welcome_id)
        assert wmail["mailStatus"] == 2 and wmail["readDate"] == now + 90005
        srv.apply_save_command(srv.STATE, make_save_payload([
            (37, now + 90006, srv.encode_uintvar(welcome_id)),
            (53, now + 90007, srv.encode_uintvar(dev_letter_id)),
        ]))
        assert all(m["id"] not in (welcome_id, dev_letter_id) for m in srv.STATE["mails"])
        print("[PASS] 9. Daily Login Bonus + Post-Battle Collectible Drops + Periodic Obstacles + Developer Mailbox OK")

        # 10. Test Global Chat (clanId=999900), Private Whispers (/w & /pm), UTF-8 accents, and updates.json
        sample_es = "¡Bienvenido! — 10 años, ¿cómo estás? Camión, pingüino."
        enc_es = srv.encode_string(sample_es)
        dec_es, end_off = srv.decode_string(enc_es, 0)
        assert dec_es == sample_es and end_off == len(enc_es), "UTF-8 char-length codec mismatch!"
        assert srv.decode_uintvar(enc_es, 0)[0] == len(sample_es), "Length prefix must be char count, not byte count!"

        _, g_body = srv.handle_command(147, srv.encode_uintvar(999900) + srv.encode_uintvar(0))
        rg = AS3Reader(g_body)
        g_msgs = rg.read_array(rg.read_clan_message)
        rg.assert_eof("getClanMessages global (999900)")
        assert len(g_msgs) >= 4

        last_gid = g_msgs[-1]["id"]
        _, ga_body = srv.handle_command(146, srv.encode_uintvar(999900) + srv.encode_uintvar(last_gid) + srv.encode_string("Hello everyone in Global!"))
        rga = AS3Reader(ga_body)
        ga_msgs = rga.read_array(rga.read_clan_message)
        rga.assert_eof("addClanMessage global")
        assert len(ga_msgs) >= 2 and any("Hello everyone in Global!" in m.get("text", "") for m in ga_msgs)

        last_gid = ga_msgs[-1]["id"]
        _, pm_body = srv.handle_command(146, srv.encode_uintvar(999900) + srv.encode_uintvar(last_gid) + srv.encode_string("/w Ironclad Ready for the tournament?"))
        rpm = AS3Reader(pm_body)
        pm_msgs = rpm.read_array(rpm.read_clan_message)
        rpm.assert_eof("addClanMessage private whisper")
        assert any("[Whisper -> Gen. Ironclad]" in m.get("text", "") for m in pm_msgs)
        assert any("[Whisper from Gen. Ironclad]" in m.get("text", "") for m in pm_msgs)
        assert "Gen. Ironclad" in srv.STATE["privateMessages"]

        print("[PASS] 10. Global Chat (999900) + Private Whispers (/w) OK")

        # 11. Test Defense Log seed + Real Revenge Battle (cmd 8) byte-exact
        def_logs = [l for l in srv.STATE["battleLogs"] if l.get("opponentUid") == state_mod.PLAYER_UID]
        assert len(def_logs) >= 1, "Expected seeded defense log for revenge!"
        dlog = def_logs[0]
        _, rev_body = srv.handle_command(8, srv.encode_uid(7, dlog["attackerUid"]) + srv.encode_string(dlog["battleId"]))
        rrev = AS3Reader(rev_body)
        assert rrev.read_bool() is True
        # readNormalBattleInfo (without ownTroops/donateTroops)
        assert rrev.read_uid() == (7, dlog["attackerUid"])
        _rbid = rrev.read_string()
        for _ in range(5):
            rrev.read_uintvar()
        rrev.read_string(); rrev.read_string(); rrev.read_uintvar(); rrev.read_uintvar()
        rrev.read_string(); rrev.read_string(); rrev.read_uintvar(); rrev.read_uintvar()
        rrev.read_bool(); rrev.read_bool()
        rcity = rrev.read_city()
        rrev.read_array(lambda: (rrev.read_uintvar(), rrev.read_uintvar()))
        rrev.read_array(lambda: (rrev.read_uintvar(), rrev.read_uintvar()))
        rrev.read_array(rrev.read_general)
        rrev.assert_eof("revengeBattle (cmd 8)")
        assert len(rcity["constructions"]) > 10
        # Second revenge attempt on same log must return canRevenge=False
        _, rev_dup = srv.handle_command(8, srv.encode_uid(7, dlog["attackerUid"]) + srv.encode_string(dlog["battleId"]))
        assert rev_dup == b"\x00\x01"
        print("[PASS] 11. Defense Log + Real Revenge Battle (cmd 8) + Clan Invite/Promote/Demote/Kick/Gift OK")

        # Notifications (143), Friends (9), etc.
        for cmd_id, expected_len in [
            (9, 2), (26, 2), (28, 1), (29, 2), (33, 3), (36, 1),
            (137, 1), (139, 1), (141, 1), (142, 1), (143, 1),
        ]:
            _, cbody = srv.handle_command(cmd_id, b"")
            assert len(cbody) == expected_len, f"cmd {cmd_id}: expected {expected_len} bytes, got {len(cbody)}"
        print("[PASS] 6. Matchmaking (99-map pool) + Top Players/Tournament (25 entries) + secondary RPCs OK")

        # 12. Test Endgame Safety: Boost deductible + clamp <=5, max-level clamp, and 99 official_maps in-range
        gd = state_mod.GAME_DATA
        for lvl_num, omap in gd.official_maps.items():
            for c in omap["constructions"]:
                assert c["level"] <= gd.get_max_building_level(c["typeId"]), f"Map {lvl_num} bld {c['typeId']} out-of-range"
            for tr in omap["traps"]:
                assert tr["level"] <= gd.get_max_research_level(tr["typeId"]), f"Map {lvl_num} trap {tr['typeId']} out-of-range"

        srv.STATE["inventoryItems"] = {str(cid): 50 for cid, _ in gd.collectibles}
        srv.STATE["buildingBoost"] = {"102": {"1": 4}}
        cost_lv5 = gd.get_boost_cost(102, 1, 5)
        assert len(cost_lv5) > 0
        p_boost = make_save_payload([
            (51, now, srv.encode_uintvar(102) + srv.encode_uintvar(2) + srv.encode_uintvar(1)),
            (51, now + 1, srv.encode_uintvar(102) + srv.encode_uintvar(2) + srv.encode_uintvar(1)),  # intento superar Lv5
        ])
        srv.apply_save_command(srv.STATE, p_boost)
        assert srv.STATE["buildingBoost"]["102"]["1"] == 5, "Boost level must clamp at 5!"
        first_cid, first_cnt = cost_lv5[0]
        assert srv.STATE["inventoryItems"][str(first_cid)] == 50 - first_cnt, "Boost must deduct collectibles once!"

        # 12b. Test Tutorial fresco (tutorial=0 -> 1 worker, level_start.xml, SAVE_TUTORIAL 0->20, skipTutorial cmd 30)
        fresh = state_mod.make_default_state(skip_tutorial=False)
        assert fresh["tutorial"] == 0 and len(fresh["workers"]) == 1
        assert fresh["diamonds"] == 500 and fresh["mineral"] == 5000 and fresh["food"] == 5000
        state_mod.STATE = fresh
        srv.STATE = fresh
        fbody = srv.build_user_body(fresh, now)
        rf = AS3Reader(fbody)
        fuser = rf.read_get_current_user(expect_trailing=True)
        rf.assert_eof("fresh tutorial=0 getCurrentUser")
        assert fuser["isFirstLogInToday"] is False, "Daily bonus must NOT interrupt tutorial=0!"
        # Progreso paso 1 -> paso 20
        srv.apply_save_command(fresh, make_save_payload([
            (35, now, srv.encode_string("Novato")),
            (34, now + 1, srv.encode_uintvar(1)),
            (24, now + 2, b""),  # Tutorial09BuyWorker
            (34, now + 3, srv.encode_uintvar(20)),
        ]))
        assert fresh["nickName"] == "Novato" and fresh["tutorial"] == 20 and len(fresh["workers"]) == 2
        # Upon reaching tutorial=20, the next login activates the daily bonus
        fbody2 = srv.build_user_body(fresh, now + 10)
        rf2 = AS3Reader(fbody2)
        fuser2 = rf2.read_get_current_user(expect_trailing=True)
        rf2.assert_eof("post-tutorial=20 getCurrentUser")
        assert fuser2["isFirstLogInToday"] is True
        print("[PASS] 12. Endgame Safety + Fresh Tutorial (0->20, level_start.xml, BuyWorker, DailyBonus unlock) OK")

        print("\nALL PROTOCOL & GAME-STATE TESTS PASSED!")
    finally:
        state_mod.save_state = orig_save
        state_mod.STATE = orig_state
        srv.STATE = orig_state


if __name__ == "__main__":
    run_tests()
