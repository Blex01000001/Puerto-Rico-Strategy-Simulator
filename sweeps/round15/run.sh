#!/bin/bash
# Round 15: cheap-engine spoiled goods (analysis section 9.2), one parameter per file, two 4-player tables. Output: results/round15/ (git-ignored).
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p results/round15
dotnet build -c Release Runner >/dev/null
for cfg in sweeps/round15/*.json; do
  name=$(basename "$cfg" .json)
  echo "== $name"
  dotnet Runner/bin/Release/net8.0/Runner.dll --config "$cfg" --sweep --out "results/round15/$name.json" 2>/dev/null | tail -8
done
