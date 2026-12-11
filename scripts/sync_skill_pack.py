"""把仓库 skills/*.md 同步进 DSH 的 bkit-kit 技能包。

为什么需要它：bkit 的分卡是仓库 `skills/` 里的单文件，而 DSH 技能包要求
`members/<name>/SKILL.md` 的目录结构。改卡只改仓库，别改技能包（技能包会被覆盖）。

    python scripts/sync_skill_pack.py                  # 同步到默认位置
    python scripts/sync_skill_pack.py <members 目录>    # 同步到指定位置

默认目标：D:/AItool/DSH-all/.dsh/skills/bkit-kit/members
可用环境变量 DSH_SKILLS_DIR 覆盖（指向 `.../skills`，脚本自动补 bkit-kit/members）。
"""

from __future__ import annotations

import os
import pathlib
import sys

DEFAULT_SKILLS_DIR = pathlib.Path(r"D:/AItool/DSH-all/.dsh/skills")
PACKAGE = "bkit-kit"


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    head = text[3:end].strip()
    body = text[end + 4:].lstrip("\n")
    fields = {}
    for line in head.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields, body


def main() -> int:
    root = pathlib.Path(__file__).resolve().parent.parent
    source = root / "skills"
    if not source.is_dir():
        print(f"ERROR: {source} 不存在")
        return 2
    if len(sys.argv) > 1:
        target = pathlib.Path(sys.argv[1])
    else:
        skills_root = pathlib.Path(os.environ.get("DSH_SKILLS_DIR", DEFAULT_SKILLS_DIR))
        target = skills_root / PACKAGE / "members"
    target.mkdir(parents=True, exist_ok=True)

    written, unchanged, removed = [], [], []
    # `_pack-entry.md` is the package entry template, not a member card.
    sources = sorted(path for path in source.glob("*.md")
                     if not path.name.startswith("_"))
    names = set()
    for path in sources:
        fields, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        name = fields.get("name") or path.stem
        names.add(name)
        destination = target / name / "SKILL.md"
        text = (path.read_text(encoding="utf-8")).rstrip() + "\n"
        if destination.exists() and destination.read_text(encoding="utf-8") == text:
            unchanged.append(name)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
        written.append(name)

    for existing in sorted(target.iterdir()):
        if existing.is_dir() and existing.name not in names:
            import shutil
            shutil.rmtree(existing)
            removed.append(existing.name)

    entry = source / "_pack-entry.md"
    entry_note = "未变"
    if entry.is_file():
        package_entry = target.parent / "SKILL.md"
        entry_text = entry.read_text(encoding="utf-8")
        if not package_entry.exists() or package_entry.read_text(encoding="utf-8") != entry_text:
            package_entry.write_text(entry_text, encoding="utf-8")
            entry_note = "已更新"

    print(f"目标: {target}")
    print(f"入口 SKILL.md: {entry_note}")
    print(f"写入 {len(written)}: {', '.join(written) or '-'}")
    print(f"未变 {len(unchanged)}: {', '.join(unchanged) or '-'}")
    if removed:
        print(f"清除多余 {len(removed)}: {', '.join(removed)}")
    print(f"合计 {len(names)} 张卡")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
