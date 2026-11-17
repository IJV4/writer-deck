"""Tests for atomic file writes and FileManager class."""

from __future__ import annotations

import time

import pytest

from writerdeck.core.document import Document
from writerdeck.utils.file_manager import FileManager, _atomic_write


class TestAtomicWrite:
    def test_basic_write(self, tmp_path):
        path = tmp_path / "test.txt"
        _atomic_write(path, "hello world")
        assert path.read_text() == "hello world"

    def test_overwrite(self, tmp_path):
        path = tmp_path / "test.txt"
        path.write_text("old")
        _atomic_write(path, "new")
        assert path.read_text() == "new"

    def test_no_temp_files_left(self, tmp_path):
        path = tmp_path / "test.txt"
        _atomic_write(path, "content")
        files = list(tmp_path.iterdir())
        assert len(files) == 1
        assert files[0].name == "test.txt"

    def test_unicode_content(self, tmp_path):
        path = tmp_path / "test.txt"
        _atomic_write(path, "hello 世界 🌍")
        assert path.read_text(encoding="utf-8") == "hello 世界 🌍"

    def test_empty_content(self, tmp_path):
        path = tmp_path / "test.txt"
        _atomic_write(path, "")
        assert path.read_text() == ""

    def test_multiline_content(self, tmp_path):
        path = tmp_path / "test.txt"
        content = "line1\nline2\nline3"
        _atomic_write(path, content)
        assert path.read_text() == content


