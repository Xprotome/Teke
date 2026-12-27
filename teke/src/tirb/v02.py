#!/usr/bin/env python3
"""TIRB 0.2 experimental Canonical IR v1 encoder/decoder.

Features: per-record-block string pools, zlib-compressed blocks, compact typed-container
preservation encoding, and Operation tags bound to the existing Warband operation profile
plus Teke_Operation_Syntax aliases. This is a research prototype, not a frozen spec.
"""
from __future__ import annotations
import json, struct, zlib, hashlib, gzip, math, base64
from pathlib import Path
from collections import Counter, defaultdict

MAGIC=b'TIRB'; VERSION=2; HEADER_SIZE=44; DIR_SIZE=40
TAG_NULL=0; TAG_FALSE=1; TAG_TRUE=2; TAG_NEGINT=3; TAG_UINT=4; TAG_FLOAT=5
TAG_STRING=6; TAG_BYTES=7; TAG_ARRAY=8; TAG_MAP=9; TAG_STRREF=10
TAG_TYPED=11; TAG_OPERATION=12; TAG_RECORD=13
TUPLE_KIND=0; LIST_KIND=1; DICT_KIND=2
NEG_FLAG=1; THIS_OR_NEXT_FLAG=2
NEG_BIT=0x80000000; THIS_OR_NEXT_BIT=0x40000000; OPCODE_MASK=0x3fffffff
BLOCK_RECORDS=64


def uvar(n:int)->bytes:
    if n<0: raise ValueError(n)
    out=bytearray()
    while n>=128:
        out.append((n&127)|128); n >>= 7
    out.append(n)
    return bytes(out)

def read_uvar(b:memoryview, pos:int):
    n=0; shift=0
    while True:
        if pos>=len(b) or shift>4096: raise ValueError('invalid/truncated UVarInt')
        x=b[pos]; pos+=1; n|=(x&127)<<shift
        if not x&128: return n,pos
        shift+=7

def vint(n:int)->bytes:
    # ZigZag, arbitrary precision.
    return uvar((-n*2-1) if n<0 else n*2)
