from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import projectctl  # noqa: E402


def make_probe(
    width: int,
    height: int,
    duration: float = 55.0,
) -> dict:
    return {
        "format": {
            "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
            "duration": str(duration),
        },
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": width,
                "height": height,
            },
            {"codec_type": "audio", "codec_name": "aac"},
        ],
    }


class MediaValidationTest(unittest.TestCase):
    def test_expected_dimensions_follow_project_aspect_ratio(self) -> None:
        self.assertEqual(projectctl.expected_video_dimensions("16:9"), (1280, 720))
        self.assertEqual(projectctl.expected_video_dimensions("9:16"), (720, 1280))
        self.assertEqual(projectctl.expected_video_dimensions("1:1"), (720, 720))
        self.assertEqual(
            projectctl.expected_video_dimensions("2.35:1"),
            (1692, 720),
        )
        self.assertIsNone(projectctl.expected_video_dimensions("invalid"))

    def test_wrong_aspect_dimensions_are_rejected(self) -> None:
        issues: list[dict[str, str]] = []
        duration = projectctl.validate_video_probe(
            "无字幕母版",
            make_probe(720, 720),
            {
                "format": "series",
                "aspect_ratio": "16:9",
                "target_total_seconds": "550",
            },
            (1280, 720),
            issues,
        )
        self.assertEqual(duration, 55.0)
        self.assertIn("QC_RESOLUTION", {item["code"] for item in issues})

    def test_matching_aspect_dimensions_pass(self) -> None:
        issues: list[dict[str, str]] = []
        duration = projectctl.validate_video_probe(
            "烧录字幕版",
            make_probe(1280, 720),
            {
                "format": "series",
                "aspect_ratio": "16:9",
                "target_total_seconds": "550",
            },
            (1280, 720),
            issues,
        )
        self.assertEqual(duration, 55.0)
        self.assertFalse(
            [
                item
                for item in issues
                if item["code"] in {"QC_RESOLUTION", "QC_VIDEO_CODEC", "QC_AUDIO_CODEC"}
            ]
        )

    def test_delivery_files_must_match_qc_file_by_path_or_hash(self) -> None:
        with tempfile.TemporaryDirectory(prefix="short-drama-hash-") as temp:
            root = Path(temp)
            first = root / "qc.mp4"
            identical = root / "delivery.mp4"
            different = root / "other.mp4"
            first.write_bytes(b"same media bytes")
            identical.write_bytes(b"same media bytes")
            different.write_bytes(b"different media")
            self.assertTrue(projectctl.media_files_equivalent(first, first))
            self.assertTrue(projectctl.media_files_equivalent(first, identical))
            self.assertFalse(projectctl.media_files_equivalent(first, different))


if __name__ == "__main__":
    unittest.main()
