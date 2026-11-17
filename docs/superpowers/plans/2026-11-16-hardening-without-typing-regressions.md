# Hardening Without Typing Regressions — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the data-loss, crash and hygiene flaws found in the 2026-11-16 audit while making it mechanically impossible to merge a change that makes typing feel slower.

**Architecture:** Phase 0 builds a "typing contract": deterministic tests plus a benchmark that pin how much work one keystroke is allowed to cause. Every later task must pass that contract unchanged. Later phases then fix crash handling, storage safety, dead power code, and project gates, in order of user risk. Anything that needs new product design is listed under Deferred and gets its own spec.

**Tech Stack:** Python 3.12, Pillow, PyYAML, pytest, mypy, ruff, systemd. No new runtime dependencies.

**Spec:** None. This plan implements the audit findings summarised in "Background" below; the design decisions are recorded in each task.

## Background (audit findings this plan fixes)

| # | Finding | Where | Task |
|---|---------|-------|------|
| F1 | Crash exits 0, unit has `Restart=on-failure`, so the service never restarts | `main.py:55-61` | 3 |
| F2 | Input path unguarded: an `OSError` in Ctrl+N / open / USB export leaves the main loop | `app.py:270`, `:442`, `:479`, `:497` | 3 |
| F3 | Rename, move, save-as overwrite an existing document silently | `file_manager.py:176-189`, `app.py:502` | 4 |
| F4 | Delete is a permanent `unlink` | `file_manager.py:191-199` | 5 |
| F5 | Atomic write never fsyncs the directory; recovery compares mtimes on a device with no RTC | `file_manager.py:24-48`, `:109-116` | 6 |
| F6 | Autosave is timer-only (90 s) and runs `fsync` on the main thread | `file_manager.py:128-135` | 7 |
| F7 | Sleep tiers 2 and 3 cannot work on the target and leave inconsistent state | `app.py:802-849` | 8 |
| F8 | `_display_sleeping` check-then-set races the keyboard thread | `app.py:307-312`, `:787-793` | 8 |
| F9 | Config validation only warns; defaults disagree; font choice not persisted | `config.py`, `app.py:540` | 9 |
| F10 | mypy 24 errors, ruff 35 errors, no CI, no LICENSE, coverage floor 0 | repo | 10, 11 |
| F11 | Overlay results are untyped dicts; `App` reaches into private members | `app.py:490-586` | 12 |
| F12 | Word count re-scans the whole document on every keystroke | `document.py:76-80` | 13 |

## Global Constraints

