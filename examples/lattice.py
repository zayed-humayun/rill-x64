def length_squared(segment: tuple[tuple[int, int], tuple[int, int]]) -> int:
    dx = segment[1][0] - segment[0][0]
    dy = segment[1][1] - segment[0][1]
    return dx * dx + dy * dy


edge = ((-1, 1), (2, 5))
print(length_squared(edge))
