import itertools
import json
import os
import unittest
from helpers import Base, FLAVORS, model

ARCH = ("sol", "sirius", "betelgeuse", "capella", "polaris", "canopus", "eliz", "priorus")


def pk(sid, suns):
    return set(model.pkgs(suns[sid]))


class Matrix(Base):
    """Every from -> to pair of the Arch suns: the computed package diff equals what the flavor files say."""

    def test_all_pairs_match_flavor_files(self):
        suns = model.load_suns(FLAVORS)
        art = lambda sid: {p for p in pk(sid, suns) if p.startswith(model.ART)}
        n = 0
        for a, b in itertools.permutations(ARCH, 2):
            self.make_root(a, installed=sorted(pk(a, suns)))
            pl = self.json("plan", b)
            self.assertEqual(set(pl["packages_install"]), pk(b, suns) - pk(a, suns), f"{a}->{b} install")
            self.assertEqual(pl["to"]["sun"], b)
            pl = self.json("plan", b, "--purge")
            prot = {"sunshine-base", "sunshine-snapshot", "sunshine-starmap"}
            want = ((pk(a, suns) - art(a)) - (pk(b, suns) - art(b))) - prot
            self.assertEqual(set(pl["packages_remove"]), want, f"{a}->{b} remove")
            self.assertEqual(self.json("plan", b)["packages_remove"], [], "nothing is removed that a migration did not install")
            n += 1
        self.assertEqual(n, 56)

    def test_non_arch_suns_refused(self):
        for s in ("eirwen", "midra", "temple"):
            self.assertIn("not", self.run_cli("plan", s, expect=3))


class Safety(Base):
    def test_held_package_refused(self):
        self.write("etc/pacman.conf", "[options]\nIgnorePkg = lazygit\n")
        self.assertIn("held packages", self.run_cli("apply", "capella", "--yes", expect=3))

    def test_partial_upgrade_refused(self):
        os.environ["STUB_OUTDATED"] = "glibc"
        self.assertIn("partial upgrade", self.run_cli("apply", "capella", "--yes", expect=3))

    def test_logs_snapshots_backup_and_boot(self):
        self.write("etc/default/grub", "GRUB_X=1\n")
        self.run_cli("apply", "polaris", "--yes")
        log = self.read("var/log/sunshine/migration.log")
        self.assertIn("start", log)
        self.assertIn(" done ", log)
        ev = [json.loads(l) for l in self.read("var/lib/sunshine/care/journal/migration.jsonl").splitlines()]
        self.assertEqual(ev[-1]["type"], "done")
        self.assertIn("after migration", self.calls())
        self.assertIn("sunshine-boot-rebuild", self.calls() + "".join(s.get("note", "") for s in json.load(open(self.p("var/lib/sunshine/migration/state.json"))).get("steps", [])) or "sunshine-boot-rebuild")
        self.assertTrue(os.path.isdir(self.p("var/lib/sunshine/migration-backup")))
        self.assertTrue(self.json("status")["recorded"])
        self.run_cli("undo", "--yes")
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "sol\n")


class Custom(Base):
    def test_compose_export_import_roundtrip(self):
        self.run_cli("compose", "--features", "tor-bridging,developer-tools", "--look", "capella", "--yes")
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "custom\n")
        rec = json.loads(self.read("etc/sunshine/custom-sun.json"))
        self.assertEqual({(f["id"], f["source"]) for f in rec["features"]}, {("tor-bridging", "polaris"), ("developer-tools", "capella")})
        self.assertEqual(rec["look"]["id"], "look-capella")
        f = os.path.join(self.tmp, "recipe.json")
        self.run_cli("export", f)
        self.make_root("sol")
        self.run_cli("import", f, "--yes")
        self.assertEqual(json.loads(self.read("etc/sunshine/custom-sun.json"))["features"], rec["features"])
        self.run_cli("apply", "sol", "--yes")
        self.assertFalse(os.path.exists(self.p("etc/sunshine/custom-sun.json")))

    def test_visuals_alias_and_preview_change_nothing(self):
        before = self.tree()
        self.run_cli("visuals", "preview", "polaris")
        self.assertEqual(self.tree(), before)
        self.run_cli("visuals", "capella", "--yes")
        self.assertEqual(self.json("status")["sun"], "sol")
        self.assertEqual(self.json("status")["look"]["id"], "look-capella")

    def test_import_rejects_garbage(self):
        f = os.path.join(self.tmp, "x.json")
        open(f, "w").write('{"format": "x"}')
        self.assertIn("not a sunshine custom sun", self.run_cli("import", f, expect=3))

    def test_two_display_managers_conflict(self):
        for u in ("dm-a.service", "dm-b.service"):
            self.write(f"usr/lib/systemd/system/{u}", "[Install]\nAlias=display-manager.service\n")
        from sunshine_migration import engine
        ctx = engine.Ctx(self.root)
        with self.assertRaises(engine.Refuse) as e:
            engine.dm_choice(ctx, ["dm-a.service", "dm-b.service"])
        self.assertIn("--dm", str(e.exception))
        ctx = engine.Ctx(self.root, dm="dm-b.service")
        self.assertEqual(engine.dm_choice(ctx, ["dm-a.service", "dm-b.service"]), {"chosen": "dm-b.service", "dropped": ["dm-a.service"]})


if __name__ == "__main__":
    unittest.main()


