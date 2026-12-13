"""RPC command dispatcher and local HTTP server for Battlefront Heroes."""

from __future__ import annotations

import json
import os
import shutil
import time
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

from server import audit as audit_mod
from server import battles as battles_mod
from server import bots as bots_mod
from server import clans as clans_mod
from server import state as state_mod
from server.codec import (
    build_response,
    decode_string,
    decode_uid,
    decode_uintvar,
    encode_bool,
    encode_uintvar,
    parse_batch_payload,
    parse_request,
)
from server.serializers import build_top_players_body, build_user_body

CRASH_DIR = os.path.join(state_mod.PROJECT_DIR, "crash_reports")
MAX_CRASH_REPORTS = 50
LAST_RPC_HISTORY: list[dict[str, Any]] = []
SESSION_CRASH_COUNT: int = 0
AUTOPILOT_STATUS: dict[str, Any] = {"done": False, "tested": 0, "errors": 0, "summary": ""}


def _push_rpc_history(msg_type: int, payload_len: int) -> None:
    LAST_RPC_HISTORY.append({
        "cmd": int(msg_type),
        "len": int(payload_len),
        "ts": int(time.time()),
    })
    if len(LAST_RPC_HISTORY) > 15:
        del LAST_RPC_HISTORY[:-15]


def record_crash_report(
    source: str,
    error_type: str,
    message: str,
    stack: str = "",
    extra: dict[str, Any] | None = None,
) -> str | None:
    """Save a structured crash report into crash_reports/ with a save.json snapshot."""
    global SESSION_CRASH_COUNT
    SESSION_CRASH_COUNT += 1
    try:
        os.makedirs(CRASH_DIR, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime())
        fname = f"crash_{stamp}_{SESSION_CRASH_COUNT:03d}_{source}.json"
        fpath = os.path.join(CRASH_DIR, fname)

        save_snap = ""
        if os.path.exists(state_mod.SAVE_PATH):
            snap_dir = os.path.join(CRASH_DIR, "saves")
            os.makedirs(snap_dir, exist_ok=True)
            save_snap = os.path.join(snap_dir, f"save_{stamp}_{SESSION_CRASH_COUNT:03d}.json")
            try:
                shutil.copy2(state_mod.SAVE_PATH, save_snap)
            except OSError:
                save_snap = ""

        report = {
            "timestamp": stamp,
            "unixTime": int(time.time()),
            "source": source,
            "errorType": error_type,
            "message": message,
            "stack": stack,
            "lastRpcHistory": list(LAST_RPC_HISTORY),
            "saveSnapshot": save_snap,
            "extra": extra or {},
        }
        with open(fpath, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        # Rotate reports to avoid filling disk
        existing = sorted(
            fn for fn in os.listdir(CRASH_DIR) if fn.startswith("crash_") and fn.endswith(".json")
        )
        while len(existing) > MAX_CRASH_REPORTS:
            old = existing.pop(0)
            try:
                os.remove(os.path.join(CRASH_DIR, old))
            except OSError:
                pass
        print(f"  [CRASH REPORT] Guardado en {fpath} ({source}: {error_type} — {message[:120]})")
        return fpath
    except Exception as exc:
        print(f"  [CRASH REPORT WARN] No se pudo escribir reporte: {exc}")
        return None


def handle_command(msg_type: int, payload: bytes) -> tuple[int, bytes]:
    st = state_mod.STATE
    _push_rpc_history(msg_type, len(payload))

    if msg_type == 254:  # getServerTime
        return 254, encode_uintvar(int(time.time()))
    if msg_type == 1:  # getCurrentUser
        return 1, build_user_body(st)
    if msg_type == 2:  # saveUser
        try:
            audit_mod.apply_save_command(st, payload)
        except Exception as exc:
            print(f"  [SAVE WARN] Error decodificando comando 2: {exc} | hex={payload.hex(' ')}")
            record_crash_report(
                "server_rpc",
                type(exc).__name__,
                f"saveUser cmd 2 decode error: {exc}",
                stack=traceback.format_exc(),
                extra={"payloadHex": payload.hex(" ")},
            )
        body = (
            encode_uintvar(0)  # success = 0 (OK)
            + encode_uintvar(0)  # errorCode = 0
            + encode_uintvar(int(st.get("food", 1000)))
            + encode_uintvar(int(st.get("mineral", 1000)))
            + encode_uintvar(int(st.get("oil", 500)))
            + encode_uintvar(0)  # mails = []
            + encode_uintvar(0)  # maintananceDate = 0
        )
        return 2, body
    if msg_type == 3:  # getBattleLog (Replay)
        return 3, battles_mod.handle_get_battle_log(st, payload)
    if msg_type == 4:  # endBattle
        return 4, battles_mod.handle_battle_end(st)
    if msg_type in (5, 16, 64):  # getBattleInfo / getTutorialBattleInfo / debugBattlePlayer
        return msg_type, battles_mod.build_battle_info_body(st, msg_type, payload)
    if msg_type == 6:  # battle (sync during/end of battle)
        battles_mod.handle_battle_sync(st, payload)
        return 6, encode_uintvar(0)
    if msg_type == 7:  # startBattle
        print("  [BATTLE START]")
        return 7, b""

    # --- Valid binary responses for secondary commands ---
    if msg_type == 8:  # revengeBattle
        return 8, battles_mod.handle_revenge_battle(st, payload)
    if msg_type == 9:  # getAllFriends
        return 9, encode_uintvar(0) + encode_uintvar(0)
    if msg_type == 26:  # sendMail (private mail between friends: message + friend Uid)
        try:
            msg_text, off = decode_string(payload, 0)
            (f_net, f_uid), _ = decode_uid(payload, off)
            st.setdefault("sentMails", []).append({
                "toNetId": f_net,
                "toUid": f_uid,
                "message": msg_text,
                "time": int(time.time()),
            })
            state_mod.save_state(st)
            print(f"  [SEND MAIL] -> {f_uid}: {msg_text}")
        except Exception:
            pass
        return 26, encode_bool(True) + encode_bool(False)
    if msg_type == 27:  # getUserInfo (visit another player/bot base)
        try:
            _ctx, off = decode_uintvar(payload, 0)
            (_net_id, friend_uid), _ = decode_uid(payload, off)
            bot_state = bots_mod.build_bot_visit_state(friend_uid)
            if bot_state is not None:
                print(f"  [VISIT] Visiting unique base of '{bot_state['nickName']}' (buildings={len(bot_state['constructions'])})")
                return 27, build_user_body(bot_state, include_trailing=False, is_visit=True)
        except Exception as exc:
            print(f"  [VISIT WARN] {exc}")
        return 27, build_user_body(st, include_trailing=False, is_visit=True)
    if msg_type == 28:  # getPvpInfo
        return 28, encode_bool(False)
    if msg_type == 29:  # claimDefendBox
        return 29, encode_uintvar(0) + encode_uintvar(0)
    if msg_type == 30:  # skipTutorial
        st["tutorial"] = max(int(st.get("tutorial", 0)), 20)
        if not str(st.get("nickName", "")).strip():
            st["nickName"] = "Commander"
        if len(st.get("workers", [])) < 2:
            st["workers"] = [{"id": 1, "buildingId": 0}, {"id": 2, "buildingId": 0}]
        state_mod.save_state(st)
        return 30, build_user_body(st, include_trailing=False)
    if msg_type == 31:  # getTopPlayers
        return 31, build_top_players_body(st, payload)
    if msg_type == 32:  # sendClanMemberGift
        return 32, clans_mod.handle_send_clan_gift(st, payload)
    if msg_type == 34:  # overwritePlayerProfile
        return 34, b""
    if msg_type == 33:  # getPlayerLevel
        return 33, encode_uintvar(1) + encode_bool(False) + encode_bool(False)
    if msg_type == 35:  # getDiamondInfo
        return 35, encode_uintvar(0) + encode_uintvar(int(st.get("diamonds", 0)))
    if msg_type == 36:  # openCrossPromotion
        return 36, encode_uintvar(0)
    if msg_type in (133, 140):  # confirmPayment(s)
        return msg_type, b"\x00" + encode_uintvar(int(st.get("diamonds", 0)))
    # --- Full Clan System (134..159) ---
    if msg_type == 134:  # listClansLeaderBoardSummary
        return 134, clans_mod.handle_list_clans(st, payload, summary=True, leaderboard=True)
    if msg_type == 135:  # listClansSummary
        return 135, clans_mod.handle_list_clans(st, payload, summary=True, leaderboard=False)
    if msg_type == 136:  # searchClanSummary
        return 136, clans_mod.handle_search_clan(st, payload, summary=True)
    if msg_type == 137:  # refuseJoin
        return 137, b"\x10"
    if msg_type == 138:  # resetOutpostTimer
        return 138, clans_mod.handle_reset_outpost_timer(st, payload)
    if msg_type == 139:  # sendInviteMail
        return 139, clans_mod.handle_send_invite_mail(st, payload)
    if msg_type == 141:  # acceptJoin
        return 141, b"\x04"
    if msg_type == 142:  # requestJoin
        return 142, b"\x00"
    if msg_type == 143:  # getNotifications (incluye ReceiveTroopNotification en vivo)
        return 143, clans_mod.handle_get_notifications(st)
    if msg_type == 144:  # donateTroops
        cid = int(st.get("clanId", 0))
        return 144, encode_uintvar(0) + (
            clans_mod.encode_clan_messages(clans_mod._get_clan_messages_list(st, cid)) if cid > 0 else encode_uintvar(0)
        )
    if msg_type == 145:  # requestTroops
        return 145, clans_mod.handle_request_troops(st, payload)
    if msg_type == 146:  # addClanMessage
        return 146, clans_mod.handle_add_message(st, payload)
    if msg_type == 147:  # getClanMessages
        return 147, clans_mod.handle_get_messages(st, payload)
    if msg_type == 148:  # listClans
        return 148, clans_mod.handle_list_clans(st, payload, summary=False, leaderboard=False)
    if msg_type == 149:  # searchClan
        return 149, clans_mod.handle_search_clan(st, payload, summary=False)
    if msg_type == 150:  # promoteClanMember
        return 150, clans_mod.handle_promote_member(st, payload)
    if msg_type == 151:  # demoteClanMember
        return 151, clans_mod.handle_demote_member(st, payload)
    if msg_type == 152:  # changeClanOwner
        return 152, clans_mod.handle_delegate_owner(st, payload)
    if msg_type == 153:  # updateClan (ChangeClanInfo)
        return 153, clans_mod.handle_update_clan(st, payload)
    if msg_type == 154:  # createClan
        return 154, clans_mod.handle_create_clan(st, payload)
    if msg_type == 155:  # kickFromClan
        return 155, clans_mod.handle_kick_member(st, payload)
    if msg_type == 156:  # leaveClan
        return 156, clans_mod.handle_leave_clan(st)
    if msg_type == 157:  # joinClan
        return 157, clans_mod.handle_join_clan(st, payload)
    if msg_type == 158:  # getClan
        return 158, clans_mod.handle_get_clan(st, payload)
    if msg_type == 159:  # listClansLeaderBoard
        return 159, clans_mod.handle_list_clans(st, payload, summary=False, leaderboard=True)

    print(f"  [RPC UNHANDLED] msg_type={msg_type} len={len(payload)}")
    record_crash_report(
        "server_unhandled_rpc",
        "UnhandledRpcCommand",
        f"RPC msg_type={msg_type} no manejado (len={len(payload)})",
        extra={"msgType": msg_type, "payloadHex": payload.hex(" ")},
    )
    return msg_type, b""


def build_batch_response(batch: dict[str, Any]) -> bytes:
    out = bytearray()
    out += encode_uintvar(batch["count"])
    for item in batch["items"]:
        sub_type = item["sub_msg_type"]
        resp_type, sub_body = handle_command(sub_type, item["sub_payload_bytes"])
        out += encode_uintvar(resp_type)
        out += encode_uintvar(len(sub_body))
        out += sub_body
    return bytes(out)


def run_mock_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    class RpcMockHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed_url = urlparse(self.path)
            path_clean = parsed_url.path.rstrip("/")
            qs = parse_qs(parsed_url.query)

            if path_clean == "/api/refill":
                cur = state_mod.STATE
                cur["diamonds"] = 9999999
                cur["mineral"] = 50000000
                cur["food"] = 50000000
                cur["oil"] = 5000000
                inv = cur.setdefault("inventoryItems", {})
                for cid, _rate in state_mod.GAME_DATA.collectibles:
                    inv[str(cid)] = 999
                state_mod.save_state(cur)
                body = json.dumps({
                    "ok": True,
                    "diamonds": cur["diamonds"],
                    "mineral": cur["mineral"],
                    "food": cur["food"],
                    "oil": cur["oil"],
                    "collectibles": len(state_mod.GAME_DATA.collectibles),
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/outpost/remove":
                oid = int(qs.get("outpost", ["0"])[0])
                aid = int(qs.get("actor", ["0"])[0])
                res = clans_mod.handle_remove_outpost_troop(state_mod.STATE, oid, aid)
                body = json.dumps(res).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/outpost/note":
                txt = qs.get("text", [""])[0]
                res = clans_mod.handle_set_request_note(state_mod.STATE, txt)
                body = json.dumps(res).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/qa/autopilot":
                flag = b"on" if os.environ.get("QA_AUTOPILOT", "0") == "1" else b"off"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(flag)))
                self.end_headers()
                self.wfile.write(flag)
                return
            if path_clean == "/api/qa/autopilot-done":
                tested = int(qs.get("tested", ["0"])[0] or 0)
                errors = int(qs.get("errors", ["0"])[0] or 0)
                summary = qs.get("summary", [""])[0]
                AUTOPILOT_STATUS.update({
                    "done": True,
                    "tested": tested,
                    "errors": errors,
                    "summary": summary,
                })
                print(f"  [QA AUTOPILOT DONE] tested={tested} errors={errors} summary={summary[:160]}")
                body = json.dumps({"ok": True, **AUTOPILOT_STATUS}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/qa/autopilot-status":
                body = json.dumps(AUTOPILOT_STATUS, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/client-errors":
                reports = []
                if os.path.isdir(CRASH_DIR):
                    for fn in sorted(os.listdir(CRASH_DIR))[-20:]:
                        if fn.startswith("crash_") and fn.endswith(".json"):
                            reports.append(fn)
                body = json.dumps({
                    "sessionCrashCount": SESSION_CRASH_COUNT,
                    "recentFiles": reports,
                    "crashDir": CRASH_DIR,
                }, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/health":
                body = b'{"status": "ok", "version": "1.3.0"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/stats":
                cur = state_mod.STATE
                stats = {
                    "nickName": cur.get("nickName", "Tester"),
                    "xp": int(cur.get("xp", 0)),
                    "medals": int(cur.get("medals", 0)),
                    "diamonds": int(cur.get("diamonds", 0)),
                    "buildings": len(cur.get("constructions", [])),
                    "clanId": int(cur.get("clanId", 0)),
                    "trainingProgress": f"{cur.get('forceFightMap', 0)}/5",
                    "campaignProgress": f"{cur.get('currentSinglePlayMission', 0)}/{len(state_mod.GAME_DATA.campaign_missions)}",
                }
                body = json.dumps(stats, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path_clean == "/api/updates":
                updates_path = f"{state_mod.PROJECT_DIR}/updates.json"
                try:
                    with open(updates_path, "rb") as uf:
                        body = uf.read()
                except OSError:
                    body = b'{"error": "updates.json not found"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.endswith(".xml"):
                body = b'<?xml version="1.0" encoding="utf-8"?><root/>'
                self.send_response(200)
                self.send_header("Content-Type", "application/xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            parsed_post = urlparse(self.path)
            post_path = parsed_post.path.rstrip("/")

            if post_path == "/api/client-error":
                text_body = raw_body.decode("utf-8", errors="replace")
                data_in: dict[str, Any] = {}
                try:
                    if text_body.lstrip().startswith("{"):
                        data_in = json.loads(text_body)
                    else:
                        qs_p = parse_qs(text_body)
                        data_in = {k: (v[0] if v else "") for k, v in qs_p.items()}
                except Exception:
                    data_in = {"raw": text_body}

                saved = record_crash_report(
                    source=str(data_in.get("source", "client_as3")),
                    error_type=str(data_in.get("errorType", "UncaughtError")),
                    message=str(data_in.get("message", ""))[:1000],
                    stack=str(data_in.get("stack", ""))[:4000],
                    extra={
                        "errorId": data_in.get("errorId", ""),
                        "version": data_in.get("version", ""),
                    },
                )
                resp_json = json.dumps({"ok": True, "saved": saved or ""}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(resp_json)))
                self.end_headers()
                self.wfile.write(resp_json)
                return

            if self.path.startswith("/g/"):
                print(f"\n[LOGIN POST {self.path}] {raw_body.decode('utf-8', errors='replace')}")
                login_vars = urlencode({
                    "gs_error_code": "0",
                    "gs_client_version_map": "0.0.0",
                    "gs_rpc_url": f"http://{host}:{port}/rpc/",
                    "gs_rpc_session_id": "mock_session_123",
                    "gs_swf_url": f"http://{host}:{port}/",
                    "gs_s3_url": f"http://{host}:{port}/s3/",
                    "gs_app_url": f"http://{host}:{port}/",
                    "gs_network_id": "1",
                    "gs_platform_lang": "en",
                    "gs_firstplay": "false",
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/x-www-form-urlencoded")
                self.send_header("Content-Length", str(len(login_vars)))
                self.end_headers()
                self.wfile.write(login_vars)
                return

            print(f"\n[POST {self.path}] {length} bytes")
            try:
                info = parse_request(raw_body)
                msg_type = info["msg_type"]
                if msg_type == 255:
                    batch = parse_batch_payload(info["payload_bytes"])
                    sub_types = [it["sub_msg_type"] for it in batch["items"]]
                    print(f"  Lote (255) save_ver={info['save_ver']} sub_types={sub_types}")
                    resp = build_response(255, build_batch_response(batch))
                else:
                    print(f"  Cmd {msg_type} save_ver={info['save_ver']}")
                    resp_type, body = handle_command(msg_type, info["payload_bytes"])
                    resp = build_response(resp_type, body)

                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)
            except Exception as exc:
                print("  Error parsing request:", exc)
                record_crash_report(
                    "server_rpc_parse",
                    type(exc).__name__,
                    f"Error parseando POST {self.path}: {exc}",
                    stack=traceback.format_exc(),
                    extra={"payloadLen": len(raw_body)},
                )
                self.send_response(400)
                self.end_headers()

        def log_message(self, format, *args):
            return

    backup_path = state_mod.backup_save_file()
    server = HTTPServer((host, port), RpcMockHandler)
    st = state_mod.STATE
    print(f"Local RPC emulator server listening at http://{host}:{port}/rpc/")
    if backup_path:
        print(f"Automatic backup created: {backup_path}")
    print(
        f"Guardado activo en: {state_mod.SAVE_PATH} "
        f"(edif={len(st['constructions'])}, training={st.get('forceFightMap', 0)}/5, "
        f"campaign={st.get('currentSinglePlayMission', 0)}/{len(state_mod.GAME_DATA.campaign_missions)})"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        server.server_close()
