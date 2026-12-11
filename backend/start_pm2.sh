#!/bin/bash
export PYTHONPATH=/opt/crypto_correlation_bot/micro_mm_bot
cd /opt/crypto_correlation_bot/micro_mm_bot/backend
exec .venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 6080
