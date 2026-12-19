# -*- coding: utf-8 -*-
"""Teke parser."""
from __future__ import annotations

# -*- coding: utf-8 -*-
"""Indentation-sensitive parser for Teke v0.4."""
import re
import ast as py_ast
try:
    from . import tokens as ast
except ImportError:
    from . import tokens as ast
try:
    from .tokens import tokenize, TekeSyntaxError
except ImportError:
    from .tokens import tokenize, TekeSyntaxError

_PRECEDENCE = {
    'or':1, 'and':2,
    '==':3, '!=':3, '>':3, '<':3, '>=':3, '<=':3, 'in':3,
    '|':4, '^':4, '&':5,
    '<<':6, '>>':6, '>>>':6,
    '+':7, '-':7,
    '*':8, '/':8, '%':8,
    '..':9, '..<':9,
}
_COMPARISONS = ('==', '!=', '>', '<', '>=', '<=', 'in')

class Parser(object):
    def __init__(self, source):
        self.source = source
        self.lines=[]; self.python_blocks=[]; pending=None; pending_indent=0; pending_line=0
        raw_lines=source.splitlines(); n=0
        while n < len(raw_lines):
            raw=raw_lines[n]
            if raw.strip() == '<p':
                start=n+1; body=[]; n+=1
                while n < len(raw_lines) and raw_lines[n].strip() != 'y>':
                    body.append(raw_lines[n]); n+=1
                if n >= len(raw_lines): raise TekeSyntaxError('line %d: Python block has no closing y>' % start)
                index=len(self.python_blocks); self.python_blocks.append('\n'.join(body))
                self.lines.append((len(raw)-len(raw.lstrip(' ')), '__teke_python_block_%d__' % index, start))
                n+=1; continue
            n+=1
            if '\t' in raw[:len(raw)-len(raw.lstrip())]:
                raise TekeSyntaxError('line %d: tabs are not allowed for indentation' % n)
            indent=len(raw)-len(raw.lstrip(' ')); stripped=raw.strip()
            if not stripped: continue
            text=self._strip_comment(stripped)
            if not text.strip(): continue
            if pending is None: pending=text.strip(); pending_indent=indent; pending_line=n
            else: pending += ' ' + text.strip()
            depth=self._delimiter_depth(pending)
            if depth < 0: raise TekeSyntaxError('line %d: unmatched closing delimiter' % n)
            if depth == 0:
                self.lines.append((pending_indent,pending,pending_line)); pending=None
        if pending is not None: raise TekeSyntaxError('line %d: unclosed delimiter' % pending_line)
        self.i=0

    def _delimiter_depth(self, s):
        q=None; esc=False; depth=0; i=0
        while i < len(s):
            c=s[i]
            if esc: esc=False; i+=1; continue
            if c=='\\': esc=True; i+=1; continue
            if q:
                if c==q: q=None
            elif s.startswith('@"', i): q='"'; i+=1
            elif c=='@':
                i+=1
                while i < len(s) and not s[i].isspace(): i+=1
                continue
            elif c in ('"', "'"): q=c
            elif c in '[{(': depth+=1
            elif c in ']})': depth-=1
            i+=1
        return depth

    def _strip_comment(self, s):
        q=None; esc=False; i=0
        while i < len(s):
            c=s[i]
            if esc: esc=False; i+=1; continue
            if c=='\\': esc=True; i+=1; continue
            if q:
                if c==q: q=None
            elif s.startswith('@"', i): q='"'; i+=1
            elif c=='@':
                i+=1
                while i < len(s) and not s[i].isspace(): i+=1
                continue
            elif c in ('"', "'"): q=c
            elif s.startswith('//', i) or c == '#': return s[:i].rstrip()
            i+=1
        return s

    def parse(self):
        # V0.6 declaration dialect is parsed by the generic structural parser.
        structural_source='\n'.join(text for _,text,_ in self.lines if not text.startswith('__teke_python_block_'))
        if any(indent == 0 and text == 'items:' for indent, text, _ in self.lines):
            return self.parse_static_items()
        body=self.block(0)
        if self.i<len(self.lines): raise TekeSyntaxError('line %d: unexpected indentation' % self.lines[self.i][2])
        return ast.Program(body)

    def _split_static_segments(self, source, field_names):
        """Split adjacent field declarations without splitting inside literals."""
        starts=[]; quote=None; escaped=False; depth=0; i=0
        while i < len(source):
            ch=source[i]
            if escaped:
                escaped=False; i+=1; continue
            if ch == "\\":
                escaped=True; i+=1; continue
            if quote:
                if ch == quote: quote=None
                i+=1; continue
            if ch in ("'", '\"'):
                quote=ch; i+=1; continue
            if ch in '[{(': depth+=1
            elif ch in ']})': depth-=1
            if depth == 0 and (i == 0 or source[i-1].isspace()):
                for field in field_names:
                    m=re.match(re.escape(field) + r'\s*(?:=|:)', source[i:])
                    if m:
                        starts.append(i); break
            i+=1
        if not starts: return [source.strip()]
        starts=sorted(set(starts))
        # A declaration at column zero starts the first segment; otherwise retain
        # the leading positional expression as its own segment.
        out=[]
        if starts[0] > 0: out.append(source[:starts[0]].strip())
        for j, pos in enumerate(starts):
            stop=starts[j+1] if j+1 < len(starts) else len(source)
            part=source[pos:stop].strip()
            if part: out.append(part)
        return [x for x in out if x]

    def parse_static_items(self):
        """Parse the Items static-resource dialect, including positional fields."""
        field_order = ('name', 'meshes', 'flags', 'capabilities', 'value', 'stats', 'modifiers', 'triggers', 'factions')
        stat_names = ('weight', 'abundance', 'difficulty', 'head_armor', 'body_armor', 'leg_armor',
                      'spd_rtng', 'weapon_length', 'swing_damage', 'thrust_damage', 'max_ammo',
                      'hit_points', 'shoot_speed', 'shield_width', 'shield_height', 'food_quality',
                      'horse_speed', 'horse_maneuver', 'horse_charge', 'horse_scale', 'accuracy')
        body=[]; records=[]; seen_root=False
        while self.i < len(self.lines):
            indent, text, line = self.lines[self.i]
            self.i += 1
            if indent == 0 and text.startswith('__teke_python_block_'):
                try: index=int(text[len('__teke_python_block_'):-2])
                except ValueError: raise TekeSyntaxError('line %d: invalid Python block marker' % line)
                body.append(ast.PythonBlock(self.python_blocks[index],line)); continue
            if indent == 0 and text == 'items:':
                if seen_root: raise TekeSyntaxError('line %d: duplicate items section' % line)
                seen_root=True; continue
            if not seen_root:
                raise TekeSyntaxError('line %d: expected items: section' % line)
            if indent != 4 or not text.endswith(':') or '=' in text:
                raise TekeSyntaxError('line %d: expected item resource ID followed by :' % line)
            name=text[:-1].strip()
            if not re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', name):
                raise TekeSyntaxError('line %d: invalid item resource ID %r' % (line,name))
            fields={}; cursor=0
            while self.i < len(self.lines) and self.lines[self.i][0] > 4:
                findent, ftext, fline = self.lines[self.i]
                if findent < 8: break
                if findent != 8:
                    raise TekeSyntaxError('line %d: unexpected nested indentation in item' % fline)
                self.i += 1
                segments=self._split_static_segments(ftext, field_order)
                for segment in segments:
                    assignment=re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$', segment)
                    block=re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$', segment)
                    if assignment:
                        key,value=assignment.group(1),assignment.group(2).strip()
                        if key not in field_order: raise TekeSyntaxError('line %d: unknown item field %s' % (fline,key))
                        if key in fields: raise TekeSyntaxError('line %d: duplicate item field %s' % (fline,key))
                        fields[key]=self._static_value(value,fline)
                        idx=field_order.index(key)
                        if idx >= cursor: cursor=idx+1
                    elif block:
                        key,inline=block.group(1),block.group(2).strip()
                        if key not in field_order: raise TekeSyntaxError('line %d: unknown item field %s' % (fline,key))
                        if key in fields: raise TekeSyntaxError('line %d: duplicate item field %s' % (fline,key))
                        nested=[]
                        if inline:
                            if key != 'stats':
                                raise TekeSyntaxError('line %d: inline subfields are currently supported only for stats' % fline)
                            for part in self._split_static_segments(inline, stat_names):
                                m=re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$',part)
                                if not m: raise TekeSyntaxError('line %d: expected stat_name = value' % fline)
                                nk,nv=m.group(1),m.group(2).strip()
                                if any(x[0]==nk for x in nested): raise TekeSyntaxError('line %d: duplicate stats entry %s' % (fline,nk))
                                nested.append((nk,self._static_value(nv,fline)))
                        else:
                            while self.i < len(self.lines) and self.lines[self.i][0] > 8:
                                nindent,ntext,nline=self.lines[self.i]
                                if nindent != 12: raise TekeSyntaxError('line %d: invalid %s block indentation' % (nline,key))
                                self.i += 1
                                for part in self._split_static_segments(ntext, stat_names):
                                    m=re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$',part)
                                    if not m: raise TekeSyntaxError('line %d: expected name = value in %s block' % (nline,key))
                                    nk,nv=m.group(1),m.group(2).strip()
                                    if any(x[0]==nk for x in nested): raise TekeSyntaxError('line %d: duplicate %s entry %s' % (nline,key,nk))
                                    nested.append((nk,self._static_value(nv,nline)))
                        fields[key]=nested
                        idx=field_order.index(key)
                        if idx >= cursor: cursor=idx+1
                    else:
                        if cursor >= len(field_order): raise TekeSyntaxError('line %d: too many positional item fields' % fline)
                        key=field_order[cursor]
                        if key in fields: raise TekeSyntaxError('line %d: positional field %s already assigned' % (fline,key))
                        fields[key]=self._static_value(segment,fline); cursor += 1
            records.append(ast.StaticRecord(name,fields,line))
        if not seen_root: raise TekeSyntaxError('missing items: section')
        body.append(ast.StaticItems(records,1))
        return ast.Program(body)

    def _static_value(self, source, line):
        if not source: raise TekeSyntaxError('line %d: empty static value' % line)
        # Flag sets are a dedicated Teke literal, not the ordinary | operator.
        if source.startswith('|') or source.endswith('|'):
            if not (source.startswith('|') and source.endswith('|')):
                raise TekeSyntaxError('line %d: flag set must be enclosed by |...|' % line)
            if not source[1:-1].strip(): return ast.StaticValue('0',line)
            if not re.match(r'^[A-Za-z0-9_()xX, .+-]+$', source[1:-1]):
                raise TekeSyntaxError('line %d: invalid flag-set contents' % line)
            return ast.StaticValue(source,line)
        try:
            py_ast.parse(source, mode='eval')
        except SyntaxError:
            # Teke's compact tuple/list form may omit commas; keep it opaque but balanced.
            if not (source.startswith('[') and source.endswith(']')):
                raise TekeSyntaxError('line %d: invalid static expression %r' % (line,source))
        return ast.StaticValue(source,line)

    def child_indent(self, parent, line):
        if self.i>=len(self.lines) or self.lines[self.i][0]<=parent:
            raise TekeSyntaxError('line %d: expected indented block' % line)
        return self.lines[self.i][0]

    def block(self, indent):
        out=[]
        while self.i<len(self.lines):
            ind,s,line=self.lines[self.i]
            if ind<indent: break
            if ind>indent: raise TekeSyntaxError('line %d: unexpected indentation' % line)
            self.i+=1
            if s == 'try' or s.startswith('try ') or s.startswith('if '):
                is_try = s == 'try' or s.startswith('try ')
                if is_try:
                    head = '' if s == 'try' else s[4:].strip()
                else:
                    head = s[3:].strip()
                if head.endswith(':'):
                    head = head[:-1].rstrip()
                branches=[]
                if head:
                    cond=self.expr(tokenize(head,line),line)
                else:
                    cond=None  # bare try => unconditional (implicit true)
                ci=self.child_indent(indent,line)
                branches.append((cond,self.block(ci))); other=[]
                # etry / eltry(alias) / elif branches
                while self.i<len(self.lines) and self.lines[self.i][0]==indent:
                    es = self.lines[self.i][1]
                    el = self.lines[self.i][2]
                    if es.endswith(':'):
                        es = es[:-1].rstrip()
                    if is_try and (es in ('etry', 'eltry') or es.startswith('etry ') or es.startswith('eltry ')):
                        self.i+=1
                        if es in ('etry', 'eltry'):
                            ehead = ''
                        elif es.startswith('etry '):
                            ehead = es[5:].strip()
                        else:
                            ehead = es[6:].strip()
                        if ehead.endswith(':'):
                            ehead = ehead[:-1].rstrip()
                        ec = self.expr(tokenize(ehead,el),el) if ehead else None
                        ei=self.child_indent(indent,el); branches.append((ec,self.block(ei)))
                        continue
                    if (not is_try) and es.startswith('elif '):
                        self.i+=1
                        ehead=es[5:].strip()
                        if ehead.endswith(':'):
                            ehead=ehead[:-1].rstrip()
                        ec=self.expr(tokenize(ehead,el),el); ei=self.child_indent(indent,el)
                        branches.append((ec,self.block(ei)))
                        continue
                    break
                if (not is_try) and self.i<len(self.lines) and self.lines[self.i][0]==indent and self.lines[self.i][1].rstrip(':')=='else':
                    _,_,el=self.lines[self.i]; self.i+=1; ei=self.child_indent(indent,el); other=self.block(ei)
                if is_try:
                    out.append(ast.TryStmt(branches, line))
                else:
                    out.append(ast.IfBlock(branches,other,line))
            elif s.startswith('for '):
                head=s[4:].rstrip()
                if head.endswith(':'): head=head[:-1].rstrip()
                ts=tokenize(head,line)
                if len(ts)<3 or ts[0][0]!='ATOM' or ts[1]!=('ATOM','in'):
                    raise TekeSyntaxError('line %d: expected for variable in <expression>' % line)
                # optional trailing reverse keyword
                reverse=False
                body_ts=ts[2:]
                if body_ts and body_ts[-1][0]=='ATOM' and body_ts[-1][1]=='reverse':
                    reverse=True; body_ts=body_ts[:-1]
                iterable=self.expr(body_ts,line); ci=self.child_indent(indent,line)
                out.append(ast.ForEach(
                    ast.LocalVariable(ts[0][1],line), iterable, self.block(ci), line,
                    reverse=reverse))
            elif s.startswith('repeat '):
                count=self.expr(tokenize(s[7:],line),line); ci=self.child_indent(indent,line)
                out.append(ast.Repeat(count,self.block(ci),line))
            elif s.startswith('script '):
                head=s[7:].rstrip()
                if head.endswith(':'): head=head[:-1].rstrip()
                ts=tokenize(head,line)
                if not ts or ts[0][0]!='ATOM': raise TekeSyntaxError('line %d: script requires a name' % line)
                params=[]
                for k,v in ts[1:]:
                    if k != 'ATOM': raise TekeSyntaxError('line %d: script parameters must be bare names (no :prefix)' % line)
                    params.append(v)
                if len(set(params))!=len(params): raise TekeSyntaxError('line %d: duplicate script parameter' % line)
                ci=self.child_indent(indent,line); out.append(ast.ScriptDef(ts[0][1],params,self.block(ci),line))
            elif s.startswith('call '):
                ts=tokenize(s[5:],line)
                if not ts or ts[0][0]!='ATOM': raise TekeSyntaxError('line %d: call requires script name' % line)
                out.append(ast.CallScript(ts[0][1],self.native_args(ts[1:],line),line))
            elif s in ('break','continue'): out.append(ast.LoopControl(s,line))
            elif s.startswith('__teke_python_block_') and s.endswith('__'):
                try: index=int(s[len('__teke_python_block_'):-2])
                except ValueError: raise TekeSyntaxError('line %d: invalid Python block marker' % line)
                out.append(ast.PythonBlock(self.python_blocks[index],line))
            else: out.append(self.statement(s,line))
        return out

    def statement(self, s, line):
        ts=tokenize(s,line)
        # Condition Marker: `? expr` (sequence condition, not Boolean assign)
        if ts and ts[0][0]=='OP' and ts[0][1]=='?':
            if len(ts)==1:
                raise TekeSyntaxError('line %d: `?` needs a condition after it (e.g. `? agent.is_alive`)' % line)
            cond=self.expr(ts[1:], line)
            return ast.ConditionStmt(cond, line)
        # Assignment to simple or complex targets: lhs = rhs / += / <<= / ...
        _ASSIGN_OPS = ('=','+=','-=','*=','/=','%=','<<=','>>=','>>>=','&=','|=','^=')
        assign_at = None
        depth = 0
        for i,(k,v) in enumerate(ts):
            if k in ('(','['): depth += 1
            elif k in (')',']'): depth -= 1
            elif depth==0 and k=='OP' and v in _ASSIGN_OPS:
                assign_at = i
                break
        if assign_at is not None and assign_at > 0:
            op = ts[assign_at][1]
            left_ts = ts[:assign_at]
            right_ts = ts[assign_at+1:]
            if not right_ts:
                raise TekeSyntaxError('line %d: assignment needs a right-hand side' % line)
            # forbid bare reserved word as simple name target
            if len(left_ts)==1 and left_ts[0][0]=='ATOM' and left_ts[0][1] in (
                'if','elif','else','for','script','call','def','true','false','not','and','or',
                'try','etry','eltry','try_begin','else_try','try_end','break','continue'):
                raise TekeSyntaxError('line %d: %s is a reserved word' % (line, left_ts[0][1]))
            target = self.expr(left_ts, line)
            # Bare names are locals as assignment targets
            if isinstance(target, ast.Atom) and getattr(target, 'kind', None) == 'symbol':
                if str(target.value).startswith('@'):
                    raise TekeSyntaxError('line %d: @name cannot be an assignment target' % line)
                target = ast.LocalVariable(str(target.value), line)
            value = self.expr(right_ts, line)
            return ast.Assign(target, value, op, line)
        if len(ts)>=3 and ts[0][0] in ('GLOBAL','ATOM') and ts[1][0]=='OP' and ts[1][1] in ('=','+=','-=','*=','/='):
            # Bare ATOM is a local. Colon locals are rejected by the lexer.
            if ts[0][0]=='ATOM' and ts[0][1] in ('if','elif','else','for','script','call','def','true','false','not','and','or','try','etry','eltry','try_begin','else_try','try_end','break','continue'):
                raise TekeSyntaxError('line %d: %s is a reserved word' % (line, ts[0][1]))
            if ts[0][0]=='ATOM' and ts[0][1].startswith('@'):
                raise TekeSyntaxError('line %d: @name cannot be an assignment target' % line)
            target=self.variable_node(ts[0],line)
            return ast.Assign(target,self.expr(ts[2:],line),ts[1][1],line)
        if ts and ts[0][0]=='REFERENCE':
            raise TekeSyntaxError('line %d: @name cannot be an assignment target' % line)
        if not ts:
            raise TekeSyntaxError('line %d: expected operation or assignment' % line)
        if ts[0][0]=='ATOM' and ts[0][1] in ('and','or','not'):
            raise TekeSyntaxError('line %d: boolean operator cannot start a statement' % line)
        if ts[0][0]=='ATOM' and ts[0][1].lower() in ('print','assert'):
            return ast.Operation(ts[0][1],[self.expr(ts[1:],line)],line)
        # Method / function call statement: quest.fail() / party.add_xp(3)
        try:
            expr_node = self.expr(ts, line)
        except TekeSyntaxError:
            expr_node = None
        if isinstance(expr_node, ast.CallExpr):
            return expr_node
        if isinstance(expr_node, ast.AttrExpr):
            # bare attribute as statement is invalid
            raise TekeSyntaxError(
                'line %d: bare attribute is not a statement — use assignment, `?` condition, or a method call'
                % line
            )
        if ts[0][0]!='ATOM':
            raise TekeSyntaxError('line %d: expected operation or assignment' % line)
        return ast.Operation(ts[0][1],self.native_args(ts[1:],line),line)

    def variable_node(self, token, line):
        if token[0]=='LOCAL':
            raw = token[1]
            bare = raw[1:] if str(raw).startswith(':') else raw
            raise TekeSyntaxError(
                "line %d: `:name` locals are retired — write `%s` without the colon "
                "(Module System needed the colon; Teke does not)."
                % (line, bare)
            )
        if token[0]=='ATOM':
            name = token[1]
            if str(name).startswith(':'):
                raise TekeSyntaxError(
                    "line %d: `:name` locals are retired — write `%s` without the colon."
                    % (line, name[1:])
                )
            return ast.LocalVariable(name, line)
        if token[0]=='GLOBAL':
            name = token[1]
            if str(name).startswith('$'):
                name = name[1:]
            return ast.GlobalVariable(name, line)
        raise TekeSyntaxError('line %d: invalid variable token %r' % (line, token[0]))

    def native_args(self, ts, line):
        out=[]; p=0
        while p<len(ts):
            if ts[p][0]==',': p+=1; continue
            if ts[p][0]=='(':
                value,p=self.parse_expr(ts,p,line,0); out.append(value); continue
            if ts[p][0] in ('[','{'):
                value,p=self.parse_expr(ts,p,line,0); out.append(value); continue
            if ts[p][0]=='OP' and ts[p][1] in ('-','+'):
                if out: raise TekeSyntaxError('line %d: compound native arguments must be parenthesized' % line)
                value,p=self.parse_expr(ts,p,line,0); out.append(value); continue
            k,v=ts[p]
            if k=='NUMBER': out.append(ast.Atom(v,'number',line))
            elif k=='STRING': out.append(ast.Atom(v,'string',line))
            elif k=='QUICK_STRING': out.append(ast.QuickString(v,line))
            elif k in ('LOCAL','GLOBAL'): out.append(self.variable_node(ts[p],line))
            elif k=='ATOM': out.append(ast.Atom(v,'symbol',line))
            else: raise TekeSyntaxError('line %d: native operation arguments must be single tokens or parenthesized expressions' % line)
            p+=1
        return out

    def expr(self, ts, line):
        if not ts: raise TekeSyntaxError('line %d: expected expression' % line)
        e,p=self.parse_expr(ts,0,line,0)
        if p!=len(ts): raise TekeSyntaxError('line %d: unexpected expression tokens' % line)
        return e

    def parse_expr(self, ts, p, line, minp):
        if p>=len(ts): raise TekeSyntaxError('line %d: expected expression' % line)
        k,v=ts[p]
        if (k=='OP' and v in ('-','+','~')) or (k=='ATOM' and v=='not'):
            right,p=self.parse_expr(ts,p+1,line,10); left=ast.UnaryExpr(v,right,line)
        elif k=='NUMBER': left=ast.Atom(v,'number',line); p+=1
        elif k=='STRING': left=ast.Atom(v,'string',line); p+=1
        elif k=='QUICK_STRING': left=ast.QuickString(v,line); p+=1
        elif k in ('LOCAL','GLOBAL'): left=self.variable_node(ts[p],line); p+=1
        elif k=='ATOM':
            if p+1<len(ts) and ts[p+1][0]=='(':
                name=v; p+=2; args=[]
                while p<len(ts) and ts[p][0]!=')':
                    if ts[p][0]==',': p+=1; continue
                    old=p; arg,p=self.parse_expr(ts,p,line,0); args.append(arg)
                    if p<=old: raise TekeSyntaxError('line %d: invalid function argument' % line)
                if p>=len(ts) or ts[p][0]!=')': raise TekeSyntaxError('line %d: unclosed function call' % line)
                p+=1
                if name=='range':
                    if len(args) not in (1,2,3): raise TekeSyntaxError('line %d: range expects 1 to 3 arguments' % line)
                    left=ast.BuiltinCall(name,args,line)
                else:
                    left=ast.CallExpr(ast.Atom(name,'symbol',line), args, line)
            else:
                if v in ('and','or'): raise TekeSyntaxError('line %d: expected expression before %s' % (line,v))
                left=ast.Atom(v,'symbol',line); p+=1
        elif k=='[':
            items=[]; p+=1
            while p<len(ts) and ts[p][0]!=']':
                if ts[p][0]==',': p+=1; continue
                old=p; item,p=self.parse_expr(ts,p,line,0)
                if p<len(ts) and ts[p][0] not in (',',']') and isinstance(item,ast.BinaryExpr):
                    raise TekeSyntaxError('line %d: compound list items must be comma-separated' % line)
                items.append(item)
                if p<=old: raise TekeSyntaxError('line %d: invalid list item' % line)
            if p>=len(ts) or ts[p][0]!=']': raise TekeSyntaxError('line %d: unclosed list' % line)
            p+=1; left=ast.ListExpr(items,line)
        elif k=='{':
            items=[]; p+=1
            while p<len(ts) and ts[p][0]!='}':
                if ts[p][0]==',': p+=1; continue
                keyk,key=ts[p]
                if keyk not in ('ATOM','STRING'): raise TekeSyntaxError('line %d: map key must be a name or string' % line)
                p+=1
                if p>=len(ts) or ts[p][0]!=':': raise TekeSyntaxError('line %d: expected : after map key' % line)
                p+=1; value,p=self.parse_expr(ts,p,line,0); items.append((key,value))
                if p<len(ts) and ts[p][0] not in (',','}'):
                    if not (ts[p][0] in ('ATOM','STRING') and p+1<len(ts) and ts[p+1][0]==':'):
                        raise TekeSyntaxError('line %d: map entries must be separated by a comma or a new key' % line)
            if p>=len(ts) or ts[p][0]!='}': raise TekeSyntaxError('line %d: unclosed map' % line)
            p+=1; keys=[key for key,_ in items]
            if len(keys)!=len(set(keys)): raise TekeSyntaxError('line %d: duplicate map key' % line)
            left=ast.MapExpr(items,line)
        elif k=='(':
            left,p=self.parse_expr(ts,p+1,line,0)
            if p>=len(ts) or ts[p][0]!=')': raise TekeSyntaxError('line %d: unclosed parentheses' % line)
            p+=1
        else: raise TekeSyntaxError('line %d: unexpected token %r' % (line,v))
        # postfix: .name / .name(args) / [indices]
        while p<len(ts):
            if ts[p][0]=='OP' and ts[p][1]=='.':
                p+=1
                if p>=len(ts) or ts[p][0]!='ATOM':
                    raise TekeSyntaxError('line %d: expected name after .' % line)
                attr=ts[p][1]; p+=1
                if p<len(ts) and ts[p][0]=='(':
                    p+=1; args=[]
                    while p<len(ts) and ts[p][0]!=')':
                        if ts[p][0]==',': p+=1; continue
                        arg,p=self.parse_expr(ts,p,line,0); args.append(arg)
                    if p>=len(ts) or ts[p][0]!=')':
                        raise TekeSyntaxError('line %d: unclosed method call' % line)
                    p+=1
                    left=ast.CallExpr(ast.AttrExpr(left, attr, line), args, line)
                else:
                    left=ast.AttrExpr(left, attr, line)
                continue
            if ts[p][0]=='[':
                p+=1; indices=[]
                while p<len(ts) and ts[p][0]!=']':
                    if ts[p][0]==',': p+=1; continue
                    idx,p=self.parse_expr(ts,p,line,0); indices.append(idx)
                if p>=len(ts) or ts[p][0]!=']':
                    raise TekeSyntaxError('line %d: unclosed index' % line)
                p+=1; left=ast.IndexExpr(left, indices, line); continue
            break
        while p<len(ts):
            if ts[p][0]=='OP': op=ts[p][1]
            elif ts[p][0]=='ATOM' and ts[p][1] in ('and','or'): op=ts[p][1]
            else: break
            prec=_PRECEDENCE.get(op,-1)
            if prec<minp: break
            if op in _COMPARISONS and isinstance(left,ast.BinaryExpr) and left.op in _COMPARISONS:
                raise TekeSyntaxError('line %d: chained comparisons are not supported' % line)
            right,p=self.parse_expr(ts,p+1,line,prec+1)
            if op in ('..','..<'):
                left=ast.RangeExpr(left, right, exclusive=(op=='..<'), line=line)
            else:
                left=ast.BinaryExpr(op,left,right,line)
        return left,p

def parse(source): return Parser(source).parse()
