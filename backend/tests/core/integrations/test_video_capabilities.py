"""视频能力映射单测。"""

from __future__ import annotations

import pytest

from app.core.contracts.provider_media import ProviderVideoInput, ProviderVideoSubject, ProviderVideoFrames
from app.core.contracts.video_generation import VideoFrameReferences, VideoGenerationInput, VideoSubjectReference
from app.core.contracts.media import MediaReference
from app.core.contracts.model_capabilities import ModelCapabilityProfile
from app.core.integrations.model_capabilities import describe_operation
from app.core.integrations.openai.video_payload import build_create_video_body
from app.core.integrations.video_capabilities import (
    VideoModelCapability,
    clear_video_model_capability_overrides,
    infer_ratio_from_size,
    register_video_model_capability,
    resolve_video_capability,
    validate_video_declaration,
    validate_video_options,
)


@pytest.mark.parametrize("resolution", ["768P", "2K"])
@pytest.mark.parametrize("ratio", ["16:9", "9:16"])
def test_h3_resolution_options_match_preflight_and_newapi_payload(resolution, ratio) -> None:
    """生成表单、预检与出站请求使用同一组 H3 档位，竖屏画幅不被网关默认值覆盖。"""
    modes = describe_operation("openai", "MiniMax-H3", ModelCapabilityProfile(), "video_generation").video_modes
    assert modes["text_to_video"].supported is False
    reference = modes["subject_reference"]
    assert reference.supported
    assert reference.duration_by_resolution == {"768P": list(range(4, 16)), "2K": list(range(4, 16))}
    inp = ProviderVideoInput(model="MiniMax-H3", prompt="blue ball", ratio=ratio, seconds=4, resolution=resolution,
                             subject_references=[ProviderVideoSubject(name="ball", images=["https://example.test/ball.png"])])
    validate_video_options(provider="openai", model=inp.model, input_=inp)
    validate_video_declaration("openai", inp, modes)
    assert build_create_video_body(inp) == {
        "model": "MiniMax-H3", "prompt": "blue ball", "size": resolution,
        "seconds": "4", "metadata": {"ratio": ratio, "content": [
            {"type": "text", "text": "blue ball"},
            {"type": "image_url", "role": "reference_image", "image_url": {"url": "https://example.test/ball.png"}},
        ]},
    }


@pytest.mark.parametrize("parameters, message", [
    ({"resolution": "720P"}, "resolution"),
    ({"seconds": 3}, "seconds must be >= 4"),
    ({"seconds": 16}, "seconds must be <= 15"),
    ({"seed": 42}, "seed is not supported"),
    ({"watermark": True}, "watermark is not supported"),
])
def test_h3_rejects_unsupported_parameters_before_submission(parameters, message) -> None:
    inp = ProviderVideoInput(model="MiniMax-H3", prompt="blue ball", ratio="16:9", **parameters)
    with pytest.raises(ValueError, match=message):
        build_create_video_body(inp)


def test_h3_defaults_do_not_change_other_openai_video_models() -> None:
    h3 = ProviderVideoInput(model="MiniMax-H3", prompt="blue ball", ratio="16:9",
                           frame_references=ProviderVideoFrames(first_frame="first"))
    assert build_create_video_body(h3)["size"] == "768P"
    for model in ("sora-2", "MiniMax-H3-Max"):
        inp = h3.model_copy(update={"model": model, "seconds": 6, "seed": 42})
        body = build_create_video_body(inp)
        assert body["size"] == "1280x720"
        assert body["ratio"] == "16:9"
        assert body["seed"] == 42
        assert "metadata" not in body
        with pytest.raises(ValueError, match="resolution is not supported"):
            validate_video_declaration("openai", inp.model_copy(update={"resolution": "768P"}), {})


@pytest.mark.parametrize("frames, subjects, message", [
    ({}, [], "requires reference media"),
    ({"first_frame": " "}, [], "requires reference media"),
    ({"last_frame": "last"}, [], "requires a first frame"),
    ({"key_frames": ["key"]}, [], "not key_frames"),
    ({"first_frame": "first"}, [{"name": "ball", "images": ["image"]}], "cannot be combined"),
    ({}, [{"name": "empty"}], "non-empty reference media"),
    ({}, [{"name": "blank", "images": [" "]}], "must not be blank"),
    ({}, [{"name": "a", "images": ["image"] * 5}, {"name": "b", "images": ["image"] * 5}], "at most 9 images in total"),
    ({}, [{"name": "a", "videos": ["https://example.test/a.mp4"] * 2},
          {"name": "b", "videos": ["https://example.test/b.mp4"] * 2}], "at most 3 videos in total"),
])
def test_h3_rejects_missing_or_incompatible_reference_modes(frames, subjects, message) -> None:
    inp = ProviderVideoInput(model="MiniMax-H3", prompt="blue ball", ratio="16:9",
                             frame_references=ProviderVideoFrames(**frames),
                             subject_references=[ProviderVideoSubject(**subject) for subject in subjects])
    with pytest.raises(ValueError, match=message):
        build_create_video_body(inp)


def test_h3_fl2va_preserves_both_frames_and_uses_adaptive_ratio() -> None:
    inp = ProviderVideoInput(model="MiniMax-H3", prompt="blue ball", ratio="16:9", resolution="2K", seconds=5,
                             frame_references=ProviderVideoFrames(first_frame="https://example.test/first.png",
                                                                 last_frame="data:image/png;base64,bGFzdA=="))
    modes = describe_operation("openai", inp.model, ModelCapabilityProfile(), "video_generation").video_modes
    assert modes["first_frame"].supported
    assert modes["first_last_frames"].supported
    assert modes["key_frames"].supported is False
    validate_video_declaration("openai", inp, modes)
    body = build_create_video_body(inp)
    assert body["metadata"] == {"content": [
        {"type": "text", "text": "blue ball"},
        {"type": "image_url", "role": "first_frame", "image_url": {"url": "https://example.test/first.png"}},
        {"type": "image_url", "role": "last_frame", "image_url": {"url": "data:image/png;base64,bGFzdA=="}},
    ]}
    assert "input_reference" not in body


