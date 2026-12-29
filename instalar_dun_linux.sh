#!/usr/bin/env bash
set -e
echo "=== INSTALANDO NODO OFICIAL DINERO UNIVERSAL (DUN) ==="
sudo apt-get update -y && sudo apt-get install -y python3 python3-pip python3-venv git
mkdir -p ~/DUN-Node && cd ~/DUN-Node
if [ ! -d .git ]; then git clone https://github.com/dinerouniversal/DUN-Protocol.git .; else git pull; fi
python3 -m venv venv && source venv/bin/activate
pip install --upgrade pip && pip install -r requirements.txt
pkill -f "lanzador_dun.py|DUN_Final.py|mempool_dun.py" || true
sleep 1
nohup python3 lanzador_dun.py > dun.log 2>&1 &
echo "OK: Nodo DUN (5000) y Explorador Mempool (5001) activos en un proceso unificado."
