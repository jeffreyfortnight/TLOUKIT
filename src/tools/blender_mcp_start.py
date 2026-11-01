"""Start script for a SEPARATE Blender instance with the blender-mcp server.

Run inside Blender (blender.exe --python tools/blender_mcp_start.py): enables
the blender_mcp_addon and starts its socket server so blender_mcp_client.py
can drive the lineup/inspection session. Never attaches to the owner's scene.
"""
# TLOUKIT lineup session: enable the blender-mcp addon and start its server.
# Runs in a SEPARATE Blender instance (never the owner's session).
import addon_utils
import bpy

_started = False
for mod in ("blender_mcp_addon", "blender_mcp", "blendermcp"):
    try:
        addon_utils.enable(mod, default_set=True, persistent=True)
        print("TLOUKIT_MCP addon enabled:", mod)
        _started = True
        break
    except Exception as ex:
        print("TLOUKIT_MCP enable failed:", mod, ex)

if not _started:
    loaded = {m.__name__ for m in addon_utils.modules()}
    print("TLOUKIT_MCP available modules sample:", sorted(loaded)[:40])

try:
    bpy.ops.blendermcp.start_server()
    print("TLOUKIT_MCP_SERVER_STARTED port", bpy.context.scene.blendermcp_port)
except Exception as ex:
    print("TLOUKIT_MCP_SERVER_FAIL", type(ex).__name__, ex)
