"""Full local clan system: pre-populated bot clans, player-created clans, chat, and troop requests."""

from __future__ import annotations

import time
from typing import Any

from server import bots as bots_mod
from server import state as state_mod
from server.codec import (
    decode_string,
    decode_uid,
    decode_uintvar,
    encode_bool,
    encode_string,
    encode_uid,
    encode_uintvar,
)


def _player_member(state: dict[str, Any], role: int) -> dict[str, Any]:
    medals = int(state.get("medals", 100))
    return {
        "networkId": state_mod.PLAYER_NETWORK_ID,
        "uid": state_mod.PLAYER_UID,
        "nickName": str(state.get("nickName", "Tester")),
        "role": role,
        "medals": medals,
        "maxMedals": max(medals, int(state.get("maxMedals", medals))),
        "troopsReceived": int(state.get("troopsReceived", 0)),
        "troopsDonated": int(state.get("troopsDonated", 0)),
        "attacksWon": int(state.get("winCount3Star", 0)),
        "defencesWon": 0,
        "losses": 0,
        "xp": int(state.get("xp", 10)),
        "lastSaveTime": int(time.time()),
        "isEliteMedal": medals >= 2000,
    }


def _bot_member(bot: dict[str, Any], now_ts: int) -> dict[str, Any]:
    return {
        "networkId": int(bot["networkId"]),
        "uid": str(bot["uid"]),
        "nickName": str(bot["nickName"]),
        "role": int(bot["role"]),
        "medals": int(bot["medals"]),
        "maxMedals": int(bot["maxMedals"]),
        "troopsReceived": int(bot["troopsReceived"]),
        "troopsDonated": int(bot["troopsDonated"]),
        "attacksWon": int(bot["attacksWon"]),
        "defencesWon": int(bot["defencesWon"]),
        "losses": int(bot["losses"]),
        "xp": int(bot["xp"]),
        "lastSaveTime": now_ts - 300,
        "isEliteMedal": int(bot["medals"]) >= 2000,
    }


