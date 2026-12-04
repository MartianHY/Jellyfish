"""OpenAI Videos API：请求体与参考图映射。"""

from __future__ import annotations

from typing import Any

from app.core.integrations.openai.video_capabilities import is_minimax_h3, validate_openai_video_options
from app.core.integrations.video_capabilities import derive_provider_size, resolve_effective_ratio
from app.core.integrations.video_adapter_usage import ordered_video_frames, resolve_video_adapter_usage
from app.core.contracts.video_generation import VideoGenerationInput
from app.core.contracts.provider_media import ProviderVideoInput


def to_image_data_url(value: str) -> str:
    v = value.strip()
    if v.startswith("data:image/"):
        return v
    return f"data:image/png;base64,{v}"


def pick_input_reference(input_: VideoGenerationInput) -> dict[str, str] | None:
    """OpenAI 仅支持单一 input_reference；优先级：key > first > last。"""
    usage = resolve_video_adapter_usage(provider="openai", model=input_.model)
    for _, value in ordered_video_frames(input_.frame_references, roles=usage.frame_roles):
        return {"image_url": to_image_data_url(value)}
    return None


def _h3_media_url(value: str, kind: str) -> str:
    """执行期媒体已有 URL/Data URL 时原样传递，避免将 URL 再包装为 Base64。"""
    value = value.strip()
    if not value:
        raise ValueError("MiniMax-H3 reference media must not be blank")
    if value.startswith(("https://", "http://", f"data:{kind}/")):
        return value
    if kind == "image":
        return to_image_data_url(value)
    raise ValueError("MiniMax-H3 video references require an HTTP(S) or data:video URL")


def _h3_content(input_: ProviderVideoInput) -> list[dict[str, Any]]:
    content: list[dict[str, Any]] = [{"type": "text", "text": input_.prompt or ""}]
    for role, value in ordered_video_frames(input_.frame_references, roles=("first_frame", "last_frame")):
        content.append({"type": "image_url", "role": role, "image_url": {"url": _h3_media_url(value, "image")}})
    for subject in input_.subject_references:
        for kind, values in (("image", subject.images), ("video", subject.videos)):
            for value in values:
                content.append({"type": kind + "_url", "role": "reference_" + kind,
                                kind + "_url": {"url": _h3_media_url(value, kind)}})
    return content


def build_create_video_body(input_: ProviderVideoInput) -> dict[str, Any]:
    validate_openai_video_options(input_)
    body: dict[str, Any] = {"prompt": input_.prompt or ""}
    if input_.model:
        body["model"] = input_.model
    # NewAPI 的 H3 插件使用 size 表示分辨率档位，metadata.ratio 表示画幅。
    h3 = is_minimax_h3(input_.model)
    size = (input_.resolution or "768P") if h3 else derive_provider_size(provider="openai", model=input_.model, ratio=input_.ratio)
    if size:
        body["size"] = size
    if input_.seconds is not None:
        body["seconds"] = str(int(input_.seconds))
    effective_ratio = resolve_effective_ratio(input_)
    if effective_ratio:
        if h3:
            body["metadata"] = {"ratio": effective_ratio}
        else:
            body["ratio"] = effective_ratio
    if input_.seed is not None:
        body["seed"] = int(input_.seed)
    if input_.watermark is not None:
        body["watermark"] = bool(input_.watermark)

    if h3:
        metadata = body.setdefault("metadata", {})
        metadata["content"] = _h3_content(input_)
        # FL2VA 由首帧决定画幅；省略 ratio 使 NewAPI 转为 adaptive。
        if input_.frame_references.first_frame:
            metadata.pop("ratio", None)
    else:
        ref = pick_input_reference(input_)
        if ref:
            body["input_reference"] = ref
    return body
