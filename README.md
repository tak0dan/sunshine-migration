# sunshine-migration

[English](README.md) · [Українська](README.uk.md) · [Español](README.es.md) · [Français](README.fr.md)

Move a Sunshine OS system from one sun to another (Arch base only), build a **custom sun** from the add-ons of the suns, or change only the
**look** of the system. Every change has a plan you can read first, a restore point, a journal that survives an interruption, and an undo.

> Not to be confused with `sunshine-migrate`, which runs the small one-off fixes that an update needs (a moved setting, a removed widget).
> `sunshine-migration` is the tool that changes which sun you run.

## Commands

| command | what it does |
|---|---|
| `status` | the sun, add-ons, moons and look of this system (recorded, or inferred from the installed sun) |
| `list` | suns you can migrate to, and why the others are not offered (Eirwen is NixOS, Midra is Gentoo, Temple is TempleOS) |
| `features` | every add-on, moon and look |
| `plan SUN [--moons a,b\|all]` | dry run: add-ons, packages to install and remove, services, configuration, files, visual changes, read-only afterwards, size, network, risks |
| `apply SUN [--moons ..] [--yes]` | migrate: restore point first, then step by step, rolled back when a step fails |
| `build --features a,b --moons all\|a,b --look SUN\|custom` | a custom sun from add-ons (asks questions on a terminal when no `--features`) |
| `feature add\|remove ID..` | change single add-ons later; `look-<sun>` is a look |
| `look SUN\|custom\|list\|status\|undo` | change only the visual aspect |
| `verify`, `undo`, `resume` | check the result, undo the last run, finish an interrupted run |

Options: `--json --yes --dry-run --offline --purge --no-snapshot --no-rollback --refresh --root DIR --keep-look --identity SUN|custom|neutral|keep`.

## Add-ons

Every sun is a set of add-ons (features) plus its moons plus its look. They are **derived from the flavor definitions** of `sunshine-starmap`
(`/usr/share/sunshine/flavors/*.json`): a flavor may have an `addons` list that only *names* members of the sun's own lists; whatever no add-on names
goes to the add-on marked `"rest"`, art packages and the edition logo belong to the look, every moon is `moon-<id>`. A sun therefore equals the union of
its add-ons, which the tests check on every flavor.

| add-on | from | what |
|---|---|---|
| `nix-management` | Sirius | Nix, the declarative file (`sunshine-declare`), generations |
| `immutability` | Betelgeuse | read-only `/usr` (pacman still works through its hooks), restore points, factory reset |
| `steam-console` | Betelgeuse | gamescope Steam session, Proton-GE, MangoHud |
| `tor-bridging` | Polaris | default-deny firewall, Tor routing, obfs4/snowflake/webtunnel bridges, kill switch (never switched on by the migration) |
| `pentesting` | Polaris | pentest tools, lab mode, AppArmor and audit |
| `developer-tools` | Capella | editors, containers, toolchains |
| `builders` | Canopus | the SunshineOS building setup |
| `recovery` | Eliz | guided recovery, restore points |
| `portage-layer` | Priorus | Portage on top of the Arch base |
| `moon-luna` … `moon-antares`, `moon-web` … | moons | all selectable, `--moons all` |

Conflicts are explained (`immutability` and `portage-layer` cannot be combined: Portage writes into `/usr` outside pacman's hooks). Safe combinations
come with notes (`data/combinations.json`), for example immutability with pentesting: packages go in through pacman's hooks, which open `/usr` for the
transaction; Tor private mode stays off until you run `sunshine-polaris on`. A system whose add-ons are exactly those of a sun is that sun; any other
set is `custom` (`VARIANT_ID=custom`).

## Leaving a sun

Betelgeuse: `sunshine-readonly off` first. Polaris: `sunshine-polaris off` first, so normal networking and SSH work again; the migration never turns
private mode on. Packages are removed only when the migration installed them (or with `--purge`), never the Sunshine base, and never what another
add-on of the new system needs; what pacman refuses to remove is kept and reported.

## Look

A look is an add-on too: `look-<sun>` or `look-custom`; one at a time. It changes only the presentation, the real sun and add-ons stay truthful
(`VARIANT_ID`, `/var/lib/sunshine/flavor`, `/etc/sunshine/sun`). It is recorded in `/etc/sunshine/look`.

* wallpapers: only for desktop environments (Plasma, XFCE, GNOME, COSMIC...), never for window managers;
* the fastfetch logo goes through `sunshine-fastfetch` (a file in `/etc/sunshine/fastfetch/logos`, then checked with `fastfetch --list-logos`);
* identity text: `PRETTY_NAME="Sunshine OS x86_64 (<Sun>)"`, `VARIANT`, boot colour `ANSI_COLOR`, login screen and boot menu through `sunshine-visuals`;
  the distro name is never replaced, `ID`, `ID_LIKE` and `VARIANT_ID` are never presentation.

Custom look: `look custom --name Aurora --primary '#4d8bff' [--accent polaris] [--logo FILE | --repaint polaris]`. The name is `Sunshine OS x86_64 (Aurora)`;
it cannot be empty, `SunshineOS`, or the name of a built-in sun. Colours are derived with the design-math formulas (OKLCH): the boot colour is the primary with
only its lightness moved until the contrast on black is at least 4.5, the accent fill until black or white text on it reaches 4.5 (what was adjusted is
printed); a repaint moves hue, chroma and lightness of every coloured pixel of the source logo from its sun colour to yours and leaves greys alone. Wallpapers
are not tinted: the art of the chosen sun is used as it is. Files you changed are kept as `<file>.pre-migration`; `look undo` restores the earlier look.

## Safety

Refuses: not a Sunshine OS/Arch system, live ISO, not root, pending reboot or a kernel without modules, pacman locked, low disk, no network when packages are
missing, an unfinished earlier run. State and journal: `/var/lib/sunshine/migration/` (`journal.json`, `state.json`, `history/`, `backup/`).

## Status and tests

Version 0.1.0 (tag `v0.1.0`). In the SunshineOS repository it is packaged as `pkgs/sunshine-migration` (published in `repo-2026d` since 2026-12-25, so installed systems get it with `sunshine-update`; the 13.4.8.1.18 ISO does not carry it).

`tests/run.sh` (unit tests on fake roots with stub tools): 59 tests pass, 4 are skipped (they need Pillow, a SunshineOS checkout in `SUNSHINE_OS_SRC`, or uid 0). `tests/container/run.sh` (real pacman and a local repository of dummy packages, in an Arch container): 6 tests pass.
Not verified: no VM run is recorded. A VM run is still needed to prove an installed Sol disk migrates to Betelgeuse and Polaris and back, with the real boot (read-only `/usr`, GRUB menu, SDDM, Plasma wallpaper, Tor).

License: GPL-3.0-or-later. `lib/sunshine_migration/designmath.py` is vendored from design-math (same author).

## Where the code lives now

From SunshineOS `sunshine-base` 0.9-108 the tool ships inside `sunshine-base` (source: `pkgs/sunshine-base/migration/` in tak0dan/SunshineOS); this repository stays a working development mirror of the same code (v0.2.0: `compose`, `visuals`, `export`/`import`, custom suns registered in the Starmap after a verified run, logs and care journal, held-package and partial-upgrade refusals).
