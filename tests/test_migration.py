import json
import os
import unittest
from helpers import Base, engine, model


class Pairs(Base):
    def test_list(self):
        rows = {r["id"]: r for r in self.json("list")}
        self.assertTrue(all(rows[s]["offered"] for s in ("sol", "sirius", "betelgeuse", "capella", "polaris", "canopus", "eliz", "priorus")))
        self.assertFalse(rows["eirwen"]["offered"])
        self.assertIn("nixos", rows["eirwen"]["why_not"])
        self.assertIn("gentoo", rows["midra"]["why_not"])
        self.assertIn("templeos", rows["temple"]["why_not"])

    def test_plan_changes_nothing(self):
        before = self.tree()
        pl = self.json("plan", "betelgeuse")
        self.assertEqual(self.tree(), before)
        self.assertIn("immutability", pl["features_add"])
        self.assertTrue(pl["read_only_after"])
        self.assertIn("snapper", pl["packages_install"])
        self.assertTrue(any("immutab" in r or "read-only" in r for r in pl["risks"]))
        self.assertTrue(pl["network"])

    def test_sol_to_betelgeuse_and_back(self):
        self.run_cli("apply", "betelgeuse", "--yes")
        self.assertIn("sunshine-edition-betelgeuse", self.installed())
        self.assertIn("sunshine-readonly on", self.calls())
        self.assertIn("sunshine-betelgeuse-readonly.service", self.units())
        self.assertIn("READONLY=yes", self.read("etc/sunshine/betelgeuse.conf"))
        self.assertIn("lib32-gamemode", self.installed())
        self.assertIn("[multilib]\nInclude", self.read("etc/pacman.conf"))
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "betelgeuse\n")
        self.assertIn("sun=betelgeuse", self.read("etc/sunshine/sun"))
        self.assertEqual(self.json("status")["sun"], "betelgeuse")
        # back to Sol: read-only is switched off BEFORE anything else is removed, and only what the migration installed goes
        open(self.log, "w").close()
        self.write("etc/sunshine/readonly", "")
        self.run_cli("apply", "sol", "--yes")
        c = self.calls()
        self.assertLess(c.index("sunshine-readonly off"), c.index("remove "))
        self.assertIn("READONLY=no", self.read("etc/sunshine/betelgeuse.conf"))
        self.assertNotIn("sunshine-betelgeuse-readonly.service", self.units())
        self.assertNotIn("snapper", self.installed())
        self.assertIn("sunshine-base", self.installed())
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "sol\n")

    def test_installed_betelgeuse_leaves_third_party_packages_unless_purge(self):
        pk = ["snapper", "gamescope", "sunshine-edition-betelgeuse", "steam-devices"]
        self.make_root("betelgeuse", pk)
        pl = self.json("plan", "sol")
        self.assertEqual(pl["packages_remove"], [])
        self.assertTrue(any(k["package"] == "snapper" for k in pl["packages_kept"]))
        self.assertIn("immutability", pl["features_remove"])
        pl = self.json("plan", "sol", "--purge")
        self.assertIn("snapper", pl["packages_remove"])
        self.assertNotIn("sunshine-base", pl["packages_remove"])

    def test_package_used_elsewhere_is_kept(self):
        # eliz and betelgeuse both want snapper: leaving betelgeuse for eliz keeps it
        self.make_root("betelgeuse", ["snapper", "gamescope"])
        pl = self.json("plan", "eliz", "--purge")
        self.assertNotIn("snapper", pl["packages_remove"])
        self.assertIn("gamescope", pl["packages_remove"])

    def test_sol_to_polaris_and_back_restores_network_first(self):
        self.run_cli("apply", "polaris", "--yes")
        self.assertIn("sunshine-polaris.service", self.units())
        self.assertIn("apparmor", self.installed())
        self.assertNotIn("sunshine-polaris on", self.calls())     # never switched on by the migration
        self.assertTrue(os.path.exists(self.p("var/lib/sunshine/pending/blackarch")))
        open(self.log, "w").close()
        self.run_cli("apply", "sol", "--yes")
        c = self.calls()
        self.assertLess(c.index("sunshine-polaris off"), c.index("remove "))
        self.assertNotIn("sunshine-polaris.service", self.units())

    def test_polaris_over_ssh_warns(self):
        os.environ["SSH_CONNECTION"] = "1.2.3.4 5 6.7.8.9 22"
        pl = self.json("plan", "polaris")
        self.assertTrue(any("SSH" in r for r in pl["risks"]))
        self.assertTrue(any("tor-bridging + pentesting" in n for n in pl["notes"]))

    def test_other_pairs(self):
        for sun, feature, pkg in (("capella", "developer-tools", "lazygit"), ("priorus", "portage-layer", "sunshine-portage"),
                                  ("eliz", "recovery", "flatpak"), ("canopus", "builders", "archiso"), ("sirius", "nix-management", "nix")):
            self.make_root("sol")
            self.run_cli("apply", sun, "--yes")
            self.assertIn(pkg, self.installed(), sun)
            self.assertEqual(self.json("status")["sun"], sun)
            self.assertIn(feature, self.json("status")["features"])
        self.assertIn("sunshine-portage setup --sync --webrsync", self.calls())
        self.assertIn("nix-daemon.socket", self.units())

    def test_any_to_eliz(self):
        for src in ("betelgeuse", "polaris", "capella"):
            self.make_root(src)
            self.run_cli("apply", "eliz", "--yes")
            self.assertEqual(self.json("status")["sun"], "eliz")

    def test_refuses_unmigratable_sun(self):
        self.run_cli("plan", "midra", expect=3)
        self.run_cli("apply", "eirwen", "--yes", expect=3)

    def test_sirius_files_and_undo_restore_user_file(self):
        self.write("etc/nix/nix.conf", "# mine\n")
        self.run_cli("apply", "sirius", "--yes")
        self.assertNotEqual(self.read("etc/nix/nix.conf"), "# mine\n")
        self.assertEqual(open(self.p("etc/nix/nix.conf.pre-migration")).read(), "# mine\n")
        self.assertTrue(os.path.exists(self.p("usr/local/bin/sunshine-declare")))
        self.run_cli("undo", "--yes")
        self.assertEqual(self.read("etc/nix/nix.conf"), "# mine\n")
        self.assertFalse(os.path.exists(self.p("usr/local/bin/sunshine-declare")))
        self.assertNotIn("nix", self.installed())
        self.assertEqual(self.read("var/lib/sunshine/flavor"), "sol\n")


