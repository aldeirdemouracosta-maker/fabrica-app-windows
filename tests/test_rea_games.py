"""Testes sem ROMs comerciais da opção REA para Jogos."""
from app.rea.inspection import inspect_game_image


def test_cue_tracks_and_indexes(tmp_path):
    (tmp_path / "disc.bin").write_bytes(b"\x00" * 32)
    cue = tmp_path / "disc.cue"
    cue.write_text(
        'FILE "disc.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n',
        encoding="utf-8",
    )
    report = inspect_game_image(cue)
    assert report["read_only"] is True
    assert report["referenced_files"][0]["exists"] is True
    assert report["tracks"][0]["mode"] == "MODE2/2352"
    assert report["tracks"][0]["indexes"][0]["position"] == "00:00:00"
    assert (tmp_path / "disc.bin").read_bytes() == b"\x00" * 32


def test_cue_rejects_out_of_folder_reference(tmp_path):
    cue = tmp_path / "disc.cue"
    cue.write_text('FILE "../private.bin" BINARY\nTRACK 01 MODE2/2352\n')
    report = inspect_game_image(cue)
    assert report["referenced_files"] == []
    assert any("recusada" in warning for warning in report["warnings"])


def test_bin_inspection_does_not_mutate_file(tmp_path):
    rom = tmp_path / "example.bin"
    rom.write_bytes(b"PlayStation image synthetic fixture")
    before = rom.read_bytes()
    report = inspect_game_image(rom)
    assert report["format"] == "BIN"
    assert report["size_bytes"] == len(before)
    assert rom.read_bytes() == before
