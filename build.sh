#!/usr/bin/env bash
# Render build script: install, collect static files, migrate Neon DB, set up, train AI.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py createcachetable
python manage.py bootstrap
# Models are (re)trained on every deploy so they always match the installed
# scikit-learn version; admin-reviewed complaints in the DB are added as training data.
python manage.py train_models

#if [ "${SEED_DEMO:-0}" = "1" ]; then
#  python manage.py seed_demo
#fi
