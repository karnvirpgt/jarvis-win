"""Brick 7: local SQLite memory on the Brick 6 daily driver. Earlier brick files stay untouched."""
import os, re, shutil, sqlite3, subprocess, sys, tempfile, threading, time, traceback
from pathlib import Path
import brick5a_power as b5
import brick5b_tray as b5b
import brick6_resilient as b6
from brick3_voice import load_settings, require_mme

ROOT = Path(__file__).resolve().parent
MEMORY_DIR = ROOT / "memory"
HEADER = "# J.A.R.V.I.S. Memory\n\nNo memories stored yet.\n"
BLOCKED = "BLOCKED_SECRET: Never store API keys or passwords in memory."
CATS = ("preference", "project", "hardware", "personal", "general")
_SECRET = re.compile(r"sk-ant-|AIza|ghp_|xai-|password\s*=|api_key\s*=|BEGIN PRIVATE KEY", re.I)
_ASK, _DISPATCH, _ASK_LOCK, STORE = b5.Brain.ask, b5.dispatch, threading.Lock(), None
_RULES = (
    " Memory tools are Tier 1 and run now. Call remember_fact when the user says yaad rakhna or asks you to remember a stable preference, project, hardware, or personal fact. "
    "Call recall_memory when they ask what you remember. Pass query all for the newest. "
    "Call forget_memory to delete one fact. If it lists several keys, ask which one. Do not bulk-delete. "
    "Never store API keys, tokens, passwords, or .env secrets. On BLOCKED_SECRET, refuse and do not retry with the secret."
)
# Block 1 stays cached. Block 2 is the live snapshot and must not carry cache_control.
STATIC_BLOCK = {"type": "text", "text": b5.SYSTEM + _RULES, "cache_control": {"type": "ephemeral"}}
PERSONA = b5.PERSONA + " For yaad rakhna, remember, what do you remember, or forget, always call consult_brain and speak its answer. Never store secrets."
MEM_TOOLS = [
    {"name": "remember_fact", "description": "Tier 1. Upsert one concise fact. Never store secrets.", "input_schema": {"type": "object", "properties": {"key": {"type": "string"}, "fact": {"type": "string"}, "category": {"type": "string"}}, "required": ["key", "fact"]}},
    {"name": "recall_memory", "description": "Tier 1. Search memories. Pass all or empty to list the newest.", "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}},
    {"name": "forget_memory", "description": "Tier 1. Delete one memory by key. If several match, list keys and do not delete.", "input_schema": {"type": "object", "properties": {"key_or_query": {"type": "string"}}, "required": ["key_or_query"]}},
]

def _probe():
    con = sqlite3.connect(":memory:")
    try: con.execute("CREATE VIRTUAL TABLE _p USING fts5(x)"); return True
    except sqlite3.OperationalError: return False
    finally: con.close()

FTS5 = _probe()
def _slug(key):
    return re.sub(r"[^a-z0-9]+", "-", (key or "").strip().lower()).strip("-")[:80]
def _cat(category):
    category = (category or "general").strip().lower()
    return category if category in CATS else "general"
def _atomic(path, text):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="mem-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp): os.remove(tmp)
        raise
def _show(rows):
    if not rows: return "No matching memories."
    return "\n".join(f"{r['key']} [{r['category']}] {r['fact']} (updated {r['updated_at']})" for r in rows)
def _fts_query(text):
    # Quote each token so punctuation or quotes cannot reach the FTS5 parser.
    return " OR ".join(f'"{tok}"' for tok in re.findall(r"\w+", text or "", flags=re.UNICODE)[:12])

class MemoryStore:
    def __init__(self, folder, use_fts=None):
        self.folder = Path(folder); self.folder.mkdir(parents=True, exist_ok=True)
        self.db_path, self.md_path = self.folder / "jarvis_memory.db", self.folder / "MEMORY.md"
        self.fts5, self.lock = (FTS5 if use_fts is None else bool(use_fts) and FTS5), threading.Lock()
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.row_factory, self.db.text_factory = sqlite3.Row, str
        try:
            with self.lock:
                self.db.execute("PRAGMA journal_mode=WAL"); self._schema(); self._write_md()
        except Exception:
            self.db.close(); raise
    def close(self):
        with self.lock:
            try: self.db.close()
            except sqlite3.ProgrammingError: pass
    def _schema(self):
        self.db.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, category TEXT NOT NULL, fact TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        if not self.fts5: self.db.commit(); return
        self.db.executescript(
            "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(key, category, fact, content='memories', content_rowid='id');"
            "CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN INSERT INTO memories_fts(rowid, key, category, fact) VALUES (new.id, new.key, new.category, new.fact); END;"
            "CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN INSERT INTO memories_fts(memories_fts, rowid, key, category, fact) VALUES('delete', old.id, old.key, old.category, old.fact); END;"
            "CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN INSERT INTO memories_fts(memories_fts, rowid, key, category, fact) VALUES('delete', old.id, old.key, old.category, old.fact); INSERT INTO memories_fts(rowid, key, category, fact) VALUES (new.id, new.key, new.category, new.fact); END;"
        )
    def _write_md(self):
        rows = list(self.db.execute("SELECT key, category, fact, updated_at FROM memories ORDER BY category, key"))
        lines = ["# J.A.R.V.I.S. Memory", ""]
        if not rows: lines.append("No memories stored yet.")
        for cat in CATS:
            items = [row for row in rows if row["category"] == cat]
            if not items: continue
            lines += [f"## {cat}", ""] + [f"- **{row['key']}** (updated {row['updated_at']}): {row['fact']}" for row in items] + [""]
        _atomic(self.md_path, "\n".join(lines).rstrip() + "\n")
    def refresh_md(self):
        with self.lock: self._write_md()
    def _recent(self, limit):
        sql = "SELECT key, category, fact, updated_at FROM memories ORDER BY updated_at DESC, id DESC LIMIT ?"
        return [dict(row) for row in self.db.execute(sql, (limit,))]
    def _search(self, query, limit):
        if self.fts5:
            match = _fts_query(query)
            if not match: return []
            sql = "SELECT m.key, m.category, m.fact, m.updated_at FROM memories_fts AS f JOIN memories AS m ON m.id = f.rowid WHERE memories_fts MATCH ? ORDER BY rank LIMIT ?"
            return [dict(row) for row in self.db.execute(sql, (match, limit))]
        tokens = re.findall(r"\w+", query or "", flags=re.UNICODE)[:12]
        if not tokens: return []
        parts, params = [], []
        for tok in tokens:
            parts.append("(key LIKE ? OR category LIKE ? OR fact LIKE ?)"); params.extend([f"%{tok}%"] * 3)
        params.append(limit)
        sql = f"SELECT key, category, fact, updated_at FROM memories WHERE {' OR '.join(parts)} ORDER BY updated_at DESC LIMIT ?"
        return [dict(row) for row in self.db.execute(sql, params)]
    def remember(self, key, fact, category="general"):
        if _SECRET.search(f"{key}\n{fact}\n{category}"): return BLOCKED
        slug, fact, now = _slug(key), " ".join((fact or "").split()), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if not slug: return "Need a short key made of letters or numbers."
        if not fact: return "Need a fact to remember."
        with self.lock:
            self.db.execute("INSERT INTO memories(key, category, fact, created_at, updated_at) VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET category=excluded.category, fact=excluded.fact, updated_at=excluded.updated_at", (slug, _cat(category), fact, now, now))
            self.db.commit(); self._write_md()
        return f"Remembered {slug} [{_cat(category)}]."
    def recall(self, query="", limit=8):
        try: limit = min(20, max(1, int(limit)))
        except (TypeError, ValueError): limit = 8
        text = (query or "").strip()
        with self.lock:
            rows = self._recent(limit) if not text or text.lower() == "all" else self._search(text, limit)
        return _show(rows)
    def forget(self, key_or_query):
        raw = (key_or_query or "").strip()
        if not raw: return "Say which memory to forget."
        with self.lock:
            slug = _slug(raw)
            hit = self.db.execute("SELECT key FROM memories WHERE key=? OR key=?", (slug, raw.lower())).fetchone()
            hits = [dict(hit)] if hit else self._search(raw, 8)
            if len(hits) != 1:
                return f"No memory matched {raw}." if not hits else "Several memories match. Say which key to forget: " + ", ".join(row["key"] for row in hits)
            self.db.execute("DELETE FROM memories WHERE key=?", (hits[0]["key"],)); self.db.commit(); self._write_md()
            return f"Forgot {hits[0]['key']}."
    def prompt_block(self):
        with self.lock: rows = self._recent(15)
        text = "Live memory: none saved yet." if not rows else "Live memory (newest 15):\n" + "\n".join(f"- {r['key']} [{r['category']}] {r['fact']}" for r in rows)
        return text if len(text) <= 1200 else text[:1197] + "..."

def _blocks(store):
    return [STATIC_BLOCK, {"type": "text", "text": store.prompt_block()}]
def _dispatch(name, args):
    args = args or {}
    if STORE is None: return _DISPATCH(name, args)
    if name == "remember_fact": return STORE.remember(str(args.get("key", "")), str(args.get("fact", "")), str(args.get("category") or "general"))
    if name == "recall_memory": return STORE.recall(str(args.get("query", "")), args.get("limit", 8))
    if name == "forget_memory": return STORE.forget(str(args.get("key_or_query", "")))
    return _DISPATCH(name, args)
def _ask(self, request):
    with _ASK_LOCK:
        b5.BRAIN_SYSTEM = _blocks(STORE)
        return _ASK(self, request)
def _install(store):
    global STORE
    STORE = store; b5.PERSONA = PERSONA
    extra = [tool for tool in MEM_TOOLS if tool["name"] not in {item["name"] for item in b5.TOOLS}]
    if extra: b5.TOOLS = [*b5.TOOLS, *extra]
    b5.dispatch, b5.Brain.ask = _dispatch, _ask
def _prepare_memory_file(folder, store=None):
    path = Path(folder) / "MEMORY.md"
    if path.is_file(): return path
    if store is not None: store.refresh_md(); return store.md_path
    _atomic(path, HEADER); return path
def _open_memory():
    store = STORE
    try: os.startfile(os.fspath(_prepare_memory_file(store.folder if store else MEMORY_DIR, store)))
    except Exception: traceback.print_exc()

def _menu(state):
    items = list(b6._menu(state).items)
    items.insert(-1, b5b.pystray.MenuItem("Open Memory File (MEMORY.md)", _open_memory))
    return b5b.pystray.Menu(*items)

def _stamp(path):
    return path.stat().st_mtime_ns if path.exists() else None

def _self_check():
    root, store, like = Path(tempfile.mkdtemp(prefix="jarvis7-")), None, None
    real = {name: _stamp(MEMORY_DIR / name) for name in ("jarvis_memory.db", "MEMORY.md")}
    try:
        assert root.resolve() != MEMORY_DIR.resolve() and FTS5
        folder = root / "db"; store = MemoryStore(folder)
        assert store.fts5 and store.db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal" and store.db.execute("PRAGMA encoding").fetchone()[0].upper() == "UTF-8"
        assert "fts5" in store.db.execute("SELECT sql FROM sqlite_master WHERE name='memories_fts'").fetchone()[0].lower()
        assert store.remember("Fav Drink", "Masala chai, no sugar.", "preference").startswith("Remembered fav-drink")
        assert store.remember("Fav Drink", "Masala chai with ginger.", "preference").startswith("Remembered fav-drink")
        listed = store.recall("all")
        assert listed.count("fav-drink") == 1 and "ginger" in listed and "no sugar" not in listed
        assert "fav-drink" in store.recall('ginger?! "masala"') and store.recall('?! " ()') == "No matching memories."
        md = store.md_path.read_text(encoding="utf-8")
        assert "## preference" in md and "ginger" in md and not list(folder.glob("mem-*.tmp"))
        store.close(); store = MemoryStore(folder)
        assert "ginger" in store.recall("all") and store.forget("fav-drink") == "Forgot fav-drink." and "fav-drink" not in store.md_path.read_text(encoding="utf-8")
        store.remember("alpha-note", "shared token one", "project"); store.remember("beta-note", "shared token one", "hardware")
        many, kept = store.forget("token"), store.recall("all")
        assert many.startswith("Several") and "alpha-note" in many and "beta-note" in many and "alpha-note" in kept and "beta-note" in kept
        assert store.forget("alpha-note") == "Forgot alpha-note." and "alpha-note" not in (left := store.recall("all")) and "beta-note" in left
        before = store.recall("all")
        assert all(store.remember("leak", secret) == BLOCKED for secret in ("sk-ant-12345", "AIzaSyTestKey", "password=123")) and store.recall("all") == before
        for n in range(15): store.remember(f"pad-{n}", "x" * 200, "general")
        blocks = _blocks(store)
        assert blocks[0] is STATIC_BLOCK and blocks[0]["cache_control"] == {"type": "ephemeral"} and "remember_fact" in blocks[0]["text"] and "forget_memory" in blocks[0]["text"]
        assert "cache_control" not in blocks[1] and len(blocks[1]["text"]) <= 1200 and blocks[1]["text"].endswith("...")
        like = MemoryStore(root / "like", use_fts=False)
        assert not like.fts5 and like.remember("note", "plain fact alpha") and "note" in like.recall('plain?! "alpha"')
        assert "memories_fts" not in [row[0] for row in like.db.execute("SELECT name FROM sqlite_master")]
        assert _prepare_memory_file(root / "click").read_text(encoding="utf-8") == HEADER
        proc = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "memory/jarvis_memory.db"], capture_output=True, text=True)
        assert proc.returncode == 0 and proc.stdout.strip() == "memory/jarvis_memory.db", proc.stdout + proc.stderr
        texts = [item.text for item in _menu(b6._state(True)).items]
        assert len(texts) == 9 and texts[4] == "Reconnect Voice Now" and texts[7] == "Open Memory File (MEMORY.md)" and texts[8] == "Exit J.A.R.V.I.S."
        assert {"Toggle Voice (Ctrl+Shift+Space)", "Audio Mode: Speakers (Half-Duplex)", "Audio Mode: Headphones (Full-Duplex)", "Kill / Stop Speech (Double-Esc)", r"Open C:\jarvis-win Folder"} <= set(texts)
        assert PERSONA.startswith(b5.PERSONA) and b5.PERSONA != PERSONA and "yaad rakhna" in PERSONA
    finally:
        for obj in (store, like):
            if obj is not None: obj.close()
        shutil.rmtree(root, ignore_errors=True)
        assert {name: _stamp(MEMORY_DIR / name) for name in real} == real

