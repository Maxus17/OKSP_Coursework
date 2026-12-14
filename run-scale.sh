#!/bin/bash
set -eu
cd "$(dirname "$0")"
dc(){ docker compose -p okspcourse -f scale.yaml "$@"; }
mkdir -p evidence
dc build api1
dc up -d api1
dc exec -T api1 python -m pytest -q tests
dc exec -T api1 python seed.py work
dc exec -T api1 python media_prepare.py fixture
dc exec -T api1 python media_prepare.py migrate
for n in 1 2; do
  export BACKENDS=api1
  if [ "$n" = 2 ]; then
    export BACKENDS=api1,api2
    dc up -d api2
  else
    dc stop api2
  fi
  dc up -d --force-recreate --no-deps proxy
  sleep 3
  dc run --rm --no-deps -T bench > "evidence/scale$n.json"
done
