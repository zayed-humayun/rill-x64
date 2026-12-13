"""System V AMD64 backend. Every IR slot lives in its routine's stack frame."""

PARAMS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9")
COMPARE = {"eq": "e", "ne": "ne", "gt": "g", "lt": "l", "le": "le", "ge": "ge"}


def home(slot):
    return f"QWORD PTR [rbp - {8 * (slot + 1)}]"


def routine(fn):
    lines = [f"{fn.symbol}:"]
    prefix = f".L_{fn.symbol}_"

    def put(*instructions):
        lines.extend("    " + s for s in instructions)

    def fetch(slot, register="rax"):
        put(f"mov {register}, {home(slot)}")

    def save(slot, register="rax"):
        put(f"mov {home(slot)}, {register}")

    # At entry rsp is 8 modulo 16. Saving rbp restores call alignment.
    put("push rbp", "mov rbp, rsp")
    frame = (8 * len(fn.types) + 15) // 16 * 16
    if frame:
        put(f"sub rsp, {frame}")
    for n in range(fn.arity):
        if n < len(PARAMS):
            save(n, PARAMS[n])
        else:
            put(f"mov rax, QWORD PTR [rbp + {16 + 8 * (n - 6)}]")
            save(n)

    for pc, instruction in enumerate(fn.code):
        op, dst, *args = instruction
        if op == "label":
            lines.append(prefix + dst + ":")
            continue
        if op == "jump":
            put(f"jmp {prefix}{dst}")
            continue
        if op in ("zero", "nonzero", "check"):
            fetch(dst)
            branch = "jne" if op == "nonzero" else "je"
            target = ".L_error" if op == "check" else prefix + args[0]
            put("cmp rax, 0", f"{branch} {target}")
            continue
        if op == "return":
            fetch(dst)
            put("mov rsp, rbp", "pop rbp", "ret")
            continue
        if op == "print":
            fetch(dst, "rsi")
            put("lea rdi, [rip + .L_number]", "mov rax, 0", "call printf@PLT")
            continue

        if op == "literal":
            put(f"mov rax, {args[0]}")
        elif op == "address":
            put(f"lea rax, [rip + {args[0]}]")
        elif op == "copy":
            fetch(args[0])
        elif op == "tuple":
            put(f"mov rdi, {8 * len(args)}", "call malloc@PLT",
                "cmp rax, 0", "je .L_error")
            for i, part in enumerate(args):
                fetch(part, "r10")
                put(f"mov QWORD PTR [rax + {i * 8}], r10")
        elif op == "item":
            fetch(args[0])
            put(f"mov rax, QWORD PTR [rax + {8 * int(args[1])}]")
        elif op == "call":
            target, *values = args
            extra = values[len(PARAMS):]
            # Put any padding above the arguments, so argument 7 is at rbp+16.
            pad = len(extra) % 2
            if pad:
                put("sub rsp, 8")
            for value in reversed(extra):
                put(f"push {home(value)}")
            for param, value in zip(PARAMS, values):
                fetch(value, param)
            fetch(target, "r11")
            put("call r11")
            if extra:
                put(f"add rsp, {8 * (pad + len(extra))}")
        elif op in ("neg", "not"):
            fetch(args[0])
            put("neg rax" if op == "neg" else "xor rax, 1")
        elif op in ("add", "sub", "mul"):
            fetch(args[0])
            mnemonic = "imul" if op == "mul" else op
            put(f"{mnemonic} rax, {home(args[1])}")
        elif op in COMPARE:
            fetch(args[0])
            put(f"cmp rax, {home(args[1])}", f"set{COMPARE[op]} al", "movzx rax, al")
        elif op in ("floor", "mod"):
            fetch(args[0])
            fetch(args[1], "r10")
            divide = prefix + f"divide_{pc}"
            done = prefix + f"rounded_{pc}"
            # Avoid idiv overflow on INT64_MIN / -1. Arithmetic wraps at 64 bits.
            put("cmp r10, 0", "je .L_error", "cmp r10, -1", f"jne {divide}",
                "neg rax", "mov rdx, 0", f"jmp {done}")
            lines.append(divide + ":")
            # idiv truncates toward zero. Python rounds toward negative infinity.
            put("cqo", "idiv r10", "cmp rdx, 0", f"je {done}",
                "mov r11, rdx", "xor r11, r10", "cmp r11, 0", f"jge {done}",
                "sub rax, 1", "add rdx, r10")
            lines.append(done + ":")
            if op == "mod":
                put("mov rax, rdx")
        else:
            raise ValueError(f"unknown IR operation {op}")
        save(dst)
    return lines


def assembly(program):
    lines = [".intel_syntax noprefix", ".section .rodata", ".L_number:",
             '    .asciz "%ld\\n"', ".text", ".globl main"]
    for fn in program:
        lines.extend(routine(fn))
    lines.extend([".L_error:", "    mov rdi, 2", "    call exit@PLT",
                  '.section .note.GNU-stack,"",@progbits'])
    return "\n".join(lines) + "\n"
