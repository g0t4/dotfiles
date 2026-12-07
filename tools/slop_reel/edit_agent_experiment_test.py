"""Exercise the ordinary edit guard against sustained audio and isolated peaks."""

import pytest

from edit_agent_experiment import require_quiet_cut_boundaries


def test_cut_inside_sustained_sound_is_rejected_with_alternatives():
    peaks = [0.0] * 500
    peaks[200:300] = [0.04] * 100
    with pytest.raises(ValueError, match="cross sustained waveform activity") as error:
        require_quiet_cut_boundaries(
            [{"source": "A", "in": 0.1, "out": 0.5}], {"A": peaks}
        )
    assert '"outward_quiet_marker": 0.65' in str(error.value)


def test_cut_at_onset_or_isolated_peak_is_allowed():
    peaks = [0.0] * 500
    peaks[100:200] = [0.04] * 100
    peaks[400] = 0.2
    require_quiet_cut_boundaries([{"source": "A", "in": 0.2, "out": 0.8}], {"A": peaks})
