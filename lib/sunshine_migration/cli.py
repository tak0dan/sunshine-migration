"""sunshine-migration: move a Sunshine OS system from one sun to another, build a custom sun from add-ons, or change only its look."""
import argparse
import fcntl
import json
import os
import sys

from . import engine as E
from . import look as lk
from . import model

USAGE = """sunshine-migration: migrate between suns (Arch base), build a custom sun from add-ons, change only the look.
  status                         the current sun, add-ons, moons and look
  list                           suns you can migrate to (and why the others are not offered)
  features                       every add-on, moon and look that can be selected
  plan SUN [--moons a,b|all]     what a migration would do (nothing is changed)
  apply SUN [--moons ..] [--yes] migrate (restore point first, journaled, rolled back when a step fails)
  build  [--features a,b] [--moons all|a,b] [--look SUN|custom] [--yes]   a custom sun from add-ons (asks when run on a terminal)
  feature add|remove|list ID..   add or remove single add-ons (look-<sun> is a look)
  look SUN|custom|list|status|undo   change only the visual aspect (custom: --name --primary --accent --logo FILE | --repaint SUN)
  verify | undo | resume
options: --json --yes --dry-run --offline --purge --no-snapshot --no-rollback --refresh --root DIR --keep-look --look SUN"""


def out(args, data, text):
    if args.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print(text)


def human(pl):
    L = [f"from: {pl['from']['sun']}  ->  to: {pl['to']['sun']}", f"look: {pl['from']['look'].get('name', pl['from']['look']['id'])} -> {pl['to']['look'].get('name', pl['to']['look']['id'])}"]
    for k, t in (("features_add", "add-ons added"), ("features_remove", "add-ons removed"), ("packages_install", "packages to install"),
                 ("packages_remove", "packages to remove"), ("services_enable", "services to enable"), ("services_disable", "services to disable"),
                 ("config", "configuration"), ("files", "files copied")):
        if pl[k]:
            L.append(f"{t}: " + (", ".join(pl[k]) if k != "files" else f"{len(pl[k])} file(s)"))
    for k in pl["packages_kept"]:
        L.append(f"kept: {k['package']} ({k['why']})")
    v = pl["visual"]
    L.append(f"visual: {v['look']}; wallpapers: {v['wallpapers']}; logo: {v['logo'].get('mode')}; identity: {v['identity']}")
    L.append(f"read-only afterwards: {'yes' if pl['read_only_after'] else 'no'}; download/size: {pl['size_bytes'] if pl['size_bytes'] is not None else 'unknown'} bytes; network: {'needed' if pl['network'] else 'not needed'}")
    L += ["risk: " + r for r in pl["risks"]] + ["note: " + n for n in pl["notes"]]
    L.append(f"{len(pl['steps'])} steps")
    return "\n".join(L)


def moon_features(feats, spec, sun=None):
    if not spec:
        return []
    ms = [f for f in feats.values() if f["kind"] == "moon" and (sun is None or f["source"] == sun)]
    if spec == "all":
        return [f["id"] for f in ms]
    ids = [x for x in spec.split(",") if x]
    out_ = []
    for i in ids:
        hit = [f["id"] for f in ms if f.get("moon") == i or f["id"] == i]
        if not hit:
            raise E.Refuse(f"no moon {i!r}" + (f" on {sun}" if sun else ""))
        out_.append(hit[0])
    return out_


def look_from_args(ctx, suns, feats, args, default_id):
    lid = args.look or default_id
    lid = "look-custom" if lid == "custom" else lid if lid.startswith("look-") else f"look-{lid}"
    return E.make_look(ctx, suns, feats, lid, args.name, args.primary, args.accent, args.logo, args.repaint)


