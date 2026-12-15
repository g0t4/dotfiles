from unittest.mock import patch
import json
import daemon


def test_batch_cooldown_recovery_retry(tmp_path, monkeypatch):
    m = daemon.Monitor()
    status = tmp_path / "status.json"
    monkeypatch.setattr(daemon, "STATUS", status)
    m.update("a", {"x": "one", "y": "two"}, {}, 1000)
    m.update("a", {"x": "one"}, {}, 1001)
    with (
        patch("daemon.time.time", return_value=1010) as clock,
        patch("daemon.subprocess.run") as send,
    ):
        send.side_effect = OSError("HS down")
        m.publish()
        assert json.loads(status.read_text())["notice"] == ["one"]
        assert m.pending
        send.side_effect = None
        clock.return_value = 1320
        m.publish()
        assert not m.pending
        m.update("a", {"x": "still open"}, {}, 1321)
        m.update("a", {}, {}, 1322)
        m.update("a", {"x": "one"}, {}, 1323)
        assert not m.pending
        m.update("a", {}, {}, 1324)
        m.update("a", {"x": "one"}, {}, 6000)
        assert m.pending


def test_failed_check_preserves_alerts_and_recovers():
    import asyncio

    monitor = daemon.Monitor()
    monitor.update("files", {"big": "still large"}, {}, 1000)
    observations = []

    def check():
        if len(observations) < 3:
            raise OSError("unavailable")
        return {}, {"healthy": True}

    async def tick(_):
        observations.append(monitor.status["files"])
        if len(observations) == 4:
            raise asyncio.CancelledError()

    with patch("daemon.asyncio.sleep", tick):
        try:
            asyncio.run(monitor.poll("files", 1, check))
        except asyncio.CancelledError:
            pass
    assert [set(o["alerts"]) for o in observations] == [
        {"big"},
        {"big"},
        {"big", "error"},
        set(),
    ]
    assert not monitor.pending
