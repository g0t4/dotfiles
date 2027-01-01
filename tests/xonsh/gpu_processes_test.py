import test_support  # noqa: F401  (adds xonsh/lib to sys.path)

import pytest

from tools.nvidia_gpu_processes import (
    BACKEND_BASALT,
    BACKEND_LLAMA_SERVER,
    BACKEND_SGLANG,
    BACKEND_VLLM,
    detect_backend,
    extract_process_info,
    highlight_cmdline,
    parse_process,
)


# Realistic cmdlines captured from live llama-server / vllm / sglang runs.
LLAMA_GEMMA = (
    "/home/wes/repos/github/ggml-org/llama.cpp/build/bin/llama-server "
    "--host 0.0.0.0 --port 8011 --flash-attn on --jinja "
    "-hf ggml-org/gemma-4-E4B-it-GGUF:Q8_0"
)
LLAMA_MUSE = (
    "/home/wes/repos/github/ggml-org/llama.cpp/build/bin/llama-server "
    "--host 0.0.0.0 --port 8016 --flash-attn on --jinja "
    "-hf unsloth/Muse-Glimmer-30B-GGUF:UD-Q8_K_XL "
    "--spec-type draft-dflash --spec-draft-n-max 16"
)
VLLM_OMNI_DOCKER = (
    "/usr/bin/docker run --rm --name qwen-image-21-vllm-omni --gpus device=1 "
    "--ipc=host -p 8031:8031 -v /home/wes/.cache/huggingface:/root/.cache/huggingface "
    "vllm/vllm-omni:v0.34.0 vllm serve Qwen/Qwen-Image-2.1 --omni "
    "--host 0.0.0.0 --port 8031 --served-model-name Qwen/Qwen-Image-2.1 --max-num-seqs 1"
)
VLLM_PYTHON = (
    "/usr/bin/python3 /usr/local/bin/vllm serve Qwen/Qwen4-35B-A3B-FP8 "
    "--revision 7e689cc8aa1658cac9c3186dacd502852f312385 "
    "--served-model-name qwen4-35b-a3b --trust-remote-code "
    "--enable-prefix-caching --max-model-len 262144 --max-num-seqs 4"
)
VLLM_NO_PORT = (
    "/usr/bin/python3 /usr/local/bin/vllm serve /model "
    "--served-model-name inkling-2-mini --max-model-len 262144 "
    "--max-num-seqs 1 --max-num-batched-tokens 2048 --gpu-memory-utilization 0.42"
)
SGLANG_LAUNCH = (
    "python3 -m sglang.launch_server --model-path /models/llama-3.1-8b "
    "--host 0.0.0.0 --port 30000"
)
UNKNOWN = "/usr/bin/docker run --rm some-image /bin/bash -c 'echo hi'"


def test_detect_backend_recognizes_all():
    assert detect_backend(LLAMA_GEMMA) == BACKEND_LLAMA_SERVER
    assert detect_backend(LLAMA_MUSE) == BACKEND_LLAMA_SERVER
    assert detect_backend(VLLM_OMNI_DOCKER) == BACKEND_VLLM
    assert detect_backend(VLLM_PYTHON) == BACKEND_VLLM
    assert detect_backend(SGLANG_LAUNCH) == BACKEND_SGLANG


def test_detect_backend_unknown_is_none():
    assert detect_backend(UNKNOWN) is None
    assert detect_backend("some-random-binary --host 0.0.0.0") is None


def test_llama_server_extracts_all_fields():
    info = extract_process_info(LLAMA_GEMMA)
    assert info == {
        "backend": BACKEND_LLAMA_SERVER,
        "model": "ggml-org/gemma-4-E4B-it-GGUF:Q8_0",
        "host": "0.0.0.0",
        "port": "8011",
    }


def test_llama_server_second_example():
    info = extract_process_info(LLAMA_MUSE)
    assert info["model"] == "unsloth/Muse-Glimmer-30B-GGUF:UD-Q8_K_XL"
    assert info["port"] == "8016"


def test_vllm_prefers_served_model_name():
    info = extract_process_info(VLLM_PYTHON)
    assert info == {
        "backend": BACKEND_VLLM,
        "model": "qwen4-35b-a3b",
        "host": None,
        "port": None,
    }


def test_vllm_docker_uses_image_and_port_from_flags():
    info = extract_process_info(VLLM_OMNI_DOCKER)
    assert info["backend"] == BACKEND_VLLM
    assert info["model"] == "Qwen/Qwen-Image-2.1"
    assert info["host"] == "0.0.0.0"
    assert info["port"] == "8031"


def test_vllm_without_port_override_has_none():
    info = extract_process_info(VLLM_NO_PORT)
    assert info["port"] is None
    assert info["host"] is None
    assert info["model"] == "inkling-2-mini"


def test_sglang_extracts_all_fields():
    info = extract_process_info(SGLANG_LAUNCH)
    assert info == {
        "backend": BACKEND_SGLANG,
        "model": "/models/llama-3.1-8b",
        "host": "0.0.0.0",
        "port": "30000",
    }


def test_unknown_process_is_all_none():
    info, spans = parse_process(UNKNOWN)
    assert info["backend"] is None
    assert info["model"] is None
    assert info["host"] is None
    assert info["port"] is None
    assert spans == []


def test_spans_cover_extracted_fields():
    info, spans = parse_process(LLAMA_GEMMA)
    fields = {field for _, _, field in spans}
    assert fields == {"backend", "model", "host", "port"}
    # Every span must be within the cmdline and point at real text.
    for start, end, field in spans:
        assert start < end, field
        assert LLAMA_GEMMA[start:end], field