def _boot():
    key, model, mic_id, speaker_id, guard = load_settings()
    require_mme(mic_id, "Mic", True); require_mme(speaker_id, "Speaker", False)
    store = MemoryStore(MEMORY_DIR); _install(store)
    brain, state = b5.Brain(), b6._state(guard); b5._arm_voice(); b5._start_kill_switch()
    print(f"[MODE] {'Half-Duplex, echo guard ON' if guard else 'Full-Duplex, barge-in ON'}\n[MODEL] {model}\n[BRAIN] {brain.model}")
    print(f"[MEMORY] {'FTS5' if store.fts5 else 'LIKE'} {store.db_path}")
    print("[KILL] Esc twice within 450 ms stops speech and PowerShell.\n[HOTKEY] Ctrl+Shift+Space pauses or resumes the mic.")
    print("[RECONNECT] Live drops wait 2, 4, 8, then 15s. A muted drop waits in STANDBY.")
    state.voice = threading.Thread(target=b6._voice, name="jarvis-voice", daemon=True, args=(state, key, model, mic_id, speaker_id, brain))
    state.voice.start()
    state.hotkeys = b5b.keyboard.GlobalHotKeys({b5b.HOTKEY: lambda: b6.toggle_voice(state, True)}); state.hotkeys.start()
    threading.Thread(target=b6._watch, args=(state,), name="jarvis-icon", daemon=True).start()
    state.icon = b5b.pystray.Icon("jarvis", b5b.draw_icon(b6._color(state)), b6._status_text(state), _menu(state))
    state.icon.run()
    return state

def main():
    argv, state = sys.argv[1:], None
    try:
        if "--check" in argv or "--check-only" in argv:
            _self_check(); b6._self_check(); b5b._self_check(); b5._self_check()
            print("[CHECK] Brick 7, Brick 6, Brick 5B, and Brick 5A passed.")
            if "--check-only" in argv: return
        else:
            print("[START] Daily launch. --check runs the full safety check.")
        state = _boot()
    except KeyboardInterrupt:
        print("\n[STOPPED]")
    finally:
        if state is not None: b6.stop_session(state)

if __name__ == "__main__":
    try: main()
    except Exception:
        traceback.print_exc(); sys.exit(1)
