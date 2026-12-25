#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
linux="$ROOT/runtime/linux"
if [ ! -x "$linux/bin/python3" ] && [ ! -f "$ROOT/runtime/linux.tar.gz" ]; then
    if [ -x "$ROOT/.venv/bin/python" ]; then
        exec "$ROOT/.venv/bin/python" -IB "$ROOT/ensbase_ui.py" "$@"
    fi
    printf '%s\n' 'See Run from a Git clone in README.md, or extract the portable ZIP.' >&2
    exit 1
fi
if [ "$(uname -m)" != "x86_64" ]; then
    printf '%s\n' 'This release is built for x86-64 Linux.' >&2
    exit 1
fi
if [ ! -x "$linux/bin/python3" ]; then
    if [ -e "$linux" ] && [ ! -x "$linux/bin/python3" ]; then
        printf '%s\n' 'The bundled Linux runtime is incomplete. Extract the ZIP into a new folder.' >&2
        exit 1
    fi
    stage=$(mktemp -d "$ROOT/runtime/.linux-unpack.XXXXXXXX")
    trap 'rm -rf -- "$stage"' 0
    trap 'exit 1' HUP INT TERM
    tar -xzf "$ROOT/runtime/linux.tar.gz" -C "$stage"
    test -x "$stage/linux/bin/python3"
    if ! mv -nT -- "$stage/linux" "$linux"; then
        test -x "$linux/bin/python3"
    fi
    test -x "$linux/bin/python3"
    rm -rf -- "$stage"
    trap - 0 HUP INT TERM
fi
export LD_LIBRARY_PATH="$ROOT/runtime/linux/desktop-libs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$ROOT/runtime/linux/bin/python3" -IB "$ROOT/ensbase_ui.py" "$@"
