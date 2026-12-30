import numpy as np
import pytest

from breath_detection import SAMPLE_RATE, Breath
from breath_levels import measure


def test_relative_level_survives_gain_changes_and_silences():
    x = np.zeros(6 * SAMPLE_RATE)
    x[:SAMPLE_RATE] = 0.1
    x[2 * SAMPLE_RATE : 3 * SAMPLE_RATE] = 0.01
    x[4 * SAMPLE_RATE : 5 * SAMPLE_RATE] = 0.005
    breaths = [Breath(4, 5, 1), Breath(2, 3, 0.6)]
    for scale in (1, 0.25):
        loud, soft = measure(x * scale, breaths)
        assert loud.start == 2
        assert loud.relative_db == pytest.approx(-20, abs=0.01)
        assert soft.relative_db == pytest.approx(-26.02, abs=0.01)


def test_skip_short_predictions_and_missing_speech():
    x = np.zeros(SAMPLE_RATE * 2)
    x[:SAMPLE_RATE] = 0.03
    assert not measure(x, [Breath(0, 1, 1)])
    assert not measure(x, [Breath(0.4, 0.49, 1)])
    assert not measure(x, [Breath(1.3, 1.6, 1)])
