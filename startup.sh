#!/bin/bash
# Azure App Service (Linux, Python) startup command: bash startup.sh
gunicorn --bind=0.0.0.0:${PORT:-8000} --workers 2 --timeout 120 wsgi:app
