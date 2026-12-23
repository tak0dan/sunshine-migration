import os
import unittest
from helpers import Base

OWNER = "nix-management,immutability,pentesting,tor-bridging,builders"


class Build(Base):
    def test_owner_example_plans_and_applies(self):
        pl = self.json("build", "--features", OWNER, "--moons", "all", "--dry-run")
        self.assertEqual(pl["to"]["sun"], "custom")
        for f in OWNER.split(",") + ["moon-luna", "moon-antares", "moon-osint"]:
            self.assertIn(f, pl["to"]["features"])
        self.assertTrue(any("immutability + pentesting" in n for n in pl["notes"]))
        self.assertTrue(any("tor-bridging + pentesting" in n for n in pl["notes"]))
        self.assertTrue(pl["read_only_after"])
        self.run_cli("build", "--features", OWNER, "--moons", "all", "--look", "custom", "--name", "Aurora", "--primary", "#4d8bff", "--yes")
        have = self.installed()
        for p in ("nix", "snapper", "archiso", "apparmor", "sunshine-edition-polaris", "sunshine-edition-betelgeuse", "sunshine-moon-luna"):
            self.assertIn(p, have, p)
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "custom\n")
        sun = self.read("etc/sunshine/sun")
        self.assertIn("sun=custom", sun)
        self.assertIn("name=Aurora", sun)
        for f in OWNER.split(","):
            self.assertIn(f, sun)
        self.assertIn("luna", self.read("var/lib/sunshine/moons"))
        self.assertTrue({"nix-daemon.socket", "sunshine-polaris.service"} <= self.units())
        self.assertNotIn("sunshine-polaris on", self.calls())
        s = self.json("status")
        self.assertEqual((s["sun"], s["look"]["name"]), ("custom", "Aurora"))
        res = self.json("verify")
        self.assertTrue(all(r["ok"] for r in res), res)

    def test_immutability_with_portage_conflicts(self):
        out = self.run_cli("build", "--features", "immutability,portage-layer", "--yes", expect=3)
        self.assertIn("conflicts with", out)
        self.assertIn("read-only /usr", out)
        out = self.run_cli("feature", "add", "portage-layer", "--yes")
        out = self.run_cli("feature", "add", "immutability", "--yes", expect=3)
        self.assertIn("Portage", out)

    def test_two_looks_and_unknown_feature_refused(self):
        self.run_cli("build", "--features", "nonsense", "--yes", expect=3)
        self.run_cli("build", "--yes", expect=3)

    def test_remove_one_feature_keeps_the_others(self):
        self.run_cli("build", "--features", "immutability,tor-bridging,pentesting", "--yes")
        edition_pol = "sunshine-edition-polaris"
        self.run_cli("feature", "remove", "tor-bridging", "--yes", "--purge")
        have = self.installed()
        self.assertIn(edition_pol, have)               # still needed by pentesting
        self.assertIn("apparmor", have)
        self.assertIn("snapper", have)                 # immutability untouched
        self.assertIn("sunshine-polaris off", self.calls())
        self.assertNotIn("sunshine-polaris.service", self.units())
        self.assertIn("sunshine-betelgeuse-readonly.service", self.units())
        self.assertEqual(self.json("status")["features"], ["immutability", "pentesting"])
        self.run_cli("feature", "remove", "pentesting", "--yes", "--purge")
        self.assertNotIn(edition_pol, self.installed())
        self.assertIn("sunshine-edition-betelgeuse", self.installed())
        self.assertEqual(self.json("status")["features"], ["immutability"])

    def test_remove_refused_when_required(self):
        self.run_cli("feature", "remove", "immutability", "--yes", expect=3)

    def test_feature_add_then_sun_name_follows(self):
        self.run_cli("feature", "add", "recovery", "--yes")
        self.assertEqual(self.json("status")["sun"], "eliz")           # exactly the features of Eliz: it is Eliz
        self.run_cli("feature", "add", "tor-bridging", "--yes")
        self.assertEqual(self.json("status")["sun"], "custom")
        self.run_cli("undo", "--yes")
        self.assertEqual(self.json("status")["sun"], "eliz")

    def test_undo_build(self):
        before = self.tree()
        self.run_cli("build", "--features", OWNER, "--moons", "luna,io", "--yes")
        self.run_cli("undo", "--yes")
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.installed(), {"sunshine-base"})

    def test_identity_keep_and_neutral(self):
        self.run_cli("apply", "polaris", "--yes")
        self.run_cli("build", "--features", "immutability", "--identity", "keep", "--yes")
        self.assertEqual(self.json("status")["look"]["sun"], "polaris")
        self.run_cli("build", "--features", "immutability", "--identity", "neutral", "--yes")
        self.assertEqual(self.json("status")["look"]["sun"], "sol")

    def test_moon_shortcuts(self):
        pl = self.json("plan", "betelgeuse", "--moons", "luna,io")
        self.assertEqual([f for f in pl["features_add"] if f.startswith("moon-")], ["moon-luna", "moon-io"])
        self.run_cli("plan", "betelgeuse", "--moons", "web", expect=3)


if __name__ == "__main__":
    unittest.main()
