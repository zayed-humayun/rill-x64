def divides(n: int, divisor: int) -> bool:
    return divisor != 0 and n % divisor == 0


for k in range(3, -1, -1):
    if divides(30, k):
        print(k)
