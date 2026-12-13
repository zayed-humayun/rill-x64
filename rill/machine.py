"""Run the compiler's emitted Intel-syntax subset using only the standard library."""

import re


class MachineError(RuntimeError):
    pass


def signed(value):
    return (value + 2**63) % 2**64 - 2**63


def read_text(source):
    labels, instructions = {}, []
    for line in source.splitlines():
        line = line.strip()
        if line.endswith(":"):
            name = line[:-1]
            if name in labels:
                raise MachineError(f"duplicate label {name}")
            labels[name] = len(instructions)
        elif line and not line.startswith("."):
            op, _, operands = line.partition(" ")
            instructions.append((op, operands.split(", ") if operands else []))
    return labels, instructions


def execute(source, limit=2_000_000):
    """Interpret the assembly text, with small models for three libc calls."""
    labels, code = read_text(source)
    pc = labels["main"]
    stack = 2**40 - 8
    regs = {"rsp": stack, "rbp": 0}
    memory = {stack: -1}
    heap = 2**24
    output = []
    conditions = {}

    def address(operand):
        match = re.fullmatch(r"QWORD PTR \[(\w+) ([+-]) (\d+)\]", operand)
        if not match:
            raise MachineError(f"invalid address {operand}")
        register, sign, distance = match.groups()
        return regs[register] + int(sign + distance)

    def get(operand):
        if operand.startswith("QWORD"):
            return memory[address(operand)]
        if operand == "al":
            return regs["rax"] & 255
        if operand[0] == "r":
            return regs[operand]
        return int(operand)

    def set_value(dst, value):
        if dst.startswith("QWORD"):
            memory[address(dst)] = signed(value)
        elif dst == "al":
            regs["rax"] = (regs["rax"] & ~255) | (value & 255)
        else:
            regs[dst] = signed(value)

    def push(value):
        regs["rsp"] -= 8
        memory[regs["rsp"]] = value

    def pop():
        value = memory[regs["rsp"]]
        regs["rsp"] += 8
        return value

    for _ in range(limit):
        if not 0 <= pc < len(code):
            raise MachineError(f"invalid instruction address {pc}")
        op, args = code[pc]
        pc += 1
        if op == "ret":
            pc = pop()
            if pc == -1:
                if regs["rsp"] != stack + 8 or regs["rbp"] != 0:
                    raise MachineError("unbalanced stack at return")
                return output
            continue
        dst = args[0] if args else ""
        if op in ("mov", "movzx"):
            set_value(dst, get(args[1]))
        elif op == "lea":
            label = args[1].removeprefix("[rip + ").removesuffix("]")
            set_value(dst, labels[label])
        elif op == "push":
            push(get(dst))
        elif op == "pop":
            set_value(dst, pop())
        elif op == "call":
            if regs["rsp"] % 16:
                raise MachineError("misaligned stack at call")
            if dst == "printf@PLT":
                output.append(regs["rsi"])
                regs["rax"] = len(str(regs["rsi"])) + 1
            elif dst == "malloc@PLT":
                regs["rax"] = heap
                heap += regs["rdi"]
            elif dst == "exit@PLT":
                raise MachineError("division by zero or zero range step")
            else:
                push(pc)
                pc = get(dst)
        elif op == "cmp":
            a, b = get(dst), get(args[1])
            conditions = {"e": a == b, "ne": a != b, "l": a < b, "g": a > b,
                          "le": a <= b, "ge": a >= b}
        elif op.startswith("set"):
            set_value(dst, int(conditions[op[3:]]))
        elif op.startswith("j"):
            if op == "jmp" or conditions[op[1:]]:
                pc = labels[dst]
        elif op in ("add", "sub", "imul", "xor"):
            a, b = get(dst), get(args[1])
            value = {"add": a + b, "sub": a - b, "imul": a * b, "xor": a ^ b}[op]
            set_value(dst, value)
        elif op == "neg":
            set_value(dst, -get(dst))
        elif op == "cqo":
            regs["rdx"] = -1 if regs["rax"] < 0 else 0
        elif op == "idiv":
            a = (regs["rdx"] << 64) | (regs["rax"] & (2**64 - 1))
            b = get(dst)
            quotient = abs(a) // abs(b)
            if (a < 0) != (b < 0):
                quotient = -quotient
            regs["rax"], regs["rdx"] = quotient, a - quotient * b
        else:
            raise MachineError(f"unrecognized instruction {op}")
    raise MachineError(f"stopped after {limit} instructions")