def read_vint(b,pos):
    z,pos=read_uvar(b,pos); return (-(z//2)-1 if z&1 else z//2),pos

def put_blob(b:bytes)->bytes: return uvar(len(b))+b
def get_blob(m,pos):
    n,pos=read_uvar(m,pos)
    if pos+n>len(m): raise ValueError('truncated blob')
    return bytes(m[pos:pos+n]),pos+n

class Catalogue:
    def __init__(self, root:Path, syntax_path:Path):
        import openpyxl

        # cat_path 走候选列表（新权威路径优先）
        _cat_candidates = []
        try:
            import sys as _sys_cfg
            if str(root / 'teke' / 'src') not in _sys_cfg.path:
                _sys_cfg.path.insert(0, str(root / 'teke' / 'src'))
            from config import get_config as _get_config
            _cfg_cat = _get_config(root, 'paths.catalogue')
            if _cfg_cat:
                _cp = Path(_cfg_cat)
                if not _cp.is_absolute():
                    _cp = root / _cp
                _cat_candidates.append(_cp)
        except Exception:
            pass
        _cat_candidates.append(root / 'teke' / 'catalogue' / 'operations.json.gz')
        _cat_candidates.append(root / 'teke' / 'src' / 'ms' / 'data' / 'operations.json.gz')
        for _cp in _cat_candidates:
            if _cp.is_file():
                self.cat_path = _cp
                break
        else:
            self.cat_path = _cat_candidates[-1]
        # profile_path 已有 fallback，无需改动
        self.profile_path=root/'ir/build/operation_profile_v0.4.json.gz'
        if not self.profile_path.is_file(): self.profile_path=root/'teke/catalogue/operation_profile_v0.4.json.gz'
        self.cat_raw=self.cat_path.read_bytes(); self.profile_raw=self.profile_path.read_bytes()
        self.cat=json.loads(gzip.decompress(self.cat_raw))
        self.profile=json.loads(gzip.decompress(self.profile_raw))
        self.syntax_raw=syntax_path.read_bytes()
        wb=openpyxl.load_workbook(syntax_path,read_only=True,data_only=True)
        try:
            ws=wb['全量细化映射']; rows=ws.iter_rows(values_only=True); headers=next(rows)
            self.syntax={}
            for row in rows:
                if not row or not row[0]: continue
                d=dict(zip(headers,row)); self.syntax[str(d['source_name'])]=d
        finally:
            wb.close()
        self.cat_sha=hashlib.sha256(self.cat_raw).digest()
        self.profile_sha=hashlib.sha256(self.profile_raw).digest()
        self.syntax_sha=hashlib.sha256(self.syntax_raw).digest()
        self.by_alias={}; self.by_code={}
        for d in self.profile['operation_definitions']:
            cname=d['canonical_name']; code=int(d['binding']['numeric_code'])
            aliases=set([cname]+list(d.get('aliases',[])))
            aliases.update(x.get('source_name') for x in d.get('source_records',[]) if x.get('source_name'))
            # Neg/this_or_next are modifier definitions, not ordinary base operations.
            if cname=='neg': continue
            for a in aliases: self.by_alias[a]=(code,cname)
            self.by_code[code]=d
        self.modifier_aliases={'neg','this_or_next'}

    def resolve(self, opcode:str):
        parts=opcode.split('|'); mods=[]
        while parts and parts[0] in self.modifier_aliases:
            mods.append(parts.pop(0))
        base='|'.join(parts)
        hit=self.by_alias.get(base)
        if hit is None: return None
        code,cname=hit
        # Numeric IDs are the profile's native base opcode binding, not Teke syntax IDs.
        flags=(NEG_FLAG if 'neg' in mods else 0)|(THIS_OR_NEXT_FLAG if 'this_or_next' in mods else 0)
        row=self.syntax.get(base,{})
        teke=row.get('teke操作符') or ''
        return code,base,flags,str(teke)


def is_operation(v):
    return isinstance(v,dict) and set(v.keys())=={'opcode','parameters','source_order'} and isinstance(v.get('opcode'),str) and isinstance(v.get('parameters'),list) and isinstance(v.get('source_order'),int)

def typed_container(v):
    return isinstance(v,dict) and v.get('$container') in ('tuple','list','dict') and set(v.keys())=={'$container','items'}

def walk_strings(v, cat:Catalogue, out:Counter):
    if is_operation(v):
        # Opcode spelling is represented in OPCT + compact OPERATION tag.
        walk_strings(v['parameters'],cat,out)
        return
    if typed_container(v):
        kind=v['$container']; items=v['items']
        if kind=='dict': walk_strings(items,cat,out)
        else: walk_strings(items,cat,out)
        return
    if isinstance(v,str): out[v]+=1
    elif isinstance(v,dict):
        for k,x in v.items(): out[k]+=1; walk_strings(x,cat,out)
    elif isinstance(v,list):
        for x in v: walk_strings(x,cat,out)

def build_string_pool(records, cat):
    counts=Counter()
    for r in records: walk_strings(r,cat,counts)
    # Block-local only. Pool only when the exact encoded representation is smaller.
    candidates=[]
    for s,n in counts.items():
        raw=s.encode('utf-8')
        inline=1+len(uvar(len(raw)))+len(raw)
        ref=1+len(uvar(0))
        entry=len(uvar(len(raw)))+len(raw)
        saving=n*(inline-ref)-entry
        if n>=2 and saving>0: candidates.append((s,saving))
    # Deterministic stable order; indices are local to this block.
    strings=sorted(s for s,_ in candidates)
    return strings,{s:i for i,s in enumerate(strings)}

def _wrap_container(kind, items):
    return {'$container': kind, 'items': items}

def _raw_opcode(op, cat):
    hit=cat.resolve(op['opcode'])
    if hit is None: raise ValueError('unmapped opcode '+op['opcode'])
    code,base,flags,teke=hit
    return code | (NEG_BIT if flags&NEG_FLAG else 0) | (THIS_OR_NEXT_BIT if flags&THIS_OR_NEXT_FLAG else 0)

def build_source_alias(record, cat):
    """Return (mode, shape arrays) only when source_record is exactly reconstructable."""
    pres=record.get('preservation')
    if not isinstance(pres,dict) or 'source_record' not in pres: return 0,[]
    raw=pres['source_record']; ident=record.get('identity',{}); ns=ident.get('namespace')
    sem=record.get('semantic',{})
    try:
        if ns=='scripts':
            ops=sem['payload']['body']['operations']
            raw_items=raw['items']; raw_ops=raw_items[1]['items']
            if len(ops)!=len(raw_ops): return 0,[]
            shapes=[]; rebuilt=[]
            for op,item in zip(ops,raw_ops):
                shape=0 if isinstance(item,int) else (1 if item.get('$container')=='tuple' else 2 if item.get('$container')=='list' else 255)
                if shape==255:return 0,[]
                shapes.append(shape); code=_raw_opcode(op,cat)
                vals=[code]+op['parameters']
                rebuilt.append(code if shape==0 else _wrap_container('tuple' if shape==1 else 'list',vals))
            candidate=_wrap_container('tuple',[raw_items[0],_wrap_container(raw_items[1]['$container'],rebuilt)])
            if candidate==raw:return 1,[bytes(shapes)]
        elif ns=='dialogs':
            cond=sem['conditions']; cons=sem['consequences']; raw_items=raw['items']
            raw_cond=raw_items[2]['items']; raw_cons=raw_items[5]['items']
            if len(cond)!=len(raw_cond) or len(cons)!=len(raw_cons): return 0,[]
            shape_sets=[]; rebuilt_sets=[]
            for ops,rawops in ((cond,raw_cond),(cons,raw_cons)):
                shapes=[]; rebuilt=[]
                for op,item in zip(ops,rawops):
                    shape=0 if isinstance(item,int) else (1 if item.get('$container')=='tuple' else 2 if item.get('$container')=='list' else 255)
                    if shape==255:return 0,[]
                    shapes.append(shape); code=_raw_opcode(op,cat); vals=[code]+op['parameters']
                    rebuilt.append(code if shape==0 else _wrap_container('tuple' if shape==1 else 'list',vals))
                shape_sets.append(bytes(shapes)); rebuilt_sets.append(rebuilt)
            candidate=_wrap_container('list',[sem['partner'],sem['input_state']['name'],_wrap_container(raw_items[2]['$container'],rebuilt_sets[0]),sem['text'],sem['output_state']['name'],_wrap_container(raw_items[5]['$container'],rebuilt_sets[1])])
            if candidate==raw:return 2,shape_sets
        elif ns=='strings':
            candidate=_wrap_container('tuple',sem['payload'])
            if candidate==raw:return 3,[]
    except (KeyError,TypeError,ValueError,IndexError):
        return 0,[]
    return 0,[]

def build_source_line_aliases(doc):
    """Find records whose source_record is exactly reconstructable from module source bytes.

    The original bytes remain in META. Only the duplicate per-record text is elided.
    """
    meta_pres=doc.get('preservation',{})
    b64=meta_pres.get('source_bytes_base64') if isinstance(meta_pres,dict) else None
    if not isinstance(b64,str): return set()
    try:
        raw=base64.b64decode(b64.encode('ascii'),validate=True)
        encoding=meta_pres.get('source_encoding') or 'utf-8'
        lines=raw.decode(encoding).splitlines()
    except (ValueError,UnicodeEncodeError,UnicodeDecodeError,LookupError):
        return set()
    records=doc.get('records',[])
    starts=[r.get('preservation',{}).get('source_line') if isinstance(r,dict) and isinstance(r.get('preservation'),dict) else None for r in records]
    eligible=set()
    for i,record in enumerate(records):
        pres=record.get('preservation',{}) if isinstance(record,dict) else {}
        line=pres.get('source_line'); source_record=pres.get('source_record')
        if not isinstance(line,int) or line<1 or not isinstance(source_record,str) or line>len(lines): continue
        next_line=next((n for n in starts[i+1:] if isinstance(n,int) and n>line),len(lines)+1)
        candidate='\n'.join(lines[line-1:next_line-1])
        if candidate==source_record: eligible.add(i)
    return eligible


def hydrate_source_line_aliases(meta, records):
    """Restore mode-4 source_record strings from the preserved module byte snapshot."""
    if not any(isinstance(r,dict) and isinstance(r.get('preservation'),dict) and r['preservation'].get('source_record')=={'$tirb_source_line_ref':True} for r in records): return
    meta_pres=meta.get('preservation',{}) if isinstance(meta,dict) else {}
    b64=meta_pres.get('source_bytes_base64') if isinstance(meta_pres,dict) else None
    if not isinstance(b64,str): raise ValueError('mode-4 Record requires META source_bytes_base64')
    encoding=meta_pres.get('source_encoding') or 'utf-8'
    try: lines=base64.b64decode(b64.encode('ascii'),validate=True).decode(encoding).splitlines()
    except Exception as exc: raise ValueError('cannot decode source bytes for mode-4 Record') from exc
    starts=[r.get('preservation',{}).get('source_line') if isinstance(r,dict) and isinstance(r.get('preservation'),dict) else None for r in records]
    for i,record in enumerate(records):
        pres=record.get('preservation',{}) if isinstance(record,dict) else {}
        marker=pres.get('source_record')
        if marker!={'$tirb_source_line_ref':True}: continue
        line=pres.get('source_line')
        if not isinstance(line,int) or line<1 or line>len(lines): raise ValueError('invalid source_line for mode-4 Record')
        next_line=next((n for n in starts[i+1:] if isinstance(n,int) and n>line),len(lines)+1)
        pres['source_record']='\n'.join(lines[line-1:next_line-1])

def encode_record(record, pool, cat, source_line_alias=False, source_alias=None):
    if source_alias is None:
        mode,shapes=build_source_alias(record,cat)
    else:
        mode,shapes=source_alias
    if mode==0 and source_line_alias:
        mode,shapes=4,[]
    if mode==0:
        return bytes([TAG_RECORD,0])+encode_value(record,pool,cat)
    reduced={k:v for k,v in record.items()}
    reduced_pres=dict(record['preservation']); reduced_pres.pop('source_record',None)
    reduced['preservation']=reduced_pres
    out=bytearray([TAG_RECORD,mode])
    if mode!=4:
        out+=uvar(len(shapes))
        for b in shapes: out+=put_blob(b)
    out+=encode_value(reduced,pool,cat)
    return bytes(out)

def _build_alias_to_code(opct):
    """Build the OPCT alias reverse index, preserving the reader's first-match rule."""
    alias_to_code = {}
    for code, aliases in opct.items():
        for alias, _teke in aliases:
            alias_to_code.setdefault(alias, code)
    return alias_to_code


def rebuild_source_alias(record, mode, shapes, opct, alias_to_code=None):
    if alias_to_code is None:
        alias_to_code = _build_alias_to_code(opct)

    def rawcode(op):
        parts=op['opcode'].split('|'); mods=[]
        while parts and parts[0] in ('neg','this_or_next'): mods.append(parts.pop(0))
        base='|'.join(parts)
        flag=(NEG_BIT if 'neg' in mods else 0)|(THIS_OR_NEXT_BIT if 'this_or_next' in mods else 0)
        code = alias_to_code.get(base)
        if code is None: raise ValueError('OPCT missing alias '+base)
        return code|flag
    def ops_rebuild(ops,shape):
        if len(ops)!=len(shape): raise ValueError('source shape count mismatch')
        out=[]
        for op,k in zip(ops,shape):
            code=rawcode(op); vals=[code]+op['parameters']
            if k==0: out.append(code)
            elif k==1: out.append(_wrap_container('tuple',vals))
            elif k==2: out.append(_wrap_container('list',vals))
            else: raise ValueError('unknown raw operation shape')
        return out
    sem=record['semantic']; ns=record['identity']['namespace']
    if mode==1 and ns=='scripts':
        ops=sem['payload']['body']['operations']
        source=_wrap_container('tuple',[record['identity']['name'],_wrap_container('list',ops_rebuild(ops,shapes[0]))])
    elif mode==2 and ns=='dialogs':
        source=_wrap_container('list',[sem['partner'],sem['input_state']['name'],_wrap_container('list',ops_rebuild(sem['conditions'],shapes[0])),sem['text'],sem['output_state']['name'],_wrap_container('list',ops_rebuild(sem['consequences'],shapes[1]))])
    elif mode==3 and ns=='strings':
        source=_wrap_container('tuple',sem['payload'])
    else: raise ValueError('record alias mode/module mismatch')
    record['preservation']['source_record']=source
    return record

def encode_value(v, pool, cat):
    if v is None:return bytes([TAG_NULL])
    if v is False:return bytes([TAG_FALSE])
    if v is True:return bytes([TAG_TRUE])
    if isinstance(v,int): return bytes([TAG_NEGINT if v<0 else TAG_UINT])+put_blob(abs(v).to_bytes(max(1,(abs(v).bit_length()+7)//8),'little'))
    if isinstance(v,float): return bytes([TAG_FLOAT])+struct.pack('<d',v)
    if isinstance(v,(bytes,bytearray)): return bytes([TAG_BYTES])+put_blob(bytes(v))
    if is_operation(v):
        hit=cat.resolve(v['opcode'])
        if hit is None:
            # Preserve unknown/new operations without requiring a matching Catalogue.
            return bytes([TAG_OPERATION,1])+put_blob(v['opcode'].encode())+uvar(len(v['parameters']))+b''.join(encode_value(x,pool,cat) for x in v['parameters'])+vint(v['source_order'])
        code,base,flags,teke=hit
        return (bytes([TAG_OPERATION,0])+uvar(code)+bytes([flags])+uvar(pool['alias_index'][(code,base)])+
                uvar(len(v['parameters']))+b''.join(encode_value(x,pool,cat) for x in v['parameters'])+vint(v['source_order']))
    if typed_container(v):
        kind={'tuple':TUPLE_KIND,'list':LIST_KIND,'dict':DICT_KIND}[v['$container']]
        items=v['items']
        if kind==DICT_KIND:
            return bytes([TAG_TYPED,kind])+uvar(len(items))+b''.join(encode_value(k,pool,cat)+encode_value(x,pool,cat) for k,x in sorted(items.items(),key=lambda kv:kv[0]))
        return bytes([TAG_TYPED,kind])+uvar(len(items))+b''.join(encode_value(x,pool,cat) for x in items)
    if isinstance(v,str):
        raw=v.encode('utf-8')
        if v in pool['index']: return bytes([TAG_STRREF])+uvar(pool['index'][v])
        return bytes([TAG_STRING])+put_blob(raw)
    if isinstance(v,list): return bytes([TAG_ARRAY])+uvar(len(v))+b''.join(encode_value(x,pool,cat) for x in v)
    if isinstance(v,dict):
        items=sorted(v.items(),key=lambda kv:kv[0])
        return bytes([TAG_MAP])+uvar(len(items))+b''.join(encode_value(k,pool,cat)+encode_value(x,pool,cat) for k,x in items)
    raise TypeError(type(v))

def decode_value(m,pos,pool,opct,alias_to_code=None):
    if alias_to_code is None:
        alias_to_code = _build_alias_to_code(opct)
    if pos>=len(m): raise ValueError('truncated value')
    tag=m[pos]; pos+=1
    if tag==TAG_NULL:return None,pos
    if tag==TAG_FALSE:return False,pos
    if tag==TAG_TRUE:return True,pos
    if tag in (TAG_NEGINT,TAG_UINT):
        b,pos=get_blob(m,pos); n=int.from_bytes(b,'little'); return (-n if tag==TAG_NEGINT else n),pos
    if tag==TAG_FLOAT:
        if pos+8>len(m): raise ValueError('truncated float')
        return struct.unpack_from('<d',m,pos)[0],pos+8
    if tag in (TAG_STRING,TAG_BYTES):
        b,pos=get_blob(m,pos); return (b.decode('utf-8') if tag==TAG_STRING else b),pos
    if tag==TAG_STRREF:
        i,pos=read_uvar(m,pos); return pool[i],pos
    if tag in (TAG_ARRAY,TAG_TYPED):
        kind=None
        if tag==TAG_TYPED:
            if pos>=len(m): raise ValueError('truncated typed container')
            kind=m[pos]; pos+=1
        n,pos=read_uvar(m,pos)
        if tag==TAG_TYPED and kind==DICT_KIND:
            d={}
            for _ in range(n):
                k,pos=decode_value(m,pos,pool,opct,alias_to_code); v,pos=decode_value(m,pos,pool,opct,alias_to_code); d[k]=v
            return {'$container':'dict','items':d},pos
        vals=[]
        for _ in range(n):
            v,pos=decode_value(m,pos,pool,opct,alias_to_code); vals.append(v)
        if tag==TAG_ARRAY:return vals,pos
        return {'$container':'tuple' if kind==TUPLE_KIND else 'list','items':vals},pos
    if tag==TAG_MAP:
        n,pos=read_uvar(m,pos); d={}
        for _ in range(n):
            k,pos=decode_value(m,pos,pool,opct,alias_to_code); v,pos=decode_value(m,pos,pool,opct,alias_to_code); d[k]=v
        return d,pos
    if tag==TAG_RECORD:
        if pos>=len(m): raise ValueError('truncated record tag')
        mode=m[pos]; pos+=1; shapes=[]
        if mode>4: raise ValueError('unknown Record mode')
        if mode in (1,2,3):
            n,pos=read_uvar(m,pos)
            for _ in range(n):
                b,pos=get_blob(m,pos); shapes.append(bytes(b))
        record,pos=decode_value(m,pos,pool,opct,alias_to_code)
        if mode in (1,2,3): record=rebuild_source_alias(record,mode,shapes,opct,alias_to_code)
        elif mode==4:
            record.setdefault('preservation',{})['source_record']={'$tirb_source_line_ref':True}
        return record,pos
    if tag==TAG_OPERATION:
        if pos>=len(m): raise ValueError('truncated operation')
        mode=m[pos]; pos+=1
        if mode==1:
            raw,pos=get_blob(m,pos); opcode=raw.decode('utf-8')
        elif mode==0:
            code,pos=read_uvar(m,pos)
            if pos>=len(m): raise ValueError('truncated operation flags')
            flags=m[pos]; pos+=1
            alias_i,pos=read_uvar(m,pos)
            aliases=opct[code]
            base=aliases[alias_i][0]
            prefix=[]
            if flags&NEG_FLAG: prefix.append('neg')
            if flags&THIS_OR_NEXT_FLAG: prefix.append('this_or_next')
            opcode='|'.join(prefix+[base]) if prefix else base
        else: raise ValueError('unknown operation encoding mode')
        n,pos=read_uvar(m,pos); params=[]
        for _ in range(n):
            x,pos=decode_value(m,pos,pool,opct,alias_to_code); params.append(x)
        order,pos=read_vint(m,pos)
        return {'opcode':opcode,'parameters':params,'source_order':order},pos
    raise ValueError(f'unknown value tag {tag}')


def encode_opct(op_names, cat):
    # Only used definitions/aliases are embedded. Teke spelling is metadata, not identity.
    entries=defaultdict(dict)
    for name in sorted(op_names):
        hit=cat.resolve(name)
        if hit is None: continue
        code,base,flags,teke=hit
        entries[code][base]=teke
    out=bytearray(b'OPC2')
    out+=cat.cat_sha+cat.profile_sha+cat.syntax_sha
    out+=uvar(len(entries))
    for code,aliases in sorted(entries.items()):
        out+=uvar(code)+uvar(len(aliases))
        for base,teke in sorted(aliases.items()):
            out+=put_blob(base.encode())+put_blob(teke.encode())
    return bytes(out),{code:{a:i for i,a in enumerate(sorted(aliases))} for code,aliases in entries.items()}, {code:sorted(aliases.items()) for code,aliases in entries.items()}

def decode_opct(raw):
    m=memoryview(raw)
    if bytes(m[:4])!=b'OPC2': raise ValueError('bad OPCT magic')
    pos=4
    cat_hash=bytes(m[pos:pos+32]); pos+=32
    profile_hash=bytes(m[pos:pos+32]); pos+=32
    syntax_hash=bytes(m[pos:pos+32]); pos+=32
    n,pos=read_uvar(m,pos); out={}
    for _ in range(n):
        code,pos=read_uvar(m,pos); c,pos=read_uvar(m,pos); arr=[]
        for _ in range(c):
            a,pos=get_blob(m,pos); t,pos=get_blob(m,pos); arr.append((a.decode(),t.decode()))
        out[code]=arr
    if pos!=len(m): raise ValueError('OPCT trailing bytes')
    return out,{'catalogue_sha256':cat_hash.hex(),'operation_profile_sha256':profile_hash.hex(),'teke_syntax_sha256':syntax_hash.hex()}

def enc_pool(strings):
    return uvar(len(strings))+b''.join(put_blob(s.encode('utf-8')) for s in strings)
def dec_pool(m,pos=0):
    n,pos=read_uvar(m,pos); out=[]
    for _ in range(n):
        b,pos=get_blob(m,pos); out.append(b.decode('utf-8'))
    return out,pos

# Section Directory format same 40-byte entry as v0.1.
def _meta_to_storage(v):
    """Store Preservation.source_bytes_base64 as raw bytes, losslessly.

    Canonical IR still exposes the original base64 string after decoding.
    """
    if isinstance(v,dict):
        out={}
        for k,x in v.items():
            if k=='source_bytes_base64' and isinstance(x,str):
                try:
                    raw=base64.b64decode(x.encode('ascii'),validate=True)
                    if base64.b64encode(raw).decode('ascii')==x: x=raw
                except (ValueError,UnicodeEncodeError):
                    pass
            else:
                x=_meta_to_storage(x)
            out[k]=x
        return out
    if isinstance(v,list): return [_meta_to_storage(x) for x in v]
    if typed_container(v):
        return {'$container':v['$container'],'items':_meta_to_storage(v['items'])}
    return v

def _meta_from_storage(v):
    if isinstance(v,dict): return {k:(base64.b64encode(x).decode('ascii') if k=='source_bytes_base64' and isinstance(x,(bytes,bytearray)) else _meta_from_storage(x)) for k,x in v.items()}
    if isinstance(v,list): return [_meta_from_storage(x) for x in v]
    if typed_container(v): return {'$container':v['$container'],'items':_meta_from_storage(v['items'])}
    return v


def write_file(doc,path,cat,block_records=BLOCK_RECORDS,compression_level=6):
    records=doc['records']; meta={k:v for k,v in doc.items() if k!='records'}
    source_line_aliases=build_source_line_aliases(doc)
    meta_storage=_meta_to_storage(meta)
    meta_raw=encode_value(meta_storage,{'index':{}},cat)
    # META may contain the complete original TXT source as base64. Compress the
    # section losslessly; Section flag bit 0 identifies zlib, CRC covers stored bytes.
    meta_comp=zlib.compress(meta_raw,9)
    if len(meta_comp)<len(meta_raw): meta_stored=meta_comp; meta_flags=1
    else: meta_stored=meta_raw; meta_flags=0
    all_names=set()
    def find_ops(v):
        if is_operation(v): all_names.add(v['opcode']); find_ops(v['parameters'])
        elif isinstance(v,dict):
            for x in v.values(): find_ops(x)
        elif isinstance(v,list):
            for x in v: find_ops(x)
    find_ops(records)
    opct_raw,alias_indices,opct=encode_opct(all_names,cat)
    global_alias_index={(code,base):i for code,amap in alias_indices.items() for base,i in amap.items()}
    compressed_blocks=[]; bidx=[]; ridx=[]; block_start=0; pooled_entries=0; alias_modes=Counter()
    for bi in range(0,len(records),block_records):
        chunk=records[bi:bi+block_records]
        strings,index=build_string_pool(chunk,cat)
        pooled_entries+=len(strings)
        chunk_aliases=[]
        for ri,_rec in enumerate(chunk,bi):
            source_alias=build_source_alias(_rec,cat)
            chunk_aliases.append(source_alias)
            _mode=source_alias[0]
            if _mode==0 and ri in source_line_aliases: _mode=4
            alias_modes[_mode]+=1
        pool={'strings':strings,'index':index,'alias_index':global_alias_index}
        sp=enc_pool(strings); rec_data=bytearray(); local_idx=[]
        for local_i,rec in enumerate(chunk):
            ri=bi+local_i
            enc=encode_record(rec,pool,cat,ri in source_line_aliases,chunk_aliases[local_i]); local_idx.append((len(rec_data),len(enc))); rec_data.extend(enc)
        raw=sp+bytes(rec_data)
        comp=zlib.compress(raw,compression_level)
        off=sum(len(x) for x in compressed_blocks)
        compressed_blocks.append(comp)
        bidx.append((bi,len(chunk),len(sp),len(raw),off,len(comp),zlib.crc32(raw)&0xffffffff,1))
        for offrec,nrec in local_idx: ridx.append((len(bidx)-1,len(sp)+offrec,nrec,0))
    bidx_raw=b''.join(struct.pack('<IIIIQQII',*x) for x in bidx)
    ridx_raw=b''.join(struct.pack('<IIII',*x) for x in ridx)
    blks_raw=b''.join(compressed_blocks)
    sections=[(b'META',meta_stored,meta_flags,len(meta_raw)),(b'OPCT',opct_raw,0,len(opct_raw)),(b'RIDX',ridx_raw,0,len(ridx_raw)),(b'BIDX',bidx_raw,0,len(bidx_raw)),(b'BLKS',blks_raw,0,len(blks_raw))]
    doff=HEADER_SIZE; dsize=len(sections)*DIR_SIZE; off=doff+dsize; directory=[]; payload=bytearray()
    for name,data,flags,raw_size in sections:
        directory.append(struct.pack('<4sIQQQI',name,flags,off,len(data),raw_size,zlib.crc32(data)&0xffffffff)+b'\0'*4)
        payload.extend(data); off+=len(data)
    fsize=off
    h0=struct.pack('<4sHHIIQQQI',MAGIC,VERSION,HEADER_SIZE,0,len(sections),doff,dsize,fsize,0)
    h=h0[:40]+struct.pack('<I',zlib.crc32(h0[:40])&0xffffffff)
    Path(path).write_bytes(h+b''.join(directory)+payload)
    return {'records':len(records),'bytes':fsize,'blocks':len(bidx),'opcodes_used':len(opct),'pooled_string_entries':pooled_entries,'source_record_alias_modes':dict(alias_modes)}

def read_file(path):
    data=Path(path).read_bytes(); m=memoryview(data)
    if len(data)<HEADER_SIZE: raise ValueError('short header')
    magic,ver,hs,flags,nsec,doff,dsize,fsize,hcrc=struct.unpack_from('<4sHHIIQQQI',m,0)
    if magic!=MAGIC or ver!=VERSION or hs!=HEADER_SIZE or fsize!=len(data): raise ValueError('invalid header')
    if zlib.crc32(m[:40])&0xffffffff!=hcrc: raise ValueError('header CRC mismatch')
    if dsize!=nsec*DIR_SIZE or doff+ dsize>len(data): raise ValueError('invalid directory')
    sections={}
    for i in range(nsec):
        p=doff+i*DIR_SIZE; name,sflags,off,ss,rs,crc,res=struct.unpack_from('<4sIQQQII',m,p)
        if off+ss>len(data): raise ValueError('section out of bounds')
        stored=bytes(m[off:off+ss])
        if zlib.crc32(stored)&0xffffffff!=crc: raise ValueError('section CRC mismatch')
        if sflags & ~1: raise ValueError('unsupported section flags')
        if sflags & 1: raw=zlib.decompress(stored)
        else: raw=stored
        if len(raw)!=rs: raise ValueError('section raw size mismatch')
        sections[name.decode()]=raw
    meta,pos=decode_value(memoryview(sections['META']),0,[],{})
    if pos!=len(sections['META']): raise ValueError('META trailing bytes')
    meta=_meta_from_storage(meta)
    opct,bindings=decode_opct(sections['OPCT'])
    alias_to_code=_build_alias_to_code(opct)
    rm=memoryview(sections['RIDX']); bm=memoryview(sections['BIDX']); blks=memoryview(sections['BLKS'])
    if len(rm)%16 or len(bm)%40: raise ValueError('bad index sizes')
    blocks=[]
    for p in range(0,len(bm),40):
        first,count,pool_len,raw_len,off,stored,crc,codec=struct.unpack_from('<IIIIQQII',bm,p)
        if off+stored>len(blks): raise ValueError('block out of bounds')
        comp=bytes(blks[off:off+stored])
        raw=zlib.decompress(comp) if codec==1 else comp
        if len(raw)!=raw_len or zlib.crc32(raw)&0xffffffff!=crc: raise ValueError('block integrity failure')
        pool,poolpos=dec_pool(memoryview(raw))
        if poolpos!=pool_len: raise ValueError('string pool length mismatch')
        blocks.append((raw,pool,first,count,pool_len))
    records=[]
    for p in range(0,len(rm),16):
        block,off,n,res=struct.unpack_from('<IIII',rm,p)
        raw,pool,first,count,pool_len=blocks[block]
        start=off
        val,pos=decode_value(memoryview(raw),start,start_pool(pool),opct,alias_to_code)
        if pos!=start+n: raise ValueError('record length mismatch')
        records.append(val)
    hydrate_source_line_aliases(meta,records)
    meta['records']=records
    return meta,bindings

def start_pool(strings): return strings


def compare_json(a,b):
    # Python equality treats bool as int; recurse with type checks to catch type loss.
    if type(a) is not type(b): return False
    if isinstance(a,dict): return a.keys()==b.keys() and all(compare_json(a[k],b[k]) for k in a)
    if isinstance(a,list): return len(a)==len(b) and all(compare_json(x,y) for x,y in zip(a,b))
    return a==b

if __name__=='__main__':
    import argparse,sys
    ap=argparse.ArgumentParser(); ap.add_argument('input_dir'); ap.add_argument('output_dir'); ap.add_argument('project_root'); ap.add_argument('syntax_xlsx'); ap.add_argument('--block-records',type=int,default=BLOCK_RECORDS)
    args=ap.parse_args(); inp=Path(args.input_dir); out=Path(args.output_dir); out.mkdir(parents=True,exist_ok=True)
    cat=Catalogue(Path(args.project_root),Path(args.syntax_xlsx)); report=[]
    for p in sorted(inp.glob('*.ir.json')):
        doc=json.loads(p.read_text(encoding='utf-8')); target=out/(p.stem+'.tirb')
        stats=write_file(doc,target,cat,args.block_records)
        decoded,bind=read_file(target)
        if not compare_json(doc,decoded): raise SystemExit('roundtrip mismatch: '+p.name)
        stats.update({'module':doc.get('module_id',p.stem),'json_bytes':p.stat().st_size,'ratio':stats['bytes']/p.stat().st_size,'roundtrip':'PASS','catalogue_binding':bind})
        report.append(stats); print(p.name,stats)
    manifest={'format':'TIRB','format_version':'0.2-experimental','canonical_ir':'v1','block_records':args.block_records,'modules':report,
              'totals':{'modules':len(report),'records':sum(x['records'] for x in report),'json_bytes':sum(x['json_bytes'] for x in report),'tirb_bytes':sum(x['bytes'] for x in report)}}
    (out/'build_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest['totals'],indent=2))
