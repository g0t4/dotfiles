from wes.ai.profiles import GLIMMER, PROFILES, QWEN4_LOW


def test_clanker_and_standalone_tools_share_model_settings():
    from wes.ai.clanker.profiles import PROFILES as old_profiles

    assert PROFILES is old_profiles
    assert PROFILES["glimmer"] is GLIMMER
    assert GLIMMER.client_options()["extra_body"]["chat_template_kwargs"] == {"reasoning_strength": "low"}
    assert QWEN4_LOW.client_options()["extra_body"]["chat_template_kwargs"] == {"reasoning_effort": "low"}
