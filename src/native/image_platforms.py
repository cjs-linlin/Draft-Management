"""Provider defaults and model suggestions; model availability is server-owned."""
from copy import deepcopy

PROVIDER_CHOICES = [('volcengine', '火山方舟'), ('minimax', 'MiniMax'), ('siliconflow', '硅基流动')]
# Text-to-image only channel. It never accepts reference images, so it is kept
# out of the reference provider list used by beautify/reference modes.
TEXT_PROVIDER_CHOICES = [('openai_compat', '自定义 OpenAI 兼容')]
ALL_PROVIDER_CHOICES = PROVIDER_CHOICES + TEXT_PROVIDER_CHOICES
PROVIDER_DEFAULTS = {
    'volcengine': {'api_endpoint': 'https://ark.cn-beijing.volces.com/api/v3/images/generations',
                   'generation_model': 'doubao-seedream-4-0-20260415', 'refinement_model': ''},
    'minimax': {'api_endpoint': 'https://api.minimax.cn/v1/images/edits',
                'generation_model': 'MiniMax-H3-Image', 'refinement_model': ''},
    'siliconflow': {'api_endpoint': 'https://api.siliconflow.cn/v1/images/generations',
                   'generation_model': 'Qwen/Qwen-Image-Edit-2509', 'refinement_model': ''},
}
TEXT_PROVIDER_DEFAULTS = {
    # BASE_URL including the version prefix; the client appends /images/generations.
    'openai_compat': {'api_endpoint': 'https://api.openai.com/v1',
                      'generation_model': 'gpt-image-2', 'refinement_model': ''},
}
ALL_PROVIDER_DEFAULTS = {**PROVIDER_DEFAULTS, **TEXT_PROVIDER_DEFAULTS}
PROVIDER_MODELS = {
    'volcengine': ['doubao-seedream-4-0-20260415', 'doubao-seedream-5-0-flash-260915'],
    'minimax': ['MiniMax-H3-Image', 'MiniMax-H3-Image-Highspeed'],
    'siliconflow': ['Qwen/Qwen-Image-Edit-2509', 'Qwen/Qwen-Image-Edit'],
    'openai_compat': [],
}
# Ratio -> OpenAI-compatible image size. "original" has no source image here.
TEXT_IMAGE_SIZES = {'original': '1024x1024', '1:1': '1024x1024', '4:3': '1536x1024',
                    '16:9': '1536x1024', '3:4': '1024x1536', '9:16': '1024x1536'}


def default_profiles():
    return deepcopy(ALL_PROVIDER_DEFAULTS)


def reference_limits(provider, model):
    """Application upload bounds, never a model allowlist or capability guess."""
    if provider == 'openai_compat':
        raise ValueError('该平台仅支持文生图。')
    if provider not in PROVIDER_DEFAULTS:
        raise ValueError('该平台尚无已接入的参考图模型。')
    # Suggestions above are never an allowlist. Submit user IDs and all images
    # to the configured service for validation; retain the bounded upload budget.
    return {'max_images': 14, 'original_ratio_only': False}
