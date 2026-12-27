#!/usr/bin/env bash
# Qwen3-VL-8B llama-server (OCR, port 8091)
set -euo pipefail

LLAMA_DIR="${LLAMA_DIR:-$HOME/.local/opt/llama.cpp}"
MODEL_DIR="${MODEL_DIR:-$HOME/.local/share/llama/models}"
PORT="${PORT:-8091}"

exec "$LLAMA_DIR/llama-server" \
  -m "$MODEL_DIR/qwen3-vl-8b.gguf" \
  --mmproj "$MODEL_DIR/qwen3-vl-8b-mmproj-f16.gguf" \
  --alias qwen3-vl \
  -ngl 99 -fa on \
  -c 32768 -np 4 \
  -ctk q4_0 -ctv q4_0 \
  -t 8 --jinja \
  --host 127.0.0.1 --port "$PORT" \
  "$@"
