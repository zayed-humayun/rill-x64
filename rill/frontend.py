"""Lower a small Python dialect to a sequence of typed operations per function."""

import ast
from dataclasses import dataclass, field


class CompileError(ValueError):
    """A diagnostic relative to the input file."""


def reject(node, message):
    raise CompileError(f"line {node.lineno}, column {node.col_offset + 1}: {message}")


@dataclass(frozen=True)
class Signature:
    inputs: tuple
    output: object


@dataclass
class Routine:
    symbol: str
    name: str
    arity: int
    types: list = field(default_factory=list)
    code: list = field(default_factory=list)

    def slot(self, kind):
        number = len(self.types)
        self.types.append(kind)
        return number

    def emit(self, op, *operands):
        self.code.append((op, *operands))

    def listing(self):
        yield f"function {self.name} / {self.arity}    ({len(self.types)} slots)"
        for op, *args in self.code:
            if op == "label":
                yield f"{args[0]}:"
            else:
                values = (f"v{x}" if type(x) is int else x for x in args)
                yield f"    {op:<10} " + " ".join(values)


def annotation(node, owner):
    if isinstance(node, ast.Name) and node.id in ("int", "bool"):
        return node.id
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and node.value.id == "tuple"):
        node = node.slice
        if not isinstance(node, ast.Tuple):
            return (annotation(node, owner),)
    if isinstance(node, ast.Tuple) and node.elts:
        return tuple(annotation(part, owner) for part in node.elts)
    reject(node or owner, "expected an int, bool or fixed tuple annotation")


def signature(fn):
    a = fn.args
    if (a.defaults or a.kwonlyargs or a.vararg or a.kwarg or fn.decorator_list
            or a.posonlyargs or getattr(fn, "type_params", None)):
        reject(fn, "use an undecorated function with plain positional parameters")
    if len(set(p.arg for p in a.args)) != len(a.args):
        reject(fn, "duplicate parameter")
    return Signature(tuple(annotation(p.annotation, p) for p in a.args),
                     annotation(fn.returns, fn))


ARITHMETIC = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul",
              ast.FloorDiv: "floor", ast.Mod: "mod"}
RELATIONS = {ast.Lt: "lt", ast.LtE: "le", ast.Gt: "gt", ast.GtE: "ge",
             ast.Eq: "eq", ast.NotEq: "ne"}


