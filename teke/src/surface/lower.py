# -*- coding: utf-8 -*-
"""Lower surface AST to native-style op lists (MS tuples).

Output form: list of [source_name, *args] suitable for further emit_txt.
Temps use reg26..reg31 by default (high end) to reduce clash with conventions
that use reg0 as return.
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

try:
    from lang import tokens as ast
except ImportError:
    from lang import tokens as ast
try:
    from surface import registry as surf_reg
except ImportError:
    from surface import registry as surf_reg

try:
    from ms.core import get_source_name, get_operation
except Exception:
    def get_source_name(n):  # type: ignore
        return n
    def get_operation(n):  # type: ignore
        return None

# Surface binary operator -> store_* opcode (dest, left, right)
BINOP_STORE = {
    '+': 'store_add',
    '-': 'store_sub',
    '*': 'store_mul',
    '/': 'store_div',
    '%': 'store_mod',
    '&': 'store_and',
    '|': 'store_or',
    '^': 'store_xor',
    '<<': 'store_shl',
    '>>': 'store_shr',
    '>>>': 'store_lshr',
}

# In-place val_* 
BINOP_VAL = {
    '+=': 'val_add',
    '-=': 'val_sub',
    '*=': 'val_mul',
    '/=': 'val_div',
    '%=': 'val_mod',
    '<<=': 'val_lshift',
    '>>=': 'val_rshift',
    '>>>=': 'val_lshr',
    '&=': 'val_and',
    '|=': 'val_or',
    '^=': 'val_xor',
}

# object.slot[index] family → (get, set, eq, ge, gt)
SLOT_OPS = {
    'agent': ('agent_get_slot', 'agent_set_slot', 'agent_slot_eq', 'agent_slot_ge', 'agent_slot_gt'),
    'troop': ('troop_get_slot', 'troop_set_slot', 'troop_slot_eq', 'troop_slot_ge', 'troop_slot_gt'),
    'party': ('party_get_slot', 'party_set_slot', 'party_slot_eq', 'party_slot_ge', 'party_slot_gt'),
    'faction': ('faction_get_slot', 'faction_set_slot', 'faction_slot_eq', 'faction_slot_ge', 'faction_slot_gt'),
    'item': ('item_get_slot', 'item_set_slot', 'item_slot_eq', 'item_slot_ge', 'item_slot_gt'),
    'quest': ('quest_get_slot', 'quest_set_slot', 'quest_slot_eq', 'quest_slot_ge', 'quest_slot_gt'),
    'scene': ('scene_get_slot', 'scene_set_slot', 'scene_slot_eq', 'scene_slot_ge', 'scene_slot_gt'),
    'scene_prop': ('scene_prop_get_slot', 'scene_prop_set_slot', 'scene_prop_slot_eq', 'scene_prop_slot_ge', 'scene_prop_slot_gt'),
    'team': ('team_get_slot', 'team_set_slot', 'team_slot_eq', 'team_slot_ge', 'team_slot_gt'),
    'player': ('player_get_slot', 'player_set_slot', 'player_slot_eq', 'player_slot_ge', 'player_slot_gt'),
    'party_template': ('party_template_get_slot', 'party_template_set_slot', 'party_template_slot_eq', 'party_template_slot_ge', 'party_template_slot_gt'),
}

# zero-arg object methods → native op taking receiver
OBJ_METHOD0 = {
    ('quest', 'fail'): 'fail_quest',
    ('quest', 'complete'): 'complete_quest',
    ('quest', 'conclude'): 'conclude_quest',
    ('quest', 'start'): 'start_quest',
    ('quest', 'succeed'): 'succeed_quest',
}

# Comparison -> (op, inverted_op for not)
CMP_OP = {
    '==': 'eq',
    '!=': 'neq',
    '>': 'gt',
    '>=': 'ge',
    '<': 'lt',
    '<=': 'le',
}

# Float compares (native feq/fgt/... take destination_fp, a, b)
FCMP_OP = {
    '==': 'feq',
    '>': 'fgt',
    '>=': 'fge',
    '<': 'flt',
    '<=': 'fle',
}

# Float arithmetic store-style
FBINOP_STORE = {
    '+': 'fadd',
    '-': 'fsub',
    '*': 'fmul',
    '/': 'fdiv',
    '%': 'fmod',
}

# Unary function name -> store_* 
UNARY_STORE = {
    'abs': 'store_abs',
    'sqrt': 'store_sqrt',
    'sin': 'store_sin',
    'cos': 'store_cos',
    'tan': 'store_tan',
    'asin': 'store_asin',
    'acos': 'store_acos',
    'atan': 'store_atan',
}

QUERY0 = {
    'current_day': 'store_current_day',
    'current_hours': 'store_current_hours',
    'time_of_day': 'store_time_of_day',
    'attacker_count': 'store_attacker_count',
    'defender_count': 'store_defender_count',
    'enemy_count': 'store_enemy_count',
    'friend_count': 'store_friend_count',
}



def _looks_float(node: Any) -> bool:
    """Heuristic: decimal number, or name suggesting fp register/value."""
    if isinstance(node, ast.Atom):
        v = node.value
        if isinstance(v, float):
            return True
        if isinstance(v, str) and ('.' in v or v.endswith('f') or v.startswith('fp_') or 'fixed' in v.lower()):
            return True
        if isinstance(v, str) and v[:1].lower() == 'f' and v[1:].replace('_','').isdigit():
            return True
    if isinstance(node, ast.LocalVariable):
        n = node.name
        if n.startswith('fp_') or n.endswith('_fp') or n.startswith('f_'):
            return True
    return False


def _either_float(a: Any, b: Any) -> bool:
    return _looks_float(a) or _looks_float(b)

class LoweringError(Exception):
    pass



def _atom_name(n: Any) -> str:
    if isinstance(n, ast.Atom):
        return str(n.value)
    if isinstance(n, ast.LocalVariable):
        return n.name
    return 'obj'


def _slot_recv_family(node: Any) -> str:
    """Map receiver expression to a slot family name for opcode selection."""
    name = _atom_name(node)
    if name in SLOT_OPS:
        return name
    for key in SLOT_OPS:
        if name == key or name.startswith(key + '_') or name.endswith('_' + key):
            return key
    raise LoweringError(
        f'slot access on {name!r}: receiver name must indicate type '
        f'(agent/troop/party/… or name prefix/suffix); typed slots without names are not lowered yet'
    )


def _match_slot_index(node: Any):
    """Return (family, recv_node, index_node) if node is recv.slot[index]."""
    if not isinstance(node, ast.IndexExpr):
        return None
    base = node.object
    if not isinstance(base, ast.AttrExpr) or base.name != 'slot':
        return None
    if len(node.indices) != 1:
        raise LoweringError(f'line {node.line}: slot index expects exactly one index')
    family = _slot_recv_family(base.object)
    return family, base.object, node.indices[0]



def _resolve_object_method(recv_type: str, method: str, arity: int) -> str:
    """Map object.method to a native source_name using catalog / conventions."""
    from ms.core import OPERATIONS, get_source_name
    # Common renames
    candidates = [
        f"{recv_type}_{method}",
        f"{method}_{recv_type}",
        f"add_{method}" if method.startswith('note') else None,
        f"{recv_type}_add_{method}" if not method.startswith('add_') else f"{recv_type}_{method}",
    ]
    # note helpers
    if method.startswith('add_note'):
        candidates.extend([
            f"add_{recv_type}_note_from_dialog" if 'dialog' in method else None,
            f"add_{recv_type}_note_tableau_mesh" if 'tableau' in method or 'tabu' in method else None,
            f"add_{recv_type}_note_from_sreg" if 'sreg' in method else None,
        ])
    # agent_add_relation_with_agent style
    if recv_type == 'agent' and method == 'add_relation':
        candidates.insert(0, 'agent_add_relation_with_agent')
    if recv_type == 'agent' and method == 'add_offer_with_timeout':
        candidates.insert(0, 'agent_add_offer_with_timeout')
    if recv_type == 'faction' and 'note_from_dialog' in method:
        candidates.insert(0, 'add_faction_note_from_dialog')
    if recv_type == 'troop' and method == 'add_note_from_dialog':
        candidates.insert(0, 'add_troop_note_from_dialog')
    if recv_type == 'quest' and method == 'add_note_from_dialog':
        candidates.insert(0, 'add_quest_note_from_dialog')
    if recv_type == 'party' and method == 'add_note_from_dialog':
        candidates.insert(0, 'add_party_note_from_dialog')
    if recv_type == 'info_page' and method == 'add_note_from_dialog':
        candidates.insert(0, 'add_info_page_note_from_dialog')
    if recv_type == 'info_page' and 'tabu' in method:
        candidates.insert(0, 'add_info_page_note_tableau_mesh')

    for c in candidates:
        if not c:
            continue
        if c in OPERATIONS:
            return c
        # try teke_name reverse via get_source_name
        src = get_source_name(c)
        if src:
            return src
    return f"{recv_type}_{method}"


def _resolve_attr_get(recv_type: str, attr: str) -> str:
    """Map result = recv.attr → get/store native op."""
    reg = surf_reg.resolve_attr_get(recv_type, attr)
    if reg and reg.get("source_name"):
        return reg["source_name"]
    regp = surf_reg.resolve_predicate(recv_type, attr)
    if regp and regp.get("source_name"):
        return regp["source_name"]
    regm = surf_reg.resolve_method(recv_type, attr)
    if regm and regm.get("source_name"):
        return regm["source_name"]
    try:
        from ms.core import OPERATIONS
    except Exception:
        OPERATIONS = {}
    candidates = [
        f"{recv_type}_get_{attr}",
        f"get_{recv_type}_{attr}",
        f"{recv_type}_{attr}",
        f"agent_ai_get_{attr[3:]}" if recv_type == "agent" and attr.startswith("ai_") else None,
    ]
    if recv_type == "agent" and attr.startswith("ai_"):
        candidates.insert(0, f"agent_ai_get_{attr[3:]}")
    for c in candidates:
        if c and c in OPERATIONS:
            return c
    # predicates often are agent_is_alive not agent_get_is_alive
    if attr.startswith("is_") or attr.startswith("has_") or attr.startswith("can_"):
        return f"{recv_type}_{attr}"
    return f"{recv_type}_get_{attr}"


class Lowerer:
    def __init__(self, temp_base: int = 26, temp_count: int = 6):
        self.temp_base = temp_base
        self.temp_count = temp_count
        self._temp_i = 0
        self.ops: List[List[Any]] = []

    def _alloc_temp(self) -> str:
        slot = self.temp_base + (self._temp_i % self.temp_count)
        self._temp_i += 1
        return f"reg{slot}"

    def _reset_temps(self) -> None:
        self._temp_i = 0

    def _emit(self, name: str, *args: Any) -> None:
        src = get_source_name(name) or name
        self.ops.append([src, *args])

    def _operand(self, node: Any) -> Any:
        """Return a simple operand (no nested store). Complex expr -> temp."""
        if isinstance(node, ast.Atom):
            return node.value
        if isinstance(node, ast.LocalVariable):
            return node.name  # bare local; MS uses :name at emit_txt layer
        if isinstance(node, ast.GlobalVariable):
            return f"${node.name}" if not str(node.name).startswith('$') else node.name
        if isinstance(node, ast.QuickString):
            return node.value
        # complex — lower into temp
        tmp = self._alloc_temp()
        self.lower_expr_into(node, tmp)
        return tmp

    def lower_expr_into(self, node: Any, dest: Any) -> None:
        if isinstance(node, ast.Atom):
            self._emit('assign', dest, node.value)
            return
        if isinstance(node, ast.LocalVariable):
            self._emit('assign', dest, node.name)
            return
        if isinstance(node, ast.GlobalVariable):
            g = node.name if str(node.name).startswith('$') else f"${node.name}"
            self._emit('assign', dest, g)
            return
        if isinstance(node, ast.BinaryExpr):
            op = node.op
            if op in BINOP_STORE:
                left = self._operand(node.left)
                right = self._operand(node.right)
                if op in FBINOP_STORE and _either_float(node.left, node.right):
                    self._emit(FBINOP_STORE[op], dest, left, right)
                else:
                    self._emit(BINOP_STORE[op], dest, left, right)
                return
            if op in CMP_OP:
                # Float: dest = a == b → feq dest a b (and siblings)
                if op in FCMP_OP and _either_float(node.left, node.right):
                    self._emit(FCMP_OP[op], dest, self._operand(node.left), self._operand(node.right))
                    return
                # Integer bool materialization not native; use feq/eq into dest only for floats above
                raise LoweringError(
                    f'line {node.line}: integer comparison cannot be assigned; use `? a {op} b` '
                    f'or float operands for feq/fgt family'
                )
            raise LoweringError(f'line {node.line}: unsupported binary op {op!r}')
        if isinstance(node, ast.UnaryExpr):
            if node.op == '~':
                self._emit('store_not', dest, self._operand(getattr(node, "value", None)))
                return
            if node.op == '-':
                self._emit('store_sub', dest, 0, self._operand(node.value))
                return
            if node.op == 'not':
                raise LoweringError(f'line {node.line}: boolean not is condition-only')
            raise LoweringError(f'line {node.line}: unsupported unary {node.op!r}')
        if isinstance(node, ast.CallExpr):
            cal = node.callee
            if isinstance(cal, ast.Atom) and cal.kind == 'symbol':
                fn = str(cal.value)
                if fn in UNARY_STORE and len(node.args) == 1:
                    self._emit(UNARY_STORE[fn], dest, self._operand(node.args[0]))
                    return
                if fn in QUERY0 and len(node.args) == 0:
                    self._emit(QUERY0[fn], dest)
                    return
                if fn == 'atan2' and len(node.args) == 2:
                    self._emit('store_atan2', dest, self._operand(node.args[0]), self._operand(node.args[1]))
                    return
                if fn == 'clamp' and len(node.args) == 3:
                    x = self._operand(node.args[0])
                    lo = self._operand(node.args[1])
                    hi = self._operand(node.args[2])
                    if x != dest:
                        self._emit('assign', dest, x)
                    self._emit('val_clamp', dest, lo, hi)
                    return
                if fn in ('min', 'max') and len(node.args) == 2:
                    op = 'val_min' if fn == 'min' else 'val_max'
                    self._emit('assign', dest, self._operand(node.args[0]))
                    self._emit(op, dest, self._operand(node.args[1]))
                    return
                # Generic getter / store-style call: result = source_name(args...)
                # Native convention: first arg is destination register.
                reg = surf_reg.by_source(fn)
                if reg is not None or fn.startswith(('store_', 'agent_', 'party_', 'troop_', 'scene_', 'team_', 'player_', 'faction_', 'item_', 'quest_', 'prop_', 'get_', 'array_')):
                    self._emit(fn, dest, *[self._operand(a) for a in node.args])
                    return
                # fall through
            if isinstance(cal, ast.AttrExpr):
                base = _atom_name(cal.object)
                op = _resolve_attr_get(base, cal.name)
                # get with extra args: dest, recv, *args
                self._emit(op, dest, self._operand(cal.object), *[_operand_simple(a, self) for a in node.args])
                return
            raise LoweringError(f'line {node.line}: unsupported call in expression')
        if isinstance(node, ast.BuiltinCall) and node.name == 'range':
            raise LoweringError('range only valid in for-iterable')
        if isinstance(node, ast.AttrExpr):
            base = _atom_name(node.object)
            # slot is index-only
            if node.name == 'slot':
                raise LoweringError(f'line {node.line}: use obj.slot[index], not obj.slot')
            op = _resolve_attr_get(base, node.name)
            self._emit(op, dest, self._operand(node.object))
            return
        if isinstance(node, ast.IndexExpr):
            matched = _match_slot_index(node)
            if matched:
                family, recv, idx = matched
                get_op = SLOT_OPS[family][0]
                self._emit(get_op, dest, self._operand(recv), self._operand(idx))
                return
            idxs = getattr(node, 'indices', None) or []
            if len(idxs) != 1:
                raise LoweringError(f'line {node.line}: only single index supported')
            self._emit('array_get_val', dest, self._operand(node.object), self._operand(idxs[0]))
            return
        # fallback assign if atom-like
        raise LoweringError(f'line {getattr(node, "line", 0)}: cannot lower expr {type(node).__name__}')

    def lower_condition(self, node: Any) -> None:
        # predicate attribute: agent.is_alive → agent_is_alive agent
        if isinstance(node, ast.AttrExpr) and node.name != 'slot':
            base = _atom_name(node.object)
            op = _resolve_attr_get(base, node.name)
            # strip mistaken get_ for is_/has_
            if node.name.startswith(('is_', 'has_', 'can_')) and '_get_' in op:
                op = f"{base}_{node.name}"
            reg = surf_reg.resolve_method(base, node.name) or surf_reg.by_source(op)
            if reg and reg.get('source_name'):
                op = reg['source_name']
            self._emit(op, self._operand(node.object))
            return
        """Emit a can_fail comparison / predicate op (no dest)."""
        if isinstance(node, ast.UnaryExpr) and node.op == 'not':
            # neg | <inner>
            inner = node.value
            before = len(self.ops)
            self.lower_condition(inner)
            if len(self.ops) > before:
                # mark first emitted with neg by rewriting name — emit_txt uses flags on opcode int;
                # here keep symbolic: prefix source with neg handled by list form ['neg', op, ...]
                op = self.ops[before]
                self.ops[before] = ['neg', *op]
            return
        if isinstance(node, ast.BinaryExpr):
            if node.op in CMP_OP:
                # agent.slot[i] == v  → agent_slot_eq / ge / gt (or generic cmp via temp)
                slot_l = _match_slot_index(node.left)
                if slot_l and node.op in ('==', '>=', '>'):
                    family, recv, idx = slot_l
                    get_op, set_op, eq_op, ge_op, gt_op = SLOT_OPS[family]
                    op_name = {'==': eq_op, '>=': ge_op, '>': gt_op}[node.op]
                    self._emit(op_name, self._operand(recv), self._operand(idx), self._operand(node.right))
                    return
                if slot_l:
                    # other compares: load slot then cmp
                    family, recv, idx = slot_l
                    tmp = self._alloc_temp()
                    self._emit(SLOT_OPS[family][0], tmp, self._operand(recv), self._operand(idx))
                    self._emit(CMP_OP[node.op], tmp, self._operand(node.right))
                    return
                # Float compares: feq/fgt/... into temp, then eq temp 1 (native takes dest)
                if node.op in FCMP_OP and _either_float(node.left, node.right):
                    tmp = self._alloc_temp()
                    self._emit(FCMP_OP[node.op], tmp, self._operand(node.left), self._operand(node.right))
                    self._emit('eq', tmp, 1)
                    return
                left = self._operand(node.left)
                right = self._operand(node.right)
                self._emit(CMP_OP[node.op], left, right)
                return
            if node.op in ('and', 'or'):
                # sequential conditions; or maps to this_or_next on first
                if node.op == 'or':
                    before = len(self.ops)
                    self.lower_condition(node.left)
                    if len(self.ops) > before:
                        self.ops[before] = ['this_or_next', *self.ops[before]]
                    self.lower_condition(node.right)
                else:
                    self.lower_condition(node.left)
                    self.lower_condition(node.right)
                return
            if node.op == 'in' and isinstance(node.right, ast.RangeExpr):
                # is_between value lo hi
                self._emit('is_between', self._operand(node.left),
                           self._operand(node.right.lower), self._operand(node.right.upper))
                return
        if isinstance(node, ast.AttrExpr):
            # agent.is_alive → agent_is_alive <agent>
            recv = self._operand(node.object)
            op_name = f"{_atom_name(node.object)}_is_{node.name}" if not node.name.startswith('is_') else f"{_atom_name(node.object)}_{node.name}"
            # Prefer standard MS: agent_is_alive
            if node.name.startswith('is_'):
                op_name = f"{_atom_name(node.object)}_{node.name}"
            else:
                op_name = f"{_atom_name(node.object)}_is_{node.name}" if node.name in (
                    'alive','active','human','wounded','routed','ally','defender'
                ) else f"{_atom_name(node.object)}_{node.name}"
            # Map agent.is_alive → agent_is_alive
            base = _atom_name(node.object)
            if base in SLOT_OPS or base in ('agent','troop','party','player','quest','item','scene','team'):
                if node.name.startswith('is_'):
                    op_name = f"{base}_{node.name}"
                else:
                    op_name = f"{base}_is_{node.name}"
                self._emit(op_name, recv)
                return
            raise LoweringError(f'line {node.line}: unknown predicate attribute {base}.{node.name}')
        if isinstance(node, ast.CallExpr) and isinstance(node.callee, ast.AttrExpr):
            # text.contains(x) -> str_contains
            method = node.callee.name
            recv = self._operand(node.callee.object)
            args = [self._operand(a) for a in node.args]
            table = {
                'contains': 'str_contains',
                'equals': 'str_equals',
                'ends_with': 'str_ends_with',
                'matches': 'str_regex_match',
                'search': 'str_regex_search',
            }
            if method in table:
                self._emit(table[method], recv, *args)
                return
        if isinstance(node, ast.Atom) and node.kind in ('symbol', 'number'):
            # bare truthy check not native — skip / assign compare to 0
            self._emit('neq', node.value, 0)
            return
        raise LoweringError(f'line {getattr(node, "line", 0)}: cannot lower condition {type(node).__name__}')

    def lower_stmt(self, node: Any) -> None:
        self._reset_temps()
        if isinstance(node, ast.ConditionStmt):
            self.lower_condition(node.condition)
            return
        if isinstance(node, ast.Assign):
            op = getattr(node, 'op', '=') or '='
            # slot assign: agent.slot[i] = v
            slot_t = _match_slot_index(node.target)
            if slot_t:
                if op != '=':
                    raise LoweringError(f'line {node.line}: slot assign only supports `=`, not {op}')
                family, recv, idx = slot_t
                set_op = SLOT_OPS[family][1]
                self._emit(set_op, self._operand(recv), self._operand(idx), self._operand(node.value))
                return
            dest = _target_name(node.target)
            if op in BINOP_VAL:
                self._emit(BINOP_VAL[op], dest, self._operand(node.value))
                return
            if op == '=':
                if isinstance(node.target, ast.AttrExpr):
                    recv = _atom_name(node.target.object)
                    attr = node.target.name
                    reg = surf_reg.resolve_attr_assign(recv, attr)
                    if reg and reg.get('source_name'):
                        self._emit(reg['source_name'], self._operand(node.target.object), self._operand(node.value))
                        return
                    # strip set_ prefix alias: .set_ai_aggressiveness already full attr name in registry
                    raise LoweringError(
                        f'line {node.line}: attr assign {recv}.{attr} not in surface registry'
                    )
                if isinstance(node.target, ast.IndexExpr):
                    matched = _match_slot_index(node.target)
                    if matched:
                        family, recv, idx = matched
                        set_op = SLOT_OPS[family][1]
                        self._emit(set_op, self._operand(recv), self._operand(idx), self._operand(node.value))
                        return
                    idxs = getattr(node.target, 'indices', None) or []
                    if len(idxs) != 1:
                        raise LoweringError(f'line {node.line}: only single index assign supported')
                    self._emit('array_set_val', self._operand(node.target.object), self._operand(idxs[0]), self._operand(node.value))
                    return
                if isinstance(node.target, ast.CallExpr):
                    raise LoweringError(
                        f'line {node.line}: assignment target form not lowered yet '
                        f'({type(node.target).__name__})'
                    )
                self.lower_expr_into(node.value, dest)
                return
            raise LoweringError(f'line {node.line}: bad assign op {op}')
        if isinstance(node, ast.CallExpr):
            cal = node.callee
            if isinstance(cal, ast.AttrExpr):
                base = _atom_name(cal.object)
                key = (base, cal.name)
                if key in OBJ_METHOD0:
                    self._emit(OBJ_METHOD0[key], self._operand(cal.object), *[self._operand(a) for a in node.args])
                    return
                # Registry-backed object methods: faction.add_note_from_dialog(...)
                reg = surf_reg.resolve_method(base, cal.name)
                if reg and reg.get('source_name'):
                    self._emit(reg['source_name'], self._operand(cal.object), *[self._operand(a) for a in node.args])
                    return
                # generic: base_name(recv, args...)  e.g. party.add_xp → need catalog
                # Prefer known patterns
                special = {
                        ('troop', 'add_xp'): 'add_xp_to_troop',
                        ('party', 'add_xp'): 'party_add_xp',
                        ('troop', 'add_gold'): 'troop_add_gold',
                        ('troop', 'remove_gold'): 'troop_remove_gold',
                        ('party', 'heal'): 'heal_party',
                    }
                if (base, cal.name) in special or cal.name in ('add_xp','add_gold','remove_gold','heal','fail','complete','start','succeed'):
                    op_name = special.get((base, cal.name), f"{base}_{cal.name}")
                    self._emit(op_name, self._operand(cal.object), *[self._operand(a) for a in node.args])
                    return
                # Confirmed object-method sugar: recv.method(args) → prefer source_name from registry/catalog
                op_name = _resolve_object_method(base, cal.name, len(node.args))
                self._emit(op_name, self._operand(cal.object), *[self._operand(a) for a in node.args])
                return
            if isinstance(cal, ast.Atom) and cal.kind == 'symbol':
                self._emit(str(cal.value), *[self._operand(a) for a in node.args])
                return
            raise LoweringError(f'line {getattr(node, "line", 0)}: unsupported call statement')
        if isinstance(node, ast.CallScript):
            self._emit('call_script', node.name, *[_operand_simple(a, self) for a in node.args])
            return
        if isinstance(node, ast.LoopControl):
            name = 'break_loop' if getattr(node, 'kind', getattr(node, 'name', '')) == 'break' else 'continue_loop'
            self._emit(name)
            return
        if isinstance(node, ast.Operation):
            src = get_source_name(node.name) or node.name
            self._emit(src, *[_operand_simple(a, self) for a in node.args])
            return
        if isinstance(node, ast.TryStmt):
            for i, (cond, body) in enumerate(node.branches):
                if i == 0:
                    self._emit('try_begin')
                else:
                    self._emit('else_try')
                if cond is not None:
                    self.lower_condition(cond)
                for st in body:
                    self.lower_stmt(st)
            self._emit('try_end')
            return
        if isinstance(node, ast.IfBlock):
            # Map if/elif to try/else_try (MS failure model) when used as surface if
            for i, (cond, body) in enumerate(node.branches):
                if i == 0:
                    self._emit('try_begin')
                else:
                    self._emit('else_try')
                if cond is not None:
                    self.lower_condition(cond)
                for st in body:
                    self.lower_stmt(st)
            if node.otherwise:
                self._emit('else_try')
                for st in node.otherwise:
                    self.lower_stmt(st)
            self._emit('try_end')
            return
        if isinstance(node, ast.ForEach):
            target = node.variable.name if hasattr(node, 'variable') else getattr(node, 'target', None)
            if hasattr(target, 'name'):
                target = target.name
            it = node.iterable
            reverse = getattr(node, 'reverse', False)
            if isinstance(it, ast.RangeExpr):
                op = 'try_for_range_backwards' if reverse else 'try_for_range'
                self._emit(op, target, self._operand(it.lower), self._operand(it.upper))
            elif isinstance(it, ast.BuiltinCall) and it.name == 'range':
                args = [self._operand(a) for a in it.args]
                if len(args) == 1:
                    lo, hi = 0, args[0]
                elif len(args) >= 2:
                    lo, hi = args[0], args[1]
                else:
                    raise LoweringError('range() needs bounds')
                op = 'try_for_range_backwards' if reverse else 'try_for_range'
                self._emit(op, target, lo, hi)
            else:
                # try_for_parties style unknown — emit generic
                self._emit('try_for_range', target, 0, self._operand(it))
            for st in node.body:
                self.lower_stmt(st)
            self._emit('try_end')
            return
        if isinstance(node, ast.ScriptDef):
            # scripts lowered at module level separately
            for st in node.body:
                self.lower_stmt(st)
            return
        if isinstance(node, ast.Repeat):
            tmp = self._alloc_temp()
            self._emit('try_for_range', tmp, 0, self._operand(node.count))
            for st in node.body:
                self.lower_stmt(st)
            self._emit('try_end')
            return
        # ignore structural
        return

    def lower_program(self, program: Any) -> List[List[Any]]:
        self.ops = []
        body = getattr(program, 'body', [])
        for st in body:
            self.lower_stmt(st)
        return self.ops


def _target_name(t: Any) -> Any:
    if isinstance(t, ast.LocalVariable):
        return t.name
    if isinstance(t, ast.GlobalVariable):
        return t.name if str(t.name).startswith('$') else f"${t.name}"
    if isinstance(t, ast.Atom):
        return t.value
    return str(t)



def _operand_simple(node: Any, lowerer: Lowerer) -> Any:
    if isinstance(node, (ast.Atom,)):
        return node.value
    if isinstance(node, ast.LocalVariable):
        return node.name
    if isinstance(node, ast.GlobalVariable):
        return node.name if str(node.name).startswith('$') else f"${node.name}"
    return lowerer._operand(node)


def lower_source(source: str) -> List[List[Any]]:
    try:
        from lang.parse import parse
    except ImportError:
        from lang.parse import parse
    prog = parse(source)
    return Lowerer().lower_program(prog)