def test_spans_are_sorted():
    _, spans = parse_process(LLAMA_GEMMA)
    starts = [s for s, _, _ in spans]
    assert starts == sorted(starts)


def test_model_value_span_equals_text():
    info, spans = parse_process(LLAMA_GEMMA)
    model_start, model_end = next((s, e) for s, e, f in spans if f == "model")
    assert LLAMA_GEMMA[model_start:model_end] == info["model"]


def test_vllm_positional_model_without_served_name():
    cmd = "/usr/bin/python3 /usr/local/bin/vllm serve MyOrg/My-Model-1B --host 0.0.0.0 --port 9000"
    info = extract_process_info(cmd)
    assert info["model"] == "MyOrg/My-Model-1B"
    assert info["port"] == "9000"


def test_flag_equals_value_form():
    cmd = "llama-server --host=127.0.0.1 --port=8080 -m model.gguf"
    info = extract_process_info(cmd)
    assert info["host"] == "127.0.0.1"
    assert info["port"] == "8080"
    assert info["model"] == "model.gguf"


def test_docker_port_mapping_not_mistaken_for_internal_port():
    # Only a container -p mapping, no --port override -> port not extracted.
    cmd = (
        "/usr/bin/docker run --rm --name test -p 8032:8000 "
        "vllm/vllm-openai:latest vllm serve Qwen/Qwen-1.5B --served-model-name qwen15"
    )
    info = extract_process_info(cmd)
    assert info["backend"] == BACKEND_VLLM
    assert info["model"] == "qwen15"
    assert info["port"] is None


def test_highlight_cmdline_applies_field_styles():
    from rich.text import Text

    proc = LLAMA_GEMMA
    info, spans = parse_process(proc)
    style_map = {
        "backend": "bold purple",
        "model": "bold green",
        "host": "bold yellow",
        "port": "bold yellow",
    }
    text = highlight_cmdline(Text(proc), spans, style_map)
    applied = {(s.start, s.end, str(s.style)) for s in text.spans}
    for start, end, field in spans:
        assert (start, end, style_map[field]) in applied


def test_highlight_cmdline_skips_unknown_fields():
    from rich.text import Text

    text = Text("a llama-server b --port 8080")
    spans = [(2, 14, "backend"), (19, 23, "port"), (25, 30, "unknown_field")]
    highlight_cmdline(text, spans, {"backend": "bold"})
    styles = {s.style for s in text.spans}
    assert "bold" in styles
    # unknown_field has no mapping -> not styled
    assert len(text.spans) == 1



# --- basalt ------------------------------------------------------------------

BASALT_ENGINE = (
    "/opt/q4speed/basalt-v0.10.0-linux-x64/bin/basalt --serve "
    "--model /opt/q4speed/Inkling-2-Mini-NVFP4-MX8.basalt "
    "--max-context 262144 --kv fp8 --spec 8 --vision --gpu 0 --grammar on"
)
BASALT_SERVER = (
    "/opt/q4speed/basalt-v0.10.0-linux-x64/.venv/bin/python -m serve.server "
    "--engine-bin /opt/q4speed/basalt-v0.10.0-linux-x64/bin/basalt "
    "--model /opt/q4speed/Inkling-2-Mini-NVFP4-MX8.basalt "
    "--alias inkling-2-mini --gpu 0 --host 127.0.0.1 --port 28017 "
    "--web-host 127.0.0.1 --web-port 18017 --vision dynamic --max-context 262144 "
    "--kv fp8 --spec 8"
)
BASALT_SERVER_QWEN = (
    "/opt/q4speed/basalt-v0.10.0-linux-x64/.venv/bin/python -m serve.server "
    "--engine-bin /opt/q4speed/basalt-v0.10.0-linux-x64/bin/basalt "
    "--model /opt/q4speed/Qwen4-35B-A3B-NVFP4.basalt "
    "--alias qwen4-35b-a3b --gpu 1 --host 127.0.0.1 --port 28032 "
    "--vision dynamic --max-context 262144 --max-running 4 --kv int8 "
    "--ple-io ram --resident-budget-gib 2 --drafter dflash2 --spec 8"
)


def test_detect_backend_recognizes_basalt():
    assert detect_backend(BASALT_ENGINE) == BACKEND_BASALT
    assert detect_backend(BASALT_SERVER) == BACKEND_BASALT


def test_basalt_server_prefers_alias():
    info = extract_process_info(BASALT_SERVER)
    assert info["backend"] == BACKEND_BASALT
    assert info["model"] == "inkling-2-mini"
    assert info["host"] == "127.0.0.1"
    assert info["port"] == "28017"


def test_basalt_server_qwen_alias_and_port():
    info = extract_process_info(BASALT_SERVER_QWEN)
    assert info["model"] == "qwen4-35b-a3b"
    assert info["port"] == "28032"


def test_basalt_engine_model_flag_is_the_model_file():
    info = extract_process_info(BASALT_ENGINE)
    assert info["backend"] == BACKEND_BASALT
    assert info["model"] == "/opt/q4speed/Inkling-2-Mini-NVFP4-MX8.basalt"
    assert info["host"] is None
    assert info["port"] is None


def test_basalt_spans_cover_model_and_backend():
    info, spans = parse_process(BASALT_ENGINE)
    fields = {f for _, _, f in spans}
    assert fields == {"backend", "model"}
    assert BASALT_ENGINE[spans[0][0]:spans[0][1]] == \
        "/opt/q4speed/basalt-v0.10.0-linux-x64/bin/basalt"
