#!/bin/sh
# Run the tablet app's tests on the PC (Robolectric) and print how many passed.
#   ./test.sh                       all tests
#   ./test.sh PageViewTest InkTest  only these test classes
# Never use connectedAndroidTest: it uninstalls the app from the tablet (wipes its settings).
cd "$(dirname "$0")" || exit 1
export JAVA_HOME="${JAVA_HOME:-$HOME/.local/opt/jdk-21}"
filters=""
for name in "$@"; do filters="$filters --tests app.reed.$name"; done
rm -rf app/build/test-results/testDebugUnitTest
./gradlew testDebugUnitTest -q $filters 2>&1 | grep -v 'SDK XML'
python3 - <<'EOF'
import glob, xml.etree.ElementTree as E
t = f = s = 0
for p in glob.glob("app/build/test-results/testDebugUnitTest/*.xml"):
    r = E.parse(p).getroot()
    t += int(r.get("tests")); f += int(r.get("failures")) + int(r.get("errors")); s += int(r.get("skipped"))
print(f"{t} tests, {f} failed, {s} skipped")
raise SystemExit(1 if f or not t else 0)
EOF
