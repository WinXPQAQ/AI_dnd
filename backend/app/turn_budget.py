"""Turn-local metering. No actor IDs, prompts, endpoints or error strings in metrics."""
from contextlib import contextmanager
from time import monotonic

from openai import APITimeoutError


class BudgetExhausted(Exception):
    pass


def milliseconds(start):
    return round((monotonic() - start) * 1000)


class TurnBudget:
    def __init__(self, registry):
        self.get_agent_runtime = registry.get_agent_runtime
        self.start = monotonic()
        self.limit = 2
        self.deadline = None
        self.requests = []
        self.considered = set()
        self.degraded = set()
        self._reserved = 0

    def classify(self, tools, now):
        # A compound plan or a wait spanning multiple five-minute intervals.
        if len(tools) > 1:
            self.limit = 3
        elif tools and isinstance(tools[0], dict) and tools[0].get("tool") == "wait":
            args = tools[0].get("args")
            if isinstance(args, dict):
                until, minutes = args.get("until"), args.get("minutes")
                if (type(until) is int and until >= now + 5) or (type(minutes) is int and minutes >= 5):
                    self.limit = 3

    def timeout(self, configured):
        deadline = self.start + configured
        self.deadline = min(self.deadline or deadline, deadline)
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            self.degraded.add("timeout")
            raise BudgetExhausted
        return remaining

    def available(self):
        if self.deadline is not None and monotonic() >= self.deadline:
            self.degraded.add("timeout")
            return False
        return len(self.requests) < self.limit - self._reserved

    @contextmanager
    def reserve(self, slots):
        self._reserved += slots
        try:
            yield
        finally:
            self._reserved -= slots

    @contextmanager
    def attempt(self, phase):
        if not self.available():
            if len(self.requests) >= self.limit:
                self.degraded.add("limit")
            raise BudgetExhausted
        record = {"phase": phase, "status": "error"}
        self.requests.append(record)
        start = monotonic()
        try:
            yield record
            record["status"] = "ok"
        except (TimeoutError, APITimeoutError):
            record["status"] = "timeout"
            self.degraded.add("timeout")
            self.deadline = monotonic()
            raise
        finally:
            record["duration_ms"] = milliseconds(start)

    def summary(self):
        return {
            "limit": self.limit, "used": len(self.requests), "attempts": self.requests,
            "model_ms": sum(a["duration_ms"] for a in self.requests),
            "turn_ms": milliseconds(self.start), "degraded": sorted(self.degraded),
        }
