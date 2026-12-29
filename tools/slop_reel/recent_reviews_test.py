from types import SimpleNamespace

from recent_reviews import RecentReviews


def test_shared_stack(tmp_path):
    first, second = RecentReviews(tmp_path), RecentReviews(tmp_path)
    paths = [tmp_path / f"v{i}.mp4" for i in range(7)]
    for i, path in enumerate(paths):
        path.touch()
        first.remember(
            SimpleNamespace(
                path=path, playlist=paths, player=SimpleNamespace(position=i)
            ),
            None,
        )
    assert second.recent() == paths[:1:-1]
    second.remember(
        SimpleNamespace(
            path=paths[4], playlist=paths, player=SimpleNamespace(position=9.5)
        ),
        0,
    )
    paths[6].unlink()
    assert first.take() == (tuple(paths[:6]), 4, 9.5, 0)
    assert second.take()[1] == 5
    assert first.take(paths[3])[1] == 3
    assert second.take()[1] == 2
    assert first.take() is None
    assert second.recent() == [paths[i] for i in (4, 5, 3, 2)]
