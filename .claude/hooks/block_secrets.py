"""PreToolUse guard: the agent never reads or uses the Datafordeler key or the Dataforsyningen token.

The keys live in two key files in the user's key folder (KEY_DIR in the user profile, outside the repo; S21c).
Only the user runs commands that need them, through `tools/with_keys.ps1`. This hook blocks (exit code 2) any agent
tool call that would touch them:
- any tool input that names the key folder;
- Read/Edit/Write of a `*.env` file; Grep/Glob whose path, glob or pattern names one or has a wildcard that
  matches a key file name (`*.e?v`, `*.{py,env}`);
- Edit/Write/NotebookEdit whose new text names a key file or the key folder (a test that reads the key and runs
  under the auto-allowed pytest); the hook and settings files are exempt (edits under .claude/ ask the user);
- Bash/PowerShell commands that name a `*.env` file, run `with_keys`, mention the key/token variables, have a
  wildcard matching a key file, or list all environment variables (`Get-ChildItem Env:`, `env`, `os.environ`).
  Commands and new text are also checked with quotes, `+` joins, backticks, carets and `\\` escapes removed.
- Malformed input (not UTF-8 JSON, wrong types) is blocked, never allowed (fails closed; settings.json adds
  `|| exit 2` so a crash or a missing interpreter blocks too).
Limit: a text check cannot see a name built at run time (character codes, string slicing); the real protection is
that the key files are outside the repo. Input: the hook JSON on stdin. Tested in tests/test_secret_guard.py.
"""
import fnmatch
import json
import re
import sys

SECRET_VARS = ("DATAFORDELER_APIKEY", "DATAFORSYNING_TOKEN")
KEY_FILES = ("datafordeler.env", "dataforsyning.env")
KEY_DIR = ".orens-keys"
ENV_FILE = re.compile(r"\.env\b", re.IGNORECASE)          # `datafordeler.env`, `*.env`; not `os.environ`, `env/`
SECRET_VAR = re.compile("|".join(SECRET_VARS), re.IGNORECASE)       # Windows variable names ignore case
WITH_KEYS = re.compile(r"with_keys", re.IGNORECASE)
KEY_DIR_NAME = re.compile(re.escape(KEY_DIR.lstrip(".")), re.IGNORECASE)
KEY_NAME = re.compile("|".join(re.escape(n) for n in KEY_FILES + (KEY_DIR.lstrip("."),)), re.IGNORECASE)
GLOB_TARGETS = KEY_FILES + (".env", "x.env")
MATCH_ALL = {"*", "**", "*.*"}
EXEMPT_FILES = (".claude/hooks/block_secrets.py", ".claude/settings.json")
WRITERS = ("Edit", "Write", "NotebookEdit")
ENV_DUMP = (
    re.compile(r"(?<![$\w{])env:", re.IGNORECASE),                       # PowerShell Env: drive
    re.compile(r"GetEnvironmentVariables\b", re.IGNORECASE),             # .NET, all variables
    re.compile(r"\benviron\b(?!\s*(?:\.get\s*\(|\[))"),                  # os.environ other than one name
    re.compile(r"(?:^|[;&|(\n]|\bcmd(?:\.exe)?\s+/[ck])\s*(?:env|printenv|set|export|declare)\s*(?=$|[;&|>)\n])",
               re.IGNORECASE),                                           # bare env / set / export ...
    re.compile(r"(?:^|[;&|(\n])\s*printenv\b", re.IGNORECASE),
    re.compile(r"\b(?:export\s+-p|declare\s+-[a-z]*[px])\b", re.IGNORECASE),
)
REASON = ("Blocked: the API key and token stay with the user. The user runs commands that need them "
          "(tools/with_keys.ps1); work offline from the key-free cache in out/ and ask the user to run the command.")
BAD_INPUT = "Blocked: the key guard could not read this tool call, so it is not allowed."


def _views(text):
    """The text as given, and with quoting and escapes removed (finding 18: split names)."""
    s = str(text)
    joined = re.sub(r"""(['"])\s*\+?\s*(['"])""", "", s)       # 'a'+'b', "a""b", 'a' 'b'
    unquoted = re.sub(r"""['"`^]""", "", joined)
    unescaped = re.sub(r"(?<=\w)\\(?=\w)", "", unquoted)         # bash `.e\nv`; keeps `.\env\...`
    return s, unquoted, unescaped


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def _any_view(texts, pattern):
    return any(pattern.search(v) for t in texts for v in _views(t))


def _env_path(value):
    return bool(value) and bool(ENV_FILE.search(str(value).replace("\\", "/").rsplit("/", 1)[-1]))


def _expand_braces(p, limit=64):
    m = re.search(r"\{([^{}]*)\}", p)
    if not m:
        return [p]
    out = []
    for alt in m.group(1).split(","):
        out += _expand_braces(p[:m.start()] + alt + p[m.end():], limit)
        if len(out) >= limit:
            break
    return out[:limit]


def _wildcard_hits_key(pattern):
    """True if a glob pattern's last part could match a key file name (`*.e?v`, `*.[e]nv`, `*.{py,env}`)."""
    base = str(pattern).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()
    for p in _expand_braces(base):
        if p in MATCH_ALL or not any(c in p for c in "*?["):
            if ENV_FILE.search(p):
                return True
            continue
        if any(fnmatch.fnmatchcase(t, p) for t in GLOB_TARGETS):
            return True
    return False


def _exempt(path):
    p = str(path or "").replace("\\", "/").lower()
    return any(p == e or p.endswith("/" + e) for e in EXEMPT_FILES)


def _check_command(cmd):
    views = _views(cmd)
    if any(ENV_FILE.search(v) or WITH_KEYS.search(v) or SECRET_VAR.search(v) or KEY_DIR_NAME.search(v)
           for v in views):
        return REASON
    for v in views[1:]:
        if any(p.search(v) for p in ENV_DUMP):
            return REASON
        for token in re.split(r"[\s;|&<>()=,]+", v):
            if any(c in token for c in "*?[") and _wildcard_hits_key(token):
                return REASON
    return None


def check(tool, tool_input):
    """Reason string if the call must be blocked, else None."""
    if tool_input is None:
        tool_input = {}
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        return BAD_INPUT
    if tool in ("Read", "Grep", "Glob") + WRITERS:
        for key in ("file_path", "notebook_path", "path", "glob"):
            if key in tool_input and not isinstance(tool_input[key], str):
                return BAD_INPUT
    strings = list(_strings(tool_input))
    if tool in WRITERS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if _env_path(path) or _any_view([path or ""], KEY_NAME):
            return REASON
        if _exempt(path):
            return None
        return REASON if _any_view(strings, KEY_NAME) else None
    if _any_view(strings, KEY_DIR_NAME):
        return REASON
    if tool == "Read":
        return REASON if _env_path(tool_input.get("file_path")) else None
    if tool in ("Grep", "Glob"):
        fields = [tool_input.get("path"), tool_input.get("glob")]
        if tool == "Glob":
            fields.append(tool_input.get("pattern"))
        return REASON if any(_env_path(f) or _wildcard_hits_key(f) for f in fields if f) else None
    if tool in ("Bash", "PowerShell"):
        cmd = tool_input.get("command", "")
        if not isinstance(cmd, str):
            return BAD_INPUT
        return _check_command(cmd)
    return None


def main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if not isinstance(payload, dict):
            reason = BAD_INPUT
        else:
            reason = check(payload.get("tool_name"), payload.get("tool_input"))
    except Exception:                                          # fail closed on anything unexpected
        reason = BAD_INPUT
    if reason:
        print(reason, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
