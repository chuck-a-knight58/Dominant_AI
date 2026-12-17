#!/bin/bash
# Start Kubla Khan: the local model server, then the web app, then the browser.
#
#   ./start.sh                  start everything; Ctrl-C stops what it started
#   SPACE=wren ./start.sh       select another KINK_SPACE (default: grasshopper)
#   PORT=9000 ./start.sh        use another port for the web app
#   NO_BROWSER=1 ./start.sh     don't open the browser
#
# To use another model profile: DOM_AI_MODEL=<profile> ./start.sh

cd "$(dirname "$0")" || exit 1

PORT="${PORT:-8765}"
SPACE="${SPACE:-grasshopper}"
URL="http://127.0.0.1:$PORT/"
LOG="${TMPDIR:-/tmp}/dom_ai_model_server.log"
STOPPING="${TMPDIR:-/tmp}/dom_ai_stopping.pid"   # exists while a copy of this script stops its model server
MODEL_PID=""
WEB_PID=""

cleanup() {
  trap - EXIT
  [ -n "$MODEL_PID" ] && echo $$ >"$STOPPING"   # before the web app goes, so the next copy sees it
  trap '' INT TERM HUP    # a second Ctrl-C mustn't cut this short
  [ -n "$WEB_PID" ] && kill "$WEB_PID" 2>/dev/null
  if [ -n "$MODEL_PID" ]; then
    echo "Stopping the model server..."
    local children child i
    children=$(pgrep -P "$MODEL_PID")   # llama-server itself
    kill $children "$MODEL_PID" 2>/dev/null
    # It can take a while to let go, mid-reply. Wait, so the next start doesn't mistake it for a running one.
    for child in $children; do
      for ((i = 0; i < 40; i++)); do kill -0 "$child" 2>/dev/null || break; sleep 0.5; done
      kill -9 "$child" 2>/dev/null      # still there after 20 seconds
    done
    rm -f "$STOPPING"
  fi
  wait 2>/dev/null
}
trap cleanup EXIT
trap 'echo; exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP    # the Terminal window was closed

if curl -s -o /dev/null --max-time 3 "$URL"; then
  echo "Port $PORT is already in use. If that's the web app, open $URL"
  echo "Otherwise choose another port: PORT=9000 ./start.sh"
  exit 1
fi

# 1. Model server (skipped if it's already running)
# One that another copy of this script is shutting down can still answer for a while: wait for it to go.
if [ -f "$STOPPING" ] && kill -0 "$(cat "$STOPPING")" 2>/dev/null; then
  echo "Waiting for the previous model server to stop..."
  for ((i = 0; i < 60; i++)); do
    [ -f "$STOPPING" ] && kill -0 "$(cat "$STOPPING")" 2>/dev/null || break
    sleep 0.5
  done
fi
if python3 -m dom_ai status >/dev/null 2>&1; then
  echo "Model server: already running"
else
  echo "Model server: starting (about 30 seconds; log: $LOG)"
  python3 -m dom_ai serve >"$LOG" 2>&1 &
  MODEL_PID=$!
  tries=0
  until python3 -m dom_ai status >/dev/null 2>&1; do
    if ! kill -0 "$MODEL_PID" 2>/dev/null; then
      echo "The model server failed to start:"
      tail -n 15 "$LOG"
      exit 1
    fi
    tries=$((tries + 1))
    if [ "$tries" -ge 150 ]; then
      echo "The model server still isn't ready after 5 minutes. See $LOG"
      exit 1
    fi
    sleep 2
  done
  echo "Model server: ready"
fi

# 2. Web app
python3 -m dom_ai web --port "$PORT" --space "$SPACE" &
WEB_PID=$!
until curl -s -o /dev/null --max-time 3 "$URL"; do
  kill -0 "$WEB_PID" 2>/dev/null || { echo "The web app failed to start."; exit 1; }
  sleep 1
done

# 3. Browser
[ -z "$NO_BROWSER" ] && open "$URL"

echo "Press Ctrl-C to stop."
wait "$WEB_PID"
