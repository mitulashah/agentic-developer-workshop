#!/bin/sh
# Creates the contract comparison and finance prompt agents after azd deploy.
# Runs only when CREATE_PROMPT_AGENTS is "true".
set -e

if [ "$CREATE_PROMPT_AGENTS" != "true" ]; then
  echo "Skipping prompt agents. Run: azd env set CREATE_PROMPT_AGENTS true"
  exit 0
fi

if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; else PYTHON=python3; fi
export PYTHONPATH=src

if [ "$DEPLOY_CONTRACTS" != "false" ]; then
  "$PYTHON" -m workshop_lab contracts agent-create
fi
if [ "$DEPLOY_FINANCE" != "false" ]; then
  "$PYTHON" -m workshop_lab finance agent-create
fi
