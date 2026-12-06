"""paths.write_json_durable: a power cut must leave the old file or the new one, never an empty one.

    python -m pytest controller/fixed_gait/webui/tests/test_durable_write.py -v
"""
import json
import os

import pytest

import paths


def test_writes_the_json_and_leaves_no_temporary(tmp_path):
    p = str(tmp_path / "a.json")
    paths.write_json_durable(p, {"x": 1.5, "y": [1, 2]})
    with open(p, encoding="utf-8") as f:
        assert json.load(f) == {"x": 1.5, "y": [1, 2]}
    assert os.listdir(tmp_path) == ["a.json"]


def test_replaces_an_existing_file(tmp_path):
    p = str(tmp_path / "a.json")
    paths.write_json_durable(p, {"v": 1})
    paths.write_json_durable(p, {"v": 2})
    with open(p, encoding="utf-8") as f:
        assert json.load(f) == {"v": 2}


def test_forces_the_file_and_its_directory_to_disk(tmp_path, monkeypatch):
    synced = []
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real(fd)))
    paths.write_json_durable(str(tmp_path / "a.json"), {"v": 1})
    assert len(synced) == 2                       # the data, then the directory entry


def test_a_failed_dump_keeps_the_old_file(tmp_path):
    p = str(tmp_path / "a.json")
    paths.write_json_durable(p, {"v": 1})
    with pytest.raises(TypeError):
        paths.write_json_durable(p, {"v": object()})          # not JSON-serialisable
    with open(p, encoding="utf-8") as f:
        assert json.load(f) == {"v": 1}
