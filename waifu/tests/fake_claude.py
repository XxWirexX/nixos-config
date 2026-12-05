#!/usr/bin/env python3
"""Faux `claude` qui imite le protocole stream-json, pour tester sans quota."""
import json, sys, uuid
sid = str(uuid.uuid4())
def out(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
out({"type": "system", "subtype": "init", "session_id": sid, "args": sys.argv[1:]})
for line in sys.stdin:
    msg = json.loads(line)
    if msg["type"] == "control_request":
        continue
    text = msg["message"]["content"][0]["text"]
    if "outil" in text:
        out({"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_start", "content_block": {"type": "tool_use", "name": "Read"}}})
        out({"type": "stream_event", "parent_tool_use_id": "toolu_x", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "SOUS-AGENT"}}})
    for tok in ["[joy] ", "Coucou ", "Wire, ", "tu as dit : ", text, "."]:
        out({"type": "stream_event", "parent_tool_use_id": None, "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": tok}}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": "ignored", "session_id": sid})