def execute(ctx, args, pl, kind, title):
    if args.json and not args.yes:
        pass
    bad = E.preflight(ctx, pl)
    if bad:
        out(args, {"refused": bad}, "refused:\n  " + "\n  ".join(bad))
        return 3
    out(args, pl, human(pl)) if not args.quiet_plan else None
    if args.dry_run:
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("refused: not on a terminal; add --yes to apply", file=sys.stderr)
            return 3
        if input("apply this? [y/N] ").strip().lower() not in ("y", "yes"):
            return 1
    os.makedirs(ctx.sdir(), exist_ok=True)
    lock = open(os.path.join(ctx.sdir(), "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("refused: another sunshine-migration is running", file=sys.stderr)
        return 3
    txn = E.new_txn(ctx, kind, title, pl)
    ok, msg = E.run_txn(ctx, txn, say=(lambda *_: None) if args.json else print)
    notes = [n for s in txn["steps"] if s["kind"] == "look" for n in s.get("notes", [])]
    kept = [k for s in txn["steps"] if s["kind"] == "pkg_remove" for k in s.get("kept", [])]
    res = {"ok": ok, "message": msg, "txn": txn["id"], "preserved": txn["preserved"], "kept_files": txn["kept_files"], "notes": notes, "kept": kept}
    if ok and not args.json:
        for p in txn["preserved"]:
            print(f"  your file kept as {p}.pre-migration")
        for n in notes:
            print("  " + n)
        for rel in txn["kept_files"]:
            print(f"  left in place (you changed it): {rel}")
        print(f"{msg}. Undo with: sunshine-migration undo")
    elif args.json:
        print(json.dumps(res, indent=1))
    else:
        print(msg, file=sys.stderr)
    return 0 if ok else 1


def build_parser():
    p = argparse.ArgumentParser(prog="sunshine-migration", add_help=False)
    p.add_argument("cmd", nargs="?", default="status")
    p.add_argument("rest", nargs="*")
    for f in ("json", "yes", "dry-run", "offline", "purge", "no-snapshot", "no-rollback", "refresh", "keep-look", "help"):
        p.add_argument("--" + f, action="store_true")
    for o in ("root", "moons", "features", "look", "identity", "name", "primary", "accent", "logo", "repaint"):
        p.add_argument("--" + o)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.dry_run = args.dry_run
    args.quiet_plan = False
    ctx = E.Ctx(args.root or os.environ.get("SUNSHINE_MIGRATION_ROOT", "/"), offline=args.offline, purge=args.purge, no_snapshot=args.no_snapshot,
                no_rollback=args.no_rollback, refresh=args.refresh)
    if args.help or args.cmd in ("help", "-h"):
        print(USAGE)
        return 0
    try:
        return dispatch(ctx, args)
    except E.Refuse as e:
        out(args, {"refused": [str(e)]}, f"refused: {e}")
        return 3
    except E.StepError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def dispatch(ctx, args):
    suns, feats, _ = E.load(ctx)
    c, r = args.cmd, args.rest
    if args.identity:      # --identity <sun>|custom|neutral|keep is the look under its other name
        if args.identity == "keep":
            args.keep_look = True
        else:
            args.look = "sol" if args.identity == "neutral" else args.identity
    if c == "list":
        rows = []
        for sid, s in suns.items():
            ok, why = model.migratable(s)
            rows.append({"id": sid, "name": s.get("name", sid), "base": model.base_of(s), "offered": ok, "why_not": why,
                         "features": model.sun_features(feats, sid), "moons": [m["id"] for m in s.get("moons", [])], "needs_network": bool(s.get("needs_network"))})
        out(args, rows, "\n".join(f"  {x['id']:<11} {'offered ' if x['offered'] else 'NOT offered'}  {x['name']:<12} " +
                                  (", ".join(x["features"]) or "(base)") + (f"   [{x['why_not']}]" if x["why_not"] else "") for x in rows))
        return 0
    if c == "features" or (c == "feature" and r[:1] == ["list"]):
        rows = [{k: f[k] for k in ("id", "kind", "source", "name", "description", "packages", "requires", "conflicts", "network")} for f in feats.values()]
        out(args, rows, "\n".join(f"  {f['id']:<22} {f['kind']:<8} {f['source']:<11} {f['name']}" for f in rows))
        return 0
    cur = E.current(ctx, suns, feats)
    if c == "status":
        d = {"sun": cur["sun"], "features": cur["features"], "look": cur["look"], "recorded": not cur.get("inferred"),
             "journal": (ctx.read_json("journal.json") or {}).get("status")}
        out(args, d, f"sun: {d['sun']}\nadd-ons: {', '.join(cur['features']) or '(base)'}\nlook: {cur['look'].get('name', cur['look']['id'])}\n" +
            ("recorded by sunshine-migration" if d["recorded"] else "inferred from the installed sun") + (f"\nunfinished run: {d['journal']}" if d["journal"] else ""))
        return 0
    if c in ("plan", "apply"):
        if not r or r[0] not in suns:
            raise E.Refuse("name a sun: " + ", ".join(s for s in suns if model.migratable(suns[s])[0]))
        ok, why = model.migratable(suns[r[0]])
        if not ok:
            raise E.Refuse(why)
        wanted = model.sun_features(feats, r[0]) + moon_features(feats, args.moons, r[0])
        look = None if args.keep_look else look_from_args(ctx, suns, feats, args, f"look-{r[0]}")
        pl = E.plan(ctx, suns, feats, wanted, look, sun_hint=r[0])
        if c == "plan":
            out(args, pl, human(pl))
            bad = E.preflight(ctx, pl)
            if bad:
                print("would refuse now:\n  " + "\n  ".join(bad))
            return 0
        return execute(ctx, args, pl, "migrate", f"migrate to {r[0]}")
    if c == "build":
        if args.features is None and sys.stdin.isatty() and not args.yes:
            args = interactive(feats, suns, args)
        if args.features is None:
            raise E.Refuse("--features a,b,c is needed (see: sunshine-migration features)")
        want = [x for x in args.features.split(",") if x] + moon_features(feats, args.moons)
        look = None if args.keep_look else look_from_args(ctx, suns, feats, args, "look-sol")
        pl = E.plan(ctx, suns, feats, want, look)
        return execute(ctx, args, pl, "build", "build a custom sun")
    if c == "feature":
        if r[:1] not in (["add"], ["remove"]) or len(r) < 2:
            print(USAGE)
            return 2
        ids = r[1:]
        want = list(cur["features"])
        look = None
        for i in ids:
            if i.startswith("look-"):
                if r[0] == "remove":
                    raise E.Refuse("a look is replaced, not removed: use `look <sun>`")
                args.look = i
                look = look_from_args(ctx, suns, feats, args, i)
            elif r[0] == "add":
                want.append(i)
            else:
                if i not in want:
                    raise E.Refuse(f"{i} is not part of this system")
                dependants = [f for f in want if i in feats[f]["requires"] and f != i and f not in ids]
                if dependants:
                    raise E.Refuse(f"{i} is required by {', '.join(dependants)}")
                want.remove(i)
        pl = E.plan(ctx, suns, feats, list(dict.fromkeys(want)), look)
        return execute(ctx, args, pl, "feature", f"feature {r[0]} {' '.join(ids)}")
    if c == "look":
        sub = r[0] if r else "status"
        if sub == "list":
            rows = [{"id": f["id"], "sun": f["source"], "color": f.get("color")} for f in feats.values() if f["kind"] == "look"] + [{"id": "look-custom", "sun": "custom", "color": None}]
            out(args, rows, "\n".join(f"  {x['id']:<18} {x['color'] or ''}" for x in rows))
            return 0
        if sub == "status":
            out(args, cur["look"], json.dumps(cur["look"], indent=1))
            return 0
        if sub == "undo":
            t, _ = E.last_done(ctx)
            if not t or t["kind"] != "look":
                raise E.Refuse("the last change was not a look change: use `sunshine-migration undo` for it")
            return do_undo(ctx, args)
        look = look_from_args(ctx, suns, feats, argparse.Namespace(**{**vars(args), "look": sub}), f"look-{sub}")
        pl = E.plan(ctx, suns, feats, cur["features"], look, sun_hint=cur["sun"])
        return execute(ctx, args, pl, "look", f"look {sub}")
    if c in ("undo", "rollback"):
        return do_undo(ctx, args)
    if c == "resume":
        j = ctx.read_json("journal.json")
        if not j or j["status"] not in ("running", "failed"):
            raise E.Refuse("nothing to resume")
        bad = [b for b in E.preflight(ctx, {"size_bytes": 0, "packages_install": [], "network": False}, resume=True) if "reboot" in b or "root" in b or "live" in b]
        if bad:
            print("refused:\n  " + "\n  ".join(bad))
            return 3
        ok, msg = E.run_txn(ctx, j)
        print(msg)
        return 0 if ok else 1
    if c == "verify":
        res = E.verify(ctx, suns, feats)
        out(args, res, "\n".join(f"  {'ok ' if x['ok'] else 'BAD'} {x['check']}: {x['detail']}" for x in res))
        return 0 if all(x["ok"] for x in res) else 1
    print(USAGE)
    return 2


def do_undo(ctx, args):
    if not args.yes and not args.json and sys.stdin.isatty():
        if input("undo the last migration? [y/N] ").strip().lower() not in ("y", "yes"):
            return 1
    t = E.undo_last(ctx, say=(lambda *_: None) if args.json else print)
    out(args, {"undone": t["id"]}, f"undone: {t['title']}")
    return 0


def interactive(feats, suns, args):
    items = [f for f in feats.values() if f["kind"] == "feature"]
    print("Add-ons (numbers, comma separated):")
    for i, f in enumerate(items, 1):
        print(f"  {i:>2}. {f['id']:<18} {f['name']} [{f['source']}] - {f['description']}")
    sel = input("add-ons> ").strip()
    args.features = ",".join(items[int(x) - 1]["id"] for x in sel.split(",") if x.strip().isdigit() and 0 < int(x) <= len(items))
    args.moons = input("moons (all, none, or ids)> ").strip() or "none"
    if args.moons == "none":
        args.moons = None
    args.look = input("look (a sun id, custom, or empty = Sol)> ").strip() or None
    if args.look == "custom":
        args.name = input("sun name> ").strip()
        args.primary = input("main colour (#rrggbb or sun name)> ").strip()
    return args
