"""Entry point for the Battlefront Heroes local preservation server.

Usage:
    python3 rpc_codec.py --serve [--host 127.0.0.1] [--port 8080]
"""

from __future__ import annotations

import os
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from server.app import build_batch_response, handle_command, run_mock_server
from server.audit import apply_save_command
from server.battles import (
    CURRENT_BATTLE,
    build_battle_info_body,
    handle_battle_end,
    handle_battle_sync,
    handle_get_battle_log,
)
from server.codec import (
    build_response,
    decode_bool,
    decode_intvar,
    decode_string,
    decode_uid,
    decode_uintvar,
    encode_bool,
    encode_intvar,
    encode_string,
    encode_uid,
    encode_uintvar,
    parse_batch_payload,
    parse_request,
)
from server.serializers import (
    build_top_players_body,
    build_user_body,
    encode_battle_log_entry,
    encode_city,
    encode_generals,
    encode_training_queues,
    encode_troops,
)
from server.state import (
    GAME_DATA,
    SAVE_PATH,
    STATE,
    find_construction,
    load_state,
    make_default_state,
    normalize_state,
    save_state,
)

if __name__ == "__main__":
    if "--serve" in sys.argv:
        host = os.environ.get("HOST", "127.0.0.1")
        port = int(os.environ.get("PORT", "8080"))
        if "--host" in sys.argv:
            idx = sys.argv.index("--host")
            if idx + 1 < len(sys.argv):
                host = sys.argv[idx + 1]
        if "--port" in sys.argv:
            idx = sys.argv.index("--port")
            if idx + 1 < len(sys.argv):
                port = int(sys.argv[idx + 1])
        run_mock_server(host=host, port=port)
    else:
        user_body = build_user_body(STATE, int(time.time()))
        print("getCurrentUser body len:", len(user_body))
