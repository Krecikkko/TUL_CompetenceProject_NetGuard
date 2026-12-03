# Test environment

| | |
|---|---|
| Date | 3–4 December 2026 |
| Tested version | `fd03ddd`: `main` at `119b7b1` plus the infrastructure changes of this campaign. No application code was changed. |
| Host | WSL2 (Linux 6.18.58), Intel Core Ultra 7 155H (22 threads), 15 GiB RAM, SSD |
| Docker | Engine 29.9.3, Compose 5.7.1 |
| Tools | Python 3.14.4, Node 24.21, Chromium (Playwright) |
| Services | Kafka 3.9.1 (one broker), PostgreSQL 17, importer (Python 3.14), analysis (Python 3.12), Django 6.1 backend, React dashboard behind nginx |
| Topics | `flows.normalized` 6 partitions, `detections.created` 3 partitions |

## Isolation

All tests ran in their own Compose project `netguard-systest` with its own network, volumes and ports, bound to localhost.
The normal NetGuard stack was stopped and its data was not touched. The traffic is synthetic, apart from the public
`bigFlows` capture for TC-023.

Each campaign stage started with an empty database and empty topics. Passwords came from a local `.env` file that is not in Git.

## Instances

| | Analysis | Flow consumer | Detection consumer |
|---|---|---|---|
| Functional, quality, security and resilience tests | 1 | 1 | 1 |
| Performance tests (TC-021, TC-022) | 6 | 6 | 1 |

PostgreSQL and Kafka ran with their default settings and no resource limits. The load generator ran on the same machine.
Generator and containers therefore share one clock, but also the CPU.
