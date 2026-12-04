"""OpenAI 视频能力声明与覆盖注册。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.integrations.video_capabilities import ALLOWED_RATIOS, VideoModelCapability

if TYPE_CHECKING:
    from app.core.contracts.video_generation import VideoGenerationInput

_OPENAI_DEFAULT = VideoModelCapability(
    supports_seed=True,
    supports_watermark=True,
    allowed_ratios=set(ALLOWED_RATIOS),
    default_ratio="16:9",
)

_MINIMAX_H3 = VideoModelCapability(
    supports_text_to_video=False,
    supports_seed=False,
    supports_watermark=False,
    allowed_ratios=set(ALLOWED_RATIOS),
    default_ratio="16:9",
    min_seconds=4,
    max_seconds=15,
    supports_subject_image_reference=True,
    supports_subject_video_reference=True,
    max_subjects=12,
    max_images_per_subject=9,
    max_videos_per_subject=3,
    max_media_per_subject=12,
    max_total_subject_images=9,
    max_total_subject_videos=3,
    seconds_by_resolution={resolution: tuple(range(4, 16)) for resolution in ("768P", "2K")},
)

# key: 模型前缀（小写）
_OPENAI_MODEL_OVERRIDES: dict[str, VideoModelCapability] = {}


def register_openai_video_capability(*, model_prefix: str, capability: VideoModelCapability) -> None:
    prefix = model_prefix.strip().lower()
    if not prefix:
        raise ValueError("model_prefix must not be empty")
    _OPENAI_MODEL_OVERRIDES[prefix] = capability


def clear_openai_video_capability_overrides() -> None:
    _OPENAI_MODEL_OVERRIDES.clear()


def _pick_override(model: str | None) -> VideoModelCapability | None:
    if not model:
        return None
    value = model.strip().lower()
    if not value:
        return None
    # 最长前缀优先，避免通用前缀覆盖具体前缀。
    for prefix, cap in sorted(_OPENAI_MODEL_OVERRIDES.items(), key=lambda item: len(item[0]), reverse=True):
        if value.startswith(prefix):
            return cap
    return None


def is_minimax_h3(model: str | None) -> bool:
    """仅匹配已接入 NewAPI 通用视频协议的 H3，避免套用到其他 H3 变体。"""
    return (model or "").strip().lower() == "minimax-h3"


def resolve_openai_video_capability(model: str | None) -> VideoModelCapability:
    return _pick_override(model) or (_MINIMAX_H3 if is_minimax_h3(model) else _OPENAI_DEFAULT)


def validate_minimax_h3_options(input_: VideoGenerationInput) -> None:
    """当前 H3 渠道只接 ref2va / FL2VA；缺素材不能退化为 t2va。"""
    if input_.resolution is not None and input_.resolution not in _MINIMAX_H3.seconds_by_resolution:
        raise ValueError("MiniMax-H3 resolution must be 768P or 2K")
    if not (input_.prompt or "").strip():
        raise ValueError("MiniMax-H3 requires a non-empty prompt")
    frames = input_.frame_references
    first = frames.first_frame
    last = frames.last_frame
    has_first = bool(first.strip()) if isinstance(first, str) else bool(first)
    has_last = bool(last.strip()) if isinstance(last, str) else bool(last)
    if frames.key_frames:
        raise ValueError("MiniMax-H3 supports first/last frames, not key_frames")
    if has_last and not has_first:
        raise ValueError("MiniMax-H3 FL2VA requires a first frame")
    if not has_first and not input_.subject_references:
        raise ValueError("MiniMax-H3 requires reference media (ref2va) or a first frame (FL2VA)")


def validate_openai_video_options(input_: VideoGenerationInput) -> None:
    """OpenAI 能力校验入口（避免调用侧传 provider 字面量）。"""
    from app.core.contracts.video_generation import VideoGenerationInput
    from app.core.integrations.video_capabilities import validate_video_options

    assert isinstance(input_, VideoGenerationInput)
    validate_video_options(provider="openai", model=input_.model, input_=input_)
