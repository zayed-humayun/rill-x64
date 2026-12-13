def reverse_digits(number: int) -> int:
    result = 0
    while number > 0:
        result = 10 * result + number % 10
        number //= 10
    return result


print(reverse_digits(2401))
