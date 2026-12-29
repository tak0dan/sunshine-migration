import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
from sunshine_migration import cli, engine, model  # noqa: E402

FLAVORS = os.path.join(HERE, "fixtures", "flavors")
STUBS = os.path.join(HERE, "stubs")
OS_SRC = os.environ.get("SUNSHINE_OS_SRC", "")
UNITS = ("nix-daemon.socket sunshine-declare.path sunshine-betelgeuse-readonly.service sunshine-betelgeuse-firstboot.service "
         "sunshine-polaris.service sunshine-polaris-harden.service")


def repo_names():
    names = set()
    for s in model.load_suns(FLAVORS).values():
        for part in [s] + s.get("moons", []):
            names |= set(model.pkgs(part))
    return sorted(names)


class Base(unittest.TestCase):
    """A fake root with the stub tools in front; nothing outside the temporary directory is touched."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sm-test-")
        self.root = os.path.join(self.tmp, "root")
        self.log = os.path.join(self.tmp, "calls.log")
        self.repo = os.path.join(self.tmp, "repo")
        open(self.repo, "w").write("\n".join(repo_names() + ["sunshine-base"]) + "\n")
        self.env = {"SUNSHINE_FLAVORS": FLAVORS, "SUNSHINE_MIGRATION_TOOLS": STUBS, "STUB_REPO": self.repo, "STUB_LOG": self.log,
                    "STUB_UNITS": UNITS, "LC_ALL": "C", "SUNSHINE_MIGRATION_ALLOW_NONROOT": "1", "SUNSHINE_MIGRATION_ONLINE": "1",
                    "SUNSHINE_MIGRATION_FREE_BYTES": str(50 << 30), "SUNSHINE_MIGRATION_RULES": os.path.join(HERE, "..", "data", "combinations.json")}
        self.saved = dict(os.environ)
        os.environ.update(self.env)
        for k in ("STUB_FAIL", "STUB_PACMAN_FAIL", "STUB_REQUIRED", "SUNSHINE_MIGRATION_FAIL_AFTER", "SSH_CONNECTION", "SUNSHINE_MIGRATION_KERNEL"):
            os.environ.pop(k, None)
        self.make_root("sol")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, rel):
        return os.path.join(self.root, rel)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.p(rel)), exist_ok=True)
        open(self.p(rel), "w").write(text)

    def read(self, rel):
        return open(self.p(rel)).read()

    def make_root(self, sun, installed=()):
        shutil.rmtree(self.root, ignore_errors=True)
        self.write("usr/lib/os-release", 'NAME="Sunshine OS"\nID=sunshineos\nID_LIKE=arch\nANSI_COLOR="38;2;255;196;61"\n')
        self.write("etc/sunshine/.keep", "")
        self.write("var/lib/sunshine/flavor", sun + "\n")
        self.write("etc/pacman.conf", "[options]\n#[multilib]\n#Include = /etc/pacman.d/mirrorlist\n")
        self.write("etc/sunshine/betelgeuse.conf", "READONLY=no        # yes/no\nSTEAM_SESSION=no\n")
        self.write("var/lib/pacman/stubdb", "\n".join(["sunshine-base"] + list(installed)) + "\n")
        for s in model.load_suns(FLAVORS):
            self.write(f"usr/share/sunshine/fastfetch/logos/{s}.png", "png")
            self.write(f"usr/share/sunshine/editions/{s}/logo.png", "png")

    def run_cli(self, *args, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(["--root", self.root, *args])
        self.assertEqual(rc, expect, f"{args}: rc={rc}\n{out.getvalue()}\n{err.getvalue()}")
        return out.getvalue()

    def json(self, *args, expect=0):
        return json.loads(self.run_cli("--json", *args, expect=expect))

    def installed(self):
        return set(self.read("var/lib/pacman/stubdb").split())

    def calls(self):
        return open(self.log).read() if os.path.exists(self.log) else ""

    def units(self):
        return set(self.read("var/lib/pacman/units-enabled").split()) if os.path.exists(self.p("var/lib/pacman/units-enabled")) else set()

    def tree(self):
        out = {}
        for d, _, fs in os.walk(self.root):
            for f in fs:
                p = os.path.join(d, f)
                rel = os.path.relpath(p, self.root)
                if rel.startswith(("var/lib/sunshine/migration", "var/log/sunshine", "var/lib/sunshine/care")) or rel.endswith("units-enabled"):
                    continue
                out[rel] = os.readlink(p) if os.path.islink(p) else open(p, "rb").read()
        return out
