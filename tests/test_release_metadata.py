
from pathlib import Path
import json
from app.core.app_info import APP_VERSION, APP_CHANNEL

def test_version_is_support_ready_2_0_3():
    assert APP_VERSION == "2.0.3"
    assert APP_CHANNEL == "Support Ready"

def test_release_metadata_matches():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    data = json.loads((root/"release"/"release.json").read_text(encoding="utf-8"))
    assert data["version"] == "2.0.3"
    assert data["target_os"] == "Windows 10/11 x64"
    assert data["channel"] == "Support Ready"
