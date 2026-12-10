"""Read the project's physical UI kit; map CSS values to native Qt roles.

The application stays Qt Widgets. CSS is the source of tokens, not a WebView.
"""
from pathlib import Path
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent


def load_tokens(root=HERE, theme='S1'):
    root = Path(root)
    spec = json.loads((root / 'theme-spec.json').read_text(encoding='utf-8'))
    for item in spec.get('baseline', spec)['files']:
        relative = Path(item['path'])
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('界面基线路径无效')
        source = root / relative
        if hashlib.sha256(source.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('界面基线摘要不一致：' + item['path'])
    values = {}
    for name in ('ui-kit/tokens.css', 'theme-override.css'):
        css = re.sub(r'/\*.*?\*/', '', (root / name).read_text(encoding='utf-8'), flags=re.S)
        for selectors, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
            selectors = [part.strip() for part in selectors.split(',')]
            if ':root' not in selectors and f'[data-theme="{theme}"]' not in selectors:
                continue
            values.update(re.findall(r'(--[\w-]+)\s*:\s*([^;]+)', body))

    def resolve(name, trail=()):
        if name in trail or name not in values:
            raise ValueError('界面 Token 缺失或循环：' + name)
        return re.sub(r'var\((--[\w-]+)\)', lambda m: resolve(m[1], (*trail, name)), values[name]).strip()

    return {name: resolve(name) for name in values}


VALUES = load_tokens()


def token(name):
    return VALUES['--' + name.removeprefix('--')]


def pixels(name):
    value = token(name)
    if not re.fullmatch(r'\d+(?:\.\d+)?px', value):
        raise ValueError('预期像素 Token：' + name)
    return round(float(value[:-2]))


def qss_value(value):
    # Qt's QSS alpha is an integer byte; CSS uses 0..1 alpha.
    return re.sub(r'rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([.\d]+)\s*\)',
                  lambda m: f'rgba({m[1]},{m[2]},{m[3]},{round(float(m[4])*255)})', value)


def stylesheet(template):
    """@bg-island etc are resolved once from the shipped kit, never page CSS."""
    return re.sub(r'@([a-z][\w-]*)', lambda m: qss_value(token(m[1])), template)