- Activate the venv first: `source venv/bin/activate`. Pure Python 3.12, no node.
- Display is 800×480, 1-bit. No grayscale path.
- Tests run on desktop with no Pi hardware. Hardware code stays behind `is_pi` checks or caught exceptions.
- Never use `rm -rf`. Never delete or overwrite a file under `~/Documents/writer-deck` or `~/.config/writer-deck` from a test; tests use `tmp_path` and a monkeypatched `HOME`.
- systemd unit directives change only in the template `writer-deck.service`.
- **Hot-path files are frozen.** Do not edit these without the supervisor's written go-ahead in the task: `writerdeck/display/driver.py`, `writerdeck/display/renderer.py`, `writerdeck/display/glyph_cache.py`, `writerdeck/display/refresh_manager.py`, `writerdeck/utils/text_wrapper.py`, and the method `App._render_and_refresh`. If a lint or type fix lands in one of them, use the smallest possible edit and run the benchmark before and after.
- **The typing contract is read-only after Task 2** (single exception: Task 7 step 5). Never edit `tests/test_typing_contract.py`, `tests/typing_harness.py`, or `docs/perf/baseline-desktop.json` to make a task pass. If a contract test fails, stop and report to the supervisor with the numbers.
- No task may add blocking I/O (file write, `fsync`, subprocess, socket) to the path between a keypress and its `display_partial` call.
- Do not deploy to the Pi. Deploys happen only when the user asks.
- One commit per task, conventional-commit subject, ending with `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>` (or the implementing model's own line).

## Task Gate (run at the end of every task from Task 2 onward)

```bash
source venv/bin/activate
python -m pytest -q --no-cov                      # all pass
python -m pytest -q --no-cov tests/test_typing_contract.py   # all pass, file unmodified
python tools/bench_typing.py --compare docs/perf/baseline-desktop.json   # exit 0
git diff --stat HEAD -- tests/test_typing_contract.py tests/typing_harness.py docs/perf/baseline-desktop.json   # empty
```

From Task 10 onward the gate is `scripts/check.sh` plus the benchmark line.

The implementer pastes the output of these commands into the task report. The supervisor re-runs them before approving.

## Supervision Protocol

- Implementer: a Sonnet subagent per task, given only that task's section plus Global Constraints and Task Gate.
- Supervisor (the session model): reads the diff, re-runs the Task Gate, checks that no frozen file changed without approval, and approves or sends back. The supervisor never accepts a report without the gate output.
- Escalate to the supervisor, do not improvise, when: a contract test fails; a step's "expected on master" result is not what you see; a fix seems to need a frozen file; a task turns out to need a decision the plan does not make.
- Phase gates (after Tasks 2, 7, 9, 13) need the user: deploy with `enable_perf_metrics: true`, run the typing script in `docs/perf/README.md`, compare against `docs/perf/pi-baseline.md`. No phase is called done on desktop numbers alone.

## Review Focus

1. Disk full while typing: typing keeps working, a status message appears, nothing crashes (Task 3 step 3, Task 7 step 2).
2. Power cut during a save: the document on disk is either the complete old text or the complete new text (Task 6 step 1).
3. Shutdown (SIGTERM, low battery) while a background write is queued: the newest text is on disk afterwards (Task 7 step 2).
4. Rename to a name that exists under the other suffix (`notes.md` exists, renaming `draft.txt` to `notes`): refused (Task 4 step 1).
5. A trashed document must not come back as "most recent document" on next boot, and a document in a subfolder must trash correctly (Task 5 step 1).

---

## Phase 0 — Typing contract

### Task 1: Typing harness and contract tests

**Files:**
- Create: `tests/typing_harness.py`
- Create: `tests/test_typing_contract.py`

**Interfaces:**
- Produces (used by Task 2 and by every later task's gate):

```python
class RecordingDriver:            # satisfies DisplayDriver
    calls: list[tuple[str, bytes, int]]   # (kind, image bytes, thread ident); kind in {"full","clean","partial"}
    def kinds(self) -> list[str]: ...

def make_app(docs_dir: Path, text: str = "", mode: str = "distraction_free",
             overrides: dict | None = None) -> tuple[App, RecordingDriver]: ...
def press(app: App, action: KeyAction, char: str = "") -> None: ...
def type_text(app: App, s: str) -> None: ...
def dirty_rows(prev: bytes, new: bytes) -> int: ...
def long_document(lines: int, seed: int = 0) -> str: ...
```

- [ ] **Step 1: Write `tests/typing_harness.py`**

  - `make_app` patches `writerdeck.core.app.get_config`, `detect_platform` and `create_driver` the same way `tests/test_app.py:46-56` does, with `keyboard_input: "stdin"`, `enable_battery_monitor: False`, all `sleep_tiers` 0, `display_idle_sleep_seconds: 0`, `display_screensaver_seconds: 0`, `documents_dir` = `docs_dir`, `mode_order` starting with `mode`. It does not call `app.run()`. It loads `text` with `app._doc.load(text, "contract")`, moves the cursor to the end of the document, marks the doc dirty by inserting and deleting one character, calls `app._mode.on_enter()` and `app._render_and_refresh(force_full=True)`, then clears `driver.calls`.
  - `press` mirrors one iteration of the main loop for one key: `app._on_any_key()`, `changed = app._handle_action(action, char)`, `app._file_mgr.maybe_autosave(app._doc)`, and if `changed` then `app._render_and_refresh()`. The harness config sets `autosave_interval_seconds: 9999`, so on master the autosave call is a no-op; Task 7 changes that (see there).
  - `RecordingDriver.display_*` store `image.convert("1").tobytes()` (100 bytes per row, 480 rows).
  - `dirty_rows` returns the second element of `compute_dirty_bands(prev, new, 480, 100)` from `writerdeck.display.driver`.
  - `long_document` builds deterministic prose: `lines` paragraphs of 8–40 words from a fixed 200-word list using `random.Random(seed)`.
  - Tests that use the harness take `tmp_path` and `monkeypatch`, and set `HOME` to `tmp_path` before `make_app` so the session ledger never touches the real home.

- [ ] **Step 2: Write `tests/test_typing_contract.py`**

```python
def test_steady_typing_is_all_partial(app_factory):
    app, drv = app_factory(text=long_document(50))
    type_text(app, "the quick brown fox jumps over the lazy dog ")
    assert drv.kinds() == ["partial"] * 44

def test_keystroke_dirties_only_the_cursor_line(app_factory):
    app, drv = app_factory(text="short line")
    type_text(app, "a")
    before = drv.calls[-1][1]
    type_text(app, "b")
    assert dirty_rows(before, drv.calls[-1][1]) <= 48

def test_keystroke_never_writes_to_disk_on_main_thread(app_factory, monkeypatch):
    # patch os.fsync with a recorder of threading.get_ident()
    app, drv = app_factory(text=long_document(50))
    type_text(app, "hello world " * 10)
    assert main_thread_ident not in fsync_threads

def test_work_per_keystroke_is_bounded_on_long_document(app_factory, monkeypatch):
    # wrap writerdeck.utils.text_wrapper._wrap_single_line with a call counter
    app, drv = app_factory(text=long_document(3000))
    type_text(app, "warm")
    counter.reset()
    type_text(app, "x")
    assert counter.calls <= 2

@pytest.mark.parametrize("mode", ["distraction_free", "dashboard", "typewriter"])
def test_every_mode_types_with_partials(app_factory, mode):
    app, drv = app_factory(text=long_document(50), mode=mode)
    type_text(app, "abcdefghij")
    assert "full" not in drv.kinds() and "clean" not in drv.kinds()
```

  `app_factory` is a fixture in the same file that sets `HOME` and calls `make_app(tmp_path / "docs", ...)`.

- [ ] **Step 3: Run on unmodified master**

  Run: `python -m pytest -q --no-cov tests/test_typing_contract.py -v`
  Expected: all pass. These tests describe current behaviour. If one fails, do not change application code and do not loosen the bound: report the test name and the observed value to the supervisor, who decides the bound.

- [ ] **Step 4: Commit** — `test: add typing contract harness and tests`

### Task 1b: Wrap cache must not thrash on long documents

Found by Task 1's contract: `writerdeck/utils/text_wrapper.py:59-60` clears the whole `_wrap_cache` whenever it holds 2000 entries. A document with more than 2000 distinct non-empty lines therefore re-wraps every line on every keystroke (measured: 3000 `_wrap_single_line` calls for one key on a 3000-line document).

`text_wrapper.py` is a frozen hot-path file; this task is the supervisor's written go-ahead to edit `wrap_lines` and the cache constant only. Do not touch `_wrap_single_line`, `_break_word`, `_text_width` or `_char_width_cache`.

**Files:**
- Modify: `writerdeck/utils/text_wrapper.py` (`wrap_lines`, new constant)
- Modify: `writerdeck/utils/CLAUDE.md:8` (the "bounded to 2000 entries" sentence)
- Test: `tests/test_text_wrapper.py`

**Interfaces:**
- Produces: module constant `_WRAP_CACHE_MIN = 4096` in `text_wrapper.py`. `wrap_lines` signature and return value are unchanged.

- [ ] **Step 1: Write the failing tests** (in `tests/test_text_wrapper.py`, using the existing `isolate_wrap_cache` fixture pattern)

```python
def test_large_document_is_not_rewrapped_on_next_call(monkeypatch):
    lines = [f"line number {i} with some words" for i in range(3000)]
    wrap_lines(lines, 0, 0, "Hack", 14, 784)
    # wrap text_wrapper._wrap_single_line with a call counter (wraps the real function)
    wrap_lines(lines, 0, 0, "Hack", 14, 784)
    assert counter.calls == 0

def test_editing_one_line_of_a_large_document_rewraps_only_that_line(monkeypatch):
    lines = [f"line number {i} with some words" for i in range(3000)]
    wrap_lines(lines, 0, 0, "Hack", 14, 784)
    lines[1500] += "x"
    # counter as above
    wrap_lines(lines, 1500, 0, "Hack", 14, 784)
    assert counter.calls == 1

def test_cache_stays_bounded_under_many_edits():
    lines = ["a stable line", "edited "]
    for i in range(3 * _WRAP_CACHE_MIN):
        lines[1] = f"edited {i}"
        wrap_lines(lines, 1, 0, "Hack", 14, 784)
    assert len(_wrap_cache) <= _WRAP_CACHE_MIN

def test_prune_keeps_the_current_document(monkeypatch):
    lines = ["a stable line", "edited "]
    for i in range(_WRAP_CACHE_MIN + 5):
        lines[1] = f"edited {i}"
        wrap_lines(lines, 1, 0, "Hack", 14, 784)
    # counter as above
    wrap_lines(lines, 1, 0, "Hack", 14, 784)
    assert counter.calls == 0
```

- [ ] **Step 2: Run them** — `python -m pytest -q --no-cov tests/test_text_wrapper.py`. Expected: the first, second and (depending on timing of the clear) fourth FAIL; `_WRAP_CACHE_MIN` import fails until Step 3.

- [ ] **Step 3: Implement in `wrap_lines`**

  - Remove the `if len(_wrap_cache) >= 2000: _wrap_cache.clear()` lines. A cache miss now only computes and stores.
  - After the loop over `doc_lines` (still inside the `perf.time("wrap_lines")` block), prune when the cache has outgrown the document:

```python
limit = max(_WRAP_CACHE_MIN, 2 * len(doc_lines))
if len(_wrap_cache) > limit:
    live = {(line, font_family, font_size, max_width_px) for line in doc_lines if line}
    for key in [k for k in _wrap_cache if k not in live]:
        del _wrap_cache[key]
```

  Why this shape: no extra work on a cache hit (the per-keystroke path stays exactly as cheap as today); the prune is O(document) but runs at most once per `limit - live` new entries, and it never evicts a line of the document being wrapped, so it cannot thrash. Do not replace it with LRU bookkeeping on hits.
  - `clear_wrap_cache()` is unchanged.

- [ ] **Step 4: Run** — `python -m pytest -q --no-cov tests/test_text_wrapper.py tests/test_typing_contract.py`. Expected: all PASS, including `test_work_per_keystroke_is_bounded_on_long_document`. Report the measured `_wrap_single_line` call count for that contract test.

- [ ] **Step 5: Update `writerdeck/utils/CLAUDE.md:8`** — replace "bounded to 2000 entries" with a description of the new rule (pruned to the current document's lines once it exceeds `max(4096, 2 × document lines)`).

- [ ] **Step 6: Full suite, then commit** — `python -m pytest -q --no-cov` all pass, output with no new warnings; commit `perf: stop wrap cache from thrashing on documents over 2000 lines`.

### Task 2: Benchmark, baselines and the Pi protocol

**Files:**
- Create: `tools/bench_typing.py`
- Create: `docs/perf/baseline-desktop.json`
- Create: `docs/perf/README.md`
- Create: `docs/perf/pi-baseline.md` (template with empty table)
- Test: `tests/test_bench_typing.py`

**Interfaces:**
- Consumes: `make_app`, `press`, `long_document`, `RecordingDriver` from Task 1.
- Produces: `python tools/bench_typing.py [--keys 300] [--json OUT] [--compare BASELINE] [--tolerance 0.25]`. Exit 0 on pass, 1 on regression.

- [ ] **Step 1: Write the failing test**

```python
def test_compare_flags_regression():
    base = {"distraction_free/2000": {"p50_ms": 2.0, "p95_ms": 4.0}}
    slow = {"distraction_free/2000": {"p50_ms": 2.1, "p95_ms": 9.0}}
    assert compare(base, slow, tolerance=0.25) == ["distraction_free/2000"]

def test_compare_ignores_noise_under_two_ms():
    base = {"distraction_free/100": {"p50_ms": 0.5, "p95_ms": 1.0}}
    now = {"distraction_free/100": {"p50_ms": 0.6, "p95_ms": 2.5}}
    assert compare(base, now, tolerance=0.25) == []
```

- [ ] **Step 2: Run it** — `python -m pytest -q --no-cov tests/test_bench_typing.py`; expected: FAIL, `compare` not defined.

- [ ] **Step 3: Implement `tools/bench_typing.py`**

  - Cases: each mode in (`distraction_free`, `dashboard`, `typewriter`) × document size in (100, 2000, 10000) lines, plus one case `distraction_free/long-line`: a single 1,300-character paragraph. Case key format `"<mode>/<size>"`.
  - Per case: build the app with the harness in a temp dir with `HOME` redirected, type 20 warm-up keys, then time `press()` for `--keys` characters cycling through `"the quick brown fox "` with `time.perf_counter()`. Report `p50_ms`, `p95_ms`, `max_ms`.
  - `compare(baseline: dict, current: dict, tolerance: float) -> list[str]` returns case keys where `current p95 > baseline p95 * (1 + tolerance)` **and** `current p95 - baseline p95 > 2.0` ms.
  - Print a table. With `--compare`, print each regressed case and exit 1.
  - Insert the repo root in `sys.path` the way `tools/render_screens.py:44` does.

- [ ] **Step 4: Record the desktop baseline**

  Run: `python tools/bench_typing.py --json docs/perf/baseline-desktop.json`, three times; keep the run with the median `distraction_free/2000` p95. Then `python tools/bench_typing.py --compare docs/perf/baseline-desktop.json` must exit 0 twice in a row. If it is flaky at 25%, report to the supervisor instead of raising the tolerance.

- [ ] **Step 5: Write `docs/perf/README.md`**

  Contents: what the contract tests assert; how to run the benchmark; the rule that baselines change only by supervisor decision with the reason written in the commit message; and the Pi protocol: set `enable_perf_metrics: true` in the config the `current/` symlink resolves to, restart, type the fixed passage (include a 120-word passage in the file) once in each mode into a document made from `tools/bench_typing.py --dump-doc 2000` (add this flag: writes the 2,000-line document to stdout), then copy the three `PerfMetrics summary` blocks from the log into the table in `docs/perf/pi-baseline.md`. A phase passes on the Pi when `total_frame` p50 and p95 are within 10% of the baseline row for each mode and the user reports no change in feel.

- [ ] **Step 6: Task Gate, then commit** — `test: add typing benchmark, desktop baseline and Pi protocol`

**Phase 0 gate (user):** record the Pi baseline in `docs/perf/pi-baseline.md` on current master before Phase 1 starts.

---

## Phase 1 — The device must not die

### Task 3: Correct exit code and a guarded input path

**Files:**
- Modify: `main.py:40-61`
- Modify: `writerdeck/core/app.py:265-272` (the drain loop) and add `_dispatch`
- Modify: `writerdeck/utils/usb_export.py:35-52`
- Test: `tests/test_main.py`, `tests/test_app.py`, `tests/test_usb_export.py`

**Interfaces:**
- Produces: `App._dispatch(self, action: KeyAction, char: str) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_main.py
def test_unhandled_exception_exits_nonzero(...):   # App.run raises RuntimeError
    with pytest.raises(SystemExit) as e: main()
    assert e.value.code == 1
def test_keyboard_interrupt_exits_zero(...):       # App.run raises KeyboardInterrupt
    assert e.value.code == 0
def test_clean_return_exits_zero(...):
    assert e.value.code == 0

# tests/test_app.py
def test_dispatch_survives_oserror_and_keeps_text(app):
    app._doc.insert("unsaved words")
    app._file_mgr.force_autosave = MagicMock(side_effect=OSError(28, "No space left"))
    assert app._dispatch(KeyAction.NEW_DOC, "") is True
    assert app._doc.text == "unsaved words"
    assert app._status.current == "Action failed — text kept"

def test_dispatch_survives_usb_copy_error(app):   # export_documents raises OSError
    assert app._dispatch(KeyAction.EXPORT_USB, "") is True

# tests/test_usb_export.py
def test_export_syncs_after_copy(tmp_path, monkeypatch):   # os.sync patched
    assert sync_calls == 1
```

- [ ] **Step 2: Run them** — expected: FAIL (`_dispatch` missing, exit code 0, no sync).

- [ ] **Step 3: Implement**

  - `main.py`: track `exit_code = 0`; the `except Exception` branch sets `exit_code = 1`; `sys.exit(exit_code)`. `KeyboardInterrupt` stays 0. Nothing else changes.
  - `App._dispatch`: calls `self._handle_action(action, char)`; on any `Exception` it logs with `logger.exception`, calls `self._status.show("Action failed — text kept")`, `self._refresh.request_full()`, and returns `True`. The drain loop in `run()` calls `_dispatch` instead of `_handle_action`. `_handle_action` itself is unchanged, so `tests/typing_harness.py` still measures the same path.
  - `export_documents`: call `os.sync()` once after the copy loop.

- [ ] **Step 4: Run** — `python -m pytest -q --no-cov tests/test_main.py tests/test_app.py tests/test_usb_export.py`; expected: PASS.

- [ ] **Step 5: Task Gate, then commit** — `fix: exit non-zero on crash and guard the input path`

---

## Phase 2 — Words are never lost

### Task 4: No silent overwrite

**Files:**
- Modify: `writerdeck/utils/file_manager.py` (`rename`, new `exists`)
- Modify: `writerdeck/modes/file_picker.py:193-212` and the move handler near `:266`
- Modify: `writerdeck/core/app.py:411-417`, `:423`, `:502-513`
- Test: `tests/test_file_manager.py`, `tests/test_overlays.py`, `tests/test_app.py`

**Interfaces:**
- Produces: `FileManager.exists(self, name: str) -> bool` — true if `name` exists under any suffix in `_DOC_SUFFIXES`. `FileManager.rename` raises `FileExistsError` when `exists(new_name)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_rename_refuses_existing_target(fm):        # a.txt and b.txt exist
    with pytest.raises(FileExistsError): fm.rename("a", "b")
    assert (docs / "b.txt").read_text() == "B"
def test_rename_refuses_target_under_other_suffix(fm):   # draft.txt, notes.md
    with pytest.raises(FileExistsError): fm.rename("draft", "notes")
def test_picker_rename_collision_stays_open_with_message(picker):
    # rename callback raises FileExistsError
    assert result is None
    assert any("Name already exists" in line for line in picker.render(frame).text_lines)
def test_save_as_existing_name_does_not_overwrite(app):
    # doc "old" on disk with text "OLD"; current unsaved doc text "NEW"; overlay returns save_as "old"
    assert (docs / "old.txt").read_text() == "OLD"
    assert isinstance(app._overlay, SaveNameOverlay)
    assert app._status.current == "Name already exists"
```

- [ ] **Step 2: Run them** — expected: FAIL.

- [ ] **Step 3: Implement**

  - `FileManager.exists` and the `FileExistsError` in `rename` (check before any filesystem change).
  - File picker rename and move handlers catch `FileExistsError`, stay in their current sub-mode, and set `self._error = "Name already exists"`, which `render` appends to the prompt lines; any next key clears it.
  - `App._handle_action`: set `self._overlay = None` **before** calling `_handle_overlay_result`, so a handler can open a new overlay.
  - `save_as` branch: if `self._file_mgr.exists(new_name)` then show `"Name already exists"`, reopen `SaveNameOverlay(new_name)`, and return without changing `self._doc.name`.
  - Replace `self._file_mgr._doc_path(self._doc.name).exists()` at `app.py:423` with `self._file_mgr.exists(self._doc.name)`.

- [ ] **Step 4: Run** — expected: PASS.
- [ ] **Step 5: Task Gate, then commit** — `fix: refuse rename, move and save-as onto an existing document`

### Task 5: Trash instead of delete

**Files:**
- Modify: `writerdeck/utils/file_manager.py` (`delete`, `most_recent_document`)
- Modify: `writerdeck/utils/usb_export.py`
- Modify: `USER_GUIDE.md` (one paragraph: where deleted documents go)
- Test: `tests/test_file_manager.py`, `tests/test_usb_export.py`

**Interfaces:**
- Produces: `FileManager.delete(name)` moves `<docs>/<name><suffix>` to `<docs>/.trash/<flat>.<time_ns><suffix>`, where `<flat>` is `name` with `/` replaced by `__`. A sidecar autosave moves alongside as `<flat>.<time_ns><suffix>.autosave`. Constant `TRASH_KEEP = 50`.

- [ ] **Step 1: Write the failing tests**

```python
def test_delete_moves_to_trash(fm):
    fm.delete("a")
    assert not (docs / "a.txt").exists()
    assert [p.read_text() for p in (docs / ".trash").glob("a.*.txt")] == ["A"]
def test_delete_nested_document(fm):                 # projects/novel.md
    assert len(list((docs / ".trash").glob("projects__novel.*.md"))) == 1
def test_trash_is_not_most_recent(fm):               # only doc is deleted
    assert fm.most_recent_document() is None
def test_trash_is_pruned_to_newest_50(fm):           # 55 deletes
    assert len(list((docs / ".trash").glob("*.txt"))) == 50
def test_deleting_same_name_twice_keeps_both(fm):
    assert len(list((docs / ".trash").glob("a.*.txt"))) == 2
def test_export_skips_trash(tmp_path):
    assert not (usb / "writer-deck" / ".trash").exists()
```

- [ ] **Step 2: Run them** — expected: FAIL.

- [ ] **Step 3: Implement**

  `delete` uses `Path.rename` into `.trash` (same filesystem, atomic). Pruning sorts by the `time_ns` field in the file name, not by mtime, and removes only regular files directly inside `.trash` with `unlink`. `most_recent_document` and `export_documents` skip any path with a component starting with `.`. There is no restore UI in this plan; the user guide says trashed files can be copied back over SSH.

- [ ] **Step 4: Run** — expected: PASS.
- [ ] **Step 5: Task Gate, then commit** — `feat: move deleted documents to a pruned trash folder`

### Task 6: Durable writes and clock-free recovery

**Files:**
- Create: `writerdeck/utils/atomic.py`
- Modify: `writerdeck/utils/file_manager.py:24-48` (remove `_atomic_write`), `:101-126` (`load`)
- Modify: `writerdeck/core/session.py:118-145` (`_save_ledger`)
- Test: `tests/test_atomic.py`, `tests/test_file_manager.py`

**Interfaces:**
- Produces: `atomic_write_text(path: Path, content: str) -> None` in `writerdeck/utils/atomic.py`. Used by Task 7 and Task 9.

- [ ] **Step 1: Write the failing tests**

```python
def test_writes_content(tmp_path): ...
def test_failed_rename_leaves_original_and_no_temp(tmp_path, monkeypatch):
    # target holds "old"; os.rename raises OSError
    assert target.read_text() == "old"
    assert list(tmp_path.glob("*.tmp")) == []
def test_fsyncs_file_then_directory(tmp_path, monkeypatch):
    # record os.fsync calls; the second fd must refer to tmp_path (compare os.fstat(fd).st_ino)
    assert len(fsync_calls) == 2
def test_load_prefers_autosave_even_when_older(fm):
    # a.txt = "saved", a.autosave = "recovered", autosave mtime set 1 hour EARLIER via os.utime
    fm.load("a", doc)
    assert doc.text == "recovered" and doc.dirty is True
```

- [ ] **Step 2: Run them** — expected: FAIL.

- [ ] **Step 3: Implement**

  - `atomic_write_text`: temp file in the target's directory, write, `fsync`, close, `os.rename`, then open the directory with `os.open(dir, os.O_RDONLY)`, `fsync` it, close. Same cleanup-on-failure behaviour as today's `_atomic_write`.
  - `file_manager.py` and `session.py` both call it; delete both hand-rolled copies.
  - `FileManager.load`: if the autosave file exists, load it and mark the doc dirty, regardless of mtimes. Reason, to be written as a comment: `save()` deletes the autosave, so any autosave that exists was written after the last explicit save; mtimes are unreliable because the Pi has no RTC.

- [ ] **Step 4: Run** — expected: PASS. Update any existing test that asserted the mtime rule; list those tests in the report.
- [ ] **Step 5: Task Gate, then commit** — `fix: fsync directory on save and drop mtime-based recovery`

### Task 7: Autosave on pause, off the main thread

This is the task most able to hurt typing feel. The supervisor reviews it line by line.

**Files:**
- Create: `writerdeck/utils/background_writer.py`
- Modify: `writerdeck/core/document.py` (`dirty` becomes a property, new `revision`)
- Modify: `writerdeck/utils/file_manager.py` (`maybe_autosave`, `force_autosave`, `save`, new `close`)
- Modify: `writerdeck/core/app.py:274-281`, `:294`, `_do_shutdown`
- Modify: `writerdeck/core/config.py`, `config_default.yaml`
- Test: `tests/test_background_writer.py`, `tests/test_file_manager.py`, `tests/test_document.py`, `tests/test_app.py`

**Interfaces:**
- Consumes: `atomic_write_text` (Task 6).
- Produces:

```python
class BackgroundWriter:
    def submit(self, path: Path, content: str) -> None   # latest wins; never blocks on I/O
    def flush(self, timeout: float = 5.0) -> bool        # True when nothing is pending or in flight
    def take_error(self) -> OSError | None               # returns and clears the last write error
    def stop(self) -> None                               # flush, then end the thread

Document.revision: int        # +1 every time dirty is set to True
FileManager.maybe_autosave(self, doc: Document, idle_secs: float, now: float | None = None) -> None
FileManager.force_autosave(self, doc: Document) -> None    # synchronous; raises OSError on failure
FileManager.take_autosave_error(self) -> OSError | None
FileManager.close(self) -> None
Config.autosave_idle_seconds -> float                      # default 2.0, schema range (0.5, 60)
```

  `autosave_interval_seconds` default changes from 90 to 30 and now means "maximum time between autosaves while typing without a pause".

- [ ] **Step 1: Write the failing tests for `BackgroundWriter`**

```python
def test_submit_then_flush_writes(tmp_path): ...
def test_latest_submission_wins(tmp_path, monkeypatch):
    # atomic_write_text blocked on an Event; submit "1","2","3"; release; flush
    assert target.read_text() == "3" and write_count <= 2
def test_submit_returns_immediately_while_write_blocked(tmp_path, monkeypatch):
    # second submit must return in < 50 ms while the first write is blocked
def test_write_error_is_reported_once(tmp_path, monkeypatch):
    # atomic_write_text raises OSError(28)
    assert isinstance(w.take_error(), OSError) and w.take_error() is None
def test_writes_happen_off_the_calling_thread(tmp_path, monkeypatch): ...
```

- [ ] **Step 2: Write the failing tests for the autosave policy**

```python
def test_revision_increments_on_each_edit(): ...          # insert, backspace, undo
def test_no_autosave_while_typing(fm, doc):
    doc.insert("x"); fm.maybe_autosave(doc, idle_secs=0.3, now=t0 + 5)
    fm.close(); assert not autosave_path.exists()
def test_autosave_after_pause(fm, doc):
    doc.insert("x"); fm.maybe_autosave(doc, idle_secs=2.0, now=t0 + 5)
    fm.close(); assert autosave_path.read_text() == "x"
def test_no_rewrite_when_revision_unchanged(fm, doc):     # two calls after pause -> one write
def test_interval_cap_during_continuous_typing(fm, doc):
    doc.insert("x"); fm.maybe_autosave(doc, idle_secs=0.1, now=t0 + 31)
    fm.close(); assert autosave_path.exists()
def test_force_autosave_after_pending_write_has_newest_text(fm, doc, monkeypatch):
    # background write of "old" blocked; doc becomes "new"; release; force_autosave(doc)
    assert autosave_path.read_text() == "new"
def test_save_does_not_leave_a_resurrected_autosave(fm, doc):
    # autosave submitted, then save(doc) immediately
    fm.close(); assert not autosave_path.exists()
def test_force_autosave_raises_on_disk_full(fm, doc, monkeypatch):
    with pytest.raises(OSError): fm.force_autosave(doc)
def test_loop_shows_status_on_background_autosave_error(app):
    assert app._status.current == "Autosave failed — retrying"
```

- [ ] **Step 3: Run them** — expected: FAIL.

- [ ] **Step 4: Implement**

  - `BackgroundWriter`: one daemon thread, one pending slot guarded by a `threading.Condition`. `submit` replaces the slot and notifies. The thread takes the slot and calls `atomic_write_text`; an `OSError` is stored for `take_error`.
  - `Document.dirty`: property over `_dirty`; the setter adds 1 to `revision` when the new value is `True`. No mutation method changes.
  - `maybe_autosave`: return unless `doc.dirty` and `doc.revision != self._autosaved_revision`. Fire when `idle_secs >= autosave_idle_seconds` or `now - self._last_autosave >= autosave_interval`. Firing means: compute `doc.text` on the caller's thread, `submit` it, record revision and time.
  - `force_autosave`: `flush()`, then write synchronously with `atomic_write_text` on the calling thread, then record the revision. This keeps shutdown and emergency paths deterministic.
  - `save`: `flush()` first, then the existing logic.
  - `App.run`: compute `idle_secs` before the autosave block and pass it in; after the call, `err = self._file_mgr.take_autosave_error()` and show `"Autosave failed — retrying"` if set. `_do_shutdown` calls `self._file_mgr.close()` after `force_autosave`.
  - Add `autosave_idle_seconds` to `_SCHEMA`, `Config`, and `config_default.yaml`.

- [ ] **Step 5: The one authorised contract change**

  This task, and only this task, edits the contract files, in exactly two ways:
  1. In `tests/typing_harness.py`, `press` passes the idle time: `app._file_mgr.maybe_autosave(app._doc, idle_secs=time.monotonic() - app._last_keypress)`.
  2. Add to `tests/test_typing_contract.py`:

```python
def test_autosave_due_while_typing_stays_off_main_thread(app_factory, monkeypatch):
    # same os.fsync thread recorder as the existing disk test
    app, drv = app_factory(text=long_document(50), overrides={"autosave_interval_seconds": 10})
    app._file_mgr._last_autosave -= 60          # make the interval cap due right now
    type_text(app, "hello world ")
    app._file_mgr.close()
    assert len(fsync_threads) >= 1              # an autosave really happened
    assert main_thread_ident not in fsync_threads
```

  No bound in any existing contract test changes. The Task Gate's "contract files unmodified" line is replaced for this task by the supervisor reading that diff.

- [ ] **Step 5b: Run** — expected: PASS, including every contract test.

- [ ] **Step 6: Extra benchmark check for this task**

  Run: `python tools/bench_typing.py --compare docs/perf/baseline-desktop.json` three times. All three exit 0. Paste all three tables in the report.

- [ ] **Step 7: Task Gate, then commit** — `feat: autosave on typing pause from a background writer`

**Phase 2 gate (user):** Pi protocol from `docs/perf/README.md`, plus one manual test: type a sentence, wait 3 seconds, pull power, boot, confirm the sentence is there.

---

## Phase 3 — Remove dead and racy code

### Task 8: Drop sleep tiers 2 and 3, lock the display-sleep flags

Decision (supervisor's call, user may veto before this task starts): remove CPU-powersave and system-suspend tiers. Raspberry Pi boards do not support suspend, the governor file is not writable by the service user, and the failure path leaves state inconsistent. Display sleep, screensaver and deep-clean stay exactly as they are.

**Files:**
- Modify: `writerdeck/core/app.py` — delete `_enter_cpu_powersave`, `_exit_cpu_powersave`, `_enter_system_suspend`, `_tier2_active`, `_tier3_active`, the Tier 2 and Tier 3 blocks in `run()`; add `_idle_lock` and `_try_enter_display_sleep`
- Modify: `config_default.yaml` (remove `cpu_powersave_minutes`, `system_suspend_minutes`), `writerdeck/utils/CLAUDE.md`, `USER_GUIDE.md`
- Test: `tests/test_app.py`

**Interfaces:**
- Produces: `App._try_enter_display_sleep(self, display_off_secs: float) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_display_sleep_not_entered_if_key_arrived(app):
    app._last_keypress = time.monotonic()
    assert app._try_enter_display_sleep(20) is False
    assert app._display_sleeping is False and app._driver.sleep.call_count == 0
def test_display_sleep_entered_when_idle(app):
    app._last_keypress = time.monotonic() - 30
    assert app._try_enter_display_sleep(20) is True
    assert app._display_sleeping is True and app._driver.sleep.call_count == 1
def test_key_after_sleep_requests_wake(app):
    app._last_keypress = time.monotonic() - 30; app._try_enter_display_sleep(20); app._on_any_key()
    assert app._needs_display_wake is True and app._display_sleeping is False
def test_no_suspend_or_governor_code_remains():
    src = Path("writerdeck/core/app.py").read_text()
    assert "scaling_governor" not in src and "suspend" not in src
```

- [ ] **Step 2: Run them** — expected: FAIL.

- [ ] **Step 3: Implement**

  `_idle_lock = threading.Lock()`. `_try_enter_display_sleep` takes the lock, re-reads `time.monotonic() - self._last_keypress`, and only if still over the threshold and not already sleeping sets `_display_sleeping = True` and `_sleep_started_at`; it releases the lock and then calls `self._driver.sleep()` (hardware call outside the lock). `_on_any_key` takes the same lock around its `_last_keypress` write and the `_display_sleeping` / `_needs_display_wake` block. The lock is never held across a driver call or any I/O. Existing tests for the removed tiers are deleted; list them in the report. A user `config.yaml` that still has the removed keys must load without error (add that test to `tests/test_config.py`).

- [ ] **Step 4: Run** — expected: PASS.
- [ ] **Step 5: Task Gate, then commit** — `refactor: remove unsupported sleep tiers and lock display-sleep state`

### Task 9: Config that rejects bad values and remembers the font

**Files:**
- Modify: `writerdeck/core/config.py`
- Create: `writerdeck/core/ui_state.py`
- Modify: `writerdeck/core/app.py:532-553` (font branch), `writerdeck/utils/power.py:25` (default `shutdown_pct=10`)
- Test: `tests/test_config.py`, `tests/test_ui_state.py`, `tests/test_app.py`

**Interfaces:**
- Consumes: `atomic_write_text` (Task 6).
- Produces:

```python
Config.set_runtime(self, key: str, value: Any) -> None
def load_ui_state() -> dict[str, Any]      # ~/.config/writer-deck/ui_state.json; {} if missing or corrupt
def save_ui_state(state: dict[str, Any]) -> None
```

- [ ] **Step 1: Write the failing tests**

```python
def test_out_of_range_value_falls_back_to_default(tmp_path):   # user font_size: 500
    assert cfg.font_size == 14
def test_wrong_type_falls_back_to_default(tmp_path):           # user autosave_interval_seconds: "soon"
    assert cfg.autosave_interval_seconds == 30
def test_shutdown_not_below_warning_reverts_both(tmp_path):    # warning 10, shutdown 15
    assert (cfg.battery_warning_percent, cfg.battery_shutdown_percent) == (15, 10)
def test_accessor_fallbacks_match_default_yaml():
    # for every key in config_default.yaml, Config({}) accessor == yaml value where an accessor has a fallback
def test_font_choice_survives_restart(tmp_path, monkeypatch):  # HOME -> tmp_path
    save_ui_state({"font_family": "DejaVu Sans Mono"})
    assert load_config(root).font_family == "DejaVu Sans Mono"
def test_corrupt_ui_state_is_ignored(tmp_path, monkeypatch): ...
def test_font_pick_persists(app): ...                          # overlay result -> ui_state.json written
```

- [ ] **Step 2: Run them** — expected: FAIL.

- [ ] **Step 3: Implement**

  `load_config` validates the user file key by key against `_SCHEMA`; an invalid value is dropped with a warning so the default stays. After merging: if `battery_shutdown_percent >= battery_warning_percent`, restore both from `config_default.yaml`. Then overlay `load_ui_state()` for the key `font_family` only, and only if `get_font` can resolve it. Fix accessor fallbacks to equal the YAML (`display_screensaver_seconds` 300). The app's font branch calls `self._config.set_runtime("font_family", ...)` and `save_ui_state(...)` inside a `try/except OSError` that shows `"Could not save font choice"`.

- [ ] **Step 4: Run** — expected: PASS.
- [ ] **Step 5: Task Gate, then commit** — `fix: enforce config validation and persist the chosen font`

**Phase 3 gate (user):** Pi protocol, plus: leave the device idle past display sleep, press a key, confirm the wake and first keystroke look the same as before.

---

## Phase 4 — Project gates

### Task 10: Clean lint and strict types, one check command

**Files:**
- Create: `scripts/check.sh`, `writerdeck/input/reader.py`
- Modify: `pyproject.toml`, files named by `ruff check .` and `mypy --strict writerdeck main.py`
- Modify: `README.md:187-190`, `.claude/skills/deploy-pi/SKILL.md:7`

**Interfaces:**
- Produces: `scripts/check.sh` — runs `ruff check .`, `mypy --strict writerdeck main.py`, `python -m pytest -q`; exits non-zero on the first failure. `KeyReader` Protocol in `writerdeck/input/reader.py` with `queue`, `start() -> None`, `stop() -> None`.

- [ ] **Step 1: Record the starting point** — run both tools, paste the counts (expected about 35 ruff, 51 strict mypy).

- [ ] **Step 2: Fix without changing behaviour**

  - `App._keyboard: KeyReader`; `App._overlay: Overlay | None`.
  - Annotate untyped functions. Replace `callable` annotations in `power.py` with `Callable[[], None]`.
  - Do not apply ruff's unsafe fixes automatically. In frozen hot-path files prefer a targeted `# noqa: <code>` with a reason over a rewrite; any real edit there needs the benchmark run before and after, both tables in the report.
  - `pyproject.toml`: `[tool.mypy] strict = true`; set `[tool.coverage.report] fail_under` to the current total coverage rounded down to a multiple of 5; remove `"pass"` from `exclude_lines` only if coverage stays above that floor.

- [ ] **Step 3: Run** — `scripts/check.sh` exits 0.
- [ ] **Step 4: Benchmark line of the Task Gate, then commit** — `chore: make ruff and strict mypy pass and add scripts/check.sh`

### Task 11: CI, license, version, tidy root

**Files:**
- Create: `.github/workflows/ci.yml`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `assets/fonts/LICENSE-Hack.md`, `CHANGELOG.md`, `docs/history/`
- Modify: `pyproject.toml`, `requirements.txt`, `setup.sh:106`, `README.md`, `CLAUDE.md`
- Move with `git mv` (no deletions): `AUDIT-FIXES-2026-07-13.md`, `FIXES-2026-07-13.md`, `IMPROVEMENTS.md`, `IMPROVEMENTS-PLAN.md`, `CHANGELOG-IMPROVEMENTS.md`, `NEXT-STEPS.md` → `docs/history/`

**License (decided by the user, 2026-11-16): GPL-3.0-or-later for the software.** Reason: the user may sell this as a product later; GPL makes clones share their changes while the user, as sole copyright holder, keeps the right to dual-license.

- [ ] **Step 0: Licensing files**
  - `LICENSE`: the unmodified GPL-3.0 text. Fetch it with `curl -sL https://www.gnu.org/licenses/gpl-3.0.txt -o LICENSE` and check the first line reads `GNU GENERAL PUBLIC LICENSE` and the file is about 674 lines. Do not type or paraphrase the text.
  - `pyproject.toml`: `license = "GPL-3.0-or-later"`.
  - `README.md`: a "License" section: software is GPL-3.0-or-later, copyright Ismael Julian; third-party parts keep their own licenses (below); `hardware/` is not yet licensed.
  - `THIRD_PARTY_NOTICES.md`: `lib/waveshare_epd/` (MIT-style permission notice in each file header, keep headers intact); `assets/fonts/Hack-*.ttf` (Hack font — MIT plus Bitstream Vera license; no license file is in the repo today, so add the upstream `LICENSE.md` from the source-foundry/Hack repository as `assets/fonts/LICENSE-Hack.md`); `firmware/bm43a-writerdeck/` (derived from QMK, GPL-2.0-or-later).
  - `CONTRIBUTING.md`: outside contributions are accepted only with a signed contributor licence agreement, so the project keeps the ability to relicense. State that no CLA text exists yet and that pull requests will wait until one does. Do not write a CLA.
  - Do not add licence headers to source files, and do not add any licence under `hardware/`: the CAD licence is a separate, still-open decision for the user (candidates: CERN-OHL-S, CC BY-NC-SA 4.0).

- [ ] **Step 1: CI workflow** — on push and pull request: `ubuntu-latest`, Python 3.12, `pip install -r requirements-dev.txt`, env `SDL_VIDEODRIVER=dummy`, run `scripts/check.sh`, then `python tools/bench_typing.py` (report only, no `--compare`: CI machines differ from the baseline machine).
- [ ] **Step 2: Packaging** — `pyproject.toml`: `version = "0.2.0"`, `dependencies` listing Pillow and PyYAML; pin exact versions in `requirements.txt` to what `pip freeze` shows in the working venv.
- [ ] **Step 3: `CHANGELOG.md`** — "Keep a Changelog" format; a `0.2.0` section listing Tasks 3–9 in user terms; a `0.1.0` section pointing at `docs/history/`.
- [ ] **Step 4: Docs** — fix every link to a moved file (`grep -rn "IMPROVEMENTS\|NEXT-STEPS\|AUDIT-FIXES\|FIXES-2026" --include=*.md .`); correct the "200+ pytest tests" line in `README.md:270`.
- [ ] **Step 5: `setup.sh:106`** — change the PiSugar installer URL to `https://`. Verify first with `curl -sIL https://cdn.pisugar.com/release/pisugar-power-manager.sh | head -1`; if it does not return 200, leave the line, add a comment, and report.
- [ ] **Step 6: Run** — `scripts/check.sh` exits 0; then commit — `chore: add CI, license, changelog and move history docs`

---

## Phase 5 — Structure and long documents

### Task 12: Typed overlay results and public accessors

**Files:**
- Create: `writerdeck/modes/results.py`
- Modify: `writerdeck/modes/overlay.py`, every overlay in `writerdeck/modes/`, `writerdeck/modes/base_mode.py`, `writerdeck/core/app.py:490-586`
- Test: `tests/test_overlays.py`, `tests/test_outline_overlay.py`, `tests/test_integration.py`, `tests/test_app.py`

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True) class OpenDoc:    name: str
@dataclass(frozen=True) class SaveAs:     name: str
@dataclass(frozen=True) class Renamed:    old: str; new: str
@dataclass(frozen=True) class Deleted:    name: str
@dataclass(frozen=True) class FontChosen: family: str
@dataclass(frozen=True) class JumpToLine: line: int
@dataclass(frozen=True) class Find:       query: str; replace: str | None = None
@dataclass(frozen=True) class Cancelled:  pass
OverlayResult = OpenDoc | SaveAs | Renamed | Deleted | FontChosen | JumpToLine | Find | Cancelled

Overlay.handle_input(self, action: KeyAction, char: str) -> OverlayResult | None
BaseMode.scroll_offset: int          # property with setter
BaseMode.follow_cursor(self) -> None # replaces app writing _page_manual = False
```

- [ ] **Step 1: Update the tests first** — every assertion on a result dict becomes an assertion on the dataclass (`{"open_doc": "a"}` → `OpenDoc("a")`, `{}` → `Cancelled()`). Run: expected FAIL.
- [ ] **Step 2: Implement** — overlays return the dataclasses; `App._handle_overlay_result` becomes a `match` statement with one private method per result type, bodies moved unchanged. Replace `self._doc._lines` with `self._doc.lines` (overlay open) and `self._doc.line_count` (perf gauge), `_mode._scroll_offset` with `scroll_offset`, `_mode._page_manual = False` with `follow_cursor()`.
- [ ] **Step 3: Verify no private reach-ins remain** — `grep -n "_doc\._\|_file_mgr\._\|_mode\._\|_config\._" writerdeck/core/app.py` prints nothing.
- [ ] **Step 4: Run** — `scripts/check.sh` exits 0.
- [ ] **Step 5: Benchmark line of the Task Gate, then commit** — `refactor: typed overlay results and public mode/document accessors`

### Task 13: Per-line word count

**Files:**
- Modify: `writerdeck/core/document.py:76-80`
- Test: `tests/test_document.py`

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.parametrize("text", ["", "one", "a  b\n\nc\td", "tab\tsep nbsp", long_document(500)])
def test_word_count_matches_whole_text_regex(text):
    assert Document(text).word_count == len(re.findall(r"\S+", text))

def test_word_count_does_not_join_whole_text(monkeypatch):
    # Document.text patched to raise; word_count must still work
```

- [ ] **Step 2: Run** — expected: the second test FAILS.
- [ ] **Step 3: Implement** — module-level `@functools.lru_cache(maxsize=65536) def _line_words(line: str) -> int` using the same `\S+` regex; `word_count` sums it over `self._lines` when the dirty flag is set. No change to invalidation.
- [ ] **Step 4: Measure** — run the benchmark before and after. Expected: `*/10000` p50 lower, no case regressed. If no case improves by more than the 2 ms noise floor, report that to the supervisor, who decides whether to keep the change.
- [ ] **Step 5: `scripts/check.sh`, benchmark compare, then commit** — `perf: count words per line instead of re-scanning the document`

**Phase 5 gate (user):** Pi protocol. If the Pi numbers improved, the supervisor updates `docs/perf/pi-baseline.md` with the reason in the commit message.

---

## Deferred — each needs its own spec

Not in this plan because each one is a product decision, not a fix:

- Flashable SD image built in CI; over-the-air update from a GitHub release.
- Document history and wifi sync (docs dir as a git repo, or another sync method).
- On-device settings and help overlays; a restore-from-trash screen.
- Read-only root filesystem with a separate data partition; RTC from the PiSugar; USB automount.
- Splitting `App.run()` into an idle/power state machine with an injected clock.
- Viewport-only wrapping for novel-length documents.
- Moving `config.yaml` to `~/.config/writer-deck/` and removing the per-release symlink.
- BOM, build guide, case STL releases.
