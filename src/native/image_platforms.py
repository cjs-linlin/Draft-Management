"""Documented reference-image providers; no credentials or runtime IO."""
from copy import deepcopy

PROVIDER_CHOICES = [('volcengine', '火山方舟'), ('minimax', 'MiniMax'), ('siliconflow', '硅基流动')]
PROVIDER_DEFAULTS = {
    'volcengine': {'api_endpoint': 'https://ark.cn-beijing.volces.com/api/v3/images/generations',
                   'generation_model': 'doubao-seedream-4-0-20260415', 'refinement_model': ''},
    'minimax': {'api_endpoint': 'https://api.minimax.cn/v1/images/edits',
                'generation_model': 'MiniMax-H3-Image', 'refinement_model': ''},
    'siliconflow': {'api_endpoint': 'https://api.siliconflow.cn/v1/images/generations',
                   'generation_model': 'Qwen/Qwen-Image-Edit-2509', 'refinement_model': ''},
}
PROVIDER_MODELS = {
    'volcengine': ['doubao-seedream-4-0-20260415', 'doubao-seedream-5-0-flash-260915'],
    'minimax': ['MiniMax-H3-Image', 'MiniMax-H3-Image-Highspeed'],
    'siliconflow': ['Qwen/Qwen-Image-Edit-2509', 'Qwen/Qwen-Image-Edit'],
}


def default_profiles():
    return deepcopy(PROVIDER_DEFAULTS)


def reference_limits(provider, model):
    """Unknown new-platform models fail closed instead of dropping reference input."""
    if provider not in PROVIDER_DEFAULTS:
        raise ValueError('该平台尚无已接入的参考图模型。')
    if provider == 'volcengine':
        seededit = model == 'doubao-seededit-3-0-i2i-250628'
        return {'max_images': 1 if seededit else (10 if model.startswith('doubao-seedream-5-') else 14),
                'original_ratio_only': seededit}
    if model not in PROVIDER_MODELS[provider]:
        raise ValueError('该平台仅接入已确认支持参考图的模型。')
    if provider == 'minimax':
        return {'max_images': 14, 'original_ratio_only': False}
    return {'max_images': 3 if model.endswith('-2509') else 1, 'original_ratio_only': True}