def test_h3_ref2va_preserves_all_images_and_videos() -> None:
    inp = ProviderVideoInput(model="MiniMax-H3", prompt="blue ball", ratio="9:16", subject_references=[
        ProviderVideoSubject(name="a", images=["https://example.test/a.png", "data:image/png;base64,Yg=="],
                             videos=["https://example.test/a.mp4"]),
        ProviderVideoSubject(name="b", images=["https://example.test/a.png"]),
    ])
    body = build_create_video_body(inp)
    assert body["metadata"]["ratio"] == "9:16"
    content = body["metadata"]["content"]
    assert [item.get("role") for item in content[1:]] == ["reference_image", "reference_image", "reference_video", "reference_image"]
    assert content[1]["image_url"]["url"] == content[-1]["image_url"]["url"] == "https://example.test/a.png"
    assert content[3]["video_url"]["url"] == "https://example.test/a.mp4"


@pytest.mark.parametrize("mode", ["ref2va", "FL2VA"])
def test_h3_business_preflight_uses_the_same_reference_modes(mode) -> None:
    from app.core.contracts.generation import FrozenGenerationConfig, VideoGenerationOperationInput
    from app.core.contracts.media import VideoMediaInput
    from app.core.integrations.media_validation import validate_media_parameters

    config = FrozenGenerationConfig(model_name="MiniMax-H3", provider_id="h3", provider_key="openai",
                                     api_key="test", base_url="https://example.test/v1")
    image = {"file_id": "image", "media_kind": "image"}
    media = VideoMediaInput.model_validate({"subjects": [{"name": "ball", "media": [image]}]} if mode == "ref2va"
                                           else {"frames": {"first": image, "last": image}})
    operation = VideoGenerationOperationInput(ratio="16:9", resolution="768P", seconds=4)
    validate_media_parameters(config, operation, media, "blue ball")
    with pytest.raises(ValueError, match="requires reference media"):
        validate_media_parameters(config, operation, None, "blue ball")


def test_infer_ratio_from_size_supports_ratio_and_resolution() -> None:
    assert infer_ratio_from_size("16:9") == "16:9"
    assert infer_ratio_from_size("1920x1080") == "16:9"
    assert infer_ratio_from_size("720x1280") == "9:16"
    assert infer_ratio_from_size("abc") is None


def test_resolve_video_capability_prefers_longest_prefix() -> None:
    clear_video_model_capability_overrides(provider="openai")
    register_video_model_capability(
        provider="openai",
        model_prefix="gpt-video",
        capability=VideoModelCapability(supports_seed=False),
    )
    register_video_model_capability(
        provider="openai",
        model_prefix="gpt-video-pro",
        capability=VideoModelCapability(supports_seed=True, supports_watermark=False),
    )
    try:
        cap = resolve_video_capability(provider="openai", model="gpt-video-pro-1")
        assert cap.supports_seed is True
        assert cap.supports_watermark is False
    finally:
        clear_video_model_capability_overrides(provider="openai")


def test_validate_video_options_rejects_capability_mismatch() -> None:
    clear_video_model_capability_overrides(provider="volcengine")
    register_video_model_capability(
        provider="volcengine",
        model_prefix="seedream-video",
        capability=VideoModelCapability(supports_seed=False),
    )
    try:
        inp = VideoGenerationInput(prompt="test", model="seedream-video-v1", ratio="16:9", seed=7)
        with pytest.raises(ValueError) as exc_info:
            validate_video_options(provider="volcengine", model=inp.model, input_=inp)
        assert "seed is not supported" in str(exc_info.value)
    finally:
        clear_video_model_capability_overrides(provider="volcengine")


@pytest.mark.parametrize("execution_input", [False, True])
def test_vidu_subject_video_is_limited_to_q2_pro_and_conflicts_with_frames(execution_input) -> None:
    """Vidu 主体视频仅 q2-pro 支持，且主体与构图帧不可混用。"""
    subject = VideoSubjectReference(
        name="hero",
        media=[MediaReference(file_id="hero-video", media_kind="video")],
    )
    if execution_input:
        subject = ProviderVideoSubject(name="hero", videos=["https://example.invalid/hero.mp4"])
    input_type = ProviderVideoInput if execution_input else VideoGenerationInput
    q2_pro = input_type(
        prompt="@hero walks into the room",
        model="viduq2-pro",
        ratio="16:9",
        subject_references=[subject],
    )
    validate_video_options(provider="vidu", model=q2_pro.model, input_=q2_pro)

    q2 = q2_pro.model_copy(update={"model": "viduq2"})
    with pytest.raises(ValueError, match="subject video references are not supported"):
        validate_video_options(provider="vidu", model=q2.model, input_=q2)

    frames = (ProviderVideoFrames(first_frame="https://example.invalid/frame.png") if execution_input else
              VideoFrameReferences(first_frame=MediaReference(file_id="frame", media_kind="image")))
    conflict = q2_pro.model_copy(
        update={"frame_references": frames}
    )
    with pytest.raises(ValueError, match="cannot be combined with frame references"):
        validate_video_options(provider="vidu", model=conflict.model, input_=conflict)
