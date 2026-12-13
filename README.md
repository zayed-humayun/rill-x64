# Rill · Python to x86-64

Rill compiles a small, statically typed subset of Python to Intel-syntax x86-64
assembly. It can run that assembly in a built-in interpreter or save it for an
x86-64 Linux toolchain.

The compiler and interpreter use the Python standard library. You need **Python
3.10 or newer**. No packages or build tools are required for the interpreter.

## Start here

From the repository root, run the [prime number example](examples/primes.py).

```sh
python run.py
```

The result is **129**, the sum of the primes below 31. The compiler reads the
source, emits assembly and gives that text to the instruction interpreter.
The interpreter starts at `main` and executes the instructions.

Use `python3` or `py` in place of `python` if that is how you start Python.

## Follow a program through the compiler

What time is 15 minutes before midnight, measured from the start of the day?
The [clock example](examples/clock.py) splits a signed minute offset into an
hour and a minute.

```python
def split_minutes(offset: int) -> tuple[int, int]:
    return (offset // 60, offset % 60)


before_midnight = split_minutes(-15)
print(before_midnight[0])
print(before_midnight[-1])
```

```sh
python run.py examples/clock.py
python run.py examples/clock.py --ir
python run.py examples/clock.py --asm
```

The first command prints `-1` and `45` on separate lines. The other two show
the intermediate instructions and the generated assembly. Look for `idiv` and
the adjustment that follows it. [See why the adjustment matters](docs/design.md#signed-division).

## Try another example

| Program | What it exercises | Output |
| --- | --- | --- |
| [Weighted score](examples/weighted.py) | Passing eight arguments in registers and on the stack | 455 |
| [Grid paths](examples/grid_paths.py) | Recursive calls and two base cases | 35 |
| [Dispatch](examples/dispatch.py) | Assigning a function to a variable and calling it | 15 |
| [Divisibility](examples/guard.py) | Descending ranges and short-circuit evaluation | 3, 2, 1 |
| [Line segment](examples/lattice.py) | Nested tuples and coordinate arithmetic | 25 |
| [Reverse digits](examples/digits.py) | A `while` loop and compound assignment | 1042 |

## Compile your own file

Save a program as `demo.py`, then run `python run.py demo.py`. Use
`python run.py demo.py -o demo.s` to save assembly instead. The output path
must be new so an existing file cannot be overwritten accidentally.

On **x86-64 Linux** with GCC or Clang and the system C library, you can also
build a native executable.

```sh
python run.py examples/weighted.py -o weighted.s
cc weighted.s -o weighted
./weighted
```

The expected output is `455`. The executable uses the System V AMD64 calling
convention. [Trace the seventh and eighth arguments](docs/design.md#function-calls)
to see where the caller puts them.

## Language boundaries

- Use signed 64-bit integers, booleans and fixed tuples. Tuple indices must be integer constants. Negative indices work.
- Use `+`, `-`, `*`, `//`, `%`, ordinary comparisons, `and`, `or` and `not`. Conditions must be Boolean. Write one comparison at a time.
- Use `if`/`else`, `while`, `for` over `range`, `break` and `continue`. A range can have a negative step.
- Define functions at module level. Annotate all parameters and return values. Calls take positional arguments. Functions can call each other recursively.
- Assign a value before reading a variable on every path. A variable keeps the same type throughout its function. Functions cannot read module-level variables.
- Print one number or Boolean at a time. Booleans appear as `0` and `1`.

Arithmetic wraps at 64 bits. The interpreter stops after two million instructions.
Tuples occupy heap space until execution ends. Use small inputs for recursion and
allocation-heavy loops. Imports, strings, lists, classes, closures, floating-point
arithmetic and arbitrary Python libraries are outside the language.

## Check the build

```sh
python run.py --test
```

The [test suite](tests/test_rill.py) compares all eight examples with CPython.
It also checks negative division, loop behavior, stack alignment, error
locations and file export. On x86-64 Linux, `python tests/native.py` compiles
the examples with `cc` and compares the executables with CPython.
[GitHub Actions](.github/workflows/check.yml) runs the portable tests on
Windows and Linux and the native checks on Linux.

## Read the implementation

The [design notes](docs/design.md) cover the intermediate instructions,
stack frames, signed division and the interpreter. Start in
[the front end](rill/frontend.py), follow a single operation into
[the backend](rill/amd64.py), then see how [the interpreter](rill/machine.py)
executes it.

### Background

Rill revisits the Python compiler exercise explored in
[Kevin Zuniga Cuellar’s project](https://github.com/kevinzunigacuellar/python-compiler).
Rill has its own front end, intermediate representation, assembly generator,
instruction interpreter and test suite. It uses no course runtime or support package.
