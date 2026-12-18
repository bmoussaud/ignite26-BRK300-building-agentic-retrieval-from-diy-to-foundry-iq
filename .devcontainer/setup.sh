#!/usr/bin/env bash
set -euo pipefail

azd extension install azure.ai.agents --no-prompt
az extension add --name containerapp --upgrade
python -m venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m playwright install --with-deps chromium

for project in python/*/pyproject.toml; do
    (
        cd "$(dirname "$project")"
        python -m venv .venv
        uv pip install --python .venv/bin/python uv
        # Keep locked versions and hashes without fetching the lockfile's direct PyPI URLs.
        uv export --frozen --offline --no-emit-project |
            uv pip install --python .venv/bin/python --require-hashes -r -
    )
done
