def split_minutes(offset: int) -> tuple[int, int]:
    return (offset // 60, offset % 60)


before_midnight = split_minutes(-15)
print(before_midnight[0])
print(before_midnight[-1])
