"""Ported from O-Rens tests/test_secret_guard.py (S1): the same guard file, the same checks, except the parts that
only exist in O-Rens (tools/with_keys.ps1 and its key lock, O-Rens's eval files), and the S50 checks of test code that reads the real key store, which
the guard copied here (an older O-Rens version) does not have yet. The tests live one folder deeper
(prep/tests), so ROOT is two levels up.

Keys stay with the user: the agent's PreToolUse guard (.claude/hooks/block_secrets.py), the permission rules in
.claude/settings.json and tools/with_keys.ps1 (S21c).

Key file and folder names are taken from the guard's constants, never written out: once the guard is active it
blocks edits whose new text names them (finding 18, the test-reads-the-key bypass)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUARD = ROOT / ".claude" / "hooks" / "block_secrets.py"
SETTINGS = ROOT / ".claude" / "settings.json"
FAKE_KEY, FAKE_TOKEN = "fake-datafordeler-key-123", "fake-dataforsyning-token-456"


def _guard():
    spec = importlib.util.spec_from_file_location("block_secrets", GUARD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = _guard()
KF, KT = G.KEY_FILES                      # key file, token file
KD = G.KEY_DIR                            # the key folder in the user profile
VAR_KEY, VAR_TOKEN = G.SECRET_VARS


# --- guard: direct key access (S14) ---

@pytest.mark.parametrize("tool, tool_input", [
    ("Read", {"file_path": f"C:\\repo\\{KF}"}),
    ("Read", {"file_path": KT}),
    ("Grep", {"pattern": "KEY", "path": KF}),
    ("Grep", {"pattern": "x", "glob": "*.env"}),
    ("Glob", {"pattern": "**/*.env"}),
    ("Edit", {"file_path": KF, "old_string": "a", "new_string": "b"}),
    ("Write", {"file_path": "new.env", "content": "x"}),
    ("Bash", {"command": f"cat {KF}"}),
    ("Bash", {"command": f"grep KEY ./{KT}"}),
    ("PowerShell", {"command": f"Get-Content -LiteralPath {KF}"}),
    ("PowerShell", {"command": r".\tools\with_keys.ps1 python tools/s14_vector.py fetch"}),
    ("Bash", {"command": "powershell -File tools/with_keys.ps1 python x.py"}),
    ("PowerShell", {"command": f"$env:{VAR_KEY}"}),
    ("Bash", {"command": f"echo ${VAR_TOKEN}"}),
    ("PowerShell", {"command": f"[Environment]::GetEnvironmentVariable('{VAR_KEY}','User')"}),
    ("Bash", {"command": f"python -c \"import os; print(os.environ['{VAR_KEY}'])\""}),
])
def test_guard_blocks_key_access(tool, tool_input):
    assert G.check(tool, tool_input), (tool, tool_input)


# --- guard: the finding 18 bypasses (S21c criterion 2), one group per bypass ---

@pytest.mark.parametrize("tool, tool_input", [
    ("Grep", {"pattern": "KEY", "glob": "*.e?v"}),
    ("Grep", {"pattern": "KEY", "glob": "*.[e]nv"}),
    ("Grep", {"pattern": "KEY", "glob": "*.{py,env}"}),
    ("Grep", {"pattern": "KEY", "path": "*.e?v"}),
    ("Glob", {"pattern": "**/*.e*"}),
    ("Glob", {"pattern": "*env"}),
    ("Glob", {"pattern": "data*", "path": "."}),
])
def test_guard_blocks_wildcards_that_match_a_key_file(tool, tool_input):
    assert G.check(tool, tool_input), (tool, tool_input)


@pytest.mark.parametrize("tool, command", [
    ("Bash", f'cat {KF[:-2]}""{KF[-2:]}'),
    ("Bash", f"cat '{KF[:-2]}'{KF[-2:]}"),
    ("Bash", f"cat {KF[:-2]}\\{KF[-2:]}"),
    ("PowerShell", f"Get-Content ('{KF[:-2]}' + '{KF[-2:]}')"),
    ("PowerShell", f"gc {KF[:5]}`{KF[5:]}"),
    ("PowerShell", f"& .\\tools\\with_ke''ys.ps1 python x.py"),
    ("PowerShell", f"$env:{VAR_KEY.lower()}"),
    ("Bash", "cat *.e?v"),
    ("PowerShell", "Get-Content *.en[v]"),
    ("Bash", "grep KEY *env"),
])
def test_guard_blocks_split_or_wildcard_names_in_shell_commands(tool, command):
    assert G.check(tool, {"command": command}), command


@pytest.mark.parametrize("tool, tool_input", [
    ("Write", {"file_path": "tests/test_peek.py", "content": f"print(open(r'C:\\Users\\x\\{KD}\\{KF}').read())"}),
    ("Write", {"file_path": "tests/test_peek.py", "content": f"print(open('{KF}').read())"}),
    ("Write", {"file_path": "tests/test_peek.py", "content": f"name = '{KF[:-2]}' + '{KF[-2:]}'"}),
    ("Edit", {"file_path": "tests/test_x.py", "old_string": "a", "new_string": f"Path.home() / '{KD}'"}),
    ("Edit", {"file_path": "tools/x.py", "old_string": "a", "new_string": f"p = '{KT}'"}),
    ("NotebookEdit", {"notebook_path": "x.ipynb", "new_source": f"open('{KF}')"}),
])
def test_guard_blocks_code_that_would_read_a_key_under_pytest(tool, tool_input):
    assert G.check(tool, tool_input), (tool, tool_input)


@pytest.mark.parametrize("tool, tool_input", [
    ("Read", {"file_path": f"C:\\Users\\x\\{KD}\\notes.txt"}),
    ("Glob", {"pattern": "*", "path": f"C:/Users/x/{KD}"}),
    ("Grep", {"pattern": "=", "path": f"~/{KD}"}),
    ("PowerShell", {"command": f"Get-ChildItem $env:USERPROFILE\\{KD}"}),
    ("Bash", {"command": f"ls ~/{KD}"}),
    ("Bash", {"command": f"ls ~/{KD[:4]}''{KD[4:]}"}),
])
def test_guard_blocks_the_key_folder(tool, tool_input):
    assert G.check(tool, tool_input), (tool, tool_input)


@pytest.mark.parametrize("tool, command", [
    ("PowerShell", "Get-ChildItem Env:"),
    ("PowerShell", "gci env:\\ | Out-String"),
    ("PowerShell", "Get-Item env:*KEY*"),
    ("PowerShell", "dir Env:"),
    ("PowerShell", "[Environment]::GetEnvironmentVariables()"),
    ("PowerShell", "cmd /c set"),
    ("Bash", "env"),
    ("Bash", "env | grep -i key"),
    ("Bash", "printenv"),
    ("Bash", "printenv | sort"),
    ("Bash", "set"),
    ("Bash", "export -p"),
    ("Bash", "python -c \"import os; print(os.environ)\""),
    ("Bash", "python -c \"import os; print(dict(os.environ))\""),
    ("PowerShell", "python -c \"import os; [print(k, v) for k, v in os.environ.items()]\""),
])
def test_guard_blocks_listing_all_environment_variables(tool, command):
    assert G.check(tool, {"command": command}), command


@pytest.mark.parametrize("tool, tool_input", [
    ("Read", {"file_path": r"C:\repo\tools\s14_vector.py"}),
    ("Read", {"file_path": ".gitignore"}),
    ("Read", {"file_path": r"C:\repo\.claude\hooks\block_secrets.py"}),
    ("Edit", {"file_path": ".gitignore", "old_string": "*.env", "new_string": "*.env\n"}),
    ("Edit", {"file_path": ".gitignore", "old_string": "eval_*.png", "new_string": "eval_*"}),
    ("Edit", {"file_path": r"C:\repo\.claude\hooks\block_secrets.py", "old_string": "a",
              "new_string": f"KEY_DIR = '{KD}'\nKEY_FILES = ('{KF}', '{KT}')"}),
    ("Write", {"file_path": "src/orens/cli.py", "content": f"key = os.environ.get('{VAR_KEY}')"}),
    ("Grep", {"pattern": "environ", "path": "src"}),
    ("Grep", {"pattern": "def ", "glob": "*.py"}),
    ("Grep", {"pattern": "x", "glob": "*"}),
    ("Glob", {"pattern": "**/*"}),
    ("Glob", {"pattern": "src/**/*.py"}),
    ("Glob", {"pattern": "tests/data/crops/*.{png,pgw}"}),
    ("Bash", {"command": "./env/Scripts/python.exe -m pytest -q"}),
    ("Bash", {"command": "env/Scripts/python.exe tools/s14_vector.py draw"}),
    ("Bash", {"command": "set -e"}),
    ("Bash", {"command": "git add specs/*.md tests/*.py"}),
    ("Bash", {"command": "git status --short"}),
    ("Bash", {"command": "git commit -m \"Fix æøå in the menu\""}),
    ("PowerShell", {"command": "& env\\Scripts\\python.exe -c \"import os; print(os.environ.get('HOME'))\""}),
    ("PowerShell", {"command": r".\env\Scripts\python.exe -m pytest -q tests/test_secret_guard.py"}),
    ("PowerShell", {"command": r"& .\env/Scripts/python.exe -m pytest -q"}),
    ("PowerShell", {"command": "$env:QT_QPA_PLATFORM = 'offscreen'"}),
    ("PowerShell", {"command": "Write-Output ${env:PATH}"}),
])
def test_guard_allows_normal_work(tool, tool_input):
    assert G.check(tool, tool_input) is None, (tool, tool_input)


# --- guard as a hook: exit codes and malformed input ---

def _run_guard(data: bytes):
    return subprocess.run([sys.executable, str(GUARD)], input=data, capture_output=True, timeout=60)


def test_guard_as_hook_exits_2_with_reason_and_0_otherwise():
    blocked = _run_guard(json.dumps({"tool_name": "Read", "tool_input": {"file_path": KF}}).encode())
    assert blocked.returncode == 2 and b"user runs" in blocked.stderr
    allowed = _run_guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}).encode())
    assert allowed.returncode == 0 and allowed.stderr == b""


def test_guard_reads_utf8_input():
    payload = {"tool_name": "Bash", "tool_input": {"command": "git commit -m \"Kort → Hent kort, æøå\""}}
    r = _run_guard(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("data", [
    b"",
    b"not json",
    b"[1, 2]",
    b'{"tool_input": {"command": "git status"}}',
    b'{"tool_name": 3, "tool_input": {}}',
    b'{"tool_name": "Bash", "tool_input": "git status"}',
    b'{"tool_name": "Bash", "tool_input": {"command": ["cat", "x"]}}',
    b'{"tool_name": "Read", "tool_input": {"file_path": 5}}',
    b'{"tool_name": "Bash", "tool_input": {"command": "\xff\xfe"}}',
])
def test_guard_fails_closed_on_malformed_input(data):
    r = _run_guard(data)
    assert r.returncode == 2, (data, r.returncode, r.stderr)
    assert b"Blocked" in r.stderr and b"Traceback" not in r.stderr


def _git_bash():
    git = shutil.which("git")
    if not git:
        return None
    for up in (1, 2):
        cand = Path(git).resolve().parents[up] / "bin" / "bash.exe"
        if cand.exists():
            return str(cand)
    return None


def _hook_command():
    s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return next(h["command"] for e in s["hooks"]["PreToolUse"] for h in e["hooks"] if "block_secrets.py" in h["command"])


HOOK_OK = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}).encode()


def _run_hook(project_dir, data):
    bash = _git_bash()
    if bash is None:
        pytest.skip("Git Bash not found")
    env = dict(os.environ, CLAUDE_PROJECT_DIR=Path(project_dir).as_posix())
    return subprocess.run([bash, "-c", _hook_command()], input=data, env=env, capture_output=True, timeout=60)


def test_hook_command_runs_the_guard_in_the_repo():
    """S31: the hook runs the guard with the checkout's env\\Scripts\\python.exe. A checkout without that folder
    (a git worktree) cannot run it, and the hook then blocks every tool call, as it should (next test); this test
    is skipped there, not failed."""
    if not (ROOT / "env" / "Scripts" / "python.exe").is_file():
        pytest.skip("this checkout has no env\\Scripts\\python.exe (e.g. a git worktree): the hook cannot run "
                    "the guard here and blocks everything, which the next test checks")
    assert _run_hook(ROOT, HOOK_OK).returncode == 0
    bad = json.dumps({"tool_name": "Read", "tool_input": {"file_path": KF}}).encode()
    assert _run_hook(ROOT, bad).returncode == 2


def test_hook_command_blocks_when_the_guard_cannot_run(tmp_path):
    assert _run_hook(tmp_path, HOOK_OK).returncode == 2                 # no env\Scripts\python.exe: block, not allow
    assert _run_hook(tmp_path / "missing", HOOK_OK).returncode == 2     # cd fails: block


# --- settings.json (S21c criteria 1 and 2) ---

def _settings():
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def test_settings_register_the_guard_and_deny_env_reads():
    s = _settings()
    hooks = s["hooks"]["PreToolUse"]
    matcher = next(e["matcher"] for e in hooks if any("block_secrets.py" in h["command"] for h in e["hooks"]))
    for tool in ("Bash", "PowerShell", "Read", "Grep", "Glob", "Edit", "Write", "NotebookEdit"):
        assert tool in matcher.split("|")
    assert _hook_command().rstrip().endswith("|| exit 2")
    assert any(r.startswith("Read(") and ".env" in r for r in s["permissions"]["deny"])
    for tool in ("Read", "Edit"):
        assert f"{tool}(~/{KD}/**)" in s["permissions"]["deny"]
    assert "Bash(./env/Scripts/python.exe -m pytest -q)" in s["permissions"]["allow"]      # existing rules kept
    assert "Edit(./.claude/**)" in s["permissions"]["ask"]


def test_settings_never_allow_git_push():
    """S81 (product owner, 2026-11-29): the git push deny moved from this shared file to the product owner's user
    settings on the PC, so cloud sessions can push their own branches. Security review M3: this file, which also drives
    every PC session, never gets a push allowance."""
    perms = _settings()["permissions"]
    for rule in perms["allow"] + perms.get("ask", []):
        assert "git push" not in rule, rule


DELETE_WORDS = {"rm", "rmdir", "unlink", "del", "erase", "rd", "ri", "remove-item"}


def test_settings_ask_before_every_delete_and_allow_none():
    perms = _settings()["permissions"]
    for rule in ("Bash(rm *)", "Bash(rmdir *)", "Bash(unlink *)",
                 "PowerShell(Remove-Item *)", "PowerShell(rm *)", "PowerShell(del *)", "PowerShell(ri *)",
                 "PowerShell(rd *)", "PowerShell(rmdir *)", "PowerShell(erase *)"):
        assert rule in perms["ask"], rule
    for rule in perms["allow"]:
        inner = rule.split("(", 1)[1].rstrip(")") if "(" in rule else ""
        first = inner.split()[0].lower() if inner.split() else ""
        assert first not in DELETE_WORDS, rule
    assert "Bash(git rm *)" in perms["allow"] and "PowerShell(git rm *)" in perms["allow"]
