
from pathlib import Path
import json
from app.core.app_info import APP_VERSION, APP_CHANNEL

def test_version_is_3_0_0():
    assert APP_VERSION == "3.0.0"
    assert APP_CHANNEL == "Agente Local"

def test_release_metadata_matches():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    data = json.loads((root/"release"/"release.json").read_text(encoding="utf-8"))
    assert data["version"] == "3.0.0"
    assert data["target_os"] == "Windows 10/11 x64"
    assert data["channel"] == "Agente Local"
