"""Black-box checks of the text backend, using CPython as an independent oracle."""

import itertools
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from rill.amd64 import assembly
from rill.frontend import CompileError, lower
from rill.machine import MachineError, execute

ROOT = Path(__file__).resolve().parents[1]


def compile_text(source):
    return assembly(lower(source))


def simulate(source):
    return execute(compile_text(source))


def command(*args, cwd=ROOT):
    return subprocess.run([sys.executable, "-I", "-S", "-B", str(ROOT / "run.py"), *args],
                          cwd=cwd, text=True, capture_output=True, timeout=20)


class OutputTests(unittest.TestCase):
    def test_examples_match_cpython(self):
        # Only the checked-in examples are run with CPython.
        for path in sorted((ROOT / "examples").glob("*.py")):
            with self.subTest(name=path.name):
                expected = subprocess.check_output(
                    [sys.executable, "-I", "-S", "-B", str(path)], timeout=10, text=True)
                self.assertEqual(simulate(path.read_text(encoding="utf-8")),
                                 list(map(int, expected.splitlines())))

    def test_floor_division_and_remainder(self):
        for a, b in itertools.product(range(-8, 9), (-4, -3, -1, 1, 3, 4)):
            with self.subTest(a=a, b=b):
                text = f"print({a} // {b})\nprint({a} % {b})"
                self.assertEqual(simulate(text), list(divmod(a, b)))

    def test_deterministic_arithmetic(self):
        rng = random.Random(4103)
        inputs = [tuple(rng.randint(-90, 90) for _ in range(3)) for _ in range(100)]
        program = "\n".join(f"print(({a} - {b}) * {c} + {a})" for a, b, c in inputs)
        self.assertEqual(simulate(program), [(a - b) * c + a for a, b, c in inputs])

    def test_machine_integer_bounds(self):
        self.assertEqual(simulate("print(9223372036854775807 + 1)"), [-2**63])
        self.assertEqual(simulate("print(-9223372036854775808 // -1)"), [-2**63])

    def test_forward_calls_and_mutual_recursion(self):
        self.assertEqual(simulate("""
def even(x: int) -> bool:
    if x == 0:
        return True
    return odd(x - 1)

def odd(x: int) -> bool:
    if x == 0:
        return False
    return even(x - 1)

print(even(60))
print(odd(60))
"""), [1, 0])

    def test_arities_and_alignment(self):
        for n in (0, 1, 5, 6, 7, 8, 9, 12):
            with self.subTest(n=n):
                params = ", ".join(f"x{i}: int" for i in range(n))
                expr = " + ".join(f"{i + 1} * x{i}" for i in range(n)) or "0"
                args = ", ".join(str(i) for i in range(n))
                source = f"def f({params}) -> int:\n    return {expr}\nprint(f({args}))"
                asm = compile_text(source)
                self.assertEqual(execute(asm), [sum(i * (i + 1) for i in range(n))])
                self.assertEqual(asm.count("push QWORD PTR"), max(0, n - 6))
                self.assertEqual("rbp + 16" in asm, n > 6)

    def test_range_snapshots_and_nested_control(self):
        self.assertEqual(simulate("""
stop = 8
s = 0
for i in range(1, stop, 2):
    stop = 0
    for j in range(5):
        if j == 1:
            continue
        if j == 3:
            break
        s += i + j
    i = 100
print(s)
"""), [40])

    def test_short_circuit(self):
        self.assertEqual(simulate("""
print(True or 1 // 0 == 0)
print(False and 1 % 0 == 0)
print(not (True and True and False))
"""), [1, 0, 1])

    def test_returned_tuple_lifetime(self):
        self.assertEqual(simulate("""
def pack(x: int) -> tuple[int, int]:
    return (x, x * x)
t = (pack(5), pack(12))
print(t[-1][1] + t[0][1])
"""), [169])

    def test_each_compilation_starts_fresh(self):
        text = "x = 0\nwhile x < 4:\n    x += 1\nprint(x)"
        self.assertEqual(compile_text(text), compile_text(text))
        with self.assertRaises(CompileError):
            compile_text("print(x)")


class DiagnosticTests(unittest.TestCase):
    def test_rejected_programs(self):
        cases = [
            ("x = True + 1", "expected int"),
            ("x = 1\nx = False", "change type"),
            ("if True:\n    a = 1\nprint(a)", "undefined"),
            ("for i in range(0):\n    pass\nprint(i)", "undefined"),
            ("print((4, 5)[2])", "in bounds"),
            ("def bad(n: int) -> int:\n    if n > 0:\n        return n", "without returning"),
            ("def f(x: int) -> int:\n    return x\nf()", "positional"),
            ("def f() -> bool:\n    return 10", "expected bool"),
            ("break", "outside"),
            ("print(2 / 1)", "unsupported"),
            ("import math", "unsupported"),
            ("print('hi')", "signed 64-bit"),
        ]
        for source, phrase in cases:
            with self.subTest(source=source):
                with self.assertRaisesRegex(CompileError, phrase):
                    lower(source)

    def test_checked_runtime_failures(self):
        for program in ("for i in range(0, 1, 0):\n    pass", "print(4 // 0)", "print(2 % 0)"):
            with self.assertRaises(MachineError):
                simulate(program)

    def test_instruction_limit(self):
        with self.assertRaisesRegex(MachineError, "stopped"):
            execute(compile_text("while True:\n    pass"), limit=100)


class CommandTests(unittest.TestCase):
    def test_run_from_another_directory(self):
        with TemporaryDirectory() as folder:
            result = command(cwd=folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "129")

    def test_output_and_overwrite_guard(self):
        with TemporaryDirectory() as folder:
            target = Path(folder, "score test.s")
            first = command("examples/weighted.py", "-o", target)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertNotEqual(command("-o", target).returncode, 0)
            self.assertEqual(execute(target.read_text(encoding="utf-8")), [455])

    def test_inspection_modes(self):
        ir = command("examples/clock.py", "--ir")
        self.assertIn("floor", ir.stdout)
        self.assertIn("mod", ir.stdout)
        asm = command("examples/clock.py", "--asm")
        self.assertIn("idiv", asm.stdout)
        self.assertEqual(execute(asm.stdout), [-1, 45])

    def test_source_location(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "input.py")
            path.write_text("x = 2\nprint(y)\n", encoding="utf-8")
            result = command(path)
            self.assertEqual(result.returncode, 1)
            self.assertIn("line 2, column 7", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
