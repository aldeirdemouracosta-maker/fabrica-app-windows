import json

import pytest

from app.history.checkpoints import CheckpointStore, CheckpointError, unique_id


def make_project(tmp_path):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("v1\n")
    (root / "README.md").write_text("leia\n")
    (root / "node_modules" / "x").mkdir(parents=True)
    (root / "node_modules" / "x" / "big.js").write_text("ignorado\n")
    return root


def test_create_copies_files_and_skips_heavy_dirs(tmp_path):
    root = make_project(tmp_path)
    cp = CheckpointStore(root).create("teste")
    assert (cp / "files" / "src" / "a.py").read_text() == "v1\n"
    assert not (cp / "files" / "node_modules").exists()
    manifest = json.loads((cp / "manifest.json").read_text())
    assert {f["path"] for f in manifest["files"]} == {"src/a.py", "README.md"}


def test_unchanged_project_reuses_last_checkpoint(tmp_path):
    root = make_project(tmp_path)
    store = CheckpointStore(root)
    first = store.create("um")
    assert store.create("dois") == first
    (root / "README.md").write_text("mudou\n")
    assert store.create("tres") != first


def test_restore_reverts_changes_removes_new_files_and_is_undoable(tmp_path):
    root = make_project(tmp_path)
    store = CheckpointStore(root)
    cp = store.create("base")
    (root / "src" / "a.py").write_text("v2 estragado\n")
    (root / "src" / "novo.py").write_text("criado depois\n")
    (root / "README.md").unlink()

    safety = store.restore(cp.name)

    assert (root / "src" / "a.py").read_text() == "v1\n"
    assert (root / "README.md").read_text() == "leia\n"
    assert not (root / "src" / "novo.py").exists()
    assert (root / "node_modules" / "x" / "big.js").exists()  # pasta ignorada intacta

    # Desfazer a restauração.
    store.restore(safety.name)
    assert (root / "src" / "a.py").read_text() == "v2 estragado\n"
    assert (root / "src" / "novo.py").exists()


def test_hard_linked_snapshots_are_not_modified_by_restore(tmp_path):
    root = make_project(tmp_path)
    store = CheckpointStore(root)
    first = store.create("um")
    (root / "README.md").write_text("mudou\n")
    second = store.create("dois")  # src/a.py vira hard link do primeiro
    store.restore(first.name)
    (root / "src" / "a.py").write_text("editado após restaurar\n")
    assert (first / "files" / "src" / "a.py").read_text() == "v1\n"
    assert (second / "files" / "src" / "a.py").read_text() == "v1\n"


def test_keeps_only_last_n(tmp_path):
    root = make_project(tmp_path)
    store = CheckpointStore(root, max_checkpoints=3)
    for i in range(5):
        (root / "README.md").write_text(f"{i}\n")
        store.create(f"c{i}")
    assert [c.reason for c in store.list()] == ["c4", "c3", "c2"]


def test_legacy_json_checkpoint_listed_but_not_restorable(tmp_path):
    root = make_project(tmp_path)
    d = root / ".fabrica" / "checkpoints"
    d.mkdir(parents=True)
    (d / "20260101-120000-open.json").write_text(json.dumps(
        {"timestamp": "20260101-120000", "reason": "open", "files": [{"path": "a"}]}))
    store = CheckpointStore(root)
    [cp] = store.list()
    assert cp.restorable is False
    with pytest.raises(CheckpointError):
        store.restore(cp.id)


def test_unique_ids_never_collide(tmp_path):
    ids = set()
    for _ in range(50):
        new = unique_id(tmp_path, "x")
        (tmp_path / new).mkdir()
        ids.add(new)
    assert len(ids) == 50


def test_restore_when_file_and_folder_swapped(tmp_path):
    root = make_project(tmp_path)
    store = CheckpointStore(root)
    cp = store.create("base")
    (root / "src" / "a.py").unlink()
    (root / "src" / "a.py").mkdir()            # arquivo virou pasta
    (root / "src" / "a.py" / "x.txt").write_text("x")
    import shutil
    shutil.rmtree(root / "src")
    (root / "src").write_text("agora sou arquivo")  # pasta virou arquivo
    store.restore(cp.name)
    assert (root / "src" / "a.py").read_text() == "v1\n"


def test_unchanged_files_are_not_rehashed(tmp_path, monkeypatch):
    import app.history.checkpoints as cpmod
    root = make_project(tmp_path)
    store = CheckpointStore(root)
    store.create("um")
    hashed = []
    real = cpmod._sha256
    monkeypatch.setattr(cpmod, "_sha256", lambda p: hashed.append(p.name) or real(p))
    (root / "README.md").write_text("mudou\n")
    store.create("dois")
    assert hashed == ["README.md"]


def test_same_mtime_and_size_do_not_hide_changes(tmp_path):
    import os
    root = make_project(tmp_path)
    path = root / "README.md"
    store = CheckpointStore(root)
    path.write_bytes(b"123")
    stamp = path.stat().st_mtime_ns
    first = store.create("original")
    path.write_bytes(b"456")
    os.utime(path, ns=(stamp, stamp))
    second = store.create("editado")
    assert second != first
    assert (first / "files" / "README.md").read_bytes() == b"123"
    assert (second / "files" / "README.md").read_bytes() == b"456"


def test_order_fixed_clock(tmp_path, monkeypatch):
    import app.history.checkpoints as module
    monkeypatch.setattr(module.time, "time_ns", lambda: 1700000000000000000)
    root = make_project(tmp_path)
    store = CheckpointStore(root, max_checkpoints=3)
    for i in range(14):
        (root / "README.md").write_text(str(i))
        store.create(f"v{99-i}")
    assert [c.reason for c in store.list()] == ["v86", "v87", "v88"]
