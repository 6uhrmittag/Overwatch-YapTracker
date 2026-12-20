"""The build leaves out what the app doesn't use (#773): keep the two in step."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def spec_tuple(name: str) -> tuple[str, ...]:
    spec = (ROOT / "packaging" / "yaptracker.spec").read_text(encoding="utf-8")
    found = re.search(rf"^{name} = \(([^)]*)\)", spec, re.MULTILINE)
    assert found, f"{name} is gone from packaging/yaptracker.spec"
    return tuple(re.findall(r'"([^"]+)"', found[1]))


def test_no_nicegui_element_is_used_whose_library_the_build_leaves_out():
    left_out = spec_tuple("UNUSED_NICEGUI")
    assert "plotly" in left_out
    names = "|".join((*left_out, "scene_view", "highchart"))
    uses = re.compile(rf"\bui\.({names})\b")
    hits = [
        f"{path.relative_to(ROOT)}: ui.{found[1]}"
        for path in sorted((ROOT / "src").rglob("*.py"))
        for found in uses.finditer(path.read_text(encoding="utf-8"))
    ]
    assert hits == [], (
        "packaging/yaptracker.spec leaves this element's JavaScript out of the app "
        "(UNUSED_NICEGUI): take it off that list first"
    )


def test_the_app_never_opens_videos_with_opencv():
    assert "opencv_videoio_ffmpeg" in spec_tuple("UNUSED_BINARIES")
    uses = re.compile(r"\b(VideoCapture|VideoWriter)\b")
    hits = [
        str(path.relative_to(ROOT))
        for path in sorted((ROOT / "src").rglob("*.py"))
        if uses.search(path.read_text(encoding="utf-8"))
    ]
    assert hits == [], "the build leaves OpenCV's ffmpeg plugin out (UNUSED_BINARIES)"