class Failures(Base):
    def test_failing_step_rolls_back_everything(self):
        before = self.tree()
        os.environ["STUB_PACMAN_FAIL"] = "gamemode"
        self.run_cli("apply", "betelgeuse", "--yes", expect=1)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.installed(), {"sunshine-base"})
        self.assertEqual(self.units(), set())
        self.assertEqual(self.json("status")["sun"], "sol")

    def test_failing_late_step_rolls_back_files_units_and_packages(self):
        before = self.tree()
        os.environ["STUB_FAIL"] = "sunshine-readonly"       # the "readonly on" command fails after packages, units and config were done
        self.run_cli("apply", "betelgeuse", "--yes", expect=1)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.installed(), {"sunshine-base"})
        self.assertEqual(self.units(), set())

    def test_interrupted_then_resumed(self):
        os.environ["SUNSHINE_MIGRATION_FAIL_AFTER"] = "03-pkg_install"
        self.run_cli("apply", "capella", "--yes", "--no-rollback", expect=1)
        j = json.load(open(self.p("var/lib/sunshine/migration/journal.json")))
        self.assertEqual(j["status"], "failed")
        self.assertIn("lazygit", self.installed())
        self.run_cli("apply", "capella", "--yes", expect=3)           # an unfinished run blocks a new one
        os.environ.pop("SUNSHINE_MIGRATION_FAIL_AFTER")
        self.run_cli("resume")
        self.assertEqual(self.json("status")["sun"], "capella")
        self.assertFalse(os.path.exists(self.p("var/lib/sunshine/migration/journal.json")))
        self.assertEqual(self.calls().count("install "), 1)         # the finished step was not repeated

    def test_snapshot_failure_refuses_before_any_change(self):
        os.environ["STUB_FAIL"] = "sunshine-snapshot"
        self.run_cli("apply", "capella", "--yes", expect=1)
        self.assertEqual(self.installed(), {"sunshine-base"})

    def test_pacman_refusing_a_removal_keeps_the_package(self):
        self.run_cli("apply", "betelgeuse", "--yes")
        os.environ["STUB_REQUIRED"] = "snapper"
        self.run_cli("apply", "sol", "--yes")
        self.assertIn("snapper", self.installed())


class Preflight(Base):
    def refused(self, why):
        out = self.run_cli("apply", "capella", "--yes", expect=3)
        self.assertIn(why, out)

    def test_not_sunshine(self):
        self.write("usr/lib/os-release", "ID=debian\n")
        os.remove(self.p("etc/sunshine/.keep")); os.rmdir(self.p("etc/sunshine/")) if not os.listdir(self.p("etc/sunshine")) else None
        self.refused("not a Sunshine OS")

    def test_live_iso(self):
        self.write("run/archiso/x", "")
        self.refused("live ISO")

    def test_reboot_pending(self):
        self.write("var/lib/sunshine/reboot-required", "")
        self.refused("reboot is pending")

    def test_kernel_updated(self):
        os.environ["SUNSHINE_MIGRATION_KERNEL"] = "6.99.1-arch1-1"
        self.refused("running kernel")

    def test_low_disk(self):
        os.environ["SUNSHINE_MIGRATION_FREE_BYTES"] = str(10 << 20)
        self.refused("not enough disk")

    def test_not_root(self):
        os.environ.pop("SUNSHINE_MIGRATION_ALLOW_NONROOT")
        if os.geteuid() != 0:
            self.refused("not root")

    def test_no_network(self):
        os.environ["SUNSHINE_MIGRATION_ONLINE"] = "0"
        self.refused("no network")
        self.run_cli("apply", "capella", "--yes", "--offline")

    def test_pacman_locked(self):
        self.write("var/lib/pacman/db.lck", "")
        self.refused("pacman is locked")

    def test_nothing_changed_when_refused(self):
        before = self.tree()
        self.write("var/lib/sunshine/reboot-required", "")
        before = self.tree()
        self.run_cli("apply", "capella", "--yes", expect=3)
        self.assertEqual(self.tree(), before)


if __name__ == "__main__":
    unittest.main()
