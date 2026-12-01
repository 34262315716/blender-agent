
import ast, os, json, re
root = r"C:/Users/28643/AppData/Local/Temp/InfHeartOS_analysis/InfHeartOS/src/studio/agent/tools/blender_scene"
consts = {}
mods = {}
for fn in sorted(os.listdir(root)):
    if not fn.endswith('.py'): continue
    src = open(os.path.join(root, fn), encoding='utf-8').read()
    for line in src.splitlines():
        m = re.match(r'^([A-Z][A-Z0-9_]+)\s*=\s*"([^"]+)"', line)
        if m: consts[m.group(1)] = m.group(2)
    tree = ast.parse(src)
    specs = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'ToolSpec':
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            name = None
            if 'name' in kw:
                v = kw['name']
                if isinstance(v, ast.Constant): name = v.value
                elif isinstance(v, ast.Name): name = consts.get(v.id, v.id)
            desc = ''
            if 'description' in kw:
                desc = ''.join(c.value for c in ast.walk(kw['description']) if isinstance(c, ast.Constant) and isinstance(c.value, str))
            params = []
            if 'parameters' in kw and isinstance(kw['parameters'], ast.Dict):
                for k in kw['parameters'].keys:
                    if isinstance(k, ast.Constant): params.append(k.value)
            def lit(key, default=None):
                if key in kw and isinstance(kw[key], ast.Constant): return kw[key].value
                if key in kw and isinstance(kw[key], ast.Name): return consts.get(kw[key].id, kw[key].id)
                return default
            specs.append({"name": name, "desc": desc[:260], "params": params,
                          "action": lit('action'), "requires_window": lit('requires_window', False),
                          "skill": lit('skill',''), "timeout": lit('timeout_seconds', 30.0)})
    if specs: mods[fn.replace('_tools.py','')] = specs
print(json.dumps(mods, ensure_ascii=False, indent=1))
