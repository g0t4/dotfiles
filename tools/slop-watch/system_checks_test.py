from system_checks import Resources, Restarts, assertions


def test_sleep_requires_idle_and_old_assertion():
    text = """ pid 384(powerd): [0x123] 05:00:01 PreventUserIdleSystemSleep named: "test"
    pid 400(App Name): [0x456] 02:10:04 NoIdleSleepAssertion named: "test"
    pid 408(Other): [0x55] 00:01:00 PreventSystemSleep named: "test" """
    assert not assertions(text, 10)[0]
    assert list(assertions(text, 3600)[0]) == ["400:NoIdleSleepAssertion"]


def test_restarts_include_gaps_and_expire():
    r = Restarts()
    for i in range(6):
        alerts, _ = r.measure(
            f"{20 + i} 0 my.service\n{40 + i} 0 application.App", i * 60
        )
        assert bool(alerts) == (i == 5)
        r.measure("- 0 my.service", i * 60 + 30)
    assert list(alerts) == ["my.service"]
    assert not r.measure("120 0 my.service", 1200)[0]


def test_resource_intervals_and_recovery():
    r = Resources()
    for t in range(0, 301, 30):
        alerts, _ = r.measure(t, t * 60 * 2**20, 1000, 1000)
        assert ("writes" in alerts) == (t >= 300)
        assert ("memory" in alerts) == (t >= 300)
        assert ("space" in alerts) == (t >= 120)
    assert not r.measure(330, 0, 20 * 2**30, 20 * 2**30)[0]