class Builder:
    def __init__(self, functions, fn=None):
        self.functions = functions
        self.locals = {}
        self.defined = set()
        self.loops = []
        self.counter = 0
        self.output = None
        if fn is None:
            self.ir = Routine("main", "<module>", 0)
        else:
            symbol, sig = functions[fn.name]
            self.output = sig.output
            self.ir = Routine(symbol, fn.name, len(sig.inputs))
            for param, kind in zip(fn.args.args, sig.inputs):
                self.binding(param, param.arg, kind)

    def binding(self, node, name, kind):
        if name in self.functions or name in ("range", "print"):
            reject(node, f"cannot rebind function '{name}'")
        if name not in self.locals:
            self.locals[name] = self.ir.slot(kind)
        index = self.locals[name]
        if self.ir.types[index] != kind:
            reject(node, f"variable '{name}' cannot change type")
        self.defined.add(name)
        return index

    def mark(self, hint):
        self.counter += 1
        return f"{hint}_{self.counter}"

    def value(self, kind, op, *args):
        slot = self.ir.slot(kind)
        self.ir.emit(op, slot, *args)
        return slot

    def integer(self, value):
        return self.value("int", "literal", str(value))

    def require(self, expr, kind):
        index = self.expression(expr)
        if self.ir.types[index] != kind:
            reject(expr, f"expected {kind}, got {self.ir.types[index]}")
        return index

    def expression(self, node):
        emit = self.ir.emit
        if isinstance(node, ast.Constant):
            if type(node.value) is bool:
                return self.value("bool", "literal", str(int(node.value)))
            if type(node.value) is int and 0 <= node.value < 2**63:
                return self.integer(node.value)
            reject(node, "only signed 64-bit integers and booleans are supported")
        if isinstance(node, ast.Name):
            if node.id in self.defined:
                return self.locals[node.id]
            if node.id in self.functions:
                symbol, kind = self.functions[node.id]
                return self.value(kind, "address", symbol)
            reject(node, f"'{node.id}' may be undefined here")
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.USub):
                if (isinstance(node.operand, ast.Constant)
                        and type(node.operand.value) is int and node.operand.value == 2**63):
                    return self.integer(-(2**63))
                return self.value("int", "neg", self.require(node.operand, "int"))
            if isinstance(node.op, ast.Not):
                return self.value("bool", "not", self.require(node.operand, "bool"))
        if isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC:
            return self.value("int", ARITHMETIC[type(node.op)],
                              self.require(node.left, "int"), self.require(node.right, "int"))
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1 or type(node.ops[0]) not in RELATIONS:
                reject(node, "use one comparison at a time")
            op = RELATIONS[type(node.ops[0])]
            lhs = self.expression(node.left)
            kind = self.ir.types[lhs]
            if kind != "int" and not (kind == "bool" and op in ("eq", "ne")):
                reject(node, "compare integers or test booleans for equality")
            return self.value("bool", op, lhs, self.require(node.comparators[0], kind))
        if isinstance(node, ast.BoolOp):
            end = self.mark("short")
            result = self.ir.slot("bool")
            jump = "zero" if isinstance(node.op, ast.And) else "nonzero"
            for i, term in enumerate(node.values):
                emit("copy", result, self.require(term, "bool"))
                if i < len(node.values) - 1:
                    emit(jump, result, end)
            emit("label", end)
            return result
        if isinstance(node, ast.Tuple) and node.elts:
            parts = [self.expression(e) for e in node.elts]
            return self.value(tuple(self.ir.types[v] for v in parts), "tuple", *parts)
        if isinstance(node, ast.Subscript):
            base = self.expression(node.value)
            layout = self.ir.types[base]
            if not isinstance(layout, tuple):
                reject(node, "only a tuple can be indexed")
            try:
                offset = ast.literal_eval(node.slice)
            except (ValueError, TypeError):
                offset = None
            if type(offset) is not int or not -len(layout) <= offset < len(layout):
                reject(node, "expected a constant tuple index in bounds")
            offset %= len(layout)
            return self.value(layout[offset], "item", base, str(offset))
        if isinstance(node, ast.Call):
            target = self.expression(node.func)
            kind = self.ir.types[target]
            if not isinstance(kind, Signature):
                reject(node, "expected a function")
            if node.keywords or len(node.args) != len(kind.inputs):
                reject(node, f"expected {len(kind.inputs)} positional arguments")
            args = [self.require(a, k) for a, k in zip(node.args, kind.inputs)]
            return self.value(kind.output, "call", target, *args)
        reject(node, f"unsupported expression: {type(node).__name__}")

    def block(self, statements):
        """Return True when execution can continue past this block."""
        live = True
        for node in statements:
            if not live:
                reject(node, "unreachable statement")
            live = self.statement(node)
        return live

    def statement(self, node):
        emit = self.ir.emit
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if not isinstance(target, ast.Name):
                reject(node, "assign to a single variable")
            val = self.expression(node.value)
            emit("copy", self.binding(target, target.id, self.ir.types[val]), val)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            if type(node.op) not in ARITHMETIC:
                reject(node, "unsupported update operator")
            left = self.require(node.target, "int")
            right = self.require(node.value, "int")
            emit(ARITHMETIC[type(node.op)], left, left, right)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if isinstance(call.func, ast.Name) and call.func.id == "print":
                if len(call.args) != 1 or call.keywords:
                    reject(call, "print expects one argument")
                val = self.expression(call.args[0])
                if self.ir.types[val] not in ("int", "bool"):
                    reject(call, "print expects an integer or boolean")
                emit("print", val)
            else:
                self.expression(call)
        elif isinstance(node, ast.Return):
            if self.output is None or node.value is None:
                reject(node, "return needs a value inside a function")
            emit("return", self.require(node.value, self.output))
            return False
        elif isinstance(node, ast.If):
            no, end = self.mark("else"), self.mark("join")
            emit("zero", self.require(node.test, "bool"), no)
            before = self.defined.copy()
            yes_live = self.block(node.body)
            yes_names = self.defined
            if yes_live:
                emit("jump", end)
            emit("label", no)
            self.defined = before
            no_live = self.block(node.orelse)
            if yes_live:
                self.defined = self.defined & yes_names if no_live else yes_names
            emit("label", end)
            return yes_live or no_live
        elif isinstance(node, (ast.While, ast.For)):
            self.loop(node)
        elif isinstance(node, (ast.Break, ast.Continue)):
            if not self.loops:
                reject(node, "loop control outside a loop")
            advance, end = self.loops[-1]
            emit("jump", end if isinstance(node, ast.Break) else advance)
            return False
        elif not isinstance(node, ast.Pass):
            reject(node, f"unsupported statement: {type(node).__name__}")
        return True

    def loop(self, node):
        if node.orelse:
            reject(node, "loop else clauses are unsupported")
        emit = self.ir.emit
        before = self.defined.copy()
        test, advance, done = self.mark("test"), self.mark("next"), self.mark("end")
        if isinstance(node, ast.For):
            call = node.iter
            if not (isinstance(node.target, ast.Name) and isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name) and call.func.id == "range"
                    and 1 <= len(call.args) <= 3 and not call.keywords):
                reject(node, "use for name in range(stop) or range(start, stop[, step])")
            # The iterator owns its counter and captures its bounds exactly once.
            args = [self.value("int", "copy", self.require(arg, "int")) for arg in call.args]
            index = args[0] if len(args) > 1 else self.integer(0)
            limit = args[1] if len(args) > 1 else args[0]
            step = args[2] if len(args) == 3 else self.integer(1)
            zero = self.integer(0)
            emit("check", step)
            positive = self.value("bool", "gt", step, zero)
            desc, body = self.mark("descending"), self.mark("body")
            emit("label", test)
            emit("zero", positive, desc)
            emit("zero", self.value("bool", "lt", index, limit), done)
            emit("jump", body)
            emit("label", desc)
            emit("zero", self.value("bool", "gt", index, limit), done)
            emit("label", body)
            emit("copy", self.binding(node.target, node.target.id, "int"), index)
        else:
            emit("label", test)
            emit("zero", self.require(node.test, "bool"), done)
        self.loops.append((advance, done))
        self.block(node.body)
        self.loops.pop()
        emit("label", advance)
        if isinstance(node, ast.For):
            emit("add", index, index, step)
        emit("jump", test)
        emit("label", done)
        self.defined = before


def lower(text):
    try:
        nodes = ast.parse(text).body
    except SyntaxError as ex:
        raise CompileError(f"line {ex.lineno}, column {ex.offset}: {ex.msg}") from None
    functions = {}
    definitions, top = [], []
    for node in nodes:
        if isinstance(node, ast.FunctionDef):
            if node.name in functions or node.name in ("print", "range"):
                reject(node, f"duplicate or reserved function '{node.name}'")
            functions[node.name] = (f"rill_{len(functions)}", signature(node))
            definitions.append(node)
        else:
            top.append(node)
    result = []
    for fn in definitions:
        builder = Builder(functions, fn)
        if builder.block(fn.body):
            reject(fn, f"'{fn.name}' can finish without returning a value")
        result.append(builder.ir)
    main = Builder(functions)
    main.block(top)
    main.ir.emit("return", main.integer(0))
    return [*result, main.ir]
