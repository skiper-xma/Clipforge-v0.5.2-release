import unittest
from clipforge.export_presets import PRESETS, get_preset

class ExportPresetTests(unittest.TestCase):
    def test_all_profiles_have_valid_even_dimensions(self):
        for key, preset in PRESETS.items():
            with self.subTest(key=key):
                preset.validate()
                self.assertEqual(preset.key, key)
                self.assertEqual(preset.width % 2, 0)
                self.assertEqual(preset.height % 2, 0)

    def test_platform_profiles_are_vertical(self):
        for key in ('shorts', 'reels', 'tiktok'):
            preset = get_preset(key)
            self.assertEqual((preset.width, preset.height), (1080, 1920))

    def test_landscape_and_square_profiles(self):
        self.assertEqual((get_preset('landscape').width, get_preset('landscape').height), (1920, 1080))
        self.assertEqual((get_preset('square').width, get_preset('square').height), (1080, 1080))

    def test_unknown_profile_is_actionable(self):
        with self.assertRaisesRegex(ValueError, 'Unknown export preset'):
            get_preset('cinema-ultra')

if __name__ == '__main__': unittest.main()
