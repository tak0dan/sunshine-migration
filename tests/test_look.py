import json
import os
import subprocess
import sys
import unittest
from helpers import Base, HERE, OS_SRC, STUBS, engine, model
from sunshine_migration import look as lk


class Colours(unittest.TestCase):
    def test_name_rules(self):
        builtin = ["Sol", "Polaris", "sol"]
        self.assertEqual(lk.check_name("Aurora", builtin), "Aurora")
        for bad in ("", "  ", "SunshineOS", "Sunshine OS", "sunshine-os", "polaris", "9lives", "a/b", "x" * 30):
            with self.assertRaises(lk.LookError, msg=bad):
                lk.check_name(bad, builtin)
        self.assertEqual(lk.slug("Aurora Borealis"), "aurora-borealis")

    def test_colour_input(self):
        pal = {"polaris": "#f4f6ff"}
        self.assertEqual(lk.resolve_colour("#AABBCC", pal), "#aabbcc")
        self.assertEqual(lk.resolve_colour("sun:polaris", pal), "#f4f6ff")
        self.assertEqual(lk.resolve_colour("polaris", pal), "#f4f6ff")
        for bad in ("red", "#12345", "#gggggg", ""):
            with self.assertRaises(lk.LookError):
                lk.resolve_colour(bad, pal)

    def test_golden_values(self):
        d = lk.derive("#4d8bff")
        self.assertEqual(d["boot"], "#4d8bff")                        # already legible on black: untouched
        self.assertEqual(d["ansi"], "38;2;77;139;255")
        self.assertEqual(d["notes"], [])
        self.assertEqual(lk.derive("#4d8bff", "#ffd83d")["accent"], "#ffd83d")

    def test_dark_colour_is_lifted_and_reported(self):
        from sunshine_migration import designmath as dm
        d = lk.derive("#101040")
        self.assertGreaterEqual(dm.contrast(d["boot"], "#000000"), 4.5)
        self.assertNotEqual(d["boot"], "#101040")
        self.assertTrue(any("boot log colour moved" in n for n in d["notes"]))
        self.assertAlmostEqual(dm.parse(d["boot"])[2], dm.parse("#101040")[2], delta=2)   # only the lightness moved

    def test_accent_fill_always_legible(self):
        from sunshine_migration import designmath as dm
        for c in ("#ffc46b", "#4cc94c", "#f4f6ff", "#a566ff", "#e8ff00", "#000000", "#ffffff", "#808080"):
            f = lk.accent_fill(c)
            self.assertGreaterEqual(dm.contrast(lk.best_on(f), f), 4.5, c)

    def test_repaint_text_moves_hue_and_keeps_grey_and_structure(self):
        paint = lk.repainter("#ffc46b", "#4d8bff")
        src = "\x1b[38;2;255;196;107m▀\x1b[48;2;128;128;128m▄\x1b[0m"
        out = lk.repaint_text(src, paint)
        self.assertIn("48;2;128;128;128", out)                         # grey stays
        self.assertNotIn("38;2;255;196;107", out)
        self.assertEqual(out.count("\x1b["), src.count("\x1b["))
        r, g, b = [int(x) for x in out.split("38;2;")[1].split("m")[0].split(";")]
        self.assertGreater(b, r)                                       # warm became blue
        self.assertEqual(lk.repainter("#ffc46b", "#ffc46b")((255, 196, 107)), (255, 196, 107))   # same colour: identity

    def test_repaint_png(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("no PIL")
        import tempfile
        d = tempfile.mkdtemp()
        Image.new("RGBA", (4, 4), (255, 196, 107, 255)).save(d + "/a.png")
        lk.repaint_png(d + "/a.png", d + "/b.png", lk.repainter("#ffc46b", "#4d8bff"))
        r, g, b, a = Image.open(d + "/b.png").getpixel((1, 1))
        self.assertTrue(b > r and a == 255)


class Looks(Base):
    def art(self):
        return {l.split()[-1] for l in self.calls().splitlines() if l.startswith("install")}

    def test_polaris_look_on_sol_touches_only_art(self):
        self.write("usr/share/xsessions/plasma.desktop", "")
        pl = self.json("look", "polaris", "--dry-run")
        self.assertEqual(pl["packages_install"], ["sunshine-art-polaris"])
        self.assertEqual(pl["features_add"] + pl["features_remove"], [])
        self.run_cli("look", "polaris", "--yes")
        self.assertEqual(self.installed(), {"sunshine-base", "sunshine-art-polaris"})
        self.assertEqual(self.json("status")["sun"], "sol")
        self.assertEqual(json.loads(self.read("etc/sunshine/look"))["name"], "Polaris")
        self.assertIn("sunshine-visuals set polaris", self.calls())
        self.assertEqual(os.readlink(self.p("etc/sunshine/edition-logo.png")), "/usr/share/sunshine/editions/polaris/logo.png")
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "sol\n")           # the real sun stays truthful
        self.run_cli("look", "undo", "--yes")
        self.assertEqual(self.installed() - {"sunshine-art-polaris"}, {"sunshine-base"})
        self.assertFalse(os.path.exists(self.p("etc/sunshine/look")))

    def test_betelgeuse_setup_with_sirius_look(self):
        self.run_cli("apply", "betelgeuse", "--yes")
        have = self.installed()
        self.run_cli("look", "sirius", "--yes")
        self.assertEqual(self.installed() - have, {"sunshine-art-sirius"})
        self.assertEqual(self.json("status")["sun"], "betelgeuse")
        self.assertIn("immutability", self.json("status")["features"])
        self.assertIn("READONLY=yes", self.read("etc/sunshine/betelgeuse.conf"))
        self.assertEqual(self.json("status")["look"]["name"], "Sirius")
        self.run_cli("look", "undo", "--yes")
        self.assertEqual(self.json("status")["look"]["sun"], "betelgeuse")
        self.assertEqual(self.read("etc/sunshine/visuals").strip(), "betelgeuse")

    def test_wallpapers_for_desktops_not_window_managers(self):
        self.write("usr/share/wayland-sessions/hyprland.desktop", "")
        v = self.json("look", "polaris", "--dry-run")["visual"]
        self.assertIn("only window managers", v["wallpapers"])
        self.assertIn("hyprland", v["wallpapers"])
        self.write("usr/share/xsessions/xfce.desktop", "")
        v = self.json("look", "polaris", "--dry-run")["visual"]
        self.assertTrue(v["wallpapers"].startswith("desktop environments only: xfce"))
        self.assertNotIn("hyprland", v["wallpapers"])
        des, wms = engine.sessions(engine.Ctx(self.root))
        self.assertEqual((des, wms), (["xfce"], ["hyprland"]))
        # no wallpaper command is issued for a WM-only system
        os.remove(self.p("usr/share/xsessions/xfce.desktop"))
        self.run_cli("look", "polaris", "--yes")
        self.assertNotIn("set-wallpaper", self.calls())

    def test_user_modified_file_kept(self):
        self.write("etc/sunshine/edition-logo.png", "my own logo")
        self.run_cli("look", "polaris", "--yes")
        self.assertEqual(open(self.p("etc/sunshine/edition-logo.png.pre-migration")).read(), "my own logo")
        self.run_cli("look", "undo", "--yes")
        self.assertEqual(self.read("etc/sunshine/edition-logo.png"), "my own logo")

    def test_custom_look_from_file_and_colours(self):
        logo = os.path.join(self.tmp, "mine.txt")
        open(logo, "w").write("\x1b[38;2;1;2;3mX\x1b[0m\n")
        self.run_cli("look", "custom", "--name", "Aurora", "--primary", "#4d8bff", "--accent", "polaris", "--logo", logo, "--yes")
        rec = json.loads(self.read("etc/sunshine/look"))
        self.assertEqual((rec["name"], rec["slug"], rec["primary"], rec["accent"]), ("Aurora", "aurora", "#4d8bff", "#f4f6ff"))
        self.assertTrue(rec["ansi"].startswith("38;2;"))
        self.assertEqual(open(self.p("etc/sunshine/fastfetch/logos/aurora.txt")).read(), "\x1b[38;2;1;2;3mX\x1b[0m\n")
        self.assertIn("--list-logos autocompletion", self.calls())
        self.run_cli("look", "undo", "--yes")
        self.assertFalse(os.path.exists(self.p("etc/sunshine/fastfetch/logos/aurora.txt")))

    def test_custom_look_repaint(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("no PIL")
        os.makedirs(self.p("usr/share/sunshine/editions/polaris"), exist_ok=True)
        Image.new("RGBA", (4, 4), (244, 246, 255, 255)).save(self.p("usr/share/sunshine/editions/polaris/logo.png"))
        self.run_cli("look", "custom", "--name", "Aurora", "--repaint", "polaris", "--primary", "#4cc94c", "--yes")
        r, g, b, a = Image.open(self.p("etc/sunshine/fastfetch/logos/aurora.png")).getpixel((1, 1))
        self.assertTrue(g > r and g > b)
        self.assertEqual(os.readlink(self.p("etc/sunshine/edition-logo.png")), "/etc/sunshine/fastfetch/logos/aurora.png")

    def test_custom_look_rejections(self):
        for args in (["--name", "SunshineOS", "--primary", "#4d8bff"], ["--name", "Polaris"], ["--name", "Ok", "--primary", "blue"],
                     ["--name", "Ok", "--logo", "/nonexistent"], ["--name", "Ok", "--logo", "x", "--repaint", "polaris"]):
            self.run_cli("look", "custom", *args, "--yes", expect=3)
        self.run_cli("look", "polaris", "--name", "Aurora", "--yes", expect=3)       # name belongs to the custom look
        self.assertFalse(os.path.exists(self.p("etc/sunshine/look")))

    def test_feature_add_look_is_look(self):
        self.run_cli("feature", "add", "look-polaris", "--yes")
        self.assertEqual(self.json("status")["look"]["sun"], "polaris")
        self.assertEqual(self.json("status")["sun"], "sol")

    def test_failing_look_rolls_back(self):
        before = self.tree()
        os.environ["STUB_FAIL"] = "sunshine-visuals"
        self.run_cli("look", "polaris", "--yes", expect=1)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.installed(), {"sunshine-base"})


