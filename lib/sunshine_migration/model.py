"""Suns, add-ons (features), moons and looks, derived from the flavor definitions of sunshine-starmap.

A flavor JSON may carry `addons`: how the lists the sun already has (packages, sunshine, apps, root/ files) are split into named features.
Nothing is copied: an add-on only NAMES members of the sun's own lists; whatever no add-on names goes to the add-on marked "rest" (or to
"<sun>-core"), art packages (sunshine-art-*) and the edition logo files belong to the LOOK of the sun, and every moon becomes "moon-<id>".
So by construction a sun is the union of its features and its look; the tests check that on every flavor shipped.

  add-on keys: id name description packages sunshine apps files rest requires conflicts{id: why} services{enable,disable}
               commands{enable,disable,before_leave} config[{file,key,value,off}] warn_leave network
  flavor key `base`: arch (default) | nixos | gentoo | templeos ... : only arch suns can be migrated to or built from.
"""
import json
import os
import re

NAME = re.compile(r"[a-z0-9][a-z0-9@._+-]{0,63}")
ART = "sunshine-art-"
LOOK_FILES = {"etc/sunshine/edition-logo.png", "etc/sunshine/edition-logo.txt", "etc/sunshine/edition"}
BASES = {"arch"}


def flavors_dir(root="/"):
    return os.environ.get("SUNSHINE_FLAVORS") or os.path.join(root, "usr/share/sunshine/flavors")


def load_suns(path):
    out = {}
    for f in sorted(os.listdir(path)) if os.path.isdir(path) else []:
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(path, f), encoding="utf-8") as fh:
                data = json.load(fh)
            if NAME.fullmatch(data["id"]):
                out[data["id"]] = data
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return dict(sorted(out.items(), key=lambda kv: kv[1].get("order", 99)))


def base_of(sun):
    if sun.get("base"):
        return sun["base"]
    return sun.get("package_backend", "arch")


def migratable(sun):
    """(True, "") or (False, why not)"""
    base = base_of(sun)
    if base not in BASES:
        return False, f"{sun.get('name', sun['id'])} is built on {base}, not on Arch: it is installed, not migrated to"
    if not sun.get("available", False):
        return False, f"{sun.get('name', sun['id'])} is not released yet"
    return True, ""


def pkgs(part):
    return [p for k in ("packages", "sunshine") for p in part.get(k, []) if NAME.fullmatch(p)]


def overlay_files(sun_id, path):
    top = os.path.join(path, sun_id, "root")
    out = []
    for folder, _dirs, files in os.walk(top):
        for f in files:
            out.append(os.path.relpath(os.path.join(folder, f), top))
    return sorted(out)


def _under(rel, prefixes):
    return any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in prefixes)


def derive(suns, path):
    """{feature id: feature}. kind is feature | moon | look."""
    feats = {}

    def add(f):
        feats[f["id"]] = f
        return f

    def blank(fid, sun, kind, name="", desc=""):
        return {"id": fid, "source": sun, "kind": kind, "name": name or fid, "description": desc, "packages": [], "apps": [], "files": [],
                "requires": [], "conflicts": {}, "services": {"enable": [], "disable": []},
                "commands": {"enable": [], "disable": [], "before_leave": []}, "config": [], "warn_leave": "", "network": False}

    for sid, sun in suns.items():
        if not migratable(sun)[0]:
            continue
        art = [p for p in pkgs(sun) if p.startswith(ART)]
        look = blank(f"look-{sid}", sid, "look", f"Look of {sun.get('name', sid)}", "wallpapers (desktops only), logo, boot and login colours, identity text")
        look["packages"] = art
        look["files"] = [f for f in overlay_files(sid, path) if f in LOOK_FILES]
        look["color"] = sun.get("color")
        add(look)
        claimed_p, claimed_a, claimed_f, rest = set(), set(), set(), None
        for ad in sun.get("addons", []):
            f = blank(ad["id"], sid, "feature", ad.get("name", ad["id"]), ad.get("description", ""))
            for k in ("requires", "conflicts", "config", "warn_leave", "network"):
                if k in ad:
                    f[k] = ad[k]
            for k in ("services", "commands"):
                f[k] = {**f[k], **ad.get(k, {})}
            f["packages"] = [p for k in ("packages", "sunshine") for p in ad.get(k, []) if p not in art]
            f["apps"] = list(ad.get("apps", []))
            f["files"] = list(ad.get("files", []))
            f["claims"] = bool(ad.get("rest"))
            claimed_p |= set(f["packages"]); claimed_a |= set(f["apps"])
            f["_prefixes"] = f["files"]
            claimed_f |= {x for x in overlay_files(sid, path) if _under(x, f["files"])}
            if ad.get("rest"):
                rest = f
            add(f)
        left_p = [p for p in pkgs(sun) if p not in claimed_p and p not in art]
        left_a = [a for a in sun.get("apps", []) if a not in claimed_a]
        left_f = [x for x in overlay_files(sid, path) if x not in claimed_f and x not in LOOK_FILES]
        if rest is None and (left_p or left_a or left_f):
            rest = add(blank(f"{sid}-core", sid, "feature", f"{sun.get('name', sid)} core", sun.get("description", "")))
            rest["network"] = bool(sun.get("needs_network"))
        if rest is not None:
            rest["packages"] = list(dict.fromkeys(rest["packages"] + left_p))
            rest["apps"] = list(dict.fromkeys(rest["apps"] + left_a))
            rest["files"] = sorted(set(rest["files"]) | set(left_f))
            rest["explicit_files"] = True
        for m in sun.get("moons", []):
            mid = f"moon-{m['id']}"
            if mid in feats:
                mid = f"moon-{sid}-{m['id']}"
            f = blank(mid, sid, "moon", m.get("name", m["id"]), m.get("description", ""))
            f["packages"] = [p for p in pkgs(m)]
            f["apps"] = list(m.get("apps", []))
            f["moon"] = m["id"]
            add(f)
    for f in feats.values():
        f.pop("_prefixes", None)
    return feats


def sun_features(feats, sun_id):
    """The non-look, non-moon features that make up a sun."""
    return [f["id"] for f in feats.values() if f["source"] == sun_id and f["kind"] == "feature"]


def moons_of(feats, sun_id):
    return [f["id"] for f in feats.values() if f["source"] == sun_id and f["kind"] == "moon"]


def files_of(feat, sun_id, path):
    """Overlay files (relative) that a feature owns, expanded from its prefixes."""
    allf = overlay_files(sun_id, path)
    return [x for x in allf if _under(x, feat["files"])]


def resolve(feats, wanted):
    """Selected features -> (ordered full set with requires added, errors). Conflicts come back as explained errors."""
    order, errors = [], []

    def visit(fid, why=None):
        if fid in order:
            return
        if fid not in feats:
            errors.append(f"unknown add-on {fid!r}" + (f" (needed by {why})" if why else ""))
            return
        for r in feats[fid]["requires"]:
            visit(r, fid)
        order.append(fid)

    for w in wanted:
        visit(w)
    looks = [f for f in order if feats.get(f, {}).get("kind") == "look"]
    if len(looks) > 1:
        errors.append(f"only one look can be active: {', '.join(looks)}")
    for fid in order:
        for other, why in feats.get(fid, {}).get("conflicts", {}).items():
            if other in order:
                errors.append(f"{fid} conflicts with {other}: {why}")
    return order, list(dict.fromkeys(errors))
