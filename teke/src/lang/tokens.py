# -*- coding: utf-8 -*-
"""Lexer and AST nodes."""
from __future__ import annotations

# -*- coding: utf-8 -*-
"""Tokenizer for Teke (v0.4 + frozen surface ops)."""
import re

class TekeSyntaxError(Exception):
    pass

_TOKEN = re.compile(
    r'\s+'
    r'|(?P<quick>@"(?:\\.|[^"\\])*")'
    r'|(?P<reference>@[A-Za-z_][A-Za-z0-9_]*)'
    r'|(?P<flags>\|[^|]*\|)'
    r'|(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')'
    r'|(?P<local>:[A-Za-z_][A-Za-z0-9_]*)'
    r'|(?P<global>\$[A-Za-z_][A-Za-z0-9_]*)'
    r'|(?P<number>0[xX][0-9a-fA-F]+|(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+(?:[eE][+-]?\d+)?)'
    r'|(?P<op>\.\.<|\.\.|<<=|>>=|>>>=|\+\=|\-\=|\*\=|/\=|%=|&=|\|=|\^=|<<|>>>|>>|==|!=|>=|<=|->|\*\*|\+|\-|\*|/|%|>|<|=|&|\||\^|~|\?|\.)'
    r'|(?P<punct>[\[\](){},:])'
    r'|(?P<atom>[^\s\[\](){},:+\-*/%=<>!@$&|^~.]+)'
)

def _decode_string(raw, prefix=0):
    source = raw[prefix + 1:-1]
    escapes = {'n': '\n', 'r': '\r', 't': '\t', 'b': '\b', 'f': '\f', '/': '/', '\\': '\\', '"': '"', "'": "'"}
    out = []
    i = 0
    while i < len(source):
        if source[i] == '\\' and i + 1 < len(source):
            nxt = source[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt]); i += 2; continue
            if nxt == 'u' and i + 6 <= len(source):
                digits = source[i + 2:i + 6]
                if re.fullmatch(r'[0-9a-fA-F]{4}', digits):
                    out.append(chr(int(digits, 16))); i += 6; continue
            if nxt == 'U' and i + 10 <= len(source):
                digits = source[i + 2:i + 10]
                if re.fullmatch(r'[0-9a-fA-F]{8}', digits):
                    out.append(chr(int(digits, 16))); i += 10; continue
        out.append(source[i]); i += 1
    return ''.join(out)

def _strip_multiline_comments(source):
    out=[]; i=0; inside=False; quote=None; escaped=False
    while i < len(source):
        if not inside and quote is None and source.startswith('///', i):
            inside=True; i+=3; continue
        if inside:
            if source.startswith('///', i): inside=False; i+=3
            else:
                if source[i]=='\n': out.append('\n')
                i+=1
            continue
        c=source[i]
        if escaped: escaped=False
        elif c=='\\': escaped=True
        elif quote:
            if c==quote: quote=None
        elif c in ('\"', "'"): quote=c
        out.append(c); i+=1
    if inside: raise TekeSyntaxError('unclosed /// multiline comment')
    return ''.join(out)

def tokenize(text, line=0):
    text = _strip_multiline_comments(text)
    out = []
    pos = 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise TekeSyntaxError('line %d: invalid token near %r' % (line, text[pos:pos + 20]))
        pos = m.end()
        kind = m.lastgroup
        raw = m.group(0)
        if kind is None:
            continue
        if kind == 'quick':
            out.append(('QUICK_STRING', _decode_string(raw, 1)))
        elif kind == 'reference':
            out.append(('REFERENCE', raw[1:]))
        elif kind == 'flags':
            out.append(('FLAGS', raw[1:-1].strip()))
        elif kind == 'string':
            out.append(('STRING', _decode_string(raw)))
        elif kind == 'local':
            # Colon locals (:x) are retired. Bare names are locals.
            raise TekeSyntaxError(
                "line %d: `:name` local variables are retired — use a bare name like `%s` "
                "(the colon was a Module System fossil; Teke left it in the ground)."
                % (line, raw[1:] if raw.startswith(':') else raw)
            )
        elif kind == 'global':
            out.append(('GLOBAL', raw))
        elif kind == 'number':
            if raw.lower().startswith('0x'):
                out.append(('NUMBER', int(raw, 16)))
            elif any(c in raw for c in '.eE') and not raw.isdigit():
                out.append(('NUMBER', float(raw)))
            else:
                out.append(('NUMBER', int(raw)))
        elif kind == 'op':
            out.append(('OP', raw))
        elif kind == 'punct':
            out.append((raw, raw))
        elif kind == 'atom':
            out.append(('ATOM', raw))
    return out


