"""MCP client for the blender-mcp addon socket (127.0.0.1:9876).

Agent tooling (2026-11-01 lineup session): send execute_code / ping commands
to a Blender instance whose MCP server was started by blender_mcp_start.py.
Not part of the TLOUKIT app; run manually:
    python tools/blender_mcp_client.py --ping
    python tools/blender_mcp_client.py --code "<python code>"
    python tools/blender_mcp_client.py --file <json command file>
"""
# Minimal MCP client for the blender-mcp addon socket (127.0.0.1:9876).
# Usage: python mcp_client.py "<file with JSON command>"  -> prints response JSON
#        python mcp_client.py --code "<python code>"      -> execute_code
#        python mcp_client.py --ping
import json
import socket
import sys

HOST, PORT = "127.0.0.1", 9876


def send(command, timeout=600.0):
    s = socket.create_connection((HOST, PORT), timeout=10)
    s.settimeout(timeout)
    try:
        s.sendall(json.dumps(command).encode("utf-8"))
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            try:
                return json.loads(buf.decode("utf-8"))
            except json.JSONDecodeError:
                continue
        return {"status": "error", "message": "connection closed, got: " + repr(buf[:200])}
    finally:
        s.close()


if __name__ == "__main__":
    if "--ping" in sys.argv:
        print(json.dumps(send({"type": "ping"}), ensure_ascii=False)[:300])
    elif "--code" in sys.argv:
        code = sys.argv[sys.argv.index("--code") + 1]
        r = send({"type": "execute_code", "params": {"code": code}})
        out = json.dumps(r, ensure_ascii=False)
        print(out[:20000])
    elif "--file" in sys.argv:
        path = sys.argv[sys.argv.index("--file") + 1]
        cmd = json.load(open(path, encoding="utf-8"))
        print(json.dumps(send(cmd), ensure_ascii=False)[:20000])
    else:
        print(__doc__)
