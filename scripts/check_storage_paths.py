"""Run with the project Python interpreter to check storage in isolated directories."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from utilities import functions as paths


def check():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        binary, home, roaming = root / "install", root / "home", root / "Roaming"
        binary.mkdir()
        with (patch.object(paths, "get_exe_parent_dir", return_value=binary),
              patch.object(paths, "get_script_parent_dir", return_value=root / "source"),
              patch.object(Path, "home", return_value=home),
              patch.dict(os.environ, APPDATA=str(roaming)),
              patch.object(sys, "frozen", True, create=True)):
            # Neither a writable installation nor sibling downloads imply portable mode.
            (binary / "downloads").mkdir()
            for platform in ("win32", "linux", "darwin"):
                with patch.object(sys, "platform", platform):
                    expected = home / ".playform"
                    data = roaming / "joybytes" / "playform" if platform == "win32" else expected
                    assert Path(paths.get_app_path()) == expected
                    assert Path(paths.get_data_dir()) == data
                    assert Path(paths.get_cache_dir()) == expected / "cache"
                    assert Path(paths.get_bin_dir()) == expected / "bin"
                    assert Path(paths.get_assets_dir()) == binary / "assets"
                    assert Path(paths.get_logs_dir()) == expected / "logs"
            assert not (binary / "data").exists()
            (binary / "data").mkdir()
            assert Path(paths.get_app_path()) == binary
            assert Path(paths.get_data_dir()) == binary / "data"
            assert Path(paths.get_cache_dir()) == binary / "cache"
            assert Path(paths.get_bin_dir()) == binary / "bin"
            with patch.object(sys, "frozen", False):
                assert Path(paths.get_data_dir()) == root / "source" / "data"
                assert Path(paths.get_cache_dir()) == root / "source" / "data" / "cache"
                assert Path(paths.get_app_path()) == root / "source"


if __name__ == "__main__":
    check()
    print("Storage layout checks passed.")
