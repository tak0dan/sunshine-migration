#!/usr/bin/env bash
# Builds dummy packages in an Arch container, makes a local repository and runs test_pacman.py against real pacman on a fake root.
# usage: tests/container/run.sh        (needs docker and the archlinux image; heavy: run under flock ~/shrimp-work/locks/heavy.lock)
set -euo pipefail
here=$(cd "$(dirname "$0")/../.." && pwd)
exec docker run --rm --memory 2g --name "sm-container-test-$$" -v "$here":/src:ro archlinux:latest bash -euo pipefail -c '
pacman -Sy --noconfirm --needed base-devel python >/dev/null
useradd -m builder; mkdir -p /work/repo /work/cache /work/gpg /work/flavors; chown builder /work/repo
mk() { # name version deps...
  n=$1; shift; d=/home/builder/pkg/$n; mkdir -p $d
  printf "pkgname=%s\npkgver=1\npkgrel=1\npkgdesc=dummy\narch=(any)\ndepends=(%s)\npackage() { install -Dm644 /dev/null \"\$pkgdir/usr/share/dummy/%s\"; }\n" "$n" "${*:-}" "$n" > $d/PKGBUILD
  chown -R builder /home/builder/pkg
  (cd $d && su builder -c "makepkg -f --nodeps --skipinteg >/dev/null 2>&1 || makepkg -f --nodeps >/dev/null"; cp $d/*.pkg.tar.* /work/repo/)
}
mk dummy-lib; mk dummy-one dummy-lib; mk dummy-two dummy-lib; mk dummy-beta dummy-lib; mk dummy-user dummy-lib; mk dummy-broken dummy-nonexistent; mk sunshine-art-alpha; mk sunshine-art-beta
repo-add /work/repo/test.db.tar.gz /work/repo/*.pkg.tar.* >/dev/null
cat > /work/pacman.conf <<EOF
[options]
Architecture = auto
SigLevel = Never
LogFile = /work/pacman.log
[test]
Server = file:///work/repo
EOF
mkdir -p /work/gpg
j() { printf "%s\n" "$2" > /work/flavors/$1.json; }
j sol "{\"id\":\"sol\",\"name\":\"Sol\",\"available\":true,\"default\":true,\"order\":1,\"color\":\"#ffc46b\",\"packages\":[]}"
j alpha "{\"id\":\"alpha\",\"name\":\"Alpha\",\"available\":true,\"order\":2,\"color\":\"#4d8bff\",\"sunshine\":[\"sunshine-art-alpha\"],\"packages\":[\"dummy-lib\",\"dummy-one\",\"dummy-two\"],\"addons\":[{\"id\":\"one\",\"packages\":[\"dummy-one\",\"dummy-lib\"]}]}"
j beta "{\"id\":\"beta\",\"name\":\"Beta\",\"available\":true,\"order\":3,\"color\":\"#4cc94c\",\"sunshine\":[\"sunshine-art-beta\"],\"packages\":[\"dummy-lib\",\"dummy-beta\"]}"
j gamma "{\"id\":\"gamma\",\"name\":\"Gamma\",\"available\":true,\"order\":4,\"color\":\"#f4f6ff\",\"packages\":[\"dummy-lib\",\"dummy-broken\"]}"
j delta "{\"id\":\"delta\",\"name\":\"Delta\",\"available\":true,\"order\":5,\"color\":\"#f06fbd\",\"packages\":[\"dummy-lib\",\"not-in-any-repository\"]}"
cd /src/tests/container && PYTHONDONTWRITEBYTECODE=1 python3 -W ignore -m unittest test_pacman -v 2>&1
'