def get_all_clans(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all clans (5 bot clans + player-created clans)."""
    now_ts = int(time.time())
    player_clan_id = int(state.get("clanId", 0))
    player_role = int(state.get("clanRole", 0))
    clans: list[dict[str, Any]] = []

    # 1. Pre-populated bot clans
    for tpl in bots_mod.BOT_CLANS_TEMPLATE:
        cid = int(tpl["id"])
        members = [
            _bot_member(b, now_ts)
            for b in bots_mod.BOT_PROFILES
            if int(b["clanId"]) == cid
        ]
        if player_clan_id == cid:
            members.append(_player_member(state, player_role))
        members.sort(key=lambda m: (m["role"], m["medals"]), reverse=True)
        clans.append({
            "id": cid,
            "clanName": tpl["clanName"],
            "clanDesc": tpl["clanDesc"],
            "clanLogo": int(tpl["clanLogo"]),
            "permission": int(tpl["permission"]),
            "medalReq": int(tpl["medalReq"]),
            "members": members,
            "totalTrophies": sum(m["medals"] for m in members),
            "isBotClan": True,
        })

    # 2. Player-created clans (persisted in save.json)
    for cid_k, cdata in state.get("customClans", {}).items():
        cid = int(cid_k)
        members: list[dict[str, Any]] = []
        if player_clan_id == cid:
            members.append(_player_member(state, int(cdata.get("playerRole", 2))))
        for bm in cdata.get("botMembers", []):
            bot = bots_mod.BOT_BY_UID.get(bm["uid"])
            if bot:
                m = _bot_member(bot, now_ts)
                m["role"] = int(bm.get("role", 0))
                members.append(m)
        if not members:
            continue
        members.sort(key=lambda m: (m["role"], m["medals"]), reverse=True)
        clans.append({
            "id": cid,
            "clanName": str(cdata["clanName"]),
            "clanDesc": str(cdata.get("clanDesc", "")),
            "clanLogo": int(cdata.get("clanLogo", 0)),
            "permission": int(cdata.get("permission", 1)),
            "medalReq": int(cdata.get("medalReq", 0)),
            "members": members,
            "totalTrophies": sum(m["medals"] for m in members),
            "isBotClan": False,
        })

    return clans


def find_clan(state: dict[str, Any], clan_id: int) -> dict[str, Any] | None:
    if clan_id <= 0:
        return None
    for c in get_all_clans(state):
        if int(c["id"]) == clan_id:
            return c
    return None


def get_player_clan(state: dict[str, Any]) -> dict[str, Any] | None:
    return find_clan(state, int(state.get("clanId", 0)))


# --- Binary serializers matching RpcResponse.as ---

def _encode_requirements(medal_req: int) -> bytes:
    if medal_req > 0:
        return encode_uintvar(1) + b"\x01" + encode_uintvar(int(medal_req))
    return encode_uintvar(1) + b"\x01" + encode_uintvar(0)


def encode_clan_member(m: dict[str, Any]) -> bytes:
    buf = bytearray()
    buf += encode_uid(int(m["networkId"]), str(m["uid"]))
    buf += encode_string(str(m["nickName"]))
    buf += bytes([int(m["role"]) & 0xFF])
    buf += encode_uintvar(int(m["medals"]))
    buf += encode_uintvar(int(m["maxMedals"]))
    buf += encode_uintvar(int(m["troopsReceived"]))
    buf += encode_uintvar(int(m["troopsDonated"]))
    buf += encode_uintvar(int(m["attacksWon"]))
    buf += encode_uintvar(int(m["defencesWon"]))
    buf += encode_uintvar(int(m["losses"]))
    buf += encode_uintvar(int(m["xp"]))
    buf += encode_uintvar(int(m["lastSaveTime"]))
    buf += encode_bool(bool(m.get("isEliteMedal", False)))
    return bytes(buf)


def encode_clan(clan: dict[str, Any]) -> bytes:
    buf = bytearray()
    buf += encode_uintvar(int(clan["id"]))
    buf += encode_string(str(clan["clanName"]))
    buf += encode_string(str(clan.get("clanDesc", "")))
    buf += encode_uintvar(int(clan.get("clanLogo", 0)))
    buf += bytes([int(clan.get("permission", 1)) & 0xFF])
    buf += _encode_requirements(int(clan.get("medalReq", 0)))
    members = clan.get("members", [])
    buf += encode_uintvar(len(members))
    for m in members:
        buf += encode_clan_member(m)
    return bytes(buf)


def encode_clan_summary(clan: dict[str, Any]) -> bytes:
    buf = bytearray()
    buf += encode_uintvar(int(clan["id"]))
    buf += encode_string(str(clan["clanName"]))
    buf += encode_string(str(clan.get("clanDesc", "")))
    buf += encode_uintvar(int(clan.get("clanLogo", 0)))
    buf += bytes([int(clan.get("permission", 1)) & 0xFF])
    buf += _encode_requirements(int(clan.get("medalReq", 0)))
    buf += encode_uintvar(int(clan.get("totalTrophies", 0)))
    buf += encode_uintvar(len(clan.get("members", [])))
    return bytes(buf)


def _get_clan_messages_list(state: dict[str, Any], clan_id: int) -> list[dict[str, Any]]:
    all_msgs = state.setdefault("clanMessages", {})
    key = str(clan_id)
    if key not in all_msgs:
        now_ts = int(time.time())
        tpl = next((t for t in bots_mod.BOT_CLANS_TEMPLATE if int(t["id"]) == clan_id), None)
        if tpl is not None:
            leader = next(
                (b for b in bots_mod.BOT_PROFILES if int(b["clanId"]) == clan_id and int(b["role"]) == 2),
                None,
            )
            if leader:
                all_msgs[key] = [{
                    "id": 1,
                    "type": 1,  # CHAT
                    "senderNetId": int(leader["networkId"]),
                    "senderUid": str(leader["uid"]),
                    "senderNick": str(leader["nickName"]),
                    "time": now_ts - 600,
                    "text": tpl["welcomeMsg"],
                }]
            else:
                all_msgs[key] = []
        else:
            all_msgs[key] = []
    return all_msgs[key]


def _append_clan_message(state: dict[str, Any], clan_id: int, entry: dict[str, Any]) -> list[dict[str, Any]]:
    msgs = _get_clan_messages_list(state, clan_id)
    next_id = max((int(m["id"]) for m in msgs), default=0) + 1
    entry["id"] = next_id
    msgs.append(entry)
    del msgs[:-40]
    return msgs


def encode_clan_messages(msgs: list[dict[str, Any]], after_id: int = 0) -> bytes:
    filtered = [m for m in msgs if int(m["id"]) > after_id] if after_id > 0 else list(msgs)
    buf = bytearray()
    buf += encode_uintvar(len(filtered))
    for m in filtered:
        mtype = int(m["type"])
        buf += encode_uintvar(mtype)
        buf += encode_uintvar(int(m["id"]))
        buf += encode_uid(int(m["senderNetId"]), str(m["senderUid"]))
        buf += encode_string(str(m["senderNick"]))
        buf += encode_uintvar(int(m["time"]))
        if mtype == 1:  # MSG (chat)
            buf += encode_string(str(m.get("text", "")))
        elif mtype == 8:  # REQUEST (troop donation request)
            requested = m.get("requested", [])
            donators = m.get("donators", [])
            buf += encode_uintvar(int(m.get("outpostId", 0)))
            buf += encode_uintvar(int(m.get("capacity", 20)))
            buf += encode_uintvar(int(m.get("currentCount", 0)))
            buf += encode_uintvar(len(requested))
            buf += encode_uintvar(len(donators))
            for actor_id, cnt in requested:
                buf += encode_uintvar(int(actor_id))
                buf += encode_uintvar(int(cnt))
            for d_net, d_uid, d_cnt in donators:
                buf += encode_uid(int(d_net), str(d_uid))
                buf += encode_uintvar(int(d_cnt))
    return bytes(buf)


def _decode_requirements(payload: bytes, offset: int) -> tuple[int, int]:
    req_cnt, offset = decode_uintvar(payload, offset)
    medal_req = 0
    for _ in range(req_cnt):
        req_type = payload[offset]
        offset += 1
        val, offset = decode_uintvar(payload, offset)
        if req_type == 1:
            medal_req = val
    return medal_req, offset


# --- Handlers de comandos RPC de Clan (134..159) ---

def handle_create_clan(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 154: createClan."""
    offset = 0
    name, offset = decode_string(payload, offset)
    desc, offset = decode_string(payload, offset)
    logo, offset = decode_uintvar(payload, offset)
    perm = payload[offset]
    offset += 1
    medal_req, offset = _decode_requirements(payload, offset)

    custom = state.setdefault("customClans", {})
    next_id = max([int(k) for k in custom.keys()] + [999]) + 1
    if logo < 100:
        logo = 10100
    custom[str(next_id)] = {
        "clanName": name.strip() or "Mi Clan",
        "clanDesc": desc.strip(),
        "clanLogo": logo,
        "permission": perm if perm in (1, 2, 3) else 1,
        "medalReq": medal_req,
        "playerRole": 2,  # OWNER
        "botMembers": [],
    }
    state["clanId"] = next_id
    state["clanRole"] = 2

    _append_clan_message(state, next_id, {
        "type": 2,  # JOIN
        "senderNetId": state_mod.PLAYER_NETWORK_ID,
        "senderUid": state_mod.PLAYER_UID,
        "senderNick": str(state.get("nickName", "Tester")),
        "time": int(time.time()),
    })
    state_mod.save_state(state)

    clan = find_clan(state, next_id)
    assert clan is not None
    print(f"  [CLAN CREATE] '{clan['clanName']}' (id={next_id}, logo={logo}, perm={perm}, req={medal_req})")
    return encode_bool(True) + encode_clan(clan)


def handle_get_clan(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 158: getClan."""
    clan_id, _ = decode_uintvar(payload, 0)
    clan = find_clan(state, clan_id)
    if clan is None:
        return b"\x06"  # NO_CLAN_ERROR
    return b"\x00" + encode_clan(clan)


def handle_join_clan(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 157: joinClan."""
    clan_id, _ = decode_uintvar(payload, 0)
    if int(state.get("clanId", 0)) > 0:
        return b"\x04"  # HAS_CLAN_ERROR
    clan = find_clan(state, clan_id)
    if clan is None:
        return b"\x06"  # NO_CLAN_ERROR

    if int(state.get("medals", 0)) < int(clan.get("medalReq", 0)):
        # RpcClient.joinClanResponseHandler reads clan when error < 4
        return b"\x03" + encode_clan(clan)  # REQUIREMENT_ERROR

    state["clanId"] = clan_id
    state["clanRole"] = 0  # SOLDIER
    now_ts = int(time.time())
    _append_clan_message(state, clan_id, {
        "type": 2,  # JOIN
        "senderNetId": state_mod.PLAYER_NETWORK_ID,
        "senderUid": state_mod.PLAYER_UID,
        "senderNick": str(state.get("nickName", "Tester")),
        "time": now_ts,
    })
    state_mod.save_state(state)
    clan = find_clan(state, clan_id)
    assert clan is not None
    print(f"  [CLAN JOIN] Player joined '{clan['clanName']}' (id={clan_id})")
    return b"\x00" + encode_clan(clan)


def handle_leave_clan(state: dict[str, Any]) -> bytes:
    """Cmd 156: leaveClan."""
    cid = int(state.get("clanId", 0))
    if cid <= 0:
        return b"\x14"  # CLOSED_CLAN (no lee clan)

    state["clanId"] = 0
    state["clanRole"] = 0
    custom = state.get("customClans", {})
    if str(cid) in custom and not custom[str(cid)].get("botMembers"):
        custom.pop(str(cid), None)
        state_mod.save_state(state)
        print(f"  [CLAN LEAVE] Custom clan disbanded (id={cid})")
        return b"\x14"  # CLOSED_CLAN = 20

    _append_clan_message(state, cid, {
        "type": 3,  # LEAVE
        "senderNetId": state_mod.PLAYER_NETWORK_ID,
        "senderUid": state_mod.PLAYER_UID,
        "senderNick": str(state.get("nickName", "Tester")),
        "time": int(time.time()),
    })
    state_mod.save_state(state)
    clan = find_clan(state, cid)
    print(f"  [CLAN LEAVE] Player left clan id={cid}")
    if clan is None:
        return b"\x14"
    return b"\x00" + encode_clan(clan)


def handle_update_clan(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 153: ChangeClanInfo."""
    offset = 0
    cid, offset = decode_uintvar(payload, offset)
    mask = payload[offset]
    offset += 1
    custom = state.get("customClans", {}).get(str(cid))
    if custom is not None:
        if mask & 1:
            custom["clanName"], offset = decode_string(payload, offset)
        if mask & 4:
            custom["clanDesc"], offset = decode_string(payload, offset)
        if mask & 2:
            custom["clanLogo"], offset = decode_uintvar(payload, offset)
        if mask & 8:
            custom["permission"] = payload[offset]
            offset += 1
        if mask & 0x10:
            custom["medalReq"], offset = _decode_requirements(payload, offset)
        state_mod.save_state(state)
    clan = find_clan(state, cid)
    if clan is None:
        return b"\x06"
    return b"\x00" + encode_clan(clan)


def handle_list_clans(state: dict[str, Any], payload: bytes, summary: bool, leaderboard: bool) -> bytes:
    """Cmds 134, 135, 148, 159."""
    start_idx = 0
    max_cnt = 50
    try:
        offset = 0
        if leaderboard:
            start_idx, offset = decode_uintvar(payload, offset)
        if offset < len(payload):
            max_cnt, offset = decode_uintvar(payload, offset)
    except Exception:
        pass

    clans = get_all_clans(state)
    if leaderboard:
        clans.sort(key=lambda c: int(c.get("totalTrophies", 0)), reverse=True)
    sliced = clans[start_idx : start_idx + max(1, max_cnt)]
    enc = encode_clan_summary if summary else encode_clan
    buf = bytearray(encode_bool(True) + encode_uintvar(len(sliced)))
    for c in sliced:
        buf += enc(c)
    return bytes(buf)


def handle_search_clan(state: dict[str, Any], payload: bytes, summary: bool) -> bytes:
    """Cmds 136, 149."""
    query = ""
    max_cnt = 50
    try:
        query, off = decode_string(payload, 0)
        if off < len(payload):
            max_cnt, _ = decode_uintvar(payload, off)
    except Exception:
        pass
    q_low = query.strip().lower()
    clans = [c for c in get_all_clans(state) if q_low in str(c["clanName"]).lower()]
    clans = clans[: max(1, max_cnt)]
    enc = encode_clan_summary if summary else encode_clan
    buf = bytearray(encode_bool(True) + encode_uintvar(len(clans)))
    for c in clans:
        buf += enc(c)
    return bytes(buf)


GLOBAL_CHAT_ID = 999900

_BOT_GLOBAL_REPLIES = [
    "Copy that, Commander! See you on the battlefield.",
    "Great strategy! My base is already fortified for the next round.",
    "Awesome to play Battlefront Heroes again after 10 years!",
    "If anyone is looking for an active clan or reinforcements, ping here!",
    "Nice! Upgrading my defenses to max level right now.",
]


def _get_global_messages_list(state: dict[str, Any]) -> list[dict[str, Any]]:
    msgs = state.setdefault("globalMessages", [])
    if not msgs:
        now = int(time.time())
        b1 = bots_mod.BOT_PROFILES[0]
        b2 = bots_mod.BOT_PROFILES[9]
        b3 = bots_mod.BOT_PROFILES[8]
        msgs.extend([
            {
                "id": 1,
                "type": 1,
                "senderNetId": state_mod.PLAYER_NETWORK_ID,
                "senderUid": "system",
                "senderNick": "Sistema",
                "time": now - 900,
                "text": "Welcome to Global Chat. Use /w <name> <message> to send a private whisper.",
            },
            {
                "id": 2,
                "type": 1,
                "senderNetId": int(b1["networkId"]),
                "senderUid": str(b1["uid"]),
                "senderNick": str(b1["nickName"]),
                "time": now - 600,
                "text": "So great to see the game running again after 10 years! Who is joining the tournament?",
            },
            {
                "id": 3,
                "type": 1,
                "senderNetId": int(b2["networkId"]),
                "senderUid": str(b2["uid"]),
                "senderNick": str(b2["nickName"]),
                "time": now - 300,
                "text": "Reporting in! Just upgraded my Outpost and helicopters.",
            },
            {
                "id": 4,
                "type": 1,
                "senderNetId": int(b3["networkId"]),
                "senderUid": str(b3["uid"]),
                "senderNick": str(b3["nickName"]),
                "time": now - 120,
                "text": "If you need tips or reinforcements, whisper me with /w Sterling <message>.",
            },
        ])
    return msgs


def _append_global_message(state: dict[str, Any], msg: dict[str, Any]) -> list[dict[str, Any]]:
    msgs = _get_global_messages_list(state)
    next_id = max((int(m.get("id", 0)) for m in msgs), default=0) + 1
    msg["id"] = next_id
    msgs.append(msg)
    if len(msgs) > 80:
        del msgs[:-80]
    return msgs


def _parse_private_whisper(text: str) -> tuple[str, str, dict[str, Any] | None] | None:
    """Detecta comandos privados /w <nombre> <msg>, /pm <nombre> <msg> o /msg <nombre> <msg>."""
    stripped = text.strip()
    low = stripped.lower()
    rest = ""
    for prefix in ("/w ", "/pm ", "/msg "):
        if low.startswith(prefix):
            rest = stripped[len(prefix) :].strip()
            break
    if not rest:
        return None

    # 1. Try matching a full bot name (e.g., "Gen. Ironclad hello")
    rest_low = rest.lower()
    for bot in bots_mod.BOT_PROFILES:
        bname = str(bot["nickName"])
        if rest_low.startswith(bname.lower() + " "):
            body = rest[len(bname) :].strip()
            if body:
                return bname, body, bot

    # 2. Try first token as recipient (e.g., "Ironclad hello" or "Friend123 hello")
    parts = rest.split(None, 1)
    if len(parts) < 2 or not parts[1].strip():
        return None
    target_tok, body = parts[0], parts[1].strip()
    tok_low = target_tok.lower()
    matched_bot = None
    for bot in bots_mod.BOT_PROFILES:
        bname = str(bot["nickName"])
        if tok_low in bname.lower() or tok_low == str(bot["uid"]).lower():
            matched_bot = bot
            target_tok = bname
            break
    return target_tok, body, matched_bot


def handle_get_messages(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 147: getClanMessages (supports clanId=999900 for Global Chat)."""
    cid, off = decode_uintvar(payload, 0)
    last_id, _ = decode_uintvar(payload, off)
    if cid == GLOBAL_CHAT_ID:
        msgs = _get_global_messages_list(state)
    else:
        msgs = _get_clan_messages_list(state, cid)
    return encode_clan_messages(msgs, after_id=last_id)


_TROOP_REQUEST_KEYWORDS: list[tuple[tuple[str, ...], int, int]] = [
    (("crucero", "battlecruiser", "nave"), 18, 1),
    (("titan", "titán", "mech", "robot", "mecha"), 19, 1),
    (("bombardero", "bomber", "avion", "avión"), 17, 1),
    (("tanque", "tank", "blindado"), 16, 1),
    (("helicoptero", "helicóptero", "heli", "gunship", "apache"), 15, 2),
    (("lanzallamas", "flamethrower", "fuego", "flame"), 12, 3),
    (("bazooka", "bazuca", "cohete", "rocket"), 13, 2),
    (("medico", "médico", "medic", "cura", "sanitario"), 14, 2),
    (("francotirador", "sniper", "tirador"), 20, 3),
    (("comando", "commando"), 21, 2),
    (("dron", "drone"), 22, 3),
    (("ranger", "especial", "fuerza"), 23, 2),
    (("marine", "soldado", "infanteria", "infantería"), 11, 5),
]


def _parse_requested_troop(text: str) -> tuple[int, int] | None:
    low = text.lower()
    for words, actor_id, count in _TROOP_REQUEST_KEYWORDS:
        if any(w in low for w in words):
            return actor_id, count
    return None


def handle_add_message(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 146: addClanMessage (soporta Chat de Clan, Chat Global 999900 y susurros /w)."""
    cid, off = decode_uintvar(payload, 0)
    last_id, off = decode_uintvar(payload, off)
    text, _ = decode_string(payload, off)
    now_ts = int(time.time())
    player_nick = str(state.get("nickName", "Tester"))
    append_fn = _append_global_message if cid == GLOBAL_CHAT_ID else (lambda s, m: _append_clan_message(s, cid, m))

    if cid != GLOBAL_CHAT_ID and ("[troop request]" in text.lower() or "[petición de tropas]" in text.lower()):
        parsed = _parse_requested_troop(text)
        if parsed is not None:
            state["lastRequestedTroop"] = {"actorId": parsed[0], "count": parsed[1]}

    whisper = _parse_private_whisper(text)
    if whisper is not None:
        target_name, body, matched_bot = whisper
        pm_store = state.setdefault("privateMessages", {})
        conv = pm_store.setdefault(target_name, [])
        conv.append({"from": player_nick, "to": target_name, "text": body, "time": now_ts})
        msgs = append_fn(state, {
            "type": 1,
            "senderNetId": state_mod.PLAYER_NETWORK_ID,
            "senderUid": state_mod.PLAYER_UID,
            "senderNick": player_nick,
            "time": now_ts,
            "text": f"[Whisper -> {target_name}] {body}",
        })
        if matched_bot is not None:
            reply_text = f"Copy that, {player_nick}. Count me in for the next battle!"
            conv.append({"from": target_name, "to": player_nick, "text": reply_text, "time": now_ts + 1})
            msgs = append_fn(state, {
                "type": 1,
                "senderNetId": int(matched_bot["networkId"]),
                "senderUid": str(matched_bot["uid"]),
                "senderNick": target_name,
                "time": now_ts + 1,
                "text": f"[Whisper from {target_name}] {reply_text}",
            })
        state_mod.save_state(state)
        print(f"  [PRIVATE CHAT] {player_nick} -> {target_name}: {body}")
        return encode_clan_messages(msgs, after_id=last_id)

    msgs = append_fn(state, {
        "type": 1,
        "senderNetId": state_mod.PLAYER_NETWORK_ID,
        "senderUid": state_mod.PLAYER_UID,
        "senderNick": player_nick,
        "time": now_ts,
        "text": text,
    })

    if cid == GLOBAL_CHAT_ID and bots_mod.BOT_PROFILES:
        # Respuesta natural de un comandante en el Chat Global local
        bot = bots_mod.BOT_PROFILES[len(msgs) % len(bots_mod.BOT_PROFILES)]
        reply = _BOT_GLOBAL_REPLIES[len(msgs) % len(_BOT_GLOBAL_REPLIES)]
        msgs = _append_global_message(state, {
            "type": 1,
            "senderNetId": int(bot["networkId"]),
            "senderUid": str(bot["uid"]),
            "senderNick": str(bot["nickName"]),
            "time": now_ts + 1,
            "text": reply,
        })
        print(f"  [GLOBAL CHAT] {player_nick}: {text}")
    else:
        print(f"  [CLAN CHAT] (clan={cid}) {player_nick}: {text}")

    state_mod.save_state(state)
    return encode_clan_messages(msgs, after_id=last_id)


def handle_request_troops(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 145: requestTroops (real housingSpace capacity + live donation via ReceiveTroopNotification)."""
    outpost_id, off = decode_uintvar(payload, 0)
    last_id, _ = decode_uintvar(payload, off)
    cid = int(state.get("clanId", 0))
    if cid <= 0:
        return encode_uintvar(30)  # DIFFERENT_CLAN

    now_ts = int(time.time())
    gd = state_mod.GAME_DATA
    clan = find_clan(state, cid)
    donator_bot = None
    if clan:
        for m in clan["members"]:
            if m["uid"] != state_mod.PLAYER_UID:
                donator_bot = m
                break

    req_pref = state.pop("lastRequestedTroop", None)
    donate_actor_id = int(req_pref["actorId"]) if isinstance(req_pref, dict) else 11
    donate_wanted = int(req_pref["count"]) if isinstance(req_pref, dict) else 5

    donated_pairs: list[tuple[int, int]] = []
    donators: list[tuple[int, str, int]] = []
    outpost_cap = 15
    used_space = 0

    outpost = state_mod.find_construction(state, outpost_id)
    if outpost is not None:
        outpost["lastTroopRequestTime"] = now_ts
        outpost_cap = gd.get_building_army_capacity(int(outpost.get("typeId", 121)), int(outpost.get("level", 0)))
        cur_donated = outpost.setdefault("donatedTroops", [])
        used_space = sum(gd.get_actor_housing_space(int(d["actorId"])) * int(d["count"]) for d in cur_donated)
        free_before = max(0, outpost_cap - used_space)

        if donator_bot is not None and free_before > 0:
            unit_space = gd.get_actor_housing_space(donate_actor_id)
            if unit_space > free_before:
                # If the requested troop does not fit in remaining space, fill with Marines
                donate_actor_id = 11
                unit_space = 1
                donate_wanted = min(5, free_before)
            max_fit = free_before // max(1, unit_space)
            add_cnt = max(0, min(donate_wanted, max_fit))
            if add_cnt > 0:
                merged = False
                for existing in cur_donated:
                    if int(existing["actorId"]) == donate_actor_id:
                        existing["count"] = int(existing["count"]) + add_cnt
                        merged = True
                        break
                if not merged:
                    cur_donated.append({"actorId": donate_actor_id, "count": add_cnt})
                donated_pairs.append((donate_actor_id, add_cnt))
                donators.append((donator_bot["networkId"], donator_bot["uid"], add_cnt))
                state["troopsReceived"] = int(state.get("troopsReceived", 0)) + add_cnt
                used_space += add_cnt * unit_space

    free_after = max(0, outpost_cap - used_space)

    # Remove previous requests from the same player and Outpost to avoid stale cards
    clan_msgs = _get_clan_messages_list(state, cid)
    clan_msgs[:] = [
        m for m in clan_msgs
        if not (
            int(m.get("type", 0)) == 8
            and str(m.get("senderUid", "")) == state_mod.PLAYER_UID
            and int(m.get("outpostId", 0)) == outpost_id
        )
    ]

    # RpcResponse.readClanMessage (REQUEST=8):
    #   slot 1 = outpostId, slot 2 = totalFreeSpace (free_after), slot 3 = receivedTroops (used_space)
    #   Cliente calcula capacity = receivedTroops + totalFreeSpace == outpost_cap!
    msgs = _append_clan_message(state, cid, {
        "type": 8,  # REQUEST
        "senderNetId": state_mod.PLAYER_NETWORK_ID,
        "senderUid": state_mod.PLAYER_UID,
        "senderNick": str(state.get("nickName", "Tester")),
        "time": now_ts,
        "outpostId": outpost_id,
        "capacity": free_after,
        "currentCount": used_space,
        "requested": donated_pairs,
        "donators": donators,
    })

    if donated_pairs and donator_bot is not None:
        req_msg_id = int(msgs[-1]["id"])
        state.setdefault("pendingNotifications", []).append({
            "type": 1,  # ReceiveTroopNotification
            "requestId": req_msg_id,
            "outpostId": outpost_id,
            "donationTime": now_ts,
            "donorNetId": int(donator_bot["networkId"]),
            "donorUid": str(donator_bot["uid"]),
            "troops": donated_pairs,
        })

    state_mod.save_state(state)
    print(f"  [CLAN REQUEST] Outpost={outpost_id} ({used_space}/{outpost_cap}) donated={donated_pairs}")
    return encode_uintvar(0) + encode_clan_messages(msgs, after_id=last_id)


def handle_get_notifications(state: dict[str, Any]) -> bytes:
    """Cmd 143: getNotifications — delivers ReceiveTroopNotification to update Outpost live."""
    pending = state.get("pendingNotifications", [])
    if not pending:
        return encode_uintvar(0)
    items = list(pending)
    state["pendingNotifications"] = []
    state_mod.save_state(state)

    buf = bytearray()
    buf += encode_uintvar(len(items))
    for n in items:
        ntype = int(n.get("type", 1))
        buf += encode_uintvar(ntype)
        if ntype == 1:  # ReceiveTroopNotification
            buf += encode_uintvar(int(n["requestId"]))
            buf += encode_uintvar(int(n["outpostId"]))
            buf += encode_uintvar(int(n["donationTime"]))
            buf += encode_uid(int(n["donorNetId"]), str(n["donorUid"]))
            troops = n.get("troops", [])
            buf += encode_uintvar(len(troops))
            for aid, cnt in troops:
                buf += encode_uintvar(int(aid))
                buf += encode_uintvar(int(cnt))
    return bytes(buf)


def handle_remove_outpost_troop(state: dict[str, Any], outpost_id: int, actor_id: int) -> dict[str, Any]:
    """Elimina 1 unidad de actor_id del Outpost (o todas si actor_id == 0)."""
    outpost = state_mod.find_construction(state, outpost_id)
    if outpost is None:
        return {"ok": False, "error": "outpost not found"}
    cur = outpost.setdefault("donatedTroops", [])
    if actor_id <= 0:
        cur.clear()
    else:
        for idx, entry in enumerate(cur):
            if int(entry.get("actorId", 0)) == actor_id:
                new_cnt = int(entry.get("count", 0)) - 1
                if new_cnt > 0:
                    entry["count"] = new_cnt
                else:
                    cur.pop(idx)
                break
    state_mod.save_state(state)
    print(f"  [OUTPOST REMOVE] Outpost={outpost_id} actor={actor_id} remaining={cur}")
    return {"ok": True, "donatedTroops": cur}


def handle_set_request_note(state: dict[str, Any], note_text: str) -> dict[str, Any]:
    """Store the player's requested troop preference for the next donation."""
    parsed = _parse_requested_troop(note_text)
    if parsed is not None:
        state["lastRequestedTroop"] = {"actorId": parsed[0], "count": parsed[1]}
    else:
        state.pop("lastRequestedTroop", None)
    print(f"  [OUTPOST NOTE] '{note_text}' -> pref={state.get('lastRequestedTroop')}")
    return {"ok": True, "pref": state.get("lastRequestedTroop")}


def handle_reset_outpost_timer(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 138: resetOutpostTimer."""
    outpost_id, _ = decode_uintvar(payload, 0)
    c = state_mod.find_construction(state, outpost_id)
    if c is not None:
        c["lastTroopRequestTime"] = 0
        state_mod.save_state(state)
    return b"\x00"


def handle_promote_member(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 150: promoteClanMember."""
    cid, off = decode_uintvar(payload, 0)
    (_net_id, target_uid), _ = decode_uid(payload, off)
    custom = state.get("customClans", {}).get(str(cid))
    if custom is not None:
        for bm in custom.get("botMembers", []):
            if str(bm.get("uid")) == target_uid:
                bm["role"] = min(2, int(bm.get("role", 0)) + 1)
                state_mod.save_state(state)
                print(f"  [CLAN PROMOTE] {target_uid} promoted to role {bm['role']} in clan {cid}")
                break
    clan = find_clan(state, cid)
    if clan is None:
        return b"\x06"
    return b"\x00" + encode_clan(clan)


def handle_demote_member(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 151: demoteClanMember."""
    cid, off = decode_uintvar(payload, 0)
    (_net_id, target_uid), _ = decode_uid(payload, off)
    custom = state.get("customClans", {}).get(str(cid))
    if custom is not None:
        for bm in custom.get("botMembers", []):
            if str(bm.get("uid")) == target_uid:
                bm["role"] = max(0, int(bm.get("role", 0)) - 1)
                state_mod.save_state(state)
                print(f"  [CLAN DEMOTE] {target_uid} demoted to role {bm['role']} in clan {cid}")
                break
    clan = find_clan(state, cid)
    if clan is None:
        return b"\x06"
    return b"\x00" + encode_clan(clan)


def handle_delegate_owner(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 152: changeClanOwner."""
    cid, off = decode_uintvar(payload, 0)
    (_net_id, target_uid), _ = decode_uid(payload, off)
    custom = state.get("customClans", {}).get(str(cid))
    if custom is not None:
        for bm in custom.get("botMembers", []):
            if str(bm.get("uid")) == target_uid:
                bm["role"] = 2
                custom["playerRole"] = 1
                state["clanRole"] = 1
                state_mod.save_state(state)
                print(f"  [CLAN DELEGATE] Liderazgo transferido a {target_uid} en clan {cid}")
                break
    clan = find_clan(state, cid)
    if clan is None:
        return b"\x06"
    return b"\x00" + encode_clan(clan)


def handle_kick_member(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 155: kickFromClan."""
    (_net_id, target_uid), _ = decode_uid(payload, 0)
    cid = int(state.get("clanId", 0))
    custom = state.get("customClans", {}).get(str(cid))
    if custom is not None:
        before = len(custom.get("botMembers", []))
        custom["botMembers"] = [bm for bm in custom.get("botMembers", []) if str(bm.get("uid")) != target_uid]
        if len(custom["botMembers"]) < before:
            bot = bots_mod.BOT_BY_UID.get(target_uid)
            bname = str(bot["nickName"]) if bot else target_uid
            _append_clan_message(state, cid, {
                "type": 3,
                "senderNetId": 7,
                "senderUid": target_uid,
                "senderNick": bname,
                "time": int(time.time()),
            })
            state_mod.save_state(state)
            print(f"  [CLAN KICK] {bname} kicked from clan {cid}")
    clan = find_clan(state, cid)
    if clan is None:
        return b"\x16"
    return b"\x00" + encode_clan(clan)


def handle_send_invite_mail(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 139: sendInviteMail — bot commanders accept invitations to your custom clan."""
    try:
        cid, off = decode_uintvar(payload, 0)
        (_net_id, target_uid), _ = decode_uid(payload, off)
    except Exception:
        return b"\x00"

    custom = state.get("customClans", {}).get(str(cid))
    bot = bots_mod.BOT_BY_UID.get(target_uid)
    if custom is not None and bot is not None:
        bms = custom.setdefault("botMembers", [])
        if all(str(bm.get("uid")) != target_uid for bm in bms):
            bms.append({"uid": target_uid, "role": 0})
            now_ts = int(time.time())
            _append_clan_message(state, cid, {
                "type": 1,
                "senderNetId": int(bot["networkId"]),
                "senderUid": target_uid,
                "senderNick": str(bot["nickName"]),
                "time": now_ts,
                "text": "Thanks for the invite! Ready to fight and donate reinforcements.",
            })
            state_mod.save_state(state)
            print(f"  [CLAN INVITE] {bot['nickName']} joined your clan id={cid}")
    return b"\x00"


def handle_send_clan_gift(state: dict[str, Any], payload: bytes) -> bytes:
    """Cmd 32: sendClanMemberGift."""
    try:
        (net_id, uid_str), _ = decode_uid(payload, 0)
        gifts = state.setdefault("clanMemberGiftSentList", [])
        entry = {"networkId": int(net_id), "uid": str(uid_str)}
        if not any(g.get("uid") == uid_str for g in gifts):
            gifts.append(entry)
            state_mod.save_state(state)
            print(f"  [CLAN GIFT] Gift sent to {uid_str}")
    except Exception:
        pass
    return b""
