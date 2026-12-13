def score(a: int, b: int, c: int, d: int, e: int, f: int, g: int, h: int) -> int:
    left = 2 * a + 3 * b + 5 * c + 7 * d
    right = 11 * e + 13 * f + 17 * g + 19 * h
    return left + right


print(score(1, 2, 3, 4, 5, 6, 7, 8))
