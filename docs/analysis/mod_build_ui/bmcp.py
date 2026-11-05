"""Minimal BlenderMCP socket client (no MCP host needed).

usage: python bmcp.py '<json command>'
"""
import json
import socket
import sys


def send(command, host="127.0.0.1", port=9876, timeout=120):
    payload = json.dumps(command).encode("utf-8")
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(payload)
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
            try:
                return json.loads(b"".join(chunks).decode("utf-8"))
            except ValueError:
                continue
    return json.loads(b"".join(chunks).decode("utf-8"))


if __name__ == "__main__":
    cmd = json.loads(sys.argv[1])
    result = send(cmd)
    print(json.dumps(result, indent=1, ensure_ascii=False)[:8000])
