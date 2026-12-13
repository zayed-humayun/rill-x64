# How Rill compiles a program

[Back to the README](../README.md)

## From source to instructions

The [front end](../rill/frontend.py) uses `ast.parse` to read syntax. It
collects the signatures of top-level functions before compiling any bodies.
That allows a function to call one defined later in the file.

Each function gets a numbered set of **slots**. Parameters come first, followed
by local variables and intermediate results. Each slot has a fixed type.
For example, `python run.py examples/clock.py --ir` starts with this function.

```text
function split_minutes / 1    (6 slots)
    literal    v1 60
    floor      v2 v0 v1
    literal    v3 60
    mod        v4 v0 v3
    tuple      v5 v2 v4
    return     v5
```

Here `v0` holds the argument. For an instruction that produces a value,
the first operand is the destination. The `floor` instruction divides `v0`
by `v1` and writes the result into `v2`. The `tuple` instruction creates a
two-word array containing the quotient and the remainder, then stores its
address in `v5`.

### Branches and loops

The front end tracks which names have been assigned. When two branches
reach the same point, a name is available there only if both paths assigned
it. If one branch returns, only the path that reaches the next statement
matters. A loop may execute zero times, so variables first assigned inside a
loop are considered uninitialized after the loop.

A `for` loop evaluates its bounds and step exactly once. The loop counter has
a separate slot from the user-visible variable, so assigning to the loop
variable does not change the next iteration. A `continue` jumps to the counter
update. A `break` jumps directly to the exit.

## Function calls

Run `python run.py examples/weighted.py --asm` and find the indirect call
`call r11`. The [backend](../rill/amd64.py) passes the eight arguments to
`score` in the following locations.

| Argument | Value | Location at function entry after saving the frame pointer |
| --- | --- | --- |
| a | 1 | `rdi` |
| b | 2 | `rsi` |
| c | 3 | `rdx` |
| d | 4 | `rcx` |
| e | 5 | `r8` |
| f | 6 | `r9` |
| g | 7 | `[rbp + 16]` |
| h | 8 | `[rbp + 24]` |

The caller pushes the eighth argument first, then the seventh. The call
instruction saves the return address. The callee saves the old frame pointer.
These two saved words put the seventh argument 16 bytes above the new frame
pointer. For an odd number of stack arguments, the caller reserves eight bytes
of padding **before** pushing the arguments to keep the stack aligned.

Each slot occupies eight bytes below the frame pointer. For example, `v0`
lives at `[rbp - 8]`. The frame size rounds up to a multiple of 16.
This simple layout is easy to inspect and uses more memory traffic than
a register allocator would. The return value travels in `rax`.

## Signed division

The x86-64 instruction `idiv` truncates the quotient toward zero. Python
floor division rounds down. The difference is visible in the
[clock example](../examples/clock.py).

| Step | Quotient | Remainder |
| --- | ---: | ---: |
| Divide −15 by 60 using `idiv` | 0 | −15 |
| Decrease the quotient by one and add 60 to the remainder | −1 | 45 |

The correction applies only when the remainder is nonzero and its sign differs
from the divisor’s sign. Both results satisfy `dividend = quotient * divisor + remainder`.
A divisor of zero and a zero range step produce a runtime error. Native programs
exit with status 2 on those errors or a failed allocation.

## Running the assembly

The [interpreter](../rill/machine.py) reads the same assembly text that
`--asm` prints. It resolves labels, tracks signed 64-bit registers, models
memory, checks call alignment and follows jumps. It models `printf`, `malloc`
and `exit` for this compiler's output. It supports the instructions generated
by Rill, with an instruction budget to stop infinite loops.

The native test runs a separate path. It asks the system toolchain to assemble
and link each example, runs the executable, then compares its output with
CPython. This also checks the assembly syntax and the platform calling convention.
