#!/usr/bin/env bash
# Unit tests on fake roots (stub tools, no real pacman, no root needed). SUNSHINE_OS_SRC=<SunshineOS checkout> also runs the tests
# of the real sunshine-identity (they need uid 0: run them as `unshare -rm tests/run.sh`).
cd "$(dirname "$0")" && exec python3 -W ignore -m unittest discover -p 'test_[!p]*.py'
