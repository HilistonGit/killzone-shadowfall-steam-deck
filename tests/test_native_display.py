from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from paths import ROOT
sys.path.insert(0, str(ROOT / "launcher"))
import deck_native_menu as menu
import kzsf_launcher as launcher


class NativeDisplayTest(unittest.TestCase):
    def test_three_sizes_keep_normal_vblank(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / menu.BASE / "settings"
            source.mkdir(parents=True)
            (source / "displaysettings.gum").write_text(
                '<!-- 30 FPS Lock --><listitem><selectview onchange="script(displaysettingscript,OnChange30fpslock)" '
                'defaultvalue="@data{settings{display/30fpslock/text()}}"><selectviewitem/></selectview></listitem>'
                '\nfunction OnChange30fpslock(event)')
            folder = root / "native-menu"
            folder.mkdir()
            ini = root / "settings.ini"
            ini.write_text("fps_limit=0\nrender_resolution=720p\n")
            with patch.object(launcher, "USER_DIR", root), patch.object(launcher, "SETTINGS_FILE", ini), patch.dict(
                os.environ, {"KZSF_NATIVE_DISPLAY_MENU": "1", "KZSF_NATIVE_FRAME_PACING": "1",
                             "KZSF_INIT_NATIVE_LOCK": "0", "GOW3_NATIVE_UI_720": "1"}
            ):
                settings = dict(launcher.load_launcher(), game_dir=str(root))
                for key, size in menu.SIZES.items():
                    (folder / "resolution").write_text(key)
                    env = launcher.game_env(settings, launcher.load_graphics(), False)
                    pixels = size.replace("×", "x")
                    for field in ("GOW3_OUTPUT_RES", "GOW3_RENDER_RES", "GOW3_WINDOW_SIZE"):
                        self.assertEqual(env[field], pixels)
                    self.assertEqual((env["GOW3_VBLANK_HZ"], env["GOW3_FPS_LIMIT"]), ("60", "0"))
                    gum = (folder / "displaysettings.gum").read_text(encoding="utf-8")
                    self.assertIn("script(displaysettingscript,OnChangeDeckResolution)", gum)
                    self.assertIn(f'local deckresolution = "{key}"', gum)
                    self.assertIn("script(displaysettingscript,OnChangeDeckUpscaler)", gum)
                    self.assertEqual(gum.count("script(displaysettingscript,OnChangeDeckUpscaler)"), 1)
                    appliers = gum.split("script(displaysettingscript,OnChangeDeckUpscaler)", 1)[1]
                    options = appliers.split("</selectview>", 1)[0]
                    self.assertLess(options.index('value="off"'), options.index('value="fsr1"'))
                    self.assertLess(options.index('value="fsr1"'), options.index('value="fsr3"'))
                    self.assertIn('OnChangeDeckLod', gum)
                    self.assertIn('OnDeckExit', gum)
                    self.assertNotIn('open(file:///settings/deck_', gum)
                    self.assertIn('local deckupscaler = "off"', gum)
                    self.assertIn('DeckRequest("" .. value)', gum)
                    self.assertIn('DeckRequest("scale_" .. value)', gum)
                    self.assertIn('DeckRequest("lod_" .. value)', gum)
                    self.assertIn('DeckRequest("exit")', gum)
                    self.assertFalse(list(folder.glob("deck_*.gum")))
                    self.assertIn("render_resolution=" + key, ini.read_text())
                    self.assertFalse((folder / "resolution").exists())
