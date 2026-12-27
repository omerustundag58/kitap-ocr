#!/usr/bin/env bash
# Qwen3-14B llama-server (oku.py sohbeti, port 8090)
set -euo pipefail

LLAMA_DIR="${LLAMA_DIR:-$HOME/.local/opt/llama.cpp}"
MODEL_DIR="${MODEL_DIR:-$HOME/.local/share/llama/models}"
MODEL="$MODEL_DIR/Qwen3-14B-Q4_K_M.gguf"
PORT="${PORT:-8090}"

exec "$LLAMA_DIR/llama-server" \
  -m "$MODEL" \
  --alias qwen3-14b \
  -ngl 99 \
  -fa on \
  -c 32768 -np 1 \
  --cache-type-k q4_0 --cache-type-v q4_0 \
  -ub 256 -b 1024 \
  -t 8 \
  --jinja \
  --chat-template-kwargs '{"enable_thinking":false}' \
  --host 127.0.0.1 --port "$PORT" \
  "$@"
