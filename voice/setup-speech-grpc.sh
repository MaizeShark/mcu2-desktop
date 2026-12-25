#!/bin/bash
# The one Python package voice/speech-grpc.py needs (h2: HTTP/2 for gRPC), into voice/work/venv.
# No sudo. Recognition itself is whisper.cpp: voice/build-whisper.sh.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
[ -x work/venv/bin/python ] || python3 -m venv work/venv
work/venv/bin/pip install --quiet h2==4.3.0
echo "   $PWD/work/venv/bin/python voice/speech-grpc.py"
