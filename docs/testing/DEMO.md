# Demonstration

Shows prepared traffic on its way from a file to a detection on the dashboard. Takes about 10 minutes. Needs Docker with
Compose v2 and Python 3.12+. All traffic is synthetic. The traffic simulator (F14) does not exist, so prepared files replace it.

1. Start the platform:

   ```bash
   cp .env.example .env          # first time only; set the two passwords and the secret key
   docker compose up -d --build --wait
   ```

2. Create the demonstration files:

   ```bash
   python3 scripts/system-test/fixtures.py data/pcap-input/demo
   ```

3. Import normal traffic first, then the anomalies. The analysis is restarted before each import, because it keeps one state for
   all imports ([#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9)):

   ```bash
   for name in normal port-scan dos-http-flood brute-force abnormal-surge; do
     docker compose restart analysis
     docker compose --profile importer run --rm pcap-importer flows /data/input/demo/$name.jsonl --dataset-id demo-$name
     sleep 15   # lets the analysis finish before the next restart
   done
   ```

   Each import reports how many flows it delivered to Kafka.

4. Open <http://localhost:3000>:

   | Page | Shows |
   |---|---|
   | `/detections` | Alerts of the four anomaly types. Filter by type, severity, source or time. |
   | A detection | Type, method, severity, confidence, measured value and explanation |
   | `/flows` | Imported flows |

   The event time of the files is 10 January 2026.

5. Stop the platform with `docker compose down`. The data is kept.

## What to expect

- Normal traffic also raises alerts, mostly brute-force alerts. This is a known defect, see
  [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).
- Some detections show no related flows. They are stored before their flows are.
- Do not import large files before a demonstration: the flows page loads the whole table.
