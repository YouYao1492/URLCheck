"""SheetsClient 的限速與配額（429）退避，使用假的 service 與假時鐘，不需要網路。"""
import httplib2
import pytest
from googleapiclient.errors import HttpError

from core.sheets import SheetsClient, is_quota_error


def http_error(status, text="boom"):
    return HttpError(httplib2.Response({"status": status}), text.encode())


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(round(seconds, 3))
        self.now += seconds


class Request:
    def __init__(self, outcomes, log, name):
        self.outcomes, self.log, self.name = outcomes, log, name

    def execute(self, num_retries=0):
        self.log.append(self.name)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeService:
    """spreadsheets().values().<method>(...) 與 spreadsheets().<method>(...) 都回傳依序給定結果的 Request。"""

    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), []

    def spreadsheets(self):
        return self

    def values(self):
        return self

    def __getattr__(self, name):
        return lambda **kw: Request(self.outcomes, self.calls, name)


def client(outcomes, **kw):
    clock = Clock()
    svc = FakeService(outcomes)
    c = SheetsClient(service=svc, sleep=clock.sleep, clock=clock.time, **kw)
    return c, svc, clock


def test_is_quota_error():
    assert is_quota_error(http_error(429))
    assert is_quota_error(http_error(403, "rateLimitExceeded"))
    assert not is_quota_error(http_error(403, "The caller does not have permission"))
    assert not is_quota_error(http_error(400))
    assert not is_quota_error(ValueError("x"))


def test_reads_are_spaced_to_stay_under_the_per_minute_quota():
    c, svc, clock = client([{"values": [["a"]]}] * 4, read_delay=1.1)
    for _ in range(4):
        c.get_values("S", "A1")
    assert clock.sleeps == [1.1, 1.1, 1.1]                 # 第一次不用等，之後每次補足到 1.1 秒
    assert 60 / 1.1 < 55                                   # 每分鐘約 54 次 < 60 次上限


def test_reads_and_writes_are_throttled_independently():
    c, _, clock = client([{"values": []}, {}, {"values": []}], read_delay=1.1, write_delay=1.0)
    c.get_values("S", "A1")
    c.update_values("S", "A1", [["x"]])                    # 寫入有自己的計時，不必等讀取的間隔
    assert clock.sleeps == []
    c.get_values("S", "A1")
    assert clock.sleeps == [1.1]


def test_quota_error_backs_off_by_minute_windows_then_succeeds():
    c, svc, clock = client([http_error(429), http_error(429), {"values": [["ok"]]}],
                           read_delay=0, quota_backoff=20.0)
    assert c.get_values("S", "A1") == [["ok"]]
    assert clock.sleeps == [20.0, 40.0] and len(svc.calls) == 3


def test_quota_error_gives_up_after_the_configured_retries():
    c, svc, clock = client([http_error(429)] * 3, read_delay=0, quota_retries=2, quota_backoff=10.0)
    with pytest.raises(HttpError):
        c.get_values("S", "A1")
    assert clock.sleeps == [10.0, 20.0] and len(svc.calls) == 3


def test_non_quota_errors_are_raised_immediately():
    c, svc, clock = client([http_error(403, "The caller does not have permission")], read_delay=0)
    with pytest.raises(HttpError):
        c.get_values("S", "A1")
    assert clock.sleeps == [] and len(svc.calls) == 1


def test_batch_get_returns_one_list_per_range_even_when_empty():
    c, svc, _ = client([{"valueRanges": [{"values": [["u1"], ["u2"]]}, {}, {"values": [["x"]]}]}], read_delay=0)
    assert c.batch_get_values("S", ["A!B2:B", "A!C2:C", "B!B2:B"]) == [[["u1"], ["u2"]], [], [["x"]]]
    assert svc.calls == ["batchGet"]                       # 一個 API 呼叫


def test_batch_get_splits_very_long_range_lists():
    c, svc, _ = client([{"valueRanges": [{}] * 2}, {"valueRanges": [{}] * 1}], read_delay=0)
    assert len(c.batch_get_values("S", ["r1", "r2", "r3"], chunk=2)) == 3
    assert svc.calls == ["batchGet", "batchGet"]
