#!/bin/bash
# Sets everything up, downloads the data and opens the map.
#   bash run.sh           full history since 2016
#   bash run.sh --world   test the startup rule on plants outside the US
#   bash run.sh --watch   newest data for the terminals due to start in 2027
#   bash run.sh --quick   last 12 months, to check that it works
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "Python 3 is not installed. Get it from python.org, then run this again."; exit 1; }
[ -d .venv ] || python3 -m venv .venv || exit 1
source .venv/bin/activate
pip install -q -r requirements.txt || exit 1
if [ "$1" = "--world" ]; then
  python download.py --world || { echo "Not finished. Wait 15 minutes, then run the same command again."; exit 1; }
  python startups.py && python public_check.py && python build_map.py
  exit
fi
if [ "$1" = "--watch" ]; then
  python download.py --world || { echo "Not finished. Wait 15 minutes, then run the same command again."; exit 1; }
  python download.py || exit 1
  python watch.py
  exit
fi
python download.py "$@"
status=$?
[ -d data/raw ] || exit $status
python build_map.py || exit 1
python detect.py || exit 1
[ $status -eq 0 ] || echo "Some downloads failed, so the map may have gaps. Run this again to fill them."
command -v open >/dev/null && open output/flare_map.html
exit $status
