import bpy, os, sys, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT + r"\\addon")
sys.path.insert(0, ROOT + r"\\client")

from bkit.executor import Executor
from bkit.server import Server
from bkit import commands
from bkit_client import Client

executor = Executor()
commands.register(executor)
server = Server(executor, port=0)
server.start()

stop = threading.Event()
def pump():
    while not stop.is_set():
        executor.pump()
        time.sleep(0.002)
threading.Thread(target=pump, daemon=True).start()

with Client(port=server.port) as client:
    print("E2E_PING", client.call("sys.ping")["ok"], client.call("sys.ping")["result"]["blender"])
    listed = client.call("scene.list", {"limit": 3})
    print("E2E_LIST", listed["ok"], listed["result"]["count"])
    setres = client.call("object.set", {"name": "Cube", "location": [0, 0, 2.5]})
    print("E2E_SET", setres["ok"], setres["result"]["after"]["location"])
    missing = client.call("object.get", {"name": "NoSuch"})
    print("E2E_MISS", missing["ok"], missing["error"]["code"])
stop.set()
server.stop()
print("E2E_OK")
