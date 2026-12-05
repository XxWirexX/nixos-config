#!/usr/bin/env python3
"""Faux `claude` qui imite le protocole stream-json, pour tester sans quota.

Imite aussi le protocole de contrôle du SDK : initialize, set_permission_mode,
et les demandes de permission can_use_tool (--permission-prompt-tool stdio).
"""
import json, os, sys, uuid
sid = str(uuid.uuid4())
mode = sys.argv[sys.argv.index("--permission-mode") + 1] if "--permission-mode" in sys.argv else "default"
def out(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def delta(tok): out({"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": tok}}})
out({"type": "system", "subtype": "init", "session_id": sid, "args": sys.argv[1:], "cwd": os.getcwd(), "permissionMode": mode})
lines = iter(sys.stdin)
for line in lines:
    msg = json.loads(line)
    if msg["type"] == "control_request":
        req = msg["request"]
        if req["subtype"] == "set_permission_mode":
            mode = req["mode"]
        if req["subtype"] in ("initialize", "set_permission_mode"):
            out({"type": "control_response", "response": {"subtype": "success", "request_id": msg["request_id"], "response": {"mode": mode}}})
        continue
    if msg["type"] == "control_response":
        continue
    text = msg["message"]["content"][0]["text"]
    if "outil" in text:
        out({"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_start", "content_block": {"type": "tool_use", "name": "Read"}}})
        out({"type": "stream_event", "parent_tool_use_id": "toolu_x", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "SOUS-AGENT"}}})
    if "modifie" in text:
        inp = {"file_path": "/tmp/a.py", "old_string": "x = 1\n", "new_string": "x = 2\n"}
        out({"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_start", "content_block": {"type": "tool_use", "name": "Edit"}}})
        out({"type": "assistant", "parent_tool_use_id": None, "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Edit", "input": inp}]}})
        out({"type": "control_request", "request_id": "perm_1", "request": {"subtype": "can_use_tool", "tool_name": "Edit", "input": inp, "tool_use_id": "toolu_1", "permission_suggestions": [{"type": "setMode", "mode": "acceptEdits", "destination": "session"}]}})
        resp = None
        for l2 in lines:
            m2 = json.loads(l2)
            if m2["type"] == "control_response" and m2["response"]["request_id"] == "perm_1":
                resp = m2["response"]; break
        r = resp["response"]
        ok = r["behavior"] == "allow"
        remembered = "updatedPermissions" in r
        out({"type": "user", "parent_tool_use_id": None, "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "is_error": not ok, "content": "ok" if ok else r.get("message", "")}]}})
        delta("Modif faite" + (" (retenue)" if remembered else "") + "." if ok else "Refusé.")
        out({"type": "result", "subtype": "success", "is_error": False, "result": "x", "session_id": sid})
        continue
    if "code" in text:
        for tok in ["Voici :\n``", "`python\nprint(1)\n`", "``\nVoilà, `x` vaut 1."]:
            delta(tok)
        out({"type": "result", "subtype": "success", "is_error": False, "result": "x", "session_id": sid})
        continue
    for tok in ["[joy] ", "Coucou ", "Wire, ", "tu as dit : ", text, "."]:
        delta(tok)
    out({"type": "result", "subtype": "success", "is_error": False, "result": "ignored", "session_id": sid})