class TestFileManagerSave:
    def test_save_creates_file(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("Hello world")
        doc.name = "test-doc"
        doc.dirty = True
        result = fm.save(doc)
        assert result.exists()
        assert result.read_text() == "Hello world"

    def test_save_clears_dirty(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("Hello")
        doc.name = "test-doc"
        doc.dirty = True
        fm.save(doc)
        assert doc.dirty is False

    def test_save_removes_autosave(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("Hello")
        doc.name = "test-doc"
        doc.dirty = True
        # Create an autosave file first
        autosave_path = tmp_path / "test-doc.autosave"
        autosave_path.write_text("old autosave")
        fm.save(doc)
        assert not autosave_path.exists()

    def test_save_overwrites_existing(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("Version 1")
        doc.name = "test-doc"
        doc.dirty = True
        fm.save(doc)
        doc.load("Version 2", "test-doc")
        doc.dirty = True
        fm.save(doc)
        assert (tmp_path / "test-doc.txt").read_text() == "Version 2"


class TestFileManagerLoad:
    def test_load_from_txt(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "my-doc.txt").write_text("Hello from file")
        doc = Document()
        fm.load("my-doc", doc)
        assert doc.text == "Hello from file"
        assert doc.name == "my-doc"
        assert doc.dirty is False

    def test_load_prefers_newer_autosave(self, tmp_path):
        fm = FileManager(tmp_path)
        txt_path = tmp_path / "my-doc.txt"
        txt_path.write_text("Old version")
        # Ensure autosave is newer
        time.sleep(0.05)
        autosave_path = tmp_path / "my-doc.autosave"
        autosave_path.write_text("Recovered version")
        doc = Document()
        fm.load("my-doc", doc)
        assert doc.text == "Recovered version"
        assert doc.dirty is True  # Marked dirty for recovery

    def test_load_prefers_txt_when_newer(self, tmp_path):
        fm = FileManager(tmp_path)
        autosave_path = tmp_path / "my-doc.autosave"
        autosave_path.write_text("Autosave version")
        time.sleep(0.05)
        txt_path = tmp_path / "my-doc.txt"
        txt_path.write_text("Saved version")
        doc = Document()
        fm.load("my-doc", doc)
        assert doc.text == "Saved version"
        assert doc.dirty is False

    def test_load_autosave_only(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "my-doc.autosave").write_text("Autosave only")
        doc = Document()
        fm.load("my-doc", doc)
        assert doc.text == "Autosave only"
        assert doc.dirty is True

    def test_load_missing_file(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("original")
        doc.name = "original"
        fm.load("nonexistent", doc)
        # Should not crash; doc keeps its original content
        # (load is only called if file exists in path or autosave)
        assert doc.name == "original"


class TestFileManagerMarkdown:
    """.md files must load and save back in place, not fork into a new .txt."""

    def test_load_md_only_document(self, tmp_path):
        # Previously loaded EMPTY because _doc_path only ever probed .txt.
        fm = FileManager(tmp_path)
        (tmp_path / "notes.md").write_text("# Heading\nbody text")
        doc = Document()
        fm.load("notes", doc)
        assert doc.text == "# Heading\nbody text"
        assert doc.name == "notes"

    def test_save_preserves_md_extension(self, tmp_path):
        # Saving a .md-loaded doc must overwrite the .md, not orphan it as .txt.
        fm = FileManager(tmp_path)
        (tmp_path / "notes.md").write_text("original")
        doc = Document()
        fm.load("notes", doc)
        doc.load("edited", "notes")
        doc.dirty = True
        result = fm.save(doc)
        assert result == tmp_path / "notes.md"
        assert (tmp_path / "notes.md").read_text() == "edited"
        assert not (tmp_path / "notes.txt").exists()

    def test_new_document_saves_as_txt(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("fresh content")
        doc.name = "fresh"
        doc.dirty = True
        result = fm.save(doc)
        assert result == tmp_path / "fresh.txt"

    def test_txt_preferred_when_both_exist(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "dup.txt").write_text("from txt")
        (tmp_path / "dup.md").write_text("from md")
        doc = Document()
        fm.load("dup", doc)
        assert doc.text == "from txt"

    def test_last_open_finds_md_document(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "notes.md").write_text("content")
        fm.save_last_open("notes")
        assert fm.load_last_open() == "notes"

    def test_rename_preserves_md_extension(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "notes.md").write_text("content")
        fm.rename("notes", "renamed")
        assert not (tmp_path / "notes.md").exists()
        assert (tmp_path / "renamed.md").read_text() == "content"
        assert not (tmp_path / "renamed.txt").exists()


class TestFileManagerLoadedSuffix:
    """Task 3: a doc must save back to the suffix it was loaded from, even when
    a sibling of the other extension also exists on disk."""

    def test_load_records_txt_suffix(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("text")
        doc = Document()
        fm.load("doc", doc)
        assert doc.loaded_suffix == ".txt"

    def test_load_records_md_suffix(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.md").write_text("md text")
        doc = Document()
        fm.load("doc", doc)
        assert doc.loaded_suffix == ".md"

    def test_md_saved_back_to_md_when_txt_sibling_exists(self, tmp_path):
        # The silent wrong-file save: a doc loaded from doc.md must NOT be
        # written to doc.txt just because a doc.txt sibling also exists.
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("old txt sibling")
        (tmp_path / "doc.md").write_text("md original")
        doc = Document()
        # Explicitly load the .md (in practice reached via the file picker).
        doc.loaded_suffix = ".md"
        doc.name = "doc"
        doc.load("md edited", "doc")
        doc.loaded_suffix = ".md"
        doc.dirty = True
        result = fm.save(doc)
        assert result == tmp_path / "doc.md"
        assert (tmp_path / "doc.md").read_text() == "md edited"
        # The .txt sibling must be left untouched.
        assert (tmp_path / "doc.txt").read_text() == "old txt sibling"

    def test_new_md_doc_stays_md_on_second_save(self, tmp_path):
        # A brand-new doc created with default_format="md" must not fork into a
        # .txt on its second save.
        fm = FileManager(tmp_path, default_format="md")
        doc = Document("first")
        doc.name = "fresh"
        doc.dirty = True
        first = fm.save(doc)
        assert first == tmp_path / "fresh.md"
        doc.insert("!")  # mutate + mark dirty
        second = fm.save(doc)
        assert second == tmp_path / "fresh.md"
        assert not (tmp_path / "fresh.txt").exists()


class TestFileManagerDefaultFormat:
    """Task 4: the default_format knob controls the suffix of brand-new docs."""

    def test_default_is_txt(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("content")
        doc.name = "fresh"
        doc.dirty = True
        assert fm.save(doc) == tmp_path / "fresh.txt"

    def test_default_md_for_new_doc(self, tmp_path):
        fm = FileManager(tmp_path, default_format="md")
        doc = Document("content")
        doc.name = "fresh"
        doc.dirty = True
        assert fm.save(doc) == tmp_path / "fresh.md"

    def test_default_format_accepts_dotted_value(self, tmp_path):
        # Robust against a caller passing ".md" instead of "md".
        fm = FileManager(tmp_path, default_format=".md")
        doc = Document("content")
        doc.name = "fresh"
        doc.dirty = True
        assert fm.save(doc) == tmp_path / "fresh.md"

    def test_load_probes_both_suffixes_regardless_of_default(self, tmp_path):
        # An existing .txt still loads even when the default is md.
        fm = FileManager(tmp_path, default_format="md")
        (tmp_path / "existing.txt").write_text("hi")
        doc = Document()
        fm.load("existing", doc)
        assert doc.text == "hi"
        assert doc.loaded_suffix == ".txt"


class TestFileManagerPathTraversal:
    """Task 5: document names must not escape the documents root."""

    def test_save_rejects_parent_traversal(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("evil")
        doc.name = "../evil"
        doc.dirty = True
        with pytest.raises(ValueError):
            fm.save(doc)
        assert not (tmp_path.parent / "evil.txt").exists()

    def test_save_rejects_absolute_path(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("evil")
        doc.name = "/etc/x"
        doc.dirty = True
        with pytest.raises(ValueError):
            fm.save(doc)

    def test_autosave_rejects_parent_traversal(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("evil")
        doc.name = "../evil"
        doc.dirty = True
        with pytest.raises(ValueError):
            fm.force_autosave(doc)

    def test_load_rejects_parent_traversal(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document()
        with pytest.raises(ValueError):
            fm.load("../../etc/passwd", doc)

    def test_legitimate_subfolder_allowed(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("in a subfolder")
        doc.name = "subfolder/doc"
        doc.dirty = True
        result = fm.save(doc)
        assert result == tmp_path / "subfolder" / "doc.txt"
        assert (tmp_path / "subfolder" / "doc.txt").read_text() == "in a subfolder"


class TestFileManagerAutosave:
    def test_force_autosave_creates_file(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("Auto content")
        doc.name = "test-doc"
        doc.dirty = True
        fm.force_autosave(doc)
        autosave_path = tmp_path / "test-doc.autosave"
        assert autosave_path.exists()
        assert autosave_path.read_text() == "Auto content"

    def test_force_autosave_skips_clean_doc(self, tmp_path):
        fm = FileManager(tmp_path)
        doc = Document("Clean content")
        doc.name = "test-doc"
        doc.dirty = False
        fm.force_autosave(doc)
        assert not (tmp_path / "test-doc.autosave").exists()

    def test_maybe_autosave_respects_interval(self, tmp_path):
        fm = FileManager(tmp_path, autosave_interval=9999)
        doc = Document("Content")
        doc.name = "test-doc"
        doc.dirty = True
        fm.maybe_autosave(doc)
        # Should not save because interval hasn't elapsed
        assert not (tmp_path / "test-doc.autosave").exists()

    def test_maybe_autosave_after_interval(self, tmp_path):
        fm = FileManager(tmp_path, autosave_interval=0)
        fm._last_autosave = 0  # Force interval to have elapsed
        doc = Document("Content")
        doc.name = "test-doc"
        doc.dirty = True
        fm.maybe_autosave(doc)
        assert (tmp_path / "test-doc.autosave").exists()

    def test_maybe_autosave_skips_clean(self, tmp_path):
        fm = FileManager(tmp_path, autosave_interval=0)
        fm._last_autosave = 0
        doc = Document("Content")
        doc.name = "test-doc"
        doc.dirty = False
        fm.maybe_autosave(doc)
        assert not (tmp_path / "test-doc.autosave").exists()


class TestFileManagerListDocuments:
    def test_list_txt_files(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "alpha.txt").write_text("a")
        (tmp_path / "beta.txt").write_text("b")
        docs = fm.list_documents()
        assert docs == ["alpha", "beta"]

    def test_list_md_files(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "notes.md").write_text("# Notes")
        docs = fm.list_documents()
        assert docs == ["notes"]

    def test_list_mixed_txt_and_md(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "alpha.txt").write_text("a")
        (tmp_path / "beta.md").write_text("b")
        docs = fm.list_documents()
        assert docs == ["alpha", "beta"]

    def test_list_ignores_autosave(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("a")
        (tmp_path / "doc.autosave").write_text("a")
        docs = fm.list_documents()
        assert docs == ["doc"]

    def test_list_empty_dir(self, tmp_path):
        fm = FileManager(tmp_path)
        assert fm.list_documents() == []

    def test_list_deduplicates_txt_and_md(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "same.txt").write_text("a")
        (tmp_path / "same.md").write_text("b")
        docs = fm.list_documents()
        assert docs == ["same"]


class TestFileManagerListEntries:
    def test_lists_files(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "alpha.txt").write_text("a")
        (tmp_path / "beta.txt").write_text("b")
        entries = fm.list_entries()
        assert entries == [("alpha", False), ("beta", False)]

    def test_lists_folders_first(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "notes.txt").write_text("a")
        (tmp_path / "projects").mkdir()
        entries = fm.list_entries()
        assert entries == [("projects", True), ("notes", False)]

    def test_skips_autosave_and_tmp(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("a")
        (tmp_path / "doc.autosave").write_text("a")
        (tmp_path / "doc.tmp").write_text("a")
        entries = fm.list_entries()
        assert entries == [("doc", False)]

    def test_skips_hidden(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / ".hidden.txt").write_text("a")
        (tmp_path / "visible.txt").write_text("a")
        entries = fm.list_entries()
        assert entries == [("visible", False)]

    def test_subfolder_listing(self, tmp_path):
        fm = FileManager(tmp_path)
        sub = tmp_path / "projects"
        sub.mkdir()
        (sub / "novel.txt").write_text("a")
        entries = fm.list_entries("projects")
        assert entries == [("novel", False)]

    def test_nonexistent_subfolder(self, tmp_path):
        fm = FileManager(tmp_path)
        assert fm.list_entries("nonexistent") == []


class TestFileManagerCreateFolder:
    def test_creates_folder(self, tmp_path):
        fm = FileManager(tmp_path)
        fm.create_folder("projects")
        assert (tmp_path / "projects").is_dir()

    def test_creates_nested_folder(self, tmp_path):
        fm = FileManager(tmp_path)
        fm.create_folder("projects/fiction")
        assert (tmp_path / "projects" / "fiction").is_dir()

    def test_idempotent(self, tmp_path):
        fm = FileManager(tmp_path)
        fm.create_folder("projects")
        fm.create_folder("projects")  # should not raise
        assert (tmp_path / "projects").is_dir()


class TestFileManagerRename:
    def test_renames_file(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "old.txt").write_text("content")
        fm.rename("old", "new")
        assert not (tmp_path / "old.txt").exists()
        assert (tmp_path / "new.txt").read_text() == "content"

    def test_renames_autosave_too(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "old.txt").write_text("content")
        (tmp_path / "old.autosave").write_text("autosave")
        fm.rename("old", "new")
        assert not (tmp_path / "old.autosave").exists()
        assert (tmp_path / "new.autosave").exists()

    def test_rename_into_subfolder(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("content")
        (tmp_path / "projects").mkdir()
        fm.rename("doc", "projects/doc")
        assert not (tmp_path / "doc.txt").exists()
        assert (tmp_path / "projects" / "doc.txt").read_text() == "content"

    def test_rename_creates_parent_dir(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("content")
        fm.rename("doc", "newdir/doc")
        assert (tmp_path / "newdir" / "doc.txt").exists()

    def test_rename_missing_file_does_not_raise(self, tmp_path):
        fm = FileManager(tmp_path)
        fm.rename("nonexistent", "new")  # should not raise


class TestFileManagerDelete:
    def test_delete_moves_to_trash(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "a.txt").write_text("A")
        fm.delete("a")
        assert not (tmp_path / "a.txt").exists()
        assert [p.read_text() for p in (tmp_path / ".trash").glob("a.*.txt")] == ["A"]

    def test_delete_moves_autosave_to_trash_too(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("content")
        (tmp_path / "doc.autosave").write_text("autosave")
        fm.delete("doc")
        assert not (tmp_path / "doc.txt").exists()
        assert not (tmp_path / "doc.autosave").exists()
        [doc] = (tmp_path / ".trash").glob("doc.*.txt")
        side = tmp_path / ".trash" / (doc.name + ".autosave")
        assert side.read_text() == "autosave"

    def test_delete_nested_document(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "projects").mkdir()
        (tmp_path / "projects" / "novel.md").write_text("N")
        fm.delete("projects/novel")
        assert not (tmp_path / "projects" / "novel.md").exists()
        [moved] = (tmp_path / ".trash").glob("projects__novel.*.md")
        assert moved.read_text() == "N"

    def test_trash_is_not_most_recent(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "a.txt").write_text("A")
        fm.delete("a")
        assert fm.most_recent_document() is None

    def test_trash_not_listed(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "a.txt").write_text("A")
        fm.delete("a")
        assert fm.list_entries() == []

    def test_trash_is_pruned_to_newest_50(self, tmp_path):
        fm = FileManager(tmp_path)
        for i in range(55):
            (tmp_path / "a.txt").write_text(str(i))
            fm.delete("a")
        kept = list((tmp_path / ".trash").glob("*.txt"))
        assert len(kept) == 50
        assert sorted(int(p.read_text()) for p in kept) == list(range(5, 55))

    def test_prune_removes_autosave_sidecar_of_pruned_document(self, tmp_path):
        fm = FileManager(tmp_path)
        for i in range(52):
            (tmp_path / "a.txt").write_text(str(i))
            (tmp_path / "a.autosave").write_text(str(i))
            fm.delete("a")
        trash = tmp_path / ".trash"
        assert len(list(trash.glob("*.txt"))) == 50
        assert len(list(trash.glob("*.autosave"))) == 50

    def test_prune_orders_by_name_timestamp_not_mtime(self, tmp_path):
        fm = FileManager(tmp_path)
        trash = tmp_path / ".trash"
        trash.mkdir()
        # Oldest by name timestamp, but newest by mtime.
        oldest = trash / "old.1.txt"
        oldest.write_text("x")
        for n in range(2, 52):
            (trash / f"b.{n}.txt").write_text("x")
        (tmp_path / "a.txt").write_text("A")
        fm.delete("a")
        assert not oldest.exists()
        assert len(list(trash.glob("*.txt"))) == 50

    def test_prune_ignores_unparseable_names_and_subdirs(self, tmp_path):
        fm = FileManager(tmp_path)
        trash = tmp_path / ".trash"
        trash.mkdir()
        (trash / "notes.txt").write_text("keep")
        (trash / "x.y.txt").write_text("keep")
        sub = trash / "sub.1.txt"
        sub.mkdir()
        for i in range(55):
            (tmp_path / "a.txt").write_text(str(i))
            fm.delete("a")
        assert (trash / "notes.txt").exists()
        assert (trash / "x.y.txt").exists()
        assert sub.is_dir()

    def test_deleting_same_name_twice_keeps_both(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "a.txt").write_text("1")
        fm.delete("a")
        (tmp_path / "a.txt").write_text("2")
        fm.delete("a")
        trash = tmp_path / ".trash"
        assert sorted(p.read_text() for p in trash.glob("a.*.txt")) == ["1", "2"]

    def test_trash_name_never_overwrites_existing(self, tmp_path, monkeypatch):
        fm = FileManager(tmp_path)
        monkeypatch.setattr("writerdeck.utils.file_manager.time.time_ns", lambda: 1000)
        (tmp_path / "a.txt").write_text("1")
        fm.delete("a")
        (tmp_path / "a.txt").write_text("2")
        fm.delete("a")
        trash = tmp_path / ".trash"
        assert (trash / "a.1000.txt").read_text() == "1"
        assert (trash / "a.1001.txt").read_text() == "2"

    def test_delete_traversal_name_raises_and_moves_nothing(self, tmp_path):
        docs = tmp_path / "docs"
        fm = FileManager(docs)
        (tmp_path / "outside.txt").write_text("secret")
        with pytest.raises(ValueError):
            fm.delete("../outside")
        assert (tmp_path / "outside.txt").read_text() == "secret"
        assert not (docs / ".trash").exists()

    def test_delete_missing_file_does_not_raise(self, tmp_path):
        fm = FileManager(tmp_path)
        fm.delete("nonexistent")  # should not raise


class TestFileManagerMostRecent:
    def test_ignores_dotted_folders_but_works_under_dotted_docs_dir(self, tmp_path):
        docs = tmp_path / ".local" / "docs"
        fm = FileManager(docs)
        (docs / "keep.txt").write_text("k")
        (docs / ".hidden").mkdir()
        (docs / ".hidden" / "newer.txt").write_text("n")
        assert fm.most_recent_document() == "keep"

    def test_returns_none_when_empty(self, tmp_path):
        fm = FileManager(tmp_path)
        assert fm.most_recent_document() is None

    def test_returns_only_document(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.txt").write_text("hello")
        assert fm.most_recent_document() == "doc"

    def test_returns_most_recently_modified(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "old.txt").write_text("old")
        time.sleep(0.05)
        (tmp_path / "new.txt").write_text("new")
        assert fm.most_recent_document() == "new"

    def test_finds_doc_in_subfolder(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "projects").mkdir()
        time.sleep(0.05)
        (tmp_path / "projects" / "novel.txt").write_text("content")
        assert fm.most_recent_document() == "projects/novel"

    def test_ignores_autosave(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "doc.autosave").write_text("autosave")
        assert fm.most_recent_document() is None


class TestFileManagerLastOpen:
    def test_returns_none_when_no_state(self, tmp_path):
        fm = FileManager(tmp_path)
        assert fm.load_last_open() is None

    def test_save_and_load(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "my-doc.txt").write_text("content")
        fm.save_last_open("my-doc")
        assert fm.load_last_open() == "my-doc"

    def test_returns_none_if_file_deleted(self, tmp_path):
        fm = FileManager(tmp_path)
        fm.save_last_open("gone")
        assert fm.load_last_open() is None

    def test_works_with_subfolder_doc(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "projects").mkdir()
        (tmp_path / "projects" / "novel.txt").write_text("content")
        fm.save_last_open("projects/novel")
        assert fm.load_last_open() == "projects/novel"


class TestFileManagerNewDocumentName:
    def test_returns_datetime_format(self, tmp_path):
        import re
        fm = FileManager(tmp_path)
        name = fm.new_document_name()
        assert re.match(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}", name)

    def test_avoids_collision(self, tmp_path):
        fm = FileManager(tmp_path)
        base = fm.new_document_name()
        (tmp_path / f"{base}.txt").write_text("")
        name2 = fm.new_document_name()
        assert name2 != base
        assert name2.startswith(base)

    def test_skips_multiple_collisions(self, tmp_path):
        fm = FileManager(tmp_path)
        base = fm.new_document_name()
        (tmp_path / f"{base}.txt").write_text("")
        (tmp_path / f"{base}-2.txt").write_text("")
        (tmp_path / f"{base}-3.txt").write_text("")
        name = fm.new_document_name()
        assert name == f"{base}-4"


class TestRenameNoOverwrite:
    def test_rename_refuses_existing_target(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "a.txt").write_text("A")
        (tmp_path / "b.txt").write_text("B")
        with pytest.raises(FileExistsError):
            fm.rename("a", "b")
        assert (tmp_path / "b.txt").read_text() == "B"
        assert (tmp_path / "a.txt").read_text() == "A"

    def test_rename_refuses_target_under_other_suffix(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "draft.txt").write_text("D")
        (tmp_path / "notes.md").write_text("N")
        with pytest.raises(FileExistsError):
            fm.rename("draft", "notes")
        assert (tmp_path / "draft.txt").exists()
        assert (tmp_path / "notes.md").read_text() == "N"

    def test_rename_to_free_name_still_works(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "a.txt").write_text("A")
        fm.rename("a", "c")
        assert (tmp_path / "c.txt").read_text() == "A"

    def test_exists_any_suffix(self, tmp_path):
        fm = FileManager(tmp_path)
        (tmp_path / "x.md").write_text("")
        assert fm.exists("x") is True
        assert fm.exists("y") is False

    def test_exists_rejects_traversal(self, tmp_path):
        fm = FileManager(tmp_path)
        with pytest.raises(ValueError):
            fm.exists("../outside")
