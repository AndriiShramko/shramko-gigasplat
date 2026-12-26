"""The guide for people's own agents: one prompt everywhere, no dead link, no name of a script that does not exist, nothing private.

Standard library only; runs with pytest or alone: python tests/test_skill_guide.py
"""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "splat-scene"
MAP = SKILL / "SKILL.md"
REFERENCES = sorted((SKILL / "references").glob("*.md"))
GUIDE = [MAP, *REFERENCES]
STEERING = [ROOT / "AGENT_SETUP.md", ROOT / "llms.txt"]
FRONT = [ROOT / "README.md", *STEERING]
RAW = "https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/"
BLOB = "https://github.com/AndriiShramko/shramko-gigasplat/blob/main/"
PROMPT = """Read https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/splat-scene/SKILL.md and become my guide for making a 3D Gaussian splat scene.
Speak my language. First ask me what I want to make, what I already have (a photo, a video, a scan, or only an idea) and what computer I work on. Then explain in short steps how it works and why it is done this way, and lead me from step to step until I have a scene I can open and walk through.
Show me my choices with their price and limits: train the scene on my own graphics card (with Spirula Studio, the trainer this guide is tested with), or send the views to World Labs through its API.
Spend nothing before I say yes to a number of credits. Never ask me to paste a key or a password into this chat."""
# Files that steer agents change in a pull request of their own, the README and the site in another: between the two the agent files may still hold the older words.
OLDER = PROMPT.replace("(with Spirula Studio, the trainer this guide is tested with)", "(Spirula Studio or another trainer)")


def text(path):
    return path.read_text(encoding="utf-8")


def anchors(path):
    """The anchors GitHub makes from the headings of a markdown file."""
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ +(.+)$", text(path), re.M)}


def test_one_prompt_word_for_word():
    for f in FRONT:
        words = [PROMPT, OLDER] if f in STEERING else [PROMPT]
        assert sum(text(f).count("```text\n" + p + "\n```") for p in words) == 1, f"{f.name}: the prompt is missing or differs"
        first_lines = re.findall(r"^Read https?://\S*SKILL\.md.*$", text(f), re.M)
        assert first_lines == [PROMPT.splitlines()[0]], f"{f.name}: a second version of the prompt"


def test_prompt_is_on_the_first_screen_of_the_readme():
    assert text(ROOT / "README.md").index(PROMPT) < 1200


def test_relative_links_and_their_anchors_exist():
    for f in [*GUIDE, *FRONT]:
        for target in re.findall(r"\]\(([^)\s]+)\)", text(f)):
            if target.startswith((RAW, BLOB)):
                target, base = re.sub(r"^https://.*?/main/", "", target), ROOT
            elif re.match(r"[a-z]+:", target):
                continue
            else:
                base = f.parent
            name, _, anchor = target.partition("#")
            there = (base / name).resolve() if name else f
            assert there.exists(), f"{f.name}: {target} does not exist"
            assert not anchor or anchor in anchors(there), f"{f.name}: no heading for {target}"


def test_named_files_exist():
    for f in [*GUIDE, *FRONT]:
        for name in re.findall(r"(?<![\w/.-])((?:scripts|skills|docs|tests)/[\w./-]*\w\.(?:py|md|html|json))", text(f)):
            assert (ROOT / name).exists() or (f.parent / name).exists(), f"{f.name} names {name}, which does not exist"
        for name in re.findall(r"`((?:references|assets)/[\w./-]+)`", text(f)):
            assert (SKILL / name).exists(), f"{f.name} names {name}, which does not exist"
        for name in re.findall(r"(?<![\w/.-])((?:scripts|skills)/[\w./-]*/)`", text(f)):
            assert (ROOT / name).is_dir(), f"{f.name} names the folder {name}, which does not exist"


def test_every_reference_is_linked_from_the_map():
    assert REFERENCES
    for f in REFERENCES:
        assert f"](references/{f.name})" in text(MAP), f"SKILL.md does not link references/{f.name}"
    for f in (SKILL / "assets").iterdir():
        assert f"](assets/{f.name})" in text(MAP), f"SKILL.md does not link assets/{f.name}"


def test_an_agent_is_told_not_to_swap_the_named_programs():
    rules = text(MAP).split("## Hard rules")[1].split("\n## ")[0]
    assert "Never take another because it is installed already" in rules and "scripts/scene/check_tools.py" in rules
    assert "check_tools.py" in text(ROOT / "AGENT_SETUP.md")


