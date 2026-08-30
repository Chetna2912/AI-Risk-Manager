"""
Synthetic Data Generator
========================
Generates realistic transaction data with legitimate traffic AND
injected fraud scenarios (card testing, account takeover, fraud rings, etc).

IMPORTANT: This module only GENERATES raw transaction records. It does NOT
compute any risk scores, fraud rates, or dashboard metrics. All of those are
calculated later, dynamically, by the analysis pipeline from this raw data.
This keeps the "no hardcoded outcomes" guarantee honest: the generator seeds
suspicious patterns into the data, but whether/how they get detected is
entirely up to the downstream detection engines.
"""
from __future__ import annotations

import random
import string
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np


COUNTRIES = ["IN", "US", "GB", "AE", "SG", "DE", "NG", "BR"]
CITIES = {
    "IN": ["Mumbai", "Delhi", "Bengaluru", "Pune", "Shegaon"],
    "US": ["New York", "Austin", "Chicago", "Miami"],
    "GB": ["London", "Manchester"],
    "AE": ["Dubai"],
    "SG": ["Singapore"],
    "DE": ["Berlin"],
    "NG": ["Lagos"],
    "BR": ["Sao Paulo"],
}
PAYMENT_STATUSES = ["success", "failed", "pending"]


def _rand_id(prefix: str, n: int = 8) -> str:
    return f"{prefix}_{''.join(random.choices(string.ascii_uppercase + string.digits, k=n))}"


def _rand_ip() -> str:
    return ".".join(str(random.randint(1, 254)) for _ in range(4))


@dataclass
class GeneratorConfig:
    num_records: int = 5000
    fraud_rate: float = 0.03          # baseline fraud rate before injected clusters
    num_clusters: int = 3             # coordinated fraud rings to inject
    cluster_severity: str = "medium"  # low | medium | high -> affects cluster size & burst intensity
    days: int = 30
    num_customers: int = 800
    num_merchants: int = 40
    seed: Optional[int] = None
    inject_recent_burst: bool = False  # if True, concentrate injected fraud clusters in the final `recent_burst_hours`
    recent_burst_hours: int = 12       # window (from dataset end) where the burst is concentrated


