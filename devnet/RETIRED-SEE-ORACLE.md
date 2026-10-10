# Laptop devnet retired (2026-10-10)

UnyKorn Chain (chainId 37332) now runs on the Oracle rail host as systemd services
`unykorn-chain@1..4` (data in /opt/unykorn-chain, RPC http://100.81.127.25:8545 over Tailscale).

DO NOT run `docker compose up` here. These folders hold the same validator keys; starting them
alongside the Oracle nodes would split the chain. The node*/data folders are a frozen backup as of block 3266.