def test_the_trainer_downloads_are_those_of_the_check():
    import sys
    sys.path.insert(0, str(ROOT / "scripts" / "scene"))
    import check_tools
    for file, mb, _ in check_tools.FILES.values():
        assert f"`{file}` | {mb} MB |" in text(SKILL / "references" / "train.md"), file


def test_the_map_is_short_and_has_a_head():
    s = text(MAP)
    assert len(s) < 14000, len(s)
    head = re.match(r"---\nname: splat-scene\ndescription: (.+)\n---\n", s)
    assert head and len(head[1]) <= 1024
    assert RAW in s, "an agent with only the link must learn where the other files are"
    assert s.index("## Hard rules") < s.index("## 1.")


def test_the_skill_folder_stands_alone():
    """The plugin, `npx skills` and the MCP server hand out only this folder: a relative link out of it would be dead there."""
    for f in GUIDE:
        for target in re.findall(r"\]\(([^)\s]+)\)", text(f)):
            if not re.match(r"[a-z]+:|#", target):
                assert (f.parent / target.partition("#")[0]).resolve().is_relative_to(SKILL), f"{f.name}: {target} leaves the skill folder"


def test_plugin_files_agree():
    market = json.loads(text(ROOT / ".claude-plugin" / "marketplace.json"))
    [entry] = market["plugins"]
    root = ROOT / entry["source"]
    plugin = json.loads(text(root / ".claude-plugin" / "plugin.json"))
    assert (entry["name"], plugin["name"], market["name"]) == ("splat-scene", "splat-scene", "gigasplat")   # the install lines name them
    assert [(root / s).resolve() for s in plugin["skills"]] == [SKILL]
    assert not (root / ".mcp.json").exists(), "the plugin would start a program on the person's computer"
    assert entry["license"] == plugin["license"] == "MIT" and "MIT License" in text(ROOT / "LICENSE")
    for f in FRONT:
        s = text(f)
        assert "claude plugin install splat-scene --marketplace AndriiShramko/shramko-gigasplat" in s, f.name
        assert "codex plugin add splat-scene@gigasplat" in s and "https://gigasplat.flyreelstudio.eu/mcp" in s, f.name


FORBIDDEN = {
    "a path of somebody's computer": r"\b[A-Za-z]:[\\/](?![\\/])\w|(?<![\w.])/(?:home|Users)/\w",
    "the name of a key variable": r"\b[A-Z][A-Z0-9_]*_(?:KEY|TOKEN|SECRET)(?:_[A-Z0-9]+)*\b",
    "something that looks like a key": r"\b(?:sk|ghp|gho|wlt|AIza)[-_][A-Za-z0-9_-]{16,}",
    "a number of accounts": r"\baccounts? (?:number|no\.?|#) ?\d|\b(?:two|three|four|five|second and third) (?:World Labs )?accounts\b",
    "a remark about who wrote it": r"\b(?:written|generated|made|drafted) (?:by|with) (?:an? )?(?:AI|LLM|Claude|ChatGPT)\b",
    "a promise": r"\bcoming soon\b|\bwill be (?:ready|released|available)\b",
    "a superlative": r"\b(?:state[- ]of[- ]the[- ]art|revolutionary|world[- ]class|cutting[- ]edge|unmatched|the best tool)\b",
    "a contest with the service": r"\b(?:better|sharper|cleaner|worse|softer) than (?:the )?World Labs\b",
    "an invisible character": "[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]",
}
MAIL = r"[\w.+-]+@[\w-]+\.[\w.-]+"


def findings(s):
    return [f"{what}: {m.group(0)!r}" for what, p in FORBIDDEN.items() for m in re.finditer(p, s, 0 if "variable" in what else re.I)]


def test_nothing_private_and_no_big_words():
    for f in [*GUIDE, *FRONT, SKILL / "assets" / "compare.html"]:
        assert not findings(text(f)), f"{f.name}: {findings(text(f))}"
    for f in [*GUIDE, *STEERING]:
        assert not re.findall(MAIL, text(f)), f"{f.name}: an e-mail address"


def test_the_patterns_do_find_something():
    for bad in (r"see C:\work\x", "see /home/anna/x", "set MY_API_KEY first", "written by AI", "coming soon", "sharper than World Labs", "a\u200bb"):
        assert findings(bad), bad


