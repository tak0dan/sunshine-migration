import unittest
from helpers import FLAVORS, model


class Model(unittest.TestCase):
    def setUp(self):
        self.suns = model.load_suns(FLAVORS)
        self.feats = model.derive(self.suns, FLAVORS)

    def test_every_arch_sun_is_the_union_of_its_features(self):
        for sid, s in self.suns.items():
            if not model.migratable(s)[0]:
                continue
            fs = [f for f in self.feats.values() if f["source"] == sid and f["kind"] in ("feature", "look")]
            got = {p for f in fs for p in f["packages"]}
            want = set(model.pkgs(s))
            self.assertEqual(got, want, sid)
            files = {x for f in fs for x in model.files_of(f, sid, FLAVORS)}
            self.assertEqual(files, set(model.overlay_files(sid, FLAVORS)), sid)
            apps = {a for f in fs for a in f["apps"]}
            self.assertEqual(apps, set(s.get("apps", [])), sid)
            moons = {f["moon"] for f in self.feats.values() if f["source"] == sid and f["kind"] == "moon"}
            self.assertEqual(moons, {m["id"] for m in s.get("moons", [])})

    def test_not_offered_with_a_reason(self):
        for sid, base in (("eirwen", "nixos"), ("midra", "gentoo"), ("temple", "templeos")):
            ok, why = model.migratable(self.suns[sid])
            self.assertFalse(ok)
            self.assertIn(base, why)
        for sid in ("sol", "sirius", "betelgeuse", "capella", "polaris", "canopus", "eliz", "priorus"):
            self.assertTrue(model.migratable(self.suns[sid])[0], sid)

    def test_owner_example_features_exist(self):
        for f in ("nix-management", "immutability", "pentesting", "tor-bridging", "builders", "developer-tools", "recovery", "portage-layer", "steam-console"):
            self.assertIn(f, self.feats)
        self.assertEqual(sum(1 for f in self.feats.values() if f["kind"] == "moon"), 11)

    def test_conflict_explained_and_requires_resolved(self):
        order, errors = model.resolve(self.feats, ["immutability", "portage-layer"])
        self.assertTrue(errors and "read-only" in errors[0])
        order, errors = model.resolve(self.feats, ["look-sol", "look-polaris"])
        self.assertTrue(errors)
        self.assertEqual(model.resolve(self.feats, ["nonsense"])[1][0], "unknown add-on 'nonsense'")

    def test_sun_of(self):
        from sunshine_migration import engine
        self.assertEqual(engine.sun_of(self.feats, self.suns, model.sun_features(self.feats, "polaris") + ["moon-luna"]), "polaris")
        self.assertEqual(engine.sun_of(self.feats, self.suns, []), "sol")
        self.assertEqual(engine.sun_of(self.feats, self.suns, ["immutability", "tor-bridging"]), "custom")


if __name__ == "__main__":
    unittest.main()
