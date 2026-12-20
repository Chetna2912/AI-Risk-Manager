AI Risk Sentinel — Test Dataset
=================================

Files
-----
transactions_test.csv  : 5,000 synthetic transactions
transactions_test.json : same data in JSON format

Intended use
------------
Upload transactions_test.csv (recommended) or transactions_test.json to AI Risk Sentinel.
The dataset is designed to exercise:
- schema inference
- data-quality reporting
- supervised ML + Isolation Forest
- 0–100 risk scoring
- fraud-spike detection
- coordinated fraud-ring/entity clustering
- exposure and threshold analysis
- review/policy workflows

Columns
-------
transaction_id : unique transaction identifier
timestamp      : transaction time (chronological)
customer_id    : customer/entity identifier
merchant_id    : merchant identifier
amount         : INR transaction amount
currency       : currency
device_id      : device identifier
ip_address     : IP identifier
card_id        : tokenized card identifier (not a real card number)
country        : transaction country
channel        : web/mobile/pos
status         : transaction status
is_fraud       : ground-truth label (0/1), for evaluation only

Embedded scenarios
------------------
- ~5,000 transactions over Aug 1–28, 2026
- Injected coordinated fraud rings sharing devices/IPs/card tokens
- Concentrated fraud burst in the final 24 hours for spike detection
- High-value transactions to create financial exposure
- Small number of missing/odd values to exercise data-quality checks
- Ground-truth labels are synthetic and should NOT be treated as real-world data

Expected workflow
-----------------
1. Start backend + frontend.
2. Open Upload / Generate.
3. Upload transactions_test.csv.
4. Run analysis.
5. Inspect Dashboard, Spikes, Clusters, Transactions, Review, Model, and Audit pages.

For a clean baseline, remove the four intentionally corrupted cells described above.
