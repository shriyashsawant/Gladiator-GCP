#!/bin/sh
# ./demo/demo.sh start   runs the app and its screens on http://127.0.0.1:8000
# ./demo/demo.sh run     in a second terminal: sends the demo emails
# ./demo/demo.sh load    in a second terminal: fills the inbox with the emails in demo/emails/loaded
#
# By default cases are kept in memory and files on this computer. Vertex AI is real.
# GCP=1 ./demo/demo.sh start   (and the same for run) saves to Firestore and the bucket instead.
cd "$(dirname "$0")/../backend" || exit 1
set -a && . ../.env && set +a
export STATIC_DIR=../web/out SQLITE_PATH=/tmp/edm-demo.db PYTHONPATH=.
export DATA_DIR=../dataset RECORDS_PATH=../dataset/records/orders.jsonl
[ "$GCP" = 1 ] || export APP_ENV=local BUCKET= FILES_DIR=/tmp/edm-demo-files

case "$1" in
  start) exec .venv/bin/uvicorn app.main:app --port 8000 ;;
  run) exec .venv/bin/python ../demo/run.py ;;
  load) exec .venv/bin/python ../demo/load.py ;;
  *) echo "usage: $0 start|run|load" ; exit 1 ;;
esac
