#!/usr/bin/env bash
# Runs on every Render deploy. Stops at the first error.
set -o errexit

pip install -r requirements.txt
npm ci
npm run build                      # builds static/css/output.css (it is not committed)
python manage.py collectstatic --no-input
python manage.py migrate --no-input
