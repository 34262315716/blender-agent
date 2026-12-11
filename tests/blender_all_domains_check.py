import bpy, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from bkit import commands, txn
bpy.utils.register_class(txn.BKIT_OT_txn_apply)

def call(domain, verb, target, props=None):
    return commands.cmd_edit({"target": target, "domain": domain, "verb": verb, "props": props or {}})

print("CAT", [d["name"] for d in commands.cmd_catalog({})["domains"]])
print("OBJ_CREATE", call("object", "create", "Box01", {"type": "MESH", "location": [0, 0, 0]}))
print("OBJ_DUP", call("object", "duplicate", "Box01"))
print("OBJ_RENAME", call("object", "rename", "Box01", {"name": "Base01"}))
print("MESH_EXTRUDE", call("mesh", "extrude", "Base01", {"offset": [0, 0, 0.5]}))
print("MESH_INSET", call("mesh", "inset", "Base01", {"thickness": 0.05}))
print("MESH_BEVEL", call("mesh", "bevel", "Base01", {"width": 0.02, "segments": 2}))
print("MESH_TRI", call("mesh", "triangulate", "Base01"))
print("MAT_CREATE", call("material", "create", "RedMat", {"color": [0.8, 0.1, 0.1]}))
print("MAT_ASSIGN", call("material", "assign", "Base01", {"name": "RedMat"}))
print("CON_ADD", call("constraint", "add", "Base01", {"type": "LIMIT_LOCATION"}))
print("CON_SET", call("constraint", "set", "Base01", {"name": "Limit Location", "use_max_x": True}))
print("CON_RM", call("constraint", "remove", "Base01", {"name": "Limit Location"}))
print("TEXT_CREATE", call("text", "create", "hello.py"))
print("TEXT_WRITE", call("text", "write", "hello.py", {"code": "print(1+1)"}))
try:
    call("text", "run", "hello.py")
except Exception as exc:
    print("TEXT_RUN_DENIED", getattr(exc, "code", "?"), exc)
print("TEXT_LIST", call("text", "list", ""))
print("TEXT_RM", call("text", "remove", "hello.py"))
print("OBJ_DELETE", call("object", "delete", "Box01.001"))
print("ALL_DOMAINS_OK")
