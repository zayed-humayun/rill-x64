"""Compile a typed Python subset to x86-64 or run the emitted assembly."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if sys.version_info < (3, 10):
    sys.exit("Rill requires Python 3.10 or newer.")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rill.amd64 import assembly
from rill.frontend import CompileError, lower
from rill.machine import MachineError, execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", help="default: examples/primes.py")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ir", action="store_true", help="display the intermediate instructions")
    mode.add_argument("--asm", action="store_true", help="print Intel-syntax assembly")
    mode.add_argument("-o", "--output", type=Path, help="write to a new .s file")
    mode.add_argument("--test", action="store_true", help="run the project's tests")
    args = parser.parse_args()
    if args.test:
        if args.source:
            parser.error("use --test alone")
        import unittest
        tests = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        return int(not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful())

    source = args.source or ROOT / "examples" / "primes.py"
    if args.output and args.output.suffix != ".s":
        parser.error("the output filename must end in .s")
    try:
        program = lower(source.read_text(encoding="utf-8-sig"))
        if args.ir:
            for fn in program:
                print("\n".join(fn.listing()))
            return 0
        text = assembly(program)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(text)
        elif args.asm:
            sys.stdout.write(text)
        else:
            for number in execute(text):
                print(number)
    except FileExistsError:
        parser.error(f"{args.output} already exists. Choose a different filename.")
    except (OSError, UnicodeError, CompileError, MachineError) as error:
        print(f"{source}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
