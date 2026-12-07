"""Перевод цвета sRGB → CIELAB (D65, 2°) без внешних зависимостей.

Повторяет skimage.color.rgb2lab для одного цвета: раньше ради одной этой функции
в зависимостях был scikit-image.
"""

# Матрица sRGB → XYZ и белая точка D65 (наблюдатель 2°), как в skimage
_RGB_TO_XYZ = (
    (0.412453, 0.357580, 0.180423),
    (0.212671, 0.715160, 0.072169),
    (0.019334, 0.119193, 0.950227),
)
_WHITE_D65 = (0.95047, 1.0, 1.08883)


def _linearize(c: float) -> float:
    return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92


def _f(t: float) -> float:
    return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116


def rgb2lab(rgb):
    """rgb — три компоненты sRGB в диапазоне 0..1. Возвращает (L, a, b)."""
    linear = [_linearize(c) for c in rgb]
    xyz = [sum(m * c for m, c in zip(row, linear)) for row in _RGB_TO_XYZ]
    fx, fy, fz = (_f(v / w) for v, w in zip(xyz, _WHITE_D65))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


_XYZ_TO_RGB = (
    (3.24048134, -1.53715152, -0.49853633),
    (-0.96925495, 1.87599, 0.04155593),
    (0.05564664, -0.20404134, 1.05731107),
)


def _f_inv(t: float) -> float:
    return t ** 3 if t > 0.2068966 else (t - 16 / 116) / 7.787


def _gamma(c: float) -> float:
    c = 1.055 * c ** (1 / 2.4) - 0.055 if c > 0.0031308 else 12.92 * c
    return min(max(c, 0.0), 1.0)


def lab2rgb(lab):
    """(L, a, b) → три компоненты sRGB 0..1; цвета вне охвата sRGB обрезаются."""
    L, a, b = lab
    fy = (L + 16) / 116
    xyz = [_f_inv(f) * w for f, w in zip((a / 500 + fy, fy, fy - b / 200), _WHITE_D65)]
    linear = [sum(m * v for m, v in zip(row, xyz)) for row in _XYZ_TO_RGB]
    return tuple(_gamma(c) for c in linear)
