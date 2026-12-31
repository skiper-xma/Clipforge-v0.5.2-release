import unittest
from unittest.mock import patch

from clipforge.reframing import clamp_crop_origin, crop_trajectory_expression, smooth_centers


class ReframingTests(unittest.TestCase):
    def test_crop_origin_is_clamped_inside_source(self):
        self.assertEqual(clamp_crop_origin(1.0, 400, 1000), 600)
        self.assertEqual(clamp_crop_origin(0.0, 400, 1000), 0)
        self.assertEqual(clamp_crop_origin(.5, 1400, 1000), 0)

    def test_two_sample_pan_preserves_distinct_origins(self):
        centers = smooth_centers([(0.2, 0.5), (0.8, 0.5)], radius=1)
        self.assertEqual(centers, [(0.2, 0.5), (0.8, 0.5)])

    def test_trajectory_is_smoothed_and_has_bounded_positions(self):
        centers = smooth_centers([(0.1, .5), (.9, .5), (.2, .5)])
        self.assertEqual(len(centers), 3)
        trajectory = crop_trajectory_expression(centers, source_width=1920, source_height=1080,
                                                crop_width=608, crop_height=1080, duration=4)
        self.assertIsNotNone(trajectory)
        self.assertIn("if(lt(t", trajectory[0])


    def test_no_detected_face_uses_center_crop_filter(self):
        from unittest.mock import patch
        from clipforge.engine import Candidate, _smart_face_filter
        from clipforge.media import VideoInfo
        with patch("clipforge.media.probe_video", return_value=VideoInfo(2.0, 1920, 1080, 100)), \
             patch("clipforge.optional_media.extract_png", return_value=b"png"), \
             patch("clipforge.reframing.face_center", return_value=None):
            result = _smart_face_filter(__import__("pathlib").Path("sample.mp4"),
                                       Candidate(0, 2, 0, ""), 608, 1080)
        self.assertEqual(result, "scale=608:1080:force_original_aspect_ratio=increase,crop=608:1080,setsar=1")

    def test_missing_face_detector_returns_no_center(self):
        with patch("clipforge.reframing.cv2", None):
            from clipforge.reframing import face_center
            self.assertIsNone(face_center("missing.png"))


if __name__ == "__main__":
    unittest.main()
