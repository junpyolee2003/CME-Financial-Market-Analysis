import hashlib
import json
import subprocess
from pathlib import Path

from services.api import macro


ROOT=Path(__file__).resolve().parents[1]


def test_dashboard_baseline_is_tracked_and_self_verifying():
    manifest=macro.verify_tracked_baseline()
    assert manifest["frozen"] is True
    assert manifest["immutable"] is True
    for source in manifest["source_artifacts"]:
        assert subprocess.run(["git","ls-files","--error-unmatch",source["path"]],cwd=ROOT,capture_output=True).returncode==0
    for path in macro.REQUIRED_BASELINE_PATHS:
        relative=path.relative_to(ROOT)
        assert relative.parts[:3]==("analysis","snapshots","dashboard_baseline_v1")
        assert subprocess.run(["git","ls-files","--error-unmatch",str(relative)],cwd=ROOT,capture_output=True).returncode==0
        assert subprocess.run(["git","check-ignore",str(relative)],cwd=ROOT,capture_output=True).returncode!=0
    for artifact in manifest["artifacts"]:
        path=macro.BASELINE_DIR/artifact["path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest()==artifact["sha256"]


def test_macro_startup_inputs_do_not_depend_on_ignored_runtime_outputs():
    source=Path(macro.__file__).read_text(encoding="utf-8")
    assert "data/processed" not in source
    assert "data/update_cache" not in source
    payload=macro.overview_payload()
    assert payload["regime"]["final_regime"]
    assert len(payload["regime"]["history"])==9
    assert len(payload["blocks"])==6
    verification=json.loads(macro.VERIFY_PATH.read_text(encoding="utf-8"))
    assert payload["regime"]["effective_date"].startswith(verification["effective_date"])
