def prime_sum(limit: int) -> int:
    total = 0
    for number in range(2, limit):
        prime = True
        for factor in range(2, number):
            if factor * factor > number:
                break
            if number % factor == 0:
                prime = False
                break
        if not prime:
            continue
        total += number
    return total


print(prime_sum(31))
