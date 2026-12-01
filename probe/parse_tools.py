
import os, re, json, collections
root = r"C:/Users/28643/AppData/Local/Temp/InfHeartOS_analysis/InfHeartOS/src/studio/agent/tools/blender_scene"
consts = {}
tool_re = re.compile(r'ToolSpec\(\s*name=["\']?([A-Za-z_0-9]+)')
const_re = re.compile(r'^([A-Z][A-Z0-9_]+)\s*=\s*["\']([^"\']+)["\']', re.M)
specs = collections.OrderedDict()
for fn in sorted(os.listdir(root)):
    if not fn.endswith('.py'):
        continue
    text = open(os.path.join(root, fn), encoding='utf-8').read()
    consts.update(dict(const_re.findall(text)))
    for name in tool_re.findall(text):
        resolved = consts.get(name, name)
        specs.setdefault(resolved, []).append(fn.replace('_tools.py', ''))
print(json.dumps({"count": len(specs), "tools": specs}, ensure_ascii=False, indent=1))