class Identity(Base):
    def compose(self, *a, expect=0):
        return self.run_cli("compose", "--features", "tor-bridging,developer-tools", "--yes", *a, expect=expect)

    def test_name_rules(self):
        from sunshine_migration import look as lk
        suns = [s.get("name", i) for i, s in model.load_suns(FLAVORS).items()]
        for bad in ("", "  ", "Polaris", "sunshine os", "9lives", "a/b", "x" * 25, "na\nme", "Ünï"):
            with self.assertRaises(lk.LookError, msg=bad):
                lk.check_name(bad, suns)
        self.assertEqual(lk.check_name("Aurora 2", suns), "Aurora 2")

    def test_palette_contrast_and_light_variant(self):
        from sunshine_migration import look as lk, designmath as d
        for c in ("#101010", "#ffffff", "#4d8bff", "#ffff00"):
            r = lk.derive(c)
            self.assertGreaterEqual(d.contrast(r["boot"], "#000000"), 4.5)
            self.assertGreaterEqual(d.contrast(r["light_text"], "#ffffff"), 4.4)
            self.assertGreaterEqual(d.contrast(r["on_accent"], r["accent_fill"]), 4.5)

    def test_logo_validation(self):
        from sunshine_migration import look as lk
        f = os.path.join(self.tmp, "l")
        open(f, "wb").write(b"\x89PNG\r\n\x1a\n" + b"0" * 10)
        self.assertEqual(lk.check_logo(f), "png")
        open(f, "w").write('<svg xmlns="http://www.w3.org/2000/svg"><circle r="4"/></svg>')
        self.assertEqual(lk.check_logo(f), "svg")
        for bad in ("<svg><script>x</script></svg>", "<svg><image href=\"http://evil/x.png\"/></svg>", "GIF89a"):
            open(f, "w").write(bad)
            with self.assertRaises(lk.LookError):
                lk.check_logo(f)
        open(f, "wb").write(b"\x89PNG\r\n\x1a\n" + b"0" * (lk.MAX_LOGO + 1))
        with self.assertRaises(lk.LookError):
            lk.check_logo(f)

    def test_registered_only_after_success_and_deduplicated(self):
        reg = "etc/sunshine/flavors.d/custom.json"
        steps = self.json("compose", "--features", "tor-bridging,developer-tools", "--dry-run", "--yes")["steps"]
        os.environ["SUNSHINE_MIGRATION_FAIL_AFTER"] = [x["id"] for x in steps if x["kind"] == "record"][0]
        self.compose("--look", "custom", "--name", "Aurora", "--primary", "#4d8bff", expect=1)
        self.assertFalse(os.path.exists(self.p(reg)), "a failed run leaves no registration")
        self.assertFalse(os.path.exists(self.p("etc/sunshine/custom-sun.json")))
        os.environ.pop("SUNSHINE_MIGRATION_FAIL_AFTER")
        self.compose("--look", "custom", "--name", "Aurora", "--primary", "#4d8bff")
        r = json.loads(self.read(reg))
        self.assertEqual((r["id"], r["name"], r["custom"], r["color"]), ("custom", "Aurora", True, "#4d8bff"))
        self.assertEqual(len(r["features"]), len(set(r["features"])))
        self.assertEqual(r["inherited_from"]["tor-bridging"], "polaris")
        self.assertEqual(r["inherited_from"]["developer-tools"], "capella")
        rec = json.loads(self.read("etc/sunshine/custom-sun.json"))
        ids = [f["id"] for f in rec["features"]]
        self.assertEqual(len(ids), len(set(ids)))
        # the Starmap loader lists it, once
        import subprocess
        flav = os.path.join(HERE_OS(), "pkgs/sunshine-starmap/bin/sunshine-flavor") if HERE_OS() else ""
        if flav and os.path.exists(flav):
            out = subprocess.run([flav, "list"], capture_output=True, text=True,
                                 env={**os.environ, "SUNSHINE_FLAVORS": FLAVORS, "SUNSHINE_FLAVORS_EXTRA": self.p("etc/sunshine/flavors.d")}).stdout
            self.assertEqual(out.count("Aurora"), 1, out)
        self.run_cli("undo", "--yes")
        self.assertFalse(os.path.exists(self.p(reg)), "undo removes the registration")

    def test_mix_everything(self):
        feats = model.derive(model.load_suns(FLAVORS), FLAVORS)
        allf = [f["id"] for f in feats.values() if f["kind"] == "feature" and f["id"] not in ("immutability", "portage-layer")]
        pl = self.json("compose", "--features", ",".join(allf), "--moons", "all", "--dry-run", "--yes")
        self.assertEqual(pl["to"]["sun"], "custom")
        ids = pl["to"]["features"]
        self.assertEqual(len(ids), len(set(ids)))
        # the conflict is surfaced, not silently resolved
        out = self.run_cli("compose", "--features", "immutability,portage-layer", "--dry-run", "--yes", expect=3)
        self.assertIn("conflicts", out)


def HERE_OS():
    return os.environ.get("SUNSHINE_OS_SRC", "")


class Translated(Base):
    def test_plan_in_uk_es_fr(self):
        src = HERE_OS()
        if not src:
            self.skipTest("SUNSHINE_OS_SRC is not set")
        import subprocess
        import sys
        for lang, loc, word in (("uk", "uk_UA.UTF-8", "додатки"), ("es", "es_ES.UTF-8", "complementos"), ("fr", "fr_FR.UTF-8", "modules")):
            env = {**os.environ, "LC_ALL": loc, "SUNSHINE_LIB": os.path.join(src, "overlay/system/usr/local/lib/sunshine"),
                   "SUNSHINE_I18N": os.path.join(src, "overlay/system/usr/share/sunshine/i18n"), "HOME": self.tmp,
                   "PYTHONPATH": os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")}
            r = subprocess.run([sys.executable, "-c", "import sys; from sunshine_migration.cli import main; sys.exit(main())", "--root", self.root, "plan", "capella"],
                               capture_output=True, text=True, env=env)
            self.assertIn(word, r.stdout, (lang, r.stdout, r.stderr))