@unittest.skipUnless(OS_SRC and os.path.isdir(OS_SRC), "set SUNSHINE_OS_SRC to the SunshineOS checkout for the identity tests")
class Identity(Base):
    """The real sunshine-identity of the checkout, on the fake root (needs uid 0: run under `unshare -r`)."""

    def setUp(self):
        super().setUp()
        if os.geteuid() != 0:
            self.skipTest("needs uid 0 (unshare -r)")
        src = os.path.join(OS_SRC, "profile/airootfs/usr/share/sunshine/identity")
        os.makedirs(self.p("usr/share/sunshine/identity"))
        for f in os.listdir(src):
            open(self.p("usr/share/sunshine/identity/" + f), "w").write(open(os.path.join(src, f)).read())
        self.tools = os.path.join(self.tmp, "tools")
        os.makedirs(self.tools)
        for f in os.listdir(STUBS):
            os.symlink(os.path.join(STUBS, f), os.path.join(self.tools, f))
        os.remove(os.path.join(self.tools, "sunshine-identity"))
        os.symlink(os.path.join(OS_SRC, "profile/airootfs/usr/local/bin/sunshine-identity"), os.path.join(self.tools, "sunshine-identity"))
        os.environ["SUNSHINE_MIGRATION_TOOLS"] = self.tools
        os.environ["SUNSHINE_IDENTITY_ARCH"] = "x86_64"

    def osr(self):
        return dict(l.rstrip("\n").split("=", 1) for l in self.read("usr/lib/os-release").splitlines() if "=" in l)

    def test_builtin_sun_strings(self):
        self.run_cli("apply", "polaris", "--yes")
        o = self.osr()
        self.assertEqual(o["PRETTY_NAME"], '"Sunshine OS x86_64 (Polaris)"')
        self.assertEqual((o["VARIANT"], o["VARIANT_ID"], o["ID"]), ('"Polaris"', "polaris", "sunshineos"))
        self.assertEqual(o["ANSI_COLOR"], '"%s"' % ("38;2;" + ";".join(str(int(json.loads(self.read("etc/sunshine/look"))["primary"][i:i + 2], 16)) for i in (1, 3, 5))))
        self.assertEqual(self.read("etc/issue").strip(), "Sunshine OS \\r (\\l)")

    def test_sol_keeps_packaged_boot_colour(self):
        self.run_cli("apply", "polaris", "--yes")
        self.run_cli("apply", "sol", "--yes")
        self.assertEqual(self.osr()["ANSI_COLOR"], '"38;2;255;196;61"')
        self.assertEqual(self.osr()["PRETTY_NAME"], '"Sunshine OS x86_64 (Sol)"')

    def test_custom_name_exact_strings_and_truthful_identity(self):
        self.run_cli("build", "--features", "immutability,tor-bridging", "--look", "custom", "--name", "Aurora", "--primary", "#4d8bff", "--yes")
        o = self.osr()
        self.assertEqual(o["PRETTY_NAME"], '"Sunshine OS x86_64 (Aurora)"')
        self.assertEqual((o["VARIANT"], o["VARIANT_ID"], o["NAME"], o["ID"], o["ID_LIKE"]), ('"Aurora"', "custom", '"Sunshine OS"', "sunshineos", "arch"))
        self.assertEqual(o["ANSI_COLOR"], '"38;2;77;139;255"')
        self.assertIn("sun=custom", self.read("etc/sunshine/sun"))
        self.assertIn("name=Aurora", self.read("etc/sunshine/sun"))

    def test_look_on_real_sun_keeps_variant_id(self):
        self.run_cli("apply", "betelgeuse", "--yes")
        self.run_cli("look", "sirius", "--yes")
        o = self.osr()
        self.assertEqual((o["VARIANT_ID"], o["PRETTY_NAME"]), ("betelgeuse", '"Sunshine OS x86_64 (Sirius)"'))
        self.run_cli("look", "undo", "--yes")
        self.assertEqual(self.osr()["PRETTY_NAME"], '"Sunshine OS x86_64 (Betelgeuse)"')


if __name__ == "__main__":
    unittest.main()