# --- AST ---
"""Abstract syntax tree for Teke v0.4."""
class Node(object):
    def __init__(self, line=0): self.line = line
class Program(Node):
    def __init__(self, body): Node.__init__(self, 1); self.body = body
class Atom(Node):
    def __init__(self, value, kind='symbol', line=0): Node.__init__(self,line); self.value=value; self.kind=kind
class LocalVariable(Node):
    def __init__(self, name, line=0): Node.__init__(self,line); self.name=name
class GlobalVariable(Node):
    def __init__(self, name, line=0): Node.__init__(self,line); self.name=name
class QuickString(Node):
    def __init__(self, value, line=0): Node.__init__(self,line); self.value=value
class BuiltinCall(Node):
    def __init__(self, name, args, line=0): Node.__init__(self,line); self.name=name; self.args=args
class ListExpr(Node):
    def __init__(self, items, line=0): Node.__init__(self,line); self.items=items
class MapExpr(Node):
    def __init__(self, items, line=0): Node.__init__(self,line); self.items=items
class UnaryExpr(Node):
    def __init__(self, op, value, line=0): Node.__init__(self,line); self.op=op; self.value=value
class BinaryExpr(Node):
    def __init__(self, op, left, right, line=0): Node.__init__(self,line); self.op=op; self.left=left; self.right=right
class Operation(Node):
    def __init__(self,name,args,line=0): Node.__init__(self,line); self.name=name; self.args=args
class Assign(Node):
    def __init__(self,target,value,op='=',line=0): Node.__init__(self,line); self.target=target; self.value=value; self.op=op
class IfBlock(Node):
    def __init__(self,branches,otherwise,line=0): Node.__init__(self,line); self.branches=branches; self.otherwise=otherwise
class ForEach(Node):
    def __init__(self,variable,iterable,body,line=0,reverse=False):
        Node.__init__(self,line); self.variable=variable; self.iterable=iterable; self.body=body; self.reverse=reverse
class Repeat(Node):
    def __init__(self,count,body,line=0): Node.__init__(self,line); self.count=count; self.body=body
class ScriptDef(Node):
    def __init__(self,name,params,body,line=0): Node.__init__(self,line); self.name=name; self.params=params; self.body=body
class CallScript(Node):
    def __init__(self,name,args,line=0): Node.__init__(self,line); self.name=name; self.args=args
class LoopControl(Node):
    def __init__(self,kind,line=0): Node.__init__(self,line); self.kind=kind
class PythonBlock(Node):
    def __init__(self, source, line=0): Node.__init__(self,line); self.source=source


class StaticValue(Node):
    """Opaque, validated expression used by static resource records."""
    def __init__(self, source, line=0): Node.__init__(self,line); self.source=source
class StaticRecord(Node):
    def __init__(self, name, fields, line=0): Node.__init__(self,line); self.name=name; self.fields=fields
class StaticItems(Node):
    def __init__(self, records, line=0): Node.__init__(self,line); self.records=records
class StaticField(Node):
    def __init__(self, name, value, line=0): Node.__init__(self,line); self.name=name; self.value=value

