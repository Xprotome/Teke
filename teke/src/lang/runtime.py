# -*- coding: utf-8 -*-
"""Semantics and interpreter."""
from __future__ import annotations


# --- semantics ---
"""Conservative static checks for Teke executable + surface subset."""
from ms.core import OPERATIONS, get_source_name, resolve_name
from . import tokens as ast

class TekeSemanticError(Exception):
    pass

def validate(program):
    warnings = []

    def walk_expr(e):
        if isinstance(e, ast.BuiltinCall):
            if e.name == 'range' and len(e.args) not in (1, 2, 3):
                raise TekeSemanticError('line %d: range expects 1 to 3 arguments' % e.line)
            for x in e.args:
                walk_expr(x)
        elif isinstance(e, ast.CallExpr):
            walk_expr(e.callee)
            for x in e.args:
                walk_expr(x)
        elif isinstance(e, ast.AttrExpr):
            walk_expr(e.object)
        elif isinstance(e, ast.IndexExpr):
            walk_expr(e.object)
            for x in e.indices:
                walk_expr(x)
        elif isinstance(e, ast.RangeExpr):
            walk_expr(e.lower)
            walk_expr(e.upper)
        elif isinstance(e, ast.UnaryExpr):
            walk_expr(e.value)
        elif isinstance(e, ast.BinaryExpr):
            walk_expr(e.left)
            walk_expr(e.right)
        elif isinstance(e, ast.ListExpr):
            for x in e.items:
                walk_expr(x)
        elif isinstance(e, ast.MapExpr):
            for _, x in e.items:
                walk_expr(x)

    def walk(body):
        for n in body:
            if isinstance(n, ast.Operation):
                if n.name.lower() in ('print', 'assert'):
                    for x in n.args:
                        walk_expr(x)
                    continue
                src = get_source_name(n.name) or n.name
                if src.lower() not in OPERATIONS and n.name.lower() not in OPERATIONS:
                    warnings.append('line %d: unknown operation %s; syntax retained' % (n.line, n.name))
                for x in n.args:
                    walk_expr(x)
            elif isinstance(n, ast.Assign):
                walk_expr(n.value)
            elif isinstance(n, ast.IfBlock):
                for cond, b in n.branches:
                    walk_expr(cond)
                    walk(b)
                walk(n.otherwise)
            elif isinstance(n, ast.TryStmt):
                for cond, b in n.branches:
                    if cond is not None:
                        walk_expr(cond)
                    walk(b)
            elif isinstance(n, ast.ForEach):
                walk_expr(n.iterable)
                walk(n.body)
            elif isinstance(n, ast.Repeat):
                walk_expr(n.count)
                walk(n.body)
            elif isinstance(n, (ast.CallScript)):
                for x in n.args:
                    walk_expr(x)
            elif isinstance(n, ast.ScriptDef):
                walk(n.body)
            elif isinstance(n, (ast.LoopControl)):
                pass

    walk(program.body)
    return warnings

# --- interpreter ---
"""Reference interpreter for the executable Teke subset.

Not the game engine. Unknown surface nodes raise detailed errors rather than
failing silently — silence is how bugs hibernate through winter.
"""
from . import tokens as ast

class TekeRuntimeError(Exception):
    pass

class _Break(Exception):
    pass

class _Continue(Exception):
    pass

_HINTS = {
    'TryStmt': "this is a try/eltry failure-block. The reference interpreter can walk it, but condition failure follows Python truthiness — not Mount & Blade's op-fail model.",
    'CallExpr': "function/method calls need lowering to native ops before the game sees them. Here only a few math-like names are emulated.",
    'AttrExpr': "attribute reads (obj.field) are surface sugar; the reference interpreter does not invent game objects.",
    'IndexExpr': "multi-index access is surface sugar for array ops; not executed here.",
    'RangeExpr': "ranges belong in `for x in lo ..< hi` — bind them there, don't evaluate them as values.",
    'OutputCallStmt': "heavy `->` calls are not implemented in the reference interpreter.",
    'ConditionStmt': "`? condition` marks a sequence condition (failure semantics); the reference interpreter evaluates comparisons as Boolean.",
    'Operation': "native-style operations go through the catalog; unknown names are declined politely.",
}

