#!/bin/bash
# Azure App Service startup script for Prism Parser Bot
# Called by: App Service → Configuration → Startup Command → "bash startup.sh"

export PYTHONPATH="/home/site/wwwroot"

python app.py
