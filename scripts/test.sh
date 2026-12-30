#!/usr/bin/env bash
# Runs every test file at the same time, each with its own database.
cd "$(dirname "$0")/.." || exit 1
python=.venv/bin/python; [ -x "$python" ] || python=.venv/Scripts/python
logs=$(mktemp -d); pids=()
for file in tests/test_*.py; do
  name=$(basename "$file" .py)
  SUITE=$name "$python" -m pytest -q -p no:cacheprovider "$file" >"$logs/$name" 2>&1 &
  pids+=($!)
done
failed=0
for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
for log in "$logs"/*; do echo "$(basename "$log"): $(tail -1 "$log")"; grep -E "^(E  |FAILED|ERROR)" "$log" | cut -c1-${WIDTH:-260} | head -${LINES_MAX:-25}; done
rm -rf "$logs"
exit $failed
