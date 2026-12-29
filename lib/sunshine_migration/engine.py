"""Planning and applying a composition of sun add-ons: stepwise, journaled, resumable, reversible.

Every command (migrate to a sun, build, feature add/remove, look) is the same operation: go from the current set of add-ons and look to a
wanted one. The plan is the list of steps; apply runs them in order, writing the journal after each one; a failing step rolls the finished
steps back (their undo records), and `undo` rolls back the last finished run the same way.

Everything is relative to ROOT (default /), so tests and the installer can work on a tree. The tools it calls are looked up in
$SUNSHINE_MIGRATION_TOOLS first, then in PATH: pacman, systemctl, sunshine-snapshot, sunshine-readonly, sunshine-flavor, sunshine-identity,
sunshine-visuals, sunshine-fastfetch/fastfetch, sunshine-health, sunshine-polaris, sunshine-portage.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

from . import look as lk
from . import model

STATE = "var/lib/sunshine/migration"
PROTECT_ALWAYS = {"sunshine-base"}


class Refuse(Exception):
    """The migration must not start (or must not go on)."""


class StepError(Exception):
    pass


class Ctx:
    def __init__(self, root="/", **flags):
        self.root = root.rstrip("/") or "/"
        self.f = flags
        self.tools = os.environ.get("SUNSHINE_MIGRATION_TOOLS", "")
        self.log = []
        self.txn = None

    def p(self, rel):
        return os.path.join(self.root, rel.lstrip("/"))

    def tool(self, name):
        if self.tools and os.access(os.path.join(self.tools, name), os.X_OK):
            return os.path.join(self.tools, name)
        return shutil.which(name)

    def run(self, argv, timeout=3600, env=None, check=False):
        e = dict(os.environ)
        if self.root != "/":
            e["SUNSHINE_VISUALS_ROOT"] = self.root
        e.update(env or {})
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=e)
        except (OSError, subprocess.TimeoutExpired) as x:
            r = subprocess.CompletedProcess(argv, 127, "", str(x))
        if check and r.returncode:
            raise StepError(f"{' '.join(argv)}: {(r.stderr or r.stdout).strip()[-400:]}")
        return r

    def pacman(self, *args, **kw):
        exe = self.tool("pacman")
        if not exe:
            raise StepError("pacman is not available")
        base = [exe]
        if self.root != "/":
            base += ["--root", self.root, "--dbpath", self.p("var/lib/pacman")]
        base += os.environ.get("SUNSHINE_MIGRATION_PACMAN_ARGS", "").split()
        return self.run(base + list(args), **kw)

    # state ------------------------------------------------------------
    def sdir(self):
        return self.p(STATE)

    def read_json(self, name, default=None):
        try:
            with open(os.path.join(self.sdir(), name), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return default

    def write_json(self, name, data):
        os.makedirs(self.sdir(), exist_ok=True)
        tmp = os.path.join(self.sdir(), name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True)
        os.replace(tmp, os.path.join(self.sdir(), name))


# ---- logging (a text log and the care event journal) ----------------------------------------------------------------------

def jlog(ctx, kind, msg):
    """One line in /var/log/sunshine/migration.log and one event in the care journal; never fails the migration."""
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    tid = (ctx.txn or {}).get("id", "-")
    try:
        os.makedirs(ctx.p("var/log/sunshine"), exist_ok=True)
        with open(ctx.p("var/log/sunshine/migration.log"), "a", encoding="utf-8") as fh:
            fh.write(f"{now} {tid} {kind} {msg}\n")
        os.makedirs(ctx.p("var/lib/sunshine/care/journal"), exist_ok=True)
        with open(ctx.p("var/lib/sunshine/care/journal/migration.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"schema": 1, "ts": now, "run": "migration", "type": kind, "msg": msg, "txn": tid}, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---- reading the system ----------------------------------------------------------------------------------------------------

def read_text(ctx, rel):
    try:
        with open(ctx.p(rel), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def installed_pkgs(ctx):
    r = ctx.pacman("-Qq")
    return set(r.stdout.split()) if r.returncode == 0 else set()


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sessions(ctx):
    """Installed login sessions split into desktop environments and window managers (wallpapers are for DEs only)."""
    de_words = ("plasma", "xfce", "gnome", "cosmic", "cinnamon", "mate", "lxqt", "budgie", "deepin", "lxde", "pantheon", "kde")
    names = []
    for d in ("usr/share/xsessions", "usr/share/wayland-sessions"):
        for f in glob.glob(ctx.p(d) + "/*.desktop"):
            names.append(os.path.basename(f)[:-8].lower())
    des = sorted(n for n in names if any(w in n for w in de_words))
    wms = sorted(n for n in names if n not in des)
    return des, wms


def load(ctx):
    path = model.flavors_dir(ctx.root)
    suns = model.load_suns(path)
    return suns, model.derive(suns, path), path


def current(ctx, suns, feats):
    st = ctx.read_json("state.json")
    if st:
        return st
    sun = read_text(ctx, "var/lib/sunshine/flavor").strip().splitlines()[0:1]
    sun = sun[0] if sun and sun[0] in suns else "sol"
    moon_ids = [m for m in read_text(ctx, "var/lib/sunshine/moons").split() if m]
    moons = [f["id"] for f in feats.values() if f["kind"] == "moon" and f["source"] == sun and f.get("moon") in moon_ids]
    look = read_text(ctx, "etc/sunshine/look")
    try:
        look = json.loads(look)
    except ValueError:
        look = None
    chosen = read_text(ctx, "etc/sunshine/visuals").strip()
    if not look:
        look = {"id": f"look-{chosen if chosen in suns else sun}", "kind": "sun", "sun": chosen if chosen in suns else sun}
    return {"sun": sun, "features": model.sun_features(feats, sun) + moons, "look": look, "owned": [], "files": {}, "inferred": True}


def sun_of(feats, suns, wanted):
    """A set of features equals a sun when it is exactly the non-moon features of that sun (no feature: Sol); anything else is custom."""
    core = {f for f in wanted if feats[f]["kind"] == "feature"}
    for sid in suns:
        if model.migratable(suns[sid])[0] and set(model.sun_features(feats, sid)) == core:
            return sid
    return "custom"


def feature_packages(ctx, f):
    pk = list(f["packages"])
    cat = ctx.p("usr/share/sunshine/catalogue.toml")
    if f["apps"] and os.path.isfile(cat):
        try:
            import tomllib
            with open(cat, "rb") as fh:
                apps = {a["id"]: a for a in tomllib.load(fh).get("app", [])}
            for a in f["apps"]:
                pk += [p for k in ("pacman", "sunshine") for p in apps.get(a, {}).get(k, []) if model.NAME.fullmatch(p)]
        except (OSError, ValueError, KeyError):
            pass
    return list(dict.fromkeys(pk))


def protected(ctx):
    out = set(PROTECT_ALWAYS)
    r = ctx.pacman("-Qi", "sunshine-base")
    m = re.search(r"^Depends On\s*:\s*(.*)$", r.stdout, re.M)
    if m and m.group(1).strip() != "None":
        out |= {re.split(r"[<>=]", x)[0] for x in m.group(1).split()}
    return out


# ---- look records ----------------------------------------------------------------------------------------------------------

def make_look(ctx, suns, feats, look_id, name=None, primary=None, accent=None, logo=None, repaint=None):
    """The look record of look-<sun> (the sun's own art and colour) or look-custom (name, colours, logo of the user)."""
    if look_id != "look-custom":
        sid = look_id[5:]
        if look_id not in feats:
            raise Refuse(f"unknown look {look_id!r}")
        if primary or name or logo or repaint:
            raise Refuse("--name/--primary/--logo/--repaint belong to the custom look: use --look custom")
        rec = {"id": look_id, "kind": "sun", "sun": sid, "name": suns[sid].get("name", sid), "primary": suns[sid].get("color")}
        if not suns[sid].get("default") and suns[sid].get("color"):   # the default sun keeps the packaged boot colour of the identity
            rec["ansi"] = lk.derive(suns[sid]["color"])["ansi"]
        return rec
    builtin = [s.get("name", i) for i, s in suns.items()] + list(suns)
    try:
        nm = lk.check_name(name, builtin)
        palettes = {i: s["color"] for i, s in suns.items() if s.get("color")}
        base_sun = "sol"
        if repaint:
            if repaint not in suns:
                raise lk.LookError(f"--repaint: {repaint!r} is not a sun")
            base_sun = repaint
        if logo and repaint:
            raise lk.LookError("--logo and --repaint exclude each other")
        pcol = lk.resolve_colour(primary, palettes) if primary else palettes.get(base_sun, "#ffc46b")
        derived = lk.derive(pcol, lk.resolve_colour(accent, palettes) if accent else None)
        rec = {"id": "look-custom", "kind": "custom", "sun": base_sun, "name": nm, "slug": lk.slug(nm), **{k: derived[k] for k in
               ("primary", "accent", "boot", "ansi", "accent_fill", "on_accent", "notes", "light_text")}}
        if logo:
            if not os.path.isfile(logo):
                raise lk.LookError(f"--logo: no such file {logo!r}")
            rec["logo"] = {"mode": "file", "file": os.path.abspath(logo), "type": lk.check_logo(logo)}
        elif repaint:
            rec["logo"] = {"mode": "repaint", "source": repaint, "from": suns[repaint].get("color")}
        else:
            rec["logo"] = {"mode": "sun", "source": base_sun}
    except lk.LookError as e:
        raise Refuse(str(e))
    return rec


# ---- plan ------------------------------------------------------------------------------------------------------------------

def plan(ctx, suns, feats, wanted, look, sun_hint=None):
    """The plan to reach `wanted` (feature ids, moons included) with `look` (record or None = keep) from the current system."""
    cur = current(ctx, suns, feats)
    order, errors = model.resolve(feats, [w for w in wanted if feats.get(w, {}).get("kind") != "look"])
    if errors:
        raise Refuse("; ".join(errors))
    cur_f = set(cur["features"])
    add = [f for f in order if f not in cur_f]
    rem = [f for f in cur["features"] if f not in order]
    new_sun = sun_hint or sun_of(feats, suns, order)
    new_look = look or cur["look"]
    look_changed = new_look != cur["look"]
    owned = set(cur.get("owned", []))
    have = installed_pkgs(ctx)
    prot = protected(ctx)
    want_pk = {p for f in order for p in feature_packages(ctx, feats[f])}
    art = []
    if look_changed:
        art = [p for p in feats.get(new_look["id"], {}).get("packages", [])] if new_look["kind"] == "sun" else \
              [p for p in feats.get(f"look-{new_look['sun']}", {}).get("packages", [])]
    install = [p for f in add for p in feature_packages(ctx, feats[f]) if p not in have] + [p for p in art if p not in have]
    install = list(dict.fromkeys(install))
    cand = [p for f in rem for p in feature_packages(ctx, feats[f]) if p not in want_pk and p in have]
    cand = list(dict.fromkeys(cand))
    purge = ctx.f.get("purge")
    remove = [p for p in cand if p not in prot and (purge or p in owned)]
    kept = [{"package": p, "why": "protected: part of the Sunshine base" if p in prot else "not installed by a migration; --purge removes it"}
            for p in cand if p not in remove]
    dms = dm_choice(ctx, [u for f in add for u in feats[f]["services"]["enable"]])
    steps = []

    def S(kind, title, **kw):
        steps.append({"id": f"{len(steps) + 1:02d}-{kind}", "kind": kind, "title": title, "status": "pending", **kw})

    if not ctx.f.get("no_snapshot"):
        S("snapshot", "restore point before the migration")
    S("readonly_open", "open the read-only /usr for this run (if it is closed)")
    for f in rem:
        for argv in feats[f]["commands"].get("before_leave", []):
            S("cmd", f"leaving {f}: {' '.join(argv)}", argv=argv, timeout=300)
    if any(re.match(r"(lib32-|steam$|wine$)", p) for p in install):
        S("multilib", "enable [multilib] in pacman.conf")
    if install:
        S("pkg_install", f"install {len(install)} package(s)", pkgs=install)
    for f in add:
        ft = feats[f]
        fl = model.files_of(ft, ft["source"], model.flavors_dir(ctx.root)) if ft["kind"] != "moon" else []
        if fl:
            S("overlay", f"files of {f}", feature=f, sun=ft["source"], files=fl)
        for c in ft["config"]:
            S("config", f"{c['file']}: {c['key']}={c['value']}", file=c["file"], key=c["key"], value=c["value"])
        if ft["apps"]:
            S("apps", f"queue apps of {f}", apps=ft["apps"])
    for f in rem:
        for c in feats[f]["config"]:
            if "off" in c:
                S("config", f"{c['file']}: {c['key']}={c['off']}", file=c["file"], key=c["key"], value=c["off"])
    for f in rem:
        for u in feats[f]["services"]["disable"]:
            S("svc", f"disable {u}", unit=u, action="disable")
    for f in add:
        for u in feats[f]["services"]["enable"]:
            if u in dms["dropped"]:
                continue
            S("svc", f"enable {u}", unit=u, action="enable")
    for f in add:
        for argv in feats[f]["commands"]["enable"]:
            S("cmd", f"{f}: {' '.join(argv)}", argv=argv, timeout=900, undo=feats[f]["commands"]["disable"][0] if feats[f]["commands"]["disable"] else None)
    for f in rem:
        for argv in feats[f]["commands"]["disable"]:
            S("cmd", f"leaving {f}: {' '.join(argv)}", argv=argv, timeout=300)
    if rem:
        gone = [x for f in rem for x in cur.get("files", {}).keys() if cur["files"][x].get("feature") == f]
        if gone:
            S("files_remove", f"remove {len(gone)} file(s) of the left add-ons", files=gone)
    if remove:
        S("pkg_remove", f"remove {len(remove)} package(s) (others are kept)", pkgs=remove)
    S("record", "record the composition", sun=new_sun, features=order, look=new_look)
    if look_changed:
        S("look", f"look: {new_look.get('name', new_look['id'])}", look=new_look)
    if look_changed or any(re.fullmatch(r"linux(-[a-z0-9-]+)?|.*-(ucode|firmware)|grub|.*-initcpio.*|mkinitcpio.*", p) for p in install):
        S("boot", "rebuild the boot menu and initramfs, then verify the kernels")
    S("readonly_close", "close /usr again")
    S("verify", "verify")
    S("register", "register the sun in the Starmap set (only a verified custom sun is listed)")
    if not ctx.f.get("no_snapshot"):
        S("snapshot_after", "restore point of the finished system")
    size = size_of(ctx, install)
    read_only_after = any(c.get("argv") == ["sunshine-readonly", "on"] for c in steps if c["kind"] == "cmd") or (
        "immutability" in order and "immutability" in cur_f)
    risks = []
    for f in rem:
        if feats[f]["warn_leave"]:
            risks.append(f"leaving {f}: {feats[f]['warn_leave']}")
    if "tor-bridging" in add and os.environ.get("SSH_CONNECTION"):
        risks.append("this is an SSH session: Polaris private mode is NOT switched on by the migration; turn it on yourself with sunshine-polaris on --timeout")
    if "immutability" in add:
        risks.append("/usr becomes read-only: pacman still works through its hooks; software that writes into /usr by hand will be refused")
    if any(feats[f]["network"] for f in add) and install:
        risks.append("needs the network for the packages that are not on this system")
    notes = combination_notes(order)
    if dms["chosen"]:
        notes.append(f"login screen {dms['chosen']} is enabled for the next boot; the running session is not touched (log out or reboot to see it)")
    if any(s["kind"] == "boot" for s in steps):
        notes.append("the boot menu and initramfs are rebuilt through the guarded tools; reboot to see the new boot look")
    return {"from": {"sun": cur["sun"], "features": cur["features"], "look": cur["look"], "inferred": bool(cur.get("inferred"))},
            "to": {"sun": new_sun, "features": order, "look": new_look},
            "features_add": add, "features_remove": rem, "packages_install": install, "packages_remove": remove, "packages_kept": kept,
            "services_enable": [s["unit"] for s in steps if s["kind"] == "svc" and s["action"] == "enable"],
            "services_disable": [s["unit"] for s in steps if s["kind"] == "svc" and s["action"] == "disable"],
            "config": [s["title"] for s in steps if s["kind"] == "config"],
            "files": [x for s in steps if s["kind"] == "overlay" for x in s["files"]],
            "visual": visual_summary(ctx, new_look, look_changed),
            "read_only_after": read_only_after, "size_bytes": size, "network": any(feats[f]["network"] for f in add) and bool(install),
            "risks": risks, "notes": notes, "steps": steps, "sources": sorted({feats[f]["source"] for f in order})}


def dm_choice(ctx, units):
    """Units that are display managers (Alias=display-manager.service in their unit file, found on this system, not by name).
    Two of them cannot both be the login screen: --dm UNIT says the winner, otherwise the plan refuses and names them."""
    found = []
    for u in dict.fromkeys(units):
        for d in ("usr/lib/systemd/system", "etc/systemd/system"):
            if re.search(r"^Alias=display-manager\.service", read_text(ctx, f"{d}/{u}"), re.M):
                found.append(u)
                break
    want = ctx.f.get("dm")
    if len(found) > 1:
        if not want:
            raise Refuse("two display managers are wanted (" + ", ".join(found) + "): only one can be the login screen; choose with --dm UNIT")
        if want not in found:
            raise Refuse(f"--dm {want}: not one of {', '.join(found)}")
    return {"chosen": want or (found[0] if found else None), "dropped": [u for u in found if u != (want or found[0])] if found else []}


def combination_notes(order):
    path = os.environ.get("SUNSHINE_MIGRATION_RULES") or os.path.join(os.path.dirname(__file__), "..", "..", "data", "combinations.json")
    if not os.path.isfile(path):
        path = "/usr/share/sunshine/migration/combinations.json"
    try:
        with open(path, encoding="utf-8") as fh:
            rules = json.load(fh)
    except (OSError, ValueError):
        return []
    return [r["text"] for r in rules if set(r["features"]) <= set(order)]


def visual_summary(ctx, look, changed):
    des, wms = sessions(ctx)
    return {"changed": changed, "look": look.get("id"), "name": look.get("name"), "primary": look.get("primary"),
            "wallpapers": "desktop environments only: " + ", ".join(des) if des else "none: only window managers are installed" + (f" ({', '.join(wms)})" if wms else ""),
            "logo": (look.get("logo") or {"mode": "sun", "source": look.get("sun")}),
            "identity": f"Sunshine OS <arch> ({look.get('name')})"}


def size_of(ctx, pkgs):
    if not pkgs:
        return 0
    r = ctx.pacman("-Si", *pkgs, env={"LC_ALL": "C"})
    tot = 0
    for m in re.finditer(r"^Installed Size\s*:\s*([0-9.]+)\s*(B|KiB|MiB|GiB)", r.stdout, re.M):
        tot += int(float(m.group(1)) * {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3}[m.group(2)])
    return tot or None


# ---- preconditions ---------------------------------------------------------------------------------------------------------

def preflight(ctx, pl, resume=False):
    bad = []
    osr = read_text(ctx, "usr/lib/os-release") or read_text(ctx, "etc/os-release")
    ident = dict(re.findall(r'^([A-Z_]+)="?([^"\n]*)"?$', osr, re.M))
    if not (ident.get("ID") in ("sunshine", "sunshineos") or ("arch" in ident.get("ID_LIKE", "") and os.path.isdir(ctx.p("etc/sunshine")))):
        bad.append("this is not a Sunshine OS / Arch based system")
    if os.path.exists(ctx.p("run/archiso")) or os.path.exists(ctx.p("etc/sunshine/.image-build")):
        bad.append("this is a live ISO session: migrate an installed system")
    if os.geteuid() != 0 and not os.environ.get("SUNSHINE_MIGRATION_ALLOW_NONROOT"):
        bad.append("not root: run with sudo")
    if os.path.exists(ctx.p("run/sunshine/reboot-required")) or os.path.exists(ctx.p("var/lib/sunshine/reboot-required")):
        bad.append("a reboot is pending: reboot first")
    kernel = os.environ.get("SUNSHINE_MIGRATION_KERNEL") or (os.uname().release if ctx.root == "/" else "")
    if kernel and not os.path.isdir(ctx.p(f"usr/lib/modules/{kernel}")):
        bad.append(f"the running kernel {kernel} has no modules on disk (it was updated): reboot first")
    if os.path.exists(ctx.p("var/lib/pacman/db.lck")):
        bad.append("pacman is locked (db.lck): another package operation is running")
    free = os.environ.get("SUNSHINE_MIGRATION_FREE_BYTES")
    try:
        free = int(free) if free else (os.statvfs(ctx.p("/")).f_bavail * os.statvfs(ctx.p("/")).f_frsize)
    except OSError:
        free = None
    need = max(1 << 30, int((pl["size_bytes"] or 0) * 1.25)) if pl["packages_install"] else 64 << 20
    if free is not None and free < need:
        bad.append(f"not enough disk space: {free >> 20} MiB free, {need >> 20} MiB needed")
    if pl["network"] and not ctx.f.get("offline") and not online(ctx):
        bad.append("no network, and this migration needs packages that are not installed: connect, or use --offline when the packages are in the cache")
    held = held_conflicts(ctx, list(pl.get("packages_install", [])) + list(pl.get("packages_remove", [])))
    if held:
        bad.append("held packages (IgnorePkg/HoldPkg in pacman.conf) are part of this change: " + ", ".join(held))
    if pl.get("packages_install") and not resume and outdated(ctx):
        bad.append("the system is not fully up to date (installing now would be a partial upgrade): run sunshine-update first")
    j = ctx.read_json("journal.json")
    if j and j.get("status") in ("running", "failed") and not resume:
        bad.append("an earlier migration did not finish: run `sunshine-migration resume` or `sunshine-migration undo`")
    return bad


def held_conflicts(ctx, pkgs):
    names = set()
    for m in re.finditer(r"^\s*(?:IgnorePkg|HoldPkg)\s*=\s*(.*)$", read_text(ctx, "etc/pacman.conf"), re.M):
        names |= set(m.group(1).split())
    return sorted(p for p in pkgs if p in names)


def outdated(ctx):
    """Packages with a newer version in the synced databases (a partial upgrade if something is installed now)."""
    r = ctx.pacman("-Qu")
    return [l.split()[0] for l in r.stdout.splitlines() if l.strip()] if r.returncode == 0 else []


def online(ctx):
    v = os.environ.get("SUNSHINE_MIGRATION_ONLINE")
    if v is not None:
        return v == "1"
    for url in ("https://archlinux.org/", "https://geo.mirror.pkgbuild.com/"):
        if ctx.run(["curl", "-fsS", "--max-time", "8", "-o", "/dev/null", "-I", url], timeout=20).returncode == 0:
            return True
    return False


# ---- file bookkeeping ------------------------------------------------------------------------------------------------------

def touch(ctx, rel, keep=True):
    """Remember what `rel` was before this run, so undo can put it back. When a file of the user is about to change,
    a visible copy `<file>.pre-migration` is kept beside it (once)."""
    t = ctx.txn
    path = ctx.p(rel)
    if rel in t["files"]:
        return
    if os.path.islink(path):
        t["files"][rel] = {"was": "link", "target": os.readlink(path)}
    elif os.path.isfile(path):
        bdir = ctx.p("var/lib/sunshine/migration-backup/" + t["id"])
        dst = os.path.join(bdir, rel.lstrip("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(path, dst)
        t["files"][rel] = {"was": "file", "backup": dst}
        owned = ctx.read_json("state.json", {}).get("files", {}).get(rel)
        if keep and not (owned and owned.get("sha") == sha(path)) and not os.path.exists(path + ".pre-migration"):
            shutil.copy2(path, path + ".pre-migration")
            t["preserved"].append(rel)
    else:
        t["files"][rel] = {"was": "absent"}


def restore_files(ctx, files):
    for rel, rec in reversed(list(files.items())):
        path = ctx.p(rel)
        try:
            if rec["was"] == "absent":
                if os.path.islink(path) or os.path.isfile(path):
                    os.remove(path)
            else:
                if os.path.lexists(path):
                    os.remove(path)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if rec["was"] == "link":
                    os.symlink(rec["target"], path)
                else:
                    shutil.copy2(rec["backup"], path)
        except OSError:
            pass


def write_file(ctx, rel, text, mode=0o644, keep=True):
    touch(ctx, rel, keep=keep)
    os.makedirs(os.path.dirname(ctx.p(rel)), exist_ok=True)
    with open(ctx.p(rel), "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(ctx.p(rel), mode)


# ---- steps -----------------------------------------------------------------------------------------------------------------

def do_snapshot(ctx, st):
    exe = ctx.tool("sunshine-snapshot")
    if not exe:
        raise Refuse("sunshine-snapshot is not installed: no restore point can be made (use --no-snapshot to go without)")
    if ctx.run([exe, "check"]).returncode:
        raise Refuse("restore points are not set up (sunshine-snapshot check failed): run sunshine-snapshots-setup, or use --no-snapshot")
    r = ctx.run([exe, "create", f"before migration {ctx.txn['id']}"])
    if r.returncode:
        raise StepError("the restore point could not be made: " + (r.stderr or r.stdout).strip()[-200:])
    ctx.txn["snapshot"] = (r.stdout.strip().splitlines() or ["created"])[-1]
    return {}


def do_readonly_open(ctx, st):
    exe = ctx.tool("sunshine-readonly")
    if exe and os.path.exists(ctx.p("etc/sunshine/readonly")):
        ctx.run([exe, "open"])
        ctx.txn["reopen"] = True
    return {}


def do_readonly_close(ctx, st):
    exe = ctx.tool("sunshine-readonly")
    if exe and ctx.txn.pop("reopen", False) and os.path.exists(ctx.p("etc/sunshine/readonly")):
        ctx.run([exe, "close"])
    return {}


def do_multilib(ctx, st):
    conf = "etc/pacman.conf"
    text = read_text(ctx, conf)
    if not text or re.search(r"^\[multilib\]", text, re.M):
        return {}
    new = re.sub(r"^#\[multilib\]\n#Include", "[multilib]\nInclude", text, flags=re.M)
    if new == text:
        new = text + "\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n"
    write_file(ctx, conf, new)
    return {}


def do_pkg_install(ctx, st):
    have = installed_pkgs(ctx)
    new = [p for p in st["pkgs"] if p not in have]
    if not new:
        return {"installed": []}
    args = ["-S", "--needed", "--noconfirm", "--overwrite", "etc/skel/.config/gtk-*", "--overwrite", "etc/xdg/mimeapps.list"]
    if ctx.f.get("refresh"):
        args.insert(1, "-y")
    r = ctx.pacman(*args, *new)
    if r.returncode:
        # one unknown package must not stop the others: find what the repositories do not know
        known = set(re.findall(r"^Name\s*:\s*(\S+)", ctx.pacman("-Si", *new, env={"LC_ALL": "C"}).stdout, re.M))
        missing = [p for p in new if p not in known]
        if missing and known:
            r2 = ctx.pacman(*args, *[p for p in new if p in known])
            if r2.returncode == 0:      # like sunshine-flavor: what no repository has yet is queued for the first update and reported
                st["missing"] = missing
                st["note"] = "not in any enabled repository, queued for the next update: " + " ".join(missing)
                rel = "var/lib/sunshine/wanted-packages"
                touch(ctx, rel, keep=False)
                have_w = read_text(ctx, rel).split()
                os.makedirs(os.path.dirname(ctx.p(rel)), exist_ok=True)
                with open(ctx.p(rel), "w") as fh:
                    fh.write("".join(x + "\n" for x in dict.fromkeys(have_w + missing)))
                return {"installed": [p for p in new if p in known]}
        raise StepError("pacman: " + (r.stderr or r.stdout).strip()[-500:])
    return {"installed": new}


def do_overlay(ctx, st):
    exe = ctx.tool("sunshine-flavor")
    if not exe:
        raise StepError("sunshine-flavor is not installed (sunshine-starmap)")
    for rel in st["files"]:
        touch(ctx, rel)
    only = ",".join(st["files"])
    r = ctx.run([exe, "overlay", st["sun"], "--root", ctx.root, "--only", only], env={"SUNSHINE_FLAVORS": model.flavors_dir(ctx.root)})
    if r.returncode:
        raise StepError("sunshine-flavor overlay: " + (r.stderr or r.stdout).strip()[-300:])
    ctx.txn["new_files"][st["feature"]] = {rel: sha(ctx.p(rel)) for rel in st["files"] if os.path.isfile(ctx.p(rel))}
    return {}


def do_config(ctx, st):
    rel = st["file"]
    text = read_text(ctx, rel)
    if not text:
        st["note"] = f"{rel} does not exist: left alone"
        return {}
    pat = re.compile(rf"^({re.escape(st['key'])}=)(\S*)", re.M)
    new = pat.sub(lambda m: m.group(1) + st["value"], text, count=1) if pat.search(text) else text.rstrip("\n") + f"\n{st['key']}={st['value']}\n"
    if new != text:
        write_file(ctx, rel, new)
    return {}


def do_apps(ctx, st):
    for a in st["apps"]:
        if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", a):
            rel = f"var/lib/sunshine/pending/{a}"
            touch(ctx, rel, keep=False)
            os.makedirs(os.path.dirname(ctx.p(rel)), exist_ok=True)
            open(ctx.p(rel), "a").close()
    return {}


def systemctl(ctx, *a):
    exe = ctx.tool("systemctl")
    if not exe:
        raise StepError("systemctl is not available")
    return ctx.run([exe] + ([f"--root={ctx.root}"] if ctx.root != "/" else []) + list(a), timeout=120)


def do_svc(ctx, st):
    if systemctl(ctx, "cat", st["unit"]).returncode:
        st["note"] = f"{st['unit']} is not installed here: skipped"
        return {}
    was = systemctl(ctx, "is-enabled", st["unit"]).stdout.strip()
    r = systemctl(ctx, st["action"], st["unit"])
    if r.returncode:
        raise StepError(f"systemctl {st['action']} {st['unit']}: {(r.stderr or r.stdout).strip()[-200:]}")
    return {"was": was}


def do_cmd(ctx, st):
    exe = ctx.tool(st["argv"][0])
    if not exe:
        st["note"] = f"{st['argv'][0]} is not installed: skipped"
        return {}
    r = ctx.run([exe] + st["argv"][1:], timeout=st.get("timeout", 600))
    if r.returncode:
        raise StepError(f"{' '.join(st['argv'])}: {(r.stderr or r.stdout).strip()[-300:]}")
    return {}


def do_pkg_remove(ctx, st):
    """One transaction for the whole set (pacman orders it and accepts packages that only need each other); what pacman refuses is
    tried again one by one, and whatever it still refuses (something else needs it) is kept and reported."""
    todo = list(st["pkgs"])
    gone = []
    if ctx.pacman("-R", "--noconfirm", *todo).returncode == 0:
        gone = todo
        todo = []
    why = {}
    progress = True
    while todo and progress:
        progress = False
        for p in list(todo):
            r = ctx.pacman("-R", "--noconfirm", p)
            if r.returncode == 0:
                gone.append(p); todo.remove(p); progress = True
            else:
                msg = (r.stderr or r.stdout).strip().splitlines()
                why[p] = msg[-1] if msg else "pacman refused"
    st["kept"] = [{"package": p, "why": why.get(p, "pacman refused")} for p in todo]
    return {"removed": gone}


def do_files_remove(ctx, st):
    state = ctx.read_json("state.json", {}).get("files", {})
    for rel in st["files"]:
        path = ctx.p(rel)
        rec = state.get(rel)
        if not os.path.isfile(path):
            continue
        if rec and rec.get("sha") == sha(path):
            touch(ctx, rel, keep=False)
            os.remove(path)
        else:
            ctx.txn["kept_files"].append(rel)
    return {}


def logo_files(ctx, rec):
    """Write the logo of a custom look through the interface of sunshine-fastfetch: a file in its local alias directory, named like the look."""
    lg = rec.get("logo", {"mode": "sun"})
    alias = rec["sun"] if rec["kind"] == "sun" else rec["slug"]
    sdir = model.flavors_dir(ctx.root)
    if rec["kind"] == "sun" or lg["mode"] == "sun" and rec["kind"] != "custom":
        link = f"usr/share/sunshine/editions/{rec['sun']}/logo.png"
        touch(ctx, "etc/sunshine/edition-logo.png")
        if os.path.lexists(ctx.p("etc/sunshine/edition-logo.png")):
            os.remove(ctx.p("etc/sunshine/edition-logo.png"))
        os.makedirs(ctx.p("etc/sunshine"), exist_ok=True)
        os.symlink("/" + link, ctx.p("etc/sunshine/edition-logo.png"))
        return alias
    base = lg.get("source") or rec["sun"]
    src = None
    if lg["mode"] == "file":
        src = lg["file"]
    else:                                         # repaint (or the plain base art for the custom look): from the sun's art
        for cand in (ctx.p(f"usr/share/sunshine/editions/{base}/logo.png"), ctx.p(f"usr/share/sunshine/fastfetch/logos/{base}.png"),
                     ctx.p(f"usr/share/sunshine/fastfetch/logos/{base}.txt")):
            if os.path.isfile(cand):
                src = cand
                break
        if not src:
            raise StepError(f"the logo of {base} is not installed (sunshine-art-{base})")
    ext = ".txt" if src.lower().endswith((".txt", ".ans", ".ansi")) else ".png"
    if lg["mode"] == "file" and lg.get("type") == "svg":
        conv = ctx.tool("rsvg-convert")
        if not conv:
            raise StepError("an SVG logo needs rsvg-convert (librsvg); give a PNG instead")
        tmp = ctx.p(f"var/lib/sunshine/migration/logo-{alias}.png")
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        ctx.run([conv, "-w", str(lk.LOGO_SIZES["icon"]), "-h", str(lk.LOGO_SIZES["icon"]), "--keep-aspect-ratio", "-o", tmp, src], check=True)
        src = tmp
    rel = f"etc/sunshine/fastfetch/logos/{alias}{ext}"
    touch(ctx, rel)
    os.makedirs(os.path.dirname(ctx.p(rel)), exist_ok=True)
    if lg["mode"] == "repaint":
        paint = lk.repainter(lg["from"], rec["primary"])
        if ext == ".txt":
            with open(src, encoding="utf-8", errors="replace") as fh, open(ctx.p(rel), "w", encoding="utf-8") as out:
                out.write(lk.repaint_text(fh.read(), paint))
        else:
            try:
                lk.repaint_png(src, ctx.p(rel), paint)
            except Exception as e:               # no PIL, or not a picture
                raise StepError(f"the logo {src} cannot be repainted ({e}); python-pillow is needed for picture logos")
    elif lg["mode"] == "file" and ext == ".png":
        try:
            from PIL import Image
            with Image.open(src) as im:
                im.convert("RGBA").save(ctx.p(rel))
        except Exception as e:                    # not a picture fastfetch can use
            raise StepError(f"--logo: {src} is not a usable picture or text logo ({e})")
    else:
        shutil.copyfile(src, ctx.p(rel))
    if ext == ".png":
        sizes_from_logo(ctx, ctx.p(rel), alias)
        touch(ctx, "etc/sunshine/edition-logo.png")
        if os.path.lexists(ctx.p("etc/sunshine/edition-logo.png")):
            os.remove(ctx.p("etc/sunshine/edition-logo.png"))
        os.symlink("/" + rel, ctx.p("etc/sunshine/edition-logo.png"))
    else:
        touch(ctx, "etc/sunshine/edition-logo.txt")
        shutil.copyfile(ctx.p(rel), ctx.p("etc/sunshine/edition-logo.txt"))
    return alias


def sizes_from_logo(ctx, png, alias):
    """The sizes the system uses (boot menu, login screen, icon, fastfetch), made from one picture; Pillow is needed, without it the one file stays."""
    try:
        from PIL import Image
    except ImportError:
        return
    try:
        with Image.open(png) as im:
            im = im.convert("RGBA")
            for use, px in lk.LOGO_SIZES.items():
                rel = f"etc/sunshine/custom-sun/logo-{use}.png"
                touch(ctx, rel, keep=False)
                os.makedirs(os.path.dirname(ctx.p(rel)), exist_ok=True)
                im.resize((px, px), Image.LANCZOS).save(ctx.p(rel))
    except Exception:       # not a picture Pillow can read: the single logo file stays, the sizes are not made
        return


def do_look(ctx, st):
    rec = st["look"]
    prev = read_text(ctx, "etc/sunshine/visuals").strip()
    ctx.txn["prev_visuals"] = prev
    for rel in ("usr/lib/os-release", "etc/os-release", "etc/lsb-release", "etc/issue", "etc/motd", "etc/default/grub"):
        touch(ctx, rel, keep=False)
    write_file(ctx, "etc/sunshine/look", json.dumps(rec, indent=1, sort_keys=True) + "\n", keep=False)
    notes = []
    exe = ctx.tool("sunshine-identity")
    if exe:
        r = ctx.run([exe, "apply", "--quiet"] + (["--root", ctx.root] if ctx.root != "/" else []))
        if r.returncode:
            raise StepError("sunshine-identity: " + (r.stderr or r.stdout).strip()[-300:])
    else:
        notes.append("sunshine-identity is not installed: identity files untouched")
    alias = logo_files(ctx, rec)
    vis = ctx.tool("sunshine-visuals")
    base = rec["sun"]
    if vis and os.path.isdir(ctx.p(f"usr/share/sunshine/editions/{base}")) or (vis and ctx.root != "/"):
        touch(ctx, "etc/sunshine/visuals", keep=False)
        for f in glob.glob(ctx.p("usr/share/sddm/themes/sunshine*/theme.conf.user")):
            touch(ctx, os.path.relpath(f, ctx.root), keep=False)
        r = ctx.run([vis, "set", base] + (["--root", ctx.root] if ctx.root != "/" else []))
        if r.returncode:
            raise StepError("sunshine-visuals set: " + (r.stderr or r.stdout).strip()[-300:])
    elif vis:
        notes.append(f"the art of {base} is not installed: login screen and boot menu untouched")
    des, wms = sessions(ctx)
    if des and vis and ctx.root == "/":
        user = os.environ.get("SUDO_USER")
        if user and user != "root":
            ctx.run(["runuser", "-u", user, "--", vis, "set-wallpaper", f"{base}-gate"])
        notes.append("wallpaper set for desktop environments: " + ", ".join(des))
    elif des:
        notes.append("wallpaper (desktop environments): " + ", ".join(des) + " (set when the user logs in)")
    else:
        notes.append("no desktop environment installed: wallpapers untouched; window manager setups are never changed")
    if rec["kind"] == "custom" and rec.get("logo", {}).get("mode") in ("file", "repaint"):
        gl = ctx.p("usr/share/grub/themes/sunshine-visuals/logo.png")
        if os.path.isfile(gl) and os.path.isfile(ctx.p("etc/sunshine/custom-sun/logo-grub.png")):
            try:
                from PIL import Image
                touch(ctx, "usr/share/grub/themes/sunshine-visuals/logo.png", keep=False)
                with Image.open(ctx.p("etc/sunshine/custom-sun/logo-grub.png")) as im:
                    im.save(gl)
            except Exception:
                notes.append("the boot menu logo was left as it was")
    ff = ctx.tool("fastfetch") or ctx.tool("sunshine-fastfetch")
    if ff:
        r = ctx.run([ff, "--list-logos", "autocompletion"], env={"FASTFETCH_LOGO_ALIAS_DIR": ctx.p("usr/share/sunshine/fastfetch/logos"),
                                                                    "SUNSHINE_FASTFETCH_LOCAL_DIR": ctx.p("etc/sunshine/fastfetch/logos")})
        names = {x.strip().lower() for x in r.stdout.split()}
        if alias.lower() not in names:
            raise StepError(f"sunshine-fastfetch does not list the logo {alias!r}: the logo was not registered")
        notes.append(f"fastfetch lists the logo {alias!r}")
    else:
        notes.append("fastfetch is not installed: the logo is registered but could not be checked")
    st["notes"] = notes
    return {}


def do_record(ctx, st):
    suns, feats, _ = load(ctx)
    sun = st["sun"]
    write_file(ctx, "var/lib/sunshine/flavor", sun + "\n", keep=False)
    moons = [feats[f]["moon"] for f in st["features"] if feats[f]["kind"] == "moon"]
    write_file(ctx, "var/lib/sunshine/moons", "".join(m + "\n" for m in moons), keep=False)
    feats_only = [f for f in st["features"] if feats[f]["kind"] == "feature"]
    write_file(ctx, "etc/sunshine/sun", "sun=%s\nbase=arch\nname=%s\nfeatures=%s\nmoons=%s\nlook=%s\n" % (
        sun, st["look"].get("name", sun) if sun == "custom" else suns[sun].get("name", sun), ",".join(feats_only), ",".join(moons), st["look"]["id"]), keep=False)
    cs = "etc/sunshine/custom-sun.json"
    if sun == "custom":
        write_file(ctx, cs, json.dumps(composition(suns, feats, st["features"], st["look"]), indent=1, sort_keys=True) + "\n", keep=False)
    elif os.path.lexists(ctx.p(cs)):
        touch(ctx, cs, keep=False)
        os.remove(ctx.p(cs))
    return {}


def do_boot(ctx, st):
    """The guarded paths only: sunshine-boot-rebuild, then sunshine-kernel verify. A tool that is not installed is skipped and said so."""
    ran = []
    if ctx.root != "/" and not ctx.tools:     # a tree that is not the running system has no boot loader to rebuild
        st["note"] = "not the running system: boot tools skipped"
        return {}
    for argv in (["sunshine-boot-rebuild"], ["sunshine-kernel", "verify"]):
        exe = ctx.tool(argv[0])
        if not exe:
            continue
        r = ctx.run([exe] + argv[1:], timeout=900)
        if r.returncode:
            raise StepError(f"{' '.join(argv)}: {(r.stderr or r.stdout).strip()[-300:]}")
        ran.append(argv[0])
    st["note"] = ("ran " + ", ".join(ran)) if ran else "no boot tools here: skipped"
    return {}


def registration(suns, feats, order, look, name):
    """The Starmap entry of a custom sun: every inherited add-on once (stable id), with the sun it came from."""
    uniq = list(dict.fromkeys(f for f in order if feats[f]["kind"] == "feature"))
    prov = {f: feats[f]["source"] for f in uniq}
    src = sorted(set(prov.values()), key=lambda x: suns[x].get("order", 99))
    pk = list(dict.fromkeys(p for f in order for p in feature_packages_static(feats[f])))
    return {"id": "custom", "name": name, "tagline": "Inherited from " + ", ".join(suns[x].get("name", x) for x in src) if src else "Built from add-ons",
            "description": f"A custom sun built from add-ons of other suns ({', '.join(src) or 'none'}).", "available": True, "stability": "preview",
            "custom": True, "order": 90, "color": look.get("primary"), "accent": look.get("accent"), "needs_network": True,
            "packages": pk, "features": [feats[f]["name"] for f in uniq], "inherited_from": prov,
            "moons": [{"id": feats[f]["moon"], "name": feats[f]["name"], "packages": feats[f]["packages"]} for f in order if feats[f]["kind"] == "moon"]}


def feature_packages_static(f):
    return list(f["packages"])


def do_register(ctx, st):
    suns, feats, _ = load(ctx)
    rel = "etc/sunshine/flavors.d/custom.json"
    to = ctx.txn["to"]
    if to["sun"] == "custom":
        write_file(ctx, rel, json.dumps(registration(suns, feats, to["features"], to["look"], to["look"].get("name", "Custom")), indent=1, sort_keys=True,
                                         ensure_ascii=False) + "\n", keep=False)
    elif os.path.lexists(ctx.p(rel)):
        touch(ctx, rel, keep=False)
        os.remove(ctx.p(rel))
    return {}


def do_snapshot_after(ctx, st):
    """Best effort: the migration is already complete, a missing restore point must not undo it."""
    exe = ctx.tool("sunshine-snapshot")
    if exe:
        r = ctx.run([exe, "create", f"after migration {ctx.txn['id']}"])
        if r.returncode == 0:
            ctx.txn["snapshot_after"] = (r.stdout.strip().splitlines() or ["created"])[-1]
        else:
            st["note"] = "the closing restore point could not be made"
    return {}


def composition(suns, feats, order, look):
    """The recipe of a custom sun: which add-on came from which sun, the moons, the look. Exportable, importable, read by updates and Care."""
    return {"format": "sunshine-custom-sun-1", "base": "arch",
            "features": [{"id": f, "source": feats[f]["source"]} for f in dict.fromkeys(order) if feats[f]["kind"] == "feature"],
            "moons": [{"id": feats[f]["moon"], "source": feats[f]["source"]} for f in order if feats[f]["kind"] == "moon"],
            "look": look}


def import_composition(feats, data):
    if not isinstance(data, dict) or data.get("format") != "sunshine-custom-sun-1":
        raise Refuse("not a sunshine custom sun file (format sunshine-custom-sun-1)")
    ids = [x["id"] for x in data.get("features", []) if isinstance(x, dict) and "id" in x]
    moons = []
    for m in data.get("moons", []):
        hit = [f["id"] for f in feats.values() if f["kind"] == "moon" and f.get("moon") == m.get("id") and f["source"] == m.get("source")]
        if not hit:
            raise Refuse(f"unknown moon {m!r}")
        moons.append(hit[0])
    for i in ids:
        if i not in feats or feats[i]["kind"] != "feature":
            raise Refuse(f"unknown add-on {i!r}")
    return ids + moons, data.get("look")


def do_verify(ctx, st):
    suns, feats, _ = load(ctx)
    res = verify(ctx, suns, feats, post=ctx.txn["to"]["sun"], features=ctx.txn["to"]["features"], look=ctx.txn["to"]["look"])
    bad = [x for x in res if not x["ok"] and x.get("hard")]
    if bad:
        raise StepError("verification failed: " + "; ".join(f"{x['check']}: {x['detail']}" for x in bad))
    st["note"] = "; ".join(f"{x['check']}: {x['detail']}" for x in res if not x["ok"]) or "all checks passed"
    return {}


STEPS = {"snapshot": do_snapshot, "readonly_open": do_readonly_open, "readonly_close": do_readonly_close, "multilib": do_multilib,
         "pkg_install": do_pkg_install, "overlay": do_overlay, "config": do_config, "apps": do_apps, "svc": do_svc, "cmd": do_cmd,
         "pkg_remove": do_pkg_remove, "boot": do_boot, "register": do_register, "snapshot_after": do_snapshot_after, "files_remove": do_files_remove, "look": do_look, "record": do_record, "verify": do_verify}


def undo_step(ctx, st):
    u = st.get("undo_rec") or {}
    k = st["kind"]
    if k == "pkg_install" and u.get("installed"):
        ctx.pacman("-R", "--noconfirm", *u["installed"])
    elif k == "pkg_remove" and u.get("removed"):
        ctx.pacman("-S", "--needed", "--noconfirm", *u["removed"])
    elif k == "svc" and u.get("was") is not None:
        was = u["was"]
        systemctl(ctx, "enable" if was in ("enabled", "enabled-runtime", "static") and st["action"] == "disable" else
                  "disable" if st["action"] == "enable" and was not in ("enabled", "enabled-runtime", "static") else "daemon-reload", st["unit"])
    elif k == "cmd" and st.get("undo"):
        exe = ctx.tool(st["undo"][0])
        if exe:
            ctx.run([exe] + st["undo"][1:], timeout=300)


# ---- running ---------------------------------------------------------------------------------------------------------------

def new_txn(ctx, kind, title, pl):
    return {"id": time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}", "kind": kind, "title": title, "status": "running",
            "from": pl["from"], "to": pl["to"], "steps": pl["steps"], "files": {}, "preserved": [], "new_files": {}, "kept_files": [],
            "prev_visuals": None, "started": time.strftime("%F %T")}


def run_txn(ctx, txn, say=print):
    """Run the pending steps of `txn`; on failure roll back what was done. Returns (ok, message)."""
    ctx.txn = txn
    txn["status"] = "running"
    ctx.write_json("journal.json", txn)
    jlog(ctx, "start", f"{txn['title']} ({txn['from']['sun']} -> {txn['to']['sun']}), {len(txn['steps'])} steps")
    for st in txn["steps"]:
        if st["status"] == "done":
            continue
        say(f"  {st['id']}  {st['title']}")
        jlog(ctx, "step", f"{st['id']} {st['title']}")
        try:
            st["undo_rec"] = STEPS[st["kind"]](ctx, st)
            st["status"] = "done"
            jlog(ctx, "step-done", f"{st['id']}" + (f": {st['note']}" if st.get("note") else ""))
            ctx.write_json("journal.json", txn)
            if os.environ.get("SUNSHINE_MIGRATION_FAIL_AFTER") == st["id"]:
                raise StepError("injected failure (test)")
        except (StepError, Refuse, OSError) as e:
            st["status"] = "failed"
            st["error"] = str(e)
            txn["error"] = f"{st['id']}: {e}"
            jlog(ctx, "step-failed", txn["error"])
            ctx.write_json("journal.json", txn)
            if ctx.f.get("no_rollback"):
                txn["status"] = "failed"
                ctx.write_json("journal.json", txn)
                return False, f"failed at {st['id']}: {e} (left as it is, --no-rollback)"
            say(f"  ! {st['id']} failed: {e}\n  rolling back")
            rollback(ctx, txn, say)
            return False, f"failed at {st['id']}: {e}; rolled back" + (f" (restore point: {txn['snapshot']})" if txn.get("snapshot") else "")
    finish(ctx, txn)
    jlog(ctx, "done", txn["title"])
    return True, "done"


def finish(ctx, txn):
    st = ctx.read_json("state.json", {})
    rec = [s for s in txn["steps"] if s["kind"] == "record"][0]
    owned = set(st.get("owned", []))
    for s in txn["steps"]:
        if s["kind"] == "pkg_install":
            owned |= set(s["undo_rec"].get("installed", []))
        if s["kind"] == "pkg_remove":
            owned -= set(s["undo_rec"].get("removed", []))
    files = dict(st.get("files", {})) if not st.get("inferred") else {}
    for f, d in txn["new_files"].items():
        for rel, h in d.items():
            files[rel] = {"sha": h, "feature": f}
    for s in txn["steps"]:
        if s["kind"] == "files_remove":
            for rel in s["files"]:
                if rel not in txn["kept_files"]:
                    files.pop(rel, None)
    ctx.write_json("state.json", {"sun": rec["sun"], "features": rec["features"], "look": rec["look"], "owned": sorted(owned), "files": files})
    txn["status"] = "done"
    txn["finished"] = time.strftime("%F %T")
    hist = os.path.join(ctx.sdir(), "history")
    os.makedirs(hist, exist_ok=True)
    prev = ctx.read_json("state.prev.json")
    ctx.write_json(f"history/{txn['id']}.json", txn)
    try:
        os.remove(os.path.join(ctx.sdir(), "journal.json"))
    except OSError:
        pass


def rollback(ctx, txn, say=print):
    ctx.txn = txn
    for st in reversed(txn["steps"]):
        if st["status"] in ("done", "failed"):
            try:
                undo_step(ctx, st)
            except (StepError, OSError) as e:
                say(f"  ! could not undo {st['id']}: {e}")
            st["status"] = "undone"
    restore_files(ctx, txn["files"])
    for rel in txn.get("preserved", []):          # the visible copies of this run: the originals are back, so the copies go
        try:
            os.remove(ctx.p(rel) + ".pre-migration")
        except OSError:
            pass
    txn["preserved"] = []
    prev = txn.get("prev_visuals")
    vis = ctx.tool("sunshine-visuals")
    if vis and prev is not None and any(s["kind"] == "look" for s in txn["steps"]):
        # what the tool changed outside the files above (icons, boot menu): back to the earlier choice, or to the edition's own look
        ctx.run([vis, "set", prev] if prev else [vis, "default"], env=None) if ctx.root == "/" else \
            ctx.run([vis, "set", prev, "--root", ctx.root] if prev else [vis, "default", "--root", ctx.root])
    txn["status"] = "rolled-back"
    jlog(ctx, "rolled-back", txn["title"])
    ctx.write_json("journal.json", txn)
    hist = os.path.join(ctx.sdir(), "history")
    os.makedirs(hist, exist_ok=True)
    ctx.write_json(f"history/{txn['id']}.json", txn)
    try:
        os.remove(os.path.join(ctx.sdir(), "journal.json"))
    except OSError:
        pass


def last_done(ctx):
    files = sorted(glob.glob(os.path.join(ctx.sdir(), "history", "*.json")))
    for f in reversed(files):
        with open(f, encoding="utf-8") as fh:
            t = json.load(fh)
        if t["status"] == "done":
            return t, f
    return None, None


def undo_last(ctx, say=print):
    t, path = last_done(ctx)
    if not t:
        raise Refuse("nothing to undo: no finished migration is recorded")
    ctx.txn = t
    # the state before: the run's own "from"
    rollback(ctx, t, say)
    st = {"sun": t["from"]["sun"], "features": t["from"]["features"], "look": t["from"]["look"]}
    old = ctx.read_json("state.json", {})
    if t["from"].get("inferred"):
        try:
            os.remove(os.path.join(ctx.sdir(), "state.json"))
        except OSError:
            pass
    else:
        ctx.write_json("state.json", {**st, "owned": sorted(set(old.get("owned", [])) - {p for s in t["steps"] if s["kind"] == "pkg_install"
                                                                                         for p in (s.get("undo_rec") or {}).get("installed", [])}),
                                      "files": {k: v for k, v in old.get("files", {}).items() if v.get("feature") not in t["new_files"]}})
    t["status"] = "undone"
    ctx.write_json(os.path.join("history", os.path.basename(path)), t)
    return t


def verify(ctx, suns, feats, post=None, features=None, look=None):
    """Checks that the system matches the recorded composition (or the one just applied: post/features/look), then asks selfheal, identity and
    sunshine-health. Only the marker and the identity are `hard` (they fail the migration); the rest is reported."""
    st = current(ctx, suns, feats)
    if post:
        st = {**st, "sun": post, "features": features, "look": look, "inferred": False}
    res = []
    have = installed_pkgs(ctx)
    for f in st["features"]:
        miss = [p for p in feature_packages(ctx, feats[f]) if p not in have]
        res.append({"check": f"packages of {f}", "ok": not miss, "detail": ("missing: " + " ".join(miss)) if miss else "installed"})
    for f in st["features"]:
        for u in feats[f]["services"]["enable"]:
            if systemctl(ctx, "cat", u).returncode == 0:
                en = systemctl(ctx, "is-enabled", u).stdout.strip()
                res.append({"check": f"{u} ({f})", "ok": en.startswith("enabled") or en == "static", "detail": en})
    flavor = read_text(ctx, "var/lib/sunshine/flavor").strip()
    res.append({"check": "flavor record", "ok": flavor == st["sun"] or bool(st.get("inferred")), "detail": flavor, "hard": True})
    idt = ctx.tool("sunshine-identity")
    if idt:
        r = ctx.run([idt, "check"] + (["--root", ctx.root] if ctx.root != "/" else []))
        res.append({"check": "identity", "ok": r.returncode == 0, "detail": r.stdout.strip()[-120:], "hard": True})
    sh = ctx.tool("sunshine-selfheal")
    if sh:
        r = ctx.run([sh, "verify", "--quiet"], timeout=600)
        res.append({"check": "selfheal verify", "ok": r.returncode in (0, 3), "detail": f"exit {r.returncode}"})
    h = ctx.tool("sunshine-health")
    if h:
        r = ctx.run([h, "--check", "--json"], timeout=600)
        res.append({"check": "sunshine-health", "ok": r.returncode == 0, "detail": f"exit {r.returncode}"})
    return res
