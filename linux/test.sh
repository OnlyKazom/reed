#!/bin/sh
# Run reed's tests safely: one file at a time, each in its own process and throwaway sandbox
# (running them all in one process leaks test books into the real ~/Documents/reed).
#   ./test.sh                 all tests
#   ./test.sh reader board    only tests/test_reader.py and tests/test_board.py
cd "$(dirname "$0")" || exit 1
before=$(ls -d "$HOME"/.cache/reed-*-test-* 2>/dev/null)
if [ $# -eq 0 ]; then
    set -- $(ls tests/test_*.py | sed 's|tests/test_||; s|\.py$||')
fi
failed=""
for name in "$@"; do
    if out=$(.venv/bin/python -m unittest "tests.test_$name" 2>&1); then
        echo "ok      $name  ($(echo "$out" | grep -o 'Ran [0-9]* tests\?'))"
    else
        echo "FAILED  $name"; echo "$out"; failed="$failed $name"
    fi
done
# remove the sandboxes these runs made (older ones are left alone)
for d in $(ls -d "$HOME"/.cache/reed-*-test-* 2>/dev/null); do
    echo "$before" | grep -qxF "$d" || rm -rf "$d"
done
if [ -n "$failed" ]; then echo "FAILED:$failed"; exit 1; fi
echo "ALL PASSED"