def _where(node):
    line = getattr(node, 'line', 0) or 0
    return 'line %d' % line if line else 'somewhere in your script'

def _refuse(node, detail=None):
    name = type(node).__name__
    hint = _HINTS.get(name, "Teke does not pretend to understand this node yet.")
    msg = "%s: cannot execute %s." % (_where(node), name)
    if detail:
        msg += ' ' + detail
    msg += ' ' + hint
    raise TekeRuntimeError(msg)


class Interpreter(object):
    def __init__(self, output=None):
        self.globals = {}
        self.scopes = [{}]
        self.registers = {}
        self.output = output if output is not None else []
        self.scripts = {}
        self.loop_limit = 100000

    def run(self, program):
        self._collect(program.body)
        self._block(program.body)
        return self.output

    def _collect(self, body):
        for n in body:
            if isinstance(n, ast.ScriptDef):
                if n.name in self.scripts:
                    raise TekeRuntimeError('line %d: duplicate script %s — one name, one body, no clones.' % (n.line, n.name))
                self.scripts[n.name] = n

    def _block(self, body):
        for n in body:
            if isinstance(n, ast.ScriptDef):
                continue
            if isinstance(n, ast.PythonBlock):
                raise TekeRuntimeError(
                    'line %d: embedded Python is build-time MS source and cannot run in the Teke reference interpreter'
                    % n.line
                )
            if isinstance(n, ast.ConditionStmt):
                self._eval_condition(n.condition)
            elif isinstance(n, ast.Operation):
                self._operation(n)
            elif isinstance(n, ast.CallExpr):
                raise TekeRuntimeError(
                    'line %d: method calls are lowered to native ops; the reference interpreter does not simulate the campaign'
                    % n.line
                )
            elif isinstance(n, ast.Assign):
                v = self._eval(n.value)
                op = getattr(n, 'op', '=') or '='
                if op != '=':
                    cur = self._get_target(n.target, n.line)
                    if op == '+=': v = cur + v
                    elif op == '-=': v = cur - v
                    elif op == '*=': v = cur * v
                    elif op == '/=': v = cur // v if isinstance(cur, int) and isinstance(v, int) else cur / v
                    elif op == '%=': v = cur % v
                    elif op == '<<=': v = cur << v
                    elif op == '>>=': v = cur >> v
                    elif op == '&=': v = cur & v
                    elif op == '|=': v = cur | v
                    elif op == '^=': v = cur ^ v
                    else:
                        v = self._binary(op[:1], cur, v, n.line)
                self._set_target(n.target, v, n.line)
            elif isinstance(n, ast.IfBlock):
                selected = None
                for cond, b in n.branches:
                    if self._eval(cond):
                        selected = b
                        break
                self._block(selected if selected is not None else n.otherwise)
            elif isinstance(n, ast.TryStmt):
                # Best-effort: Python truthiness, NOT native op-fail semantics.
                for cond, b in n.branches:
                    if cond is None or self._eval(cond):
                        self._block(b)
                        break
            elif isinstance(n, ast.ForEach):
                values = self._eval_iterable(n.iterable, n.line)
                if getattr(n, 'reverse', False):
                    try:
                        values = list(values)[::-1]
                    except TypeError:
                        raise TekeRuntimeError('line %d: reverse for-loop needs a finite sequence' % n.line)
                try:
                    iterator = iter(values)
                except TypeError:
                    raise TekeRuntimeError('line %d: for expression is not iterable' % n.line)
                count = 0
                for value in iterator:
                    count += 1
                    if count > self.loop_limit:
                        raise TekeRuntimeError('line %d: loop limit exceeded — infinite loops are a lifestyle, not a feature' % n.line)
                    self._set_target(n.variable, value, n.line)
                    try:
                        self._block(n.body)
                    except _Continue:
                        continue
                    except _Break:
                        break
            elif isinstance(n, ast.Repeat):
                count = int(self._eval(n.count))
                if count < 0 or count > self.loop_limit:
                    raise TekeRuntimeError('line %d: invalid repeat count' % n.line)
                for _ in range(count):
                    try:
                        self._block(n.body)
                    except _Continue:
                        continue
                    except _Break:
                        break
            elif isinstance(n, ast.CallScript):
                self._call(n)
            elif isinstance(n, ast.LoopControl):
                raise _Break() if n.kind == 'break' else _Continue()
            else:
                _refuse(n)

    def _eval_iterable(self, e, line):
        if isinstance(e, ast.RangeExpr):
            lo = int(self._eval(e.lower))
            hi = int(self._eval(e.upper))
            step = 1
            if e.exclusive:
                return range(lo, hi, step)
            return range(lo, hi + 1, step)
        if isinstance(e, ast.BuiltinCall) and e.name == 'range':
            return self._eval(e)
        return self._eval(e)

    def _eval(self, e):
        if isinstance(e, ast.Atom):
            if e.kind in ('number', 'string'):
                return e.value
            if e.value == 'true':
                return True
            if e.value == 'false':
                return False
            if self._is_register(e.value):
                return self._get(e.value, e.line)
            # Bare symbols act as local / global names in the reference interpreter.
            if e.kind == 'symbol' and isinstance(e.value, str):
                return self._get(e.value, e.line)
            return e.value
        if isinstance(e, ast.LocalVariable):
            return self._get(e.name, e.line)
        if isinstance(e, ast.GlobalVariable):
            return self._get(e.name, e.line)
        if isinstance(e, ast.QuickString):
            return e.value
        if isinstance(e, ast.ListExpr):
            return [self._eval(x) for x in e.items]
        if isinstance(e, ast.MapExpr):
            return dict((key, self._eval(value)) for key, value in e.items)
        if isinstance(e, ast.BuiltinCall):
            args = [int(self._eval(x)) for x in e.args]
            if e.name == 'range':
                return range(*args)
            raise TekeRuntimeError('line %d: unsupported built-in %s' % (e.line, e.name))
        if isinstance(e, ast.UnaryExpr):
            v = self._eval(e.value)
            if e.op == '-':
                return -v
            if e.op == '+':
                return +v
            if e.op == 'not':
                return not bool(v)
            if e.op == '~':
                return ~int(v)
            raise TekeRuntimeError('line %d: unsupported unary operator %s' % (e.line, e.op))
        if isinstance(e, ast.BinaryExpr):
            if e.op in ('and', 'or'):
                left = self._eval(e.left)
                if e.op == 'and':
                    return left and self._eval(e.right)
                return left or self._eval(e.right)
            return self._binary(e.op, self._eval(e.left), self._eval(e.right), e.line)
        if isinstance(e, ast.CallExpr):
            # minimal pure helpers
            if isinstance(e.callee, ast.Atom) and e.callee.kind == 'symbol':
                fn = str(e.callee.value)
                args = [self._eval(a) for a in e.args]
                if fn == 'abs' and len(args) == 1:
                    return abs(args[0])
                if fn in ('sin', 'cos', 'tan', 'sqrt') and len(args) == 1:
                    import math
                    return getattr(math, fn)(float(args[0]))
            _refuse(e, detail='callee=%r' % (getattr(e.callee, 'value', type(e.callee).__name__),))
        if isinstance(e, (ast.AttrExpr, ast.IndexExpr, ast.RangeExpr)):
            _refuse(e)
        raise TekeRuntimeError('line %d: invalid expression (%s)' % (getattr(e, 'line', 0), type(e).__name__))

    def _binary(self, op, a, b, line):
        try:
            if op == '+': return a + b
            if op == '-': return a - b
            if op == '*': return a * b
            if op == '/': return a // b if isinstance(a, int) and isinstance(b, int) else a / b
            if op == '%': return a % b
            if op == '==': return a == b
            if op == '!=': return a != b
            if op == '>': return a > b
            if op == '>=': return a >= b
            if op == '<': return a < b
            if op == '<=': return a <= b
            if op == '<<': return int(a) << int(b)
            if op == '>>': return int(a) >> int(b)
            if op == '>>>': return (int(a) & 0xFFFFFFFF) >> int(b)
            if op == '&': return int(a) & int(b)
            if op == '|': return int(a) | int(b)
            if op == '^': return int(a) ^ int(b)
        except Exception as ex:
            raise TekeRuntimeError('line %d: bad operands for %s (%s)' % (line, op, ex))
        raise TekeRuntimeError('line %d: unsupported operator %s' % (line, op))

    def _is_register(self, name):
        return isinstance(name, str) and len(name) >= 4 and name.startswith('reg') and name[3:].isdigit()

    def _get(self, name, line):
        if self._is_register(name):
            return self.registers.get(name, 0)
        if isinstance(name, str) and name.startswith('$'):
            return self.globals.get(name, 0)
        # local
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return 0

    def _set(self, name, value, line):
        if self._is_register(name):
            self.registers[name] = value
            return
        if isinstance(name, str) and name.startswith('$'):
            self.globals[name] = value
            return
        self.scopes[-1][name] = value

    def _get_target(self, target, line):
        if isinstance(target, ast.LocalVariable):
            return self._get(target.name, line)
        if isinstance(target, ast.GlobalVariable):
            key = target.name if str(target.name).startswith('$') else '$' + target.name
            return self._get(key, line)
        if isinstance(target, ast.Atom) and self._is_register(target.value):
            return self._get(target.value, line)
        raise TekeRuntimeError('line %d: destination must be a variable or register' % line)

    def _set_target(self, target, value, line):
        if isinstance(target, ast.LocalVariable):
            self._set(target.name, value, line); return
        if isinstance(target, ast.GlobalVariable):
            key = target.name if str(target.name).startswith('$') else '$' + target.name
            self._set(key, value, line); return
        if isinstance(target, ast.Atom) and self._is_register(target.value):
            self._set(target.value, value, line); return
        raise TekeRuntimeError('line %d: destination must be a variable or register' % line)

    def _operation(self, n):
        if n.name.lower() == 'print':
            self.output.append(' '.join(str(self._eval(x)) for x in n.args))
            return
        if n.name.lower() == 'assert':
            if not self._eval(n.args[0]):
                raise TekeRuntimeError('line %d: assertion failed' % n.line)
            return
        _refuse(n, detail='op=%s' % n.name)

    def _call(self, n):
        script = self.scripts.get(n.name)
        if script is None:
            raise TekeRuntimeError(
                'line %d: unknown script %s — called before it existed, or never defined. '
                'Names are not wishes.' % (n.line, n.name)
            )
        args = [self._eval(a) for a in n.args]
        if len(args) != len(script.params):
            raise TekeRuntimeError(
                'line %d: script %s expects %d argument(s), got %d'
                % (n.line, n.name, len(script.params), len(args))
            )
        scope = dict(zip(script.params, args))
        self.scopes.append(scope)
        try:
            self._block(script.body)
        finally:
            self.scopes.pop()

    def _arity(self, *args):
        return len(args)

    def _eval_condition(self, e):
        if isinstance(e, ast.UnaryExpr) and e.op == 'not':
            return not self._eval_condition(e.value)
        if isinstance(e, ast.BinaryExpr):
            return bool(self._eval(e))
        if isinstance(e, ast.AttrExpr):
            raise TekeRuntimeError(
                'line %d: predicate attribute %s needs the game runtime'
                % (e.line, getattr(e, 'name', '?'))
            )
        return bool(self._eval(e))
