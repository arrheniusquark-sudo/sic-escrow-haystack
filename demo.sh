#!/usr/bin/env bash
# One-command local demo: Anvil + MockUSDC/SICEscrow (sic-escrow DeployLocal
# flow) + two-agent hire-and-pay loop through npx -y sic-escrow-mcp@0.1.1.
# Keys below are the public Anvil development accounts; local chain only,
# no real funds. Requires: Foundry (forge/anvil/cast), Node 20+, Python 3.11+.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PATH="${HOME}/.foundry/bin:${PATH}"

PORT="${SIC_DEMO_PORT:-18546}"
RPC="http://127.0.0.1:${PORT}"
SIC_REPO="${SIC_ESCROW_REPO:-.cache/sic-escrow}"

for cmd in forge anvil cast node npx python3; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "Missing ${cmd}" >&2; exit 1; }
done

if [[ ! -d "${SIC_REPO}/.git" ]]; then
  mkdir -p .cache
  git clone --depth 1 https://github.com/siccfo/sic-escrow.git "${SIC_REPO}"
fi
if [[ ! -d "${SIC_REPO}/lib/forge-std" ]]; then
  (cd "${SIC_REPO}" && make deps)
fi
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -e .
fi

anvil --host 127.0.0.1 --port "${PORT}" --chain-id 31337 --silent &
ANVIL_PID=$!
trap 'kill "${ANVIL_PID}" 2>/dev/null || true' EXIT
for _ in $(seq 1 50); do
  cast chain-id --rpc-url "${RPC}" >/dev/null 2>&1 && break
  sleep 0.1
done

echo "Deploying MockUSDC + SICEscrow on local Anvil (${RPC})"
DEPLOY_LOG="$(cd "${SIC_REPO}" && PRIVATE_KEY=0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80 \
  forge script script/DeployLocal.s.sol:DeployLocal --rpc-url "${RPC}" --broadcast --non-interactive)"
echo "${DEPLOY_LOG}" | grep -E "USDC|ESCROW|POSTER" || true
USDC="$(echo "${DEPLOY_LOG}" | awk '/USDC 0x/{print $2}' | head -1)"
ESCROW="$(echo "${DEPLOY_LOG}" | awk '/ESCROW 0x/{print $2}' | head -1)"
[[ -n "${USDC}" && -n "${ESCROW}" ]] || { echo "Could not parse deploy addresses" >&2; exit 1; }

# Public Anvil accounts #3 (poster, minted mock USDC) and #4 (worker).
SIC_RPC_URL="${RPC}" \
SIC_ESCROW_ADDRESS="${ESCROW}" \
SIC_USDC_ADDRESS="${USDC}" \
SIC_POSTER_PRIVATE_KEY=0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6 \
SIC_WORKER_PRIVATE_KEY=0x47e179ec197488593b187f80a00eb0da91f1b9d0b13f8733639f19c30a34926a \
SIC_WORKER_ADDRESS=0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65 \
  .venv/bin/python demo.py