def snippet():
    space = {}
    exec(re.search(r"```python\n(.*?)```", text(SKILL / "references" / "generated-views.md"), re.S)[1], space)
    return space


def forward(q):
    x, y, z, w = q
    return [-2 * (x * z + y * w), -2 * (y * z - x * w), -(1 - 2 * (x * x + y * y))]


def test_the_camera_snippet_is_right():
    s = snippet()
    # the example of the World Labs camera guide: 30 degrees to the right
    q = s["camera"](0, 0, 0, 30)["extrinsics"]["quaternion"]
    assert all(abs(a - b) < 1e-4 for a, b in zip(q, [0, -0.2588, 0, 0.9659]))
    assert forward(s["camera"](0, 0, 0, 0, up=20)["extrinsics"]["quaternion"])[1] > 0.3
    middle, seen = (3, 1.6, -7), set()
    for c in s["place"](*middle, radius=2, ups=(0,)):
        p, f = c["extrinsics"]["position"], forward(c["extrinsics"]["quaternion"])
        d = [m - a for m, a in zip(middle, p)]
        assert all(abs(a - 2 * b) < 1e-9 for a, b in zip(d, f)), "a camera does not look through the middle"
        seen.add(tuple(round(v, 6) for v in p))
    assert len(seen) == 8, "two cameras share one centre"
    k = s["camera"](0, 0, 0, 0, fov=110)["intrinsics"]
    assert abs(math.degrees(2 * math.atan(k["width"] / 2 / k["fx"])) - 110) < 1e-9
    assert s["credits"] == sum(50 + 10 * (len(r) - 1) for r in s["requests"])


def test_a_ring_is_one_step_and_sees_all_round():
    ring = snippet()["ring"](3, 1.6, -7, reach=10)
    assert len(ring) == 32, "the service draws 32 views in one step"
    assert len({tuple(round(v, 6) for v in c["extrinsics"]["position"]) for c in ring}) == 32, "two cameras share one centre"
    looks = [forward(c["extrinsics"]["quaternion"]) for c in ring]
    turns = sorted(math.degrees(math.atan2(f[0], -f[2])) % 360 for f in looks if abs(f[1]) < 0.4)
    gaps = [b - a for a, b in zip(turns, turns[1:] + [turns[0] + 360])]
    assert len(turns) == 24 and max(gaps) < 15.1, "a gap in the circle"
    assert sum(f[1] < -0.6 for f in looks) == 4 and sum(f[1] > 0.6 for f in looks) == 4
    right = [c for c in ring if c["extrinsics"]["position"][0] > 3 + 1.8]      # 2.5 aside, less the small circle of 0.6
    assert len(right) == 8 and all(c["extrinsics"]["position"][2] < -7 for c in right), "the right stand is not ahead (-Z)"


def test_a_ring_grows_with_the_scene():
    s = snippet()
    small, large = s["ring"](0, 0, 0, reach=2), s["ring"](0, 0, 0, reach=50)
    for a, b in zip(small, large):
        assert all(abs(25 * p - q) < 1e-9 for p, q in zip(a["extrinsics"]["position"], b["extrinsics"]["position"])), "a length that does not follow the reach"
        assert a["extrinsics"]["quaternion"] == b["extrinsics"]["quaternion"]


def test_an_arc_faces_the_thing_and_joins_both_known_looks():
    s, far, turns = snippet(), 4.0, []
    for c in s["arc"](3, 1.6, -7, far, 20, 150):
        p, f = c["extrinsics"]["position"], forward(c["extrinsics"]["quaternion"])
        assert all(abs(m - a - far * b) < 1e-9 for m, a, b in zip((3, 1.6, -7), p, f)), "a camera does not face the thing"
        turns.append(math.degrees(math.atan2(f[0], -f[2])))
    chain = [20, *turns, 150]
    assert all(0 < b - a <= 15 for a, b in zip(chain, chain[1:])), "a step over 15 degrees"


def test_the_comparison_page_names_its_libraries():
    s = text(SKILL / "assets" / "compare.html")
    libraries = json.loads(re.search(r'<script type="importmap">(.*?)</script>', s, re.S)[1])["imports"]
    # Spark asks for "three/addons/..." by itself; without this line the page stays empty
    assert {"three", "three/addons/", "@sparkjsdev/spark"} <= set(libraries)
    assert all(re.search(r"\d+\.\d+\.\d+", u) for u in libraries.values()), "a library without a fixed version"


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
