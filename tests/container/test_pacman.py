"""Real pacman, fake root, local repository of dummy packages (run by tests/container/run.sh inside an Arch container, as root).
Proves: packages install in dependency order, a feature's packages are removed together and what is still needed is kept, a package missing
from the repositories rolls everything back, undo removes what the run installed."""
import json
import os
import re
import subprocess
import sys
import unittest

W = "/work"
ROOT = f"{W}/root"
CONF = f"{W}/pacman.conf"
ENV = dict(os.environ, SUNSHINE_FLAVORS=f"{W}/flavors", SUNSHINE_MIGRATION_ONLINE="1", SUNSHINE_MIGRATION_FREE_BYTES=str(50 << 30),
           SUNSHINE_MIGRATION_PACMAN_ARGS=f"--config {CONF} --cachedir {W}/cache --gpgdir {W}/gpg", SUNSHINE_MIGRATION_RULES="/nonexistent")
sys.path.insert(0, "/src/lib")


def sm(*a, ok=0):
    r = subprocess.run(["python3", "-I", "-c", "import sys; sys.path.insert(0,'/src/lib'); from sunshine_migration.cli import main; sys.exit(main())",
                        "--root", ROOT, "--no-snapshot", "--refresh", *a], capture_output=True, text=True, env=ENV)
    assert r.returncode == ok, f"{a}: rc={r.returncode}\n{r.stdout}\n{r.stderr}"
    return r.stdout


def queried():
    r = subprocess.run(["pacman", "--root", ROOT, "--dbpath", f"{ROOT}/var/lib/pacman", "-Qq"], capture_output=True, text=True)
    return set(r.stdout.split())


class RealPacman(unittest.TestCase):
    def setUp(self):
        subprocess.run(["rm", "-rf", ROOT, f"{W}/pacman.log"], check=True)
        os.makedirs(f"{ROOT}/etc/sunshine"); os.makedirs(f"{ROOT}/usr/lib"); os.makedirs(f"{ROOT}/var/lib/pacman")
        open(f"{ROOT}/usr/lib/os-release", "w").write('ID=sunshineos\nID_LIKE=arch\n')
        open(f"{ROOT}/var/lib/sunshine-flavor", "w").close()
        os.makedirs(f"{ROOT}/var/lib/sunshine"); open(f"{ROOT}/var/lib/sunshine/flavor", "w").write("sol\n")

    def test_install_order_remove_and_keep(self):
        pl = json.loads(sm("--json", "plan", "alpha"))
        self.assertEqual(sorted(pl["packages_install"]), ["dummy-lib", "dummy-one", "dummy-two", "sunshine-art-alpha"])
        sm("apply", "alpha", "--yes")
        have = queried()
        self.assertTrue({"dummy-lib", "dummy-one", "dummy-two", "sunshine-art-alpha"} <= have, have)
        log = open(f"{W}/pacman.log").read()
        self.assertLess(log.index("installed dummy-lib"), log.index("installed dummy-one"))      # dependency first
        self.assertLess(log.index("installed dummy-lib"), log.index("installed dummy-two"))
        self.assertEqual(json.loads(sm("--json", "status"))["sun"], "alpha")
        # leaving alpha: its packages go in one transaction, in an order pacman accepts (dummy-lib is needed by the others)
        sm("apply", "sol", "--yes")
        left = queried()
        self.assertFalse({"dummy-lib", "dummy-one", "dummy-two"} & left, left)
        self.assertEqual(json.loads(sm("--json", "status"))["sun"], "sol")

    def test_package_needed_elsewhere_is_kept(self):
        sm("apply", "alpha", "--yes")
        # beta also wants dummy-lib: leaving alpha for beta keeps it, and removes dummy-one / dummy-two
        sm("apply", "beta", "--yes")
        have = queried()
        self.assertIn("dummy-lib", have)
        self.assertNotIn("dummy-one", have)
        self.assertNotIn("dummy-two", have)
        self.assertIn("dummy-beta", have)

    def test_something_outside_still_needs_it(self):
        sm("apply", "alpha", "--yes")
        subprocess.run(["pacman", "--root", ROOT, "--dbpath", f"{ROOT}/var/lib/pacman", "--config", CONF, "--cachedir", f"{W}/cache", "--gpgdir", f"{W}/gpg",
                        "-S", "--noconfirm", "dummy-user"], check=True, capture_output=True)       # a package of the user needing dummy-lib
        out = sm("apply", "sol", "--yes")
        self.assertIn("dummy-lib", queried())
        self.assertNotIn("dummy-one", queried())

    def test_unsatisfiable_package_rolls_back(self):
        before = queried()
        sm("apply", "gamma", "--yes", ok=1)
        self.assertEqual(queried(), before)
        self.assertFalse(os.path.exists(f"{ROOT}/var/lib/sunshine/migration/journal.json"))

    def test_package_no_repository_has_is_queued_not_fatal(self):
        sm("apply", "delta", "--yes")
        self.assertIn("dummy-lib", queried())
        self.assertIn("not-in-any-repository", open(f"{ROOT}/var/lib/sunshine/wanted-packages").read())

    def test_undo(self):
        before = queried()
        sm("apply", "alpha", "--yes")
        sm("undo", "--yes")
        self.assertEqual(queried(), before)


if __name__ == "__main__":
    unittest.main()
