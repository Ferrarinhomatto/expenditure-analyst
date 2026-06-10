#!/bin/bash
# launcher.sh — eseguibile dentro Spese.app: avvia (se serve) la dashboard e apre la finestra.
PROJECT="/Users/ferrarinho/Desktop/expenditure_analyst"
PYTHON="/opt/anaconda3/bin/python3"
PORT=8599
URL="http://localhost:$PORT"

# 1. Avvia il server solo se non già attivo.
if ! curl -s --max-time 2 "$URL/healthz" | grep -q ok; then
    cd "$PROJECT" || exit 1
    nohup "$PYTHON" -m streamlit run scripts/dashboard.py \
        --server.headless true --server.port $PORT \
        > /tmp/spese_dashboard.log 2>&1 &
    # 2. Aspetta che risponda (max ~20s).
    for _ in $(seq 1 40); do
        sleep 0.5
        curl -s --max-time 2 "$URL/healthz" | grep -q ok && break
    done
fi

# 3. Apri come finestra-app di Chrome; fallback: browser di default.
if [ -d "/Applications/Google Chrome.app" ]; then
    open -na "Google Chrome" --args --app="$URL"
else
    open "$URL"
fi
