#!/bin/bash
# Round 14: cheap-engine's remaining weaknesses (analysis section 9), one parameter per file, two 4-player tables. Output: results/round14/ (git-ignored).
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p results/round14
dotnet build -c Release Runner >/dev/null
for cfg in sweeps/round14/*.json; do
  name=$(basename "$cfg" .json)
  echo "== $name"
  dotnet Runner/bin/Release/net8.0/Runner.dll --config "$cfg" --sweep --out "results/round14/$name.json" 2>/dev/null | tail -8
done
