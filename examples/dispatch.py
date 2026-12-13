def double(x: int) -> int:
    return x * 2


def increment(x: int) -> int:
    return x + 1


value = 1
for i in range(6):
    if i % 2 == 0:
        update = double
    else:
        update = increment
    value = update(value)
print(value)