class SyntheticDataGenerator:
    """
    Generates a population of legitimate transactions across `days` days,
    then injects distinct, labeled fraud scenarios on top. Every record has
    a ground-truth `is_fraud` label plus a `fraud_scenario` tag (empty for
    legitimate transactions) so evaluation code and demo narration can refer
    to genuine known-cause events instead of guessing.
    """

    SEVERITY_PARAMS = {
        "low": {"cluster_size_range": (3, 5), "burst_multiplier": 3},
        "medium": {"cluster_size_range": (5, 10), "burst_multiplier": 6},
        "high": {"cluster_size_range": (10, 20), "burst_multiplier": 12},
    }

    def __init__(self, config: GeneratorConfig):
        self.cfg = config
        if config.seed is not None:
            random.seed(config.seed)
            np.random.seed(config.seed)

        self.start_time = datetime.now(timezone.utc) - timedelta(days=config.days)
        self.end_time = datetime.now(timezone.utc)

        # Entity pools sized ~1:1 with customers (each customer normally owns their
        # own device/IP/card) so that legitimate traffic does NOT create incidental
        # shared-entity graph edges between unrelated customers. Fraud rings
        # deliberately reuse ONE device/IP across many accounts, which is what
        # makes them stand out from the graph's perspective.
        self.devices = [_rand_id("DEV") for _ in range(int(config.num_customers * 1.05))]
        self.ips = [_rand_ip() for _ in range(int(config.num_customers * 1.05))]
        self.cards = [_rand_id("CARD") for _ in range(int(config.num_customers * 1.05))]
        self.merchants = [self._make_merchant(i) for i in range(config.num_merchants)]
        self.customers = [self._make_customer(i) for i in range(config.num_customers)]

        self.records: list[dict] = []
        self.scenario_log: list[dict] = []  # human-readable record of what was injected, for demo narration

    # ---------- entity helpers ----------

    def _make_customer(self, i: int) -> dict:
        country = random.choice(COUNTRIES)
        created = self.start_time - timedelta(days=random.randint(0, 900))
        # Assign each customer their OWN device/ip/card by index (with modulo wraparound
        # for the small pool surplus) so legitimate traffic doesn't create spurious
        # shared-entity graph edges. Only fraud rings deliberately reuse ONE entity
        # across many distinct customers.
        return {
            "customer_id": f"CUST{i:05d}",
            "country": country,
            "city": random.choice(CITIES[country]),
            "account_age_days": max(0, (self.start_time - created).days),
            "typical_amount": round(np.random.lognormal(mean=4.0, sigma=0.6), 2),
            "primary_device": self.devices[i % len(self.devices)],
            "primary_ip": self.ips[i % len(self.ips)],
            "primary_card": self.cards[i % len(self.cards)],
        }

    def _make_merchant(self, i: int) -> dict:
        return {
            "merchant_id": f"MERCH{i:04d}",
            "category": random.choice(["retail", "electronics", "travel", "digital_goods", "grocery", "fashion"]),
        }

    def _rand_timestamp(self) -> datetime:
        delta = self.end_time - self.start_time
        return self.start_time + timedelta(seconds=random.randint(0, int(delta.total_seconds())))

    def _rand_recent_timestamp(self) -> datetime:
        """Timestamp within the configured recent-burst window near the dataset end."""
        window_start = self.end_time - timedelta(hours=self.cfg.recent_burst_hours)
        delta = (self.end_time - window_start).total_seconds()
        return window_start + timedelta(seconds=random.randint(0, max(1, int(delta))))

    # ---------- record builder ----------

    def _base_record(self, customer: dict, ts: datetime, amount: float,
                      device_id: str = None, ip: str = None, card_id: str = None,
                      merchant: dict = None, status: str = "success") -> dict:
        merchant = merchant or random.choice(self.merchants)
        return {
            "transaction_id": _rand_id("TXN", 10),
            "timestamp": ts.isoformat(),
            "customer_id": customer["customer_id"],
            "merchant_id": merchant["merchant_id"],
            "amount": round(amount, 2),
            "currency": "INR" if customer["country"] == "IN" else "USD",
            "device_id": device_id or customer["primary_device"],
            "ip_address": ip or customer["primary_ip"],
            "card_id": card_id or customer["primary_card"],
            "country": customer["country"],
            "city": customer["city"],
            "account_age_days": customer["account_age_days"],
            "payment_status": status,
            "is_fraud": 0,
            "fraud_scenario": "",
            "is_refund": 0,
            "is_dispute": 0,
        }

    # ---------- legitimate traffic ----------

    def _generate_legit_traffic(self):
        n_legit = int(self.cfg.num_records * (1 - self.cfg.fraud_rate))
        for _ in range(n_legit):
            cust = random.choice(self.customers)
            ts = self._rand_timestamp()
            amount = max(1.0, np.random.normal(cust["typical_amount"], cust["typical_amount"] * 0.25))
            status = np.random.choice(PAYMENT_STATUSES, p=[0.94, 0.04, 0.02])
            rec = self._base_record(cust, ts, amount, status=status)
            # occasional legitimate refund
            if random.random() < 0.03:
                rec["is_refund"] = 1
            self.records.append(rec)

    # ---------- fraud scenarios ----------

    def _generate_card_testing_burst(self, count: int):
        """Rapid small-amount authorization attempts on one stolen card/device."""
        cust = random.choice(self.customers)
        device = _rand_id("DEV")
        card = _rand_id("CARD")
        start = self._rand_timestamp()
        for i in range(count):
            ts = start + timedelta(seconds=random.randint(1, 20) * i)
            amount = round(random.uniform(1, 5), 2)
            status = random.choices(["failed", "success"], weights=[0.8, 0.2])[0]
            rec = self._base_record(cust, ts, amount, device_id=device, card_id=card, status=status)
            rec["is_fraud"] = 1
            rec["fraud_scenario"] = "card_testing_burst"
            self.records.append(rec)
        self.scenario_log.append({"scenario": "card_testing_burst", "device_id": device,
                                   "card_id": card, "count": count, "window_start": start.isoformat()})

    def _generate_account_takeover(self):
        """Existing account suddenly transacts from new device/IP/location at high value."""
        cust = random.choice(self.customers)
        new_device = _rand_id("DEV")
        new_ip = _rand_ip()
        ts = self._rand_timestamp()
        amount = cust["typical_amount"] * random.uniform(6, 15)
        rec = self._base_record(cust, ts, amount, device_id=new_device, ip=new_ip, status="success")
        rec["country"] = random.choice([c for c in COUNTRIES if c != cust["country"]])
        rec["city"] = random.choice(CITIES[rec["country"]])
        rec["is_fraud"] = 1
        rec["fraud_scenario"] = "account_takeover"
        self.records.append(rec)
        self.scenario_log.append({"scenario": "account_takeover", "customer_id": cust["customer_id"],
                                   "new_device": new_device, "amount": rec["amount"]})

    def _generate_new_account_high_value(self):
        cust = dict(random.choice(self.customers))
        cust["account_age_days"] = random.randint(0, 2)
        ts = self._rand_timestamp()
        amount = random.uniform(2000, 8000)
        rec = self._base_record(cust, ts, amount, status="success")
        rec["is_fraud"] = 1
        rec["fraud_scenario"] = "new_account_high_value"
        self.records.append(rec)

    def _generate_shared_device_ring(self, ring_size: int, burst_multiplier: int, recent: bool = False):
        """Multiple distinct accounts transacting from ONE shared device = fraud ring."""
        device = _rand_id("DEV")
        ring_customers = random.sample(self.customers, min(ring_size, len(self.customers)))
        start = self._rand_recent_timestamp() if recent else self._rand_timestamp()
        exposure_amounts = []
        for i, cust in enumerate(ring_customers):
            n_txns = random.randint(1, 3) * burst_multiplier // 3
            for j in range(max(1, n_txns)):
                ts = start + timedelta(minutes=random.randint(0, 180))
                amount = random.uniform(500, 5000)
                rec = self._base_record(cust, ts, amount, device_id=device, status="success")
                rec["is_fraud"] = 1
                rec["fraud_scenario"] = "shared_device_ring"
                self.records.append(rec)
                exposure_amounts.append(rec["amount"])
        self.scenario_log.append({"scenario": "shared_device_ring", "device_id": device,
                                   "accounts_involved": [c["customer_id"] for c in ring_customers],
                                   "transaction_count": len(exposure_amounts),
                                   "total_exposure": round(sum(exposure_amounts), 2),
                                   "window_start": start.isoformat()})

    def _generate_shared_ip_ring(self, ring_size: int, burst_multiplier: int, recent: bool = False):
        ip = _rand_ip()
        ring_customers = random.sample(self.customers, min(ring_size, len(self.customers)))
        start = self._rand_recent_timestamp() if recent else self._rand_timestamp()
        exposure_amounts = []
        for cust in ring_customers:
            n_txns = random.randint(1, 3) * burst_multiplier // 3
            for _ in range(max(1, n_txns)):
                ts = start + timedelta(minutes=random.randint(0, 240))
                amount = random.uniform(300, 4000)
                rec = self._base_record(cust, ts, amount, ip=ip, status="success")
                rec["is_fraud"] = 1
                rec["fraud_scenario"] = "shared_ip_ring"
                self.records.append(rec)
                exposure_amounts.append(rec["amount"])
        self.scenario_log.append({"scenario": "shared_ip_ring", "ip_address": ip,
                                   "accounts_involved": [c["customer_id"] for c in ring_customers],
                                   "transaction_count": len(exposure_amounts),
                                   "total_exposure": round(sum(exposure_amounts), 2),
                                   "window_start": start.isoformat()})

    def _generate_geo_anomaly(self):
        cust = random.choice(self.customers)
        ts = self._rand_timestamp()
        foreign_country = random.choice([c for c in COUNTRIES if c != cust["country"]])
        amount = cust["typical_amount"] * random.uniform(2, 6)
        rec = self._base_record(cust, ts, amount, status="success")
        rec["country"] = foreign_country
        rec["city"] = random.choice(CITIES[foreign_country])
        rec["is_fraud"] = 1
        rec["fraud_scenario"] = "geo_anomaly"
        self.records.append(rec)

    def _generate_repeated_failures(self):
        cust = random.choice(self.customers)
        start = self._rand_timestamp()
        n = random.randint(4, 9)
        for i in range(n):
            ts = start + timedelta(minutes=random.randint(1, 10) * i)
            amount = cust["typical_amount"] * random.uniform(0.8, 1.5)
            status = "failed" if i < n - 1 else "success"
            rec = self._base_record(cust, ts, amount, status=status)
            rec["is_fraud"] = 1 if status == "success" else 0
            rec["fraud_scenario"] = "repeated_failures" if status == "success" else ""
            self.records.append(rec)

    def _generate_rapid_burst(self):
        cust = random.choice(self.customers)
        start = self._rand_timestamp()
        n = random.randint(5, 12)
        for i in range(n):
            ts = start + timedelta(seconds=random.randint(1, 30) * i)
            amount = cust["typical_amount"] * random.uniform(0.5, 2)
            rec = self._base_record(cust, ts, amount, status="success")
            rec["is_fraud"] = 1
            rec["fraud_scenario"] = "rapid_transaction_burst"
            self.records.append(rec)

    def _generate_refund_abuse(self):
        cust = random.choice(self.customers)
        for _ in range(random.randint(3, 6)):
            ts = self._rand_timestamp()
            amount = cust["typical_amount"] * random.uniform(1, 3)
            rec = self._base_record(cust, ts, amount, status="success")
            rec["is_refund"] = 1
            rec["is_fraud"] = 1
            rec["fraud_scenario"] = "refund_abuse"
            self.records.append(rec)

    def _generate_friendly_fraud_chargeback(self):
        cust = random.choice(self.customers)
        ts = self._rand_timestamp()
        amount = cust["typical_amount"] * random.uniform(1, 4)
        rec = self._base_record(cust, ts, amount, status="success")
        rec["is_dispute"] = 1
        rec["is_fraud"] = 1
        rec["fraud_scenario"] = "friendly_fraud_chargeback"
        self.records.append(rec)

    # ---------- orchestration ----------

    def generate(self) -> list[dict]:
        self._generate_legit_traffic()

        n_target_fraud = int(self.cfg.num_records * self.cfg.fraud_rate)
        severity = self.SEVERITY_PARAMS.get(self.cfg.cluster_severity, self.SEVERITY_PARAMS["medium"])

        # Injected coordinated clusters (the "signature feature" fuel).
        # When inject_recent_burst is enabled, ALL clusters are concentrated in the
        # recent window so the spike detector has something genuine to find (used by Demo Mode).
        for _ in range(self.cfg.num_clusters):
            ring_size = random.randint(*severity["cluster_size_range"])
            recent = self.cfg.inject_recent_burst
            if random.random() < 0.5:
                self._generate_shared_device_ring(ring_size, severity["burst_multiplier"], recent=recent)
            else:
                self._generate_shared_ip_ring(ring_size, severity["burst_multiplier"], recent=recent)

        # Scatter remaining fraud budget across individual scenario types
        scenario_fns = [
            self._generate_account_takeover,
            self._generate_new_account_high_value,
            self._generate_geo_anomaly,
            self._generate_repeated_failures,
            self._generate_rapid_burst,
            self._generate_refund_abuse,
            self._generate_friendly_fraud_chargeback,
        ]
        current_fraud = sum(1 for r in self.records if r["is_fraud"] == 1)
        guard = 0
        while current_fraud < n_target_fraud and guard < n_target_fraud * 5:
            fn = random.choice(scenario_fns)
            fn()
            current_fraud = sum(1 for r in self.records if r["is_fraud"] == 1)
            guard += 1

        # One card-testing burst always included as a distinctive scenario
        self._generate_card_testing_burst(random.randint(8, 15))

        random.shuffle(self.records)
        return self.records

    def summary(self) -> dict:
        total = len(self.records)
        fraud = sum(1 for r in self.records if r["is_fraud"] == 1)
        return {
            "total_records": total,
            "fraud_records": fraud,
            "fraud_rate": round(fraud / total, 4) if total else 0.0,
            "clusters_injected": len([s for s in self.scenario_log if "ring" in s["scenario"]]),
            "scenario_breakdown": self.scenario_log,
        }