# V0.6 structural AST; separate from executable runtime operations and static IR.
class Declaration(Node):
    def __init__(self,name,value=None,children=None,line=0): Node.__init__(self,line); self.name=name; self.value=value; self.children=children or []
class ValueLine(Node):
    def __init__(self,source,line=0): Node.__init__(self,line); self.source=source
class FieldExpression(Node):
    def __init__(self,path,op,value,line=0): Node.__init__(self,line); self.path=path; self.op=op; self.value=value
class ReferenceArguments(Node):
    def __init__(self,values=None,line=0): Node.__init__(self,line); self.values=values or []
class Reference(Node):
    def __init__(self,name,args=None,line=0): Node.__init__(self,line); self.name=name; self.arguments=ReferenceArguments(args or [],line); self.args=self.arguments.values
class Definition(Node):
    def __init__(self,kind,name,params,body,line=0): Node.__init__(self,line); self.kind=kind; self.name=name; self.params=params; self.body=body
class TemplateSection(Node):
    def __init__(self,templates,line=0): Node.__init__(self,line); self.templates=templates
class Template(Node):
    def __init__(self,name,params,body,line=0,parent=None,parent_args=None): Node.__init__(self,line); self.name=name; self.params=params; self.body=body; self.parent=parent; self.parent_args=parent_args or []
class SparsePredicate(Node):
    def __init__(self,path,op,value,line=0): Node.__init__(self,line); self.path=path; self.op=op; self.value=value
    @classmethod
    def from_source(cls,source,line=0):
        import re
        m=re.match(r'^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*(inc|==|!=|>=|<=|>|<)\s*(.*?)$',source)
        if not m or not m.group(3): raise ValueError('line %d: invalid sparse predicate %r' %(line,source))
        return cls(m.group(1),'inc' if m.group(2)=='inc' else m.group(2),m.group(3),line)
class SparseBlock(Node):
    def __init__(self,resource,predicates,edits,line=0): Node.__init__(self,line); self.resource=resource; self.predicates=predicates; self.edits=edits
class TemplateExpansion(Node):
    def __init__(self,name,fields,parameters,line=0): Node.__init__(self,line); self.name=name; self.fields=fields; self.parameters=parameters
class DefinitionExpansion(Node):
    def __init__(self,name,body,arguments,line=0): Node.__init__(self,line); self.name=name; self.body=body; self.arguments=arguments

# --- Frozen surface syntax nodes (parse recognition; lowering TBD) ---
class AttrExpr(Node):
    """object.property"""
    def __init__(self, object, name, line=0):
        Node.__init__(self, line); self.object=object; self.name=name

class CallExpr(Node):
    """fn(args...) or object.method(args...) when object is AttrExpr target."""
    def __init__(self, callee, args=None, line=0):
        Node.__init__(self, line); self.callee=callee; self.args=args or []

class IndexExpr(Node):
    """object[i j ...] multi-index with space-separated indices."""
    def __init__(self, object, indices=None, line=0):
        Node.__init__(self, line); self.object=object; self.indices=indices or []

class RangeExpr(Node):
    """lower ..< upper  or  lower .. upper"""
    def __init__(self, lower, upper, exclusive=True, line=0):
        Node.__init__(self, line); self.lower=lower; self.upper=upper; self.exclusive=exclusive

class ConditionStmt(Node):
    """Sequence condition marker: `? expr` — not a Boolean value expression."""
    def __init__(self, condition, line=0):
        Node.__init__(self, line); self.condition = condition

class TryStmt(Node):
    """try / etry branches with condition + body."""
    def __init__(self, branches, line=0):
        # branches: list of (cond_or_None, body_stmts)
        Node.__init__(self, line); self.branches=branches





class OutputCallStmt(Node):
    """heavy: text.regex_matches -> count: ..."""
    def __init__(self, callee, target, fields=None, line=0):
        Node.__init__(self, line); self.callee=callee; self.target=target; self.fields=fields or []
