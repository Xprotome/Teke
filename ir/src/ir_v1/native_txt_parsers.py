# -*- coding: utf-8 -*-
"""Strict parsers for Native TXT formats whose record framing is established
by the matching NVsource process_*.py writers.

All 27 canonical Native module IDs have module-specific readers. Parsing
strictness and semantic normalization are reported separately in the module
registry: opaque compiled payloads and unresolved build indices remain explicit.
"""
from __future__ import annotations

import re
from pathlib import Path

class TXTFormatError(ValueError):
    pass

def _read(path):
    raw = Path(path).read_bytes()
    # The current Native build is ASCII-compatible UTF-8. Do not replace bytes.
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        try: text = raw.decode('cp1252')
        except UnicodeDecodeError as exc: raise TXTFormatError(f'{path}: invalid UTF-8/CP1252') from exc
    return text.splitlines()

def _header_count(lines, label=None):
    if len(lines) < 2:
        raise TXTFormatError('missing header/count')
    start = 0
    version = None
    if label is not None:
        m = re.fullmatch(re.escape(label) + r' version (\d+)', lines[0].strip())
        if not m:
            raise TXTFormatError(f'expected {label} version header')
        version = int(m.group(1)); start = 1
    try:
        count = int(lines[start].strip())
    except (ValueError, IndexError) as exc:
        raise TXTFormatError('invalid record count') from exc
    if count < 0:
        raise TXTFormatError('negative record count')
    return start + 1, count, version

def _identity(module_id, name, index):
    return {'domain': 'native', 'namespace': module_id, 'name': name, 'build_index': index}

def _record(module_id, name, index, payload, line_no, raw_line):
    return {
        'identity': _identity(module_id, name, index),
        'semantic': {'payload': payload},
        'preservation': {
            'source_record': raw_line,
            'source_line': line_no,
            'source_record_index': index,
            'raw_tokens': raw_line.split(),
            'unavailable_fields': [],
            'notes': [],
        },
    }

def _finish(module_id, records, preservation):
    return {'ir_version': '1.0.0', 'module_id': module_id,
            'records': records, 'preservation': preservation}

def _rows(path, label, module_id, parse):
    lines = _read(path)
    pos, count, version = _header_count(lines, label)
    body = lines[pos:]
    # Writers emit exactly one row per record for this family.
    if len(body) != count:
        raise TXTFormatError(f'{path.name}: declared {count} records, found {len(body)} lines')
    out=[]
    for i, line in enumerate(body):
        if not line.strip():
            raise TXTFormatError(f'{path.name}:{pos+i+1}: blank record')
        try: name, payload = parse(line)
        except Exception as exc:
            raise TXTFormatError(f'{path.name}:{pos+i+1}: {exc}') from exc
        if not name: raise TXTFormatError(f'{path.name}:{pos+i+1}: empty identity')
        out.append(_record(module_id, name, i, payload, pos+i+1, line))
    return out, version

def parse_strings(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']
    lines=_read(p); pos,count,version=_header_count(lines,'stringsfile')
    body=lines[pos:]
    if len(body)!=count: raise TXTFormatError(f'strings: declared {count}, found {len(body)}')
    records=[]
    for i,line in enumerate(body):
        m=re.match(r'^(str_[^\s]+)\s(.*)$',line)
        if not m: raise TXTFormatError(f'strings:{pos+i+1}: malformed string row')
        records.append(_record('strings',m.group(1),i,{'text_encoded':m.group(2)},pos+i+1,line))
    return records,version

def parse_skills(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']
    records,version=_rows(p,None,'skills',lambda line: _parse_skill(line))
    return records,version

def _parse_skill(line):
    parts=line.split(None,4)
    if len(parts)!=5: raise ValueError('expected id name attribute max_level description')
    ident,name,attribute,max_level,desc=parts
    if not ident.startswith('skl_'): raise ValueError('expected skl_ identity')
    return ident, {'display_name_encoded':name,'attribute_code':int(attribute),'max_level':int(max_level),'description_encoded':desc}

def parse_quests(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']
    lines=_read(p);pos,count,version=_header_count(lines,'questsfile')
    body=lines[pos:]
    if len(body)!=count: raise TXTFormatError(f'quests: declared {count}, found {len(body)}')
    records=[]
    for i,line in enumerate(body):
        parts=line.split(None,3)
        if len(parts)<4: raise TXTFormatError(f'quests:{pos+i+1}: expected id name flags description')
        ident,name,flags,desc=parts
        if not ident.startswith('qst_'): raise TXTFormatError(f'quests:{pos+i+1}: expected qst_ identity')
        try: flags=int(flags)
        except ValueError as exc: raise TXTFormatError(f'quests:{pos+i+1}: invalid flags') from exc
        records.append(_record('quests',ident,i,{'display_name_encoded':name,'flags':flags,'description_encoded':desc},pos+i+1,line))
    return records,version

def parse_info_pages(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']
    lines=_read(p);pos,count,version=_header_count(lines,'infopagesfile')
    body=lines[pos:]
    if len(body)!=count: raise TXTFormatError(f'info_pages: declared {count}, found {len(body)}')
    records=[]
    for i,line in enumerate(body):
        parts=line.split(None,2)
        if len(parts)!=3: raise TXTFormatError(f'info_pages:{pos+i+1}: expected id title text')
        ident,title,bodytxt=parts
        if not ident.startswith('ip_'): raise TXTFormatError(f'info_pages:{pos+i+1}: expected ip_ identity')
        records.append(_record('info_pages',ident,i,{'title_encoded':title,'text_encoded':bodytxt},pos+i+1,line))
    return records,version

def parse_tracks(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']
    lines=_read(p);pos,count,version=_header_count(lines)
    body=lines[pos:]
    if len(body)!=count: raise TXTFormatError(f'tracks: declared {count}, found {len(body)}')
    records=[]
    for i,line in enumerate(body):
        parts=line.split()
        if len(parts)!=3: raise TXTFormatError(f'tracks:{pos+i+1}: expected filename flags flags_or')
        filename,a,b=parts
        try: a=int(a);b=int(b)
        except ValueError as exc: raise TXTFormatError(f'tracks:{pos+i+1}: invalid flags') from exc
        # Track name is not serialized in music.txt; filename is the only stable
        # available identity, so preserve that limitation explicitly.
        records.append(_record('tracks',filename,i,{'filename':filename,'flags':a,'compiled_flags':b},pos+i+1,line))
        records[-1]['preservation']['unavailable_fields']=['source_track_identifier']
        records[-1]['preservation']['notes']=['music.txt does not serialize the module_music track identifier']
    return records,version

def parse_meshes(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']
    lines=_read(p);pos,count,version=_header_count(lines)
    body=lines[pos:]
    if len(body)!=count: raise TXTFormatError(f'meshes: declared {count}, found {len(body)}')
    records=[]
    for i,line in enumerate(body):
        parts=line.split()
        if len(parts)!=12: raise TXTFormatError(f'meshes:{pos+i+1}: expected 12 fields, got {len(parts)}')
        ident,flags,resource,*nums=parts
        try: flags=int(flags); values=[float(x) for x in nums]
        except ValueError as exc: raise TXTFormatError(f'meshes:{pos+i+1}: invalid numeric field') from exc
        if not ident.startswith('mesh_'): raise TXTFormatError(f'meshes:{pos+i+1}: expected mesh_ identity')
        records.append(_record('meshes',ident,i,{'flags':flags,'resource_name':resource,'transform_values':values},pos+i+1,line))
    return records,version

def parse_factions(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'factionsfile')
    tokens=[]
    for line_no,line in enumerate(lines[pos:],start=pos+1):
        for token in line.split(): tokens.append((token,line_no))
    cursor=0; records=[]
    def take(label):
        nonlocal cursor
        if cursor>=len(tokens): raise TXTFormatError(f'factions: truncated while reading {label}')
        value,line_no=tokens[cursor]; cursor+=1; return value,line_no
    for i in range(count):
        ident,line_no=take('identity'); name,_=take('name'); flags_s,_=take('flags'); color_s,_=take('color')
        if not ident.startswith('fac_'): raise TXTFormatError(f'factions:{line_no}: expected fac_ identity')
        try: flags=int(flags_s); color=int(color_s)
        except ValueError as exc: raise TXTFormatError(f'factions:{line_no}: invalid flags/color') from exc
        relations=[]
        for j in range(count):
            value,_=take('relation')
            try: relations.append(float(value))
            except ValueError as exc: raise TXTFormatError(f'factions:{line_no}: invalid relation value') from exc
        rank_count_s,_=take('rank count')
        try: rank_count=int(rank_count_s)
        except ValueError as exc: raise TXTFormatError(f'factions:{line_no}: invalid rank count') from exc
        if rank_count<0: raise TXTFormatError(f'factions:{line_no}: negative rank count')
        ranks=[take('rank')[0] for _ in range(rank_count)]
        raw_tokens=[ident,name,flags_s,color_s]+[str(x) for x in relations]+[rank_count_s]+ranks
        records.append(_record('factions',ident,i,{'display_name_encoded':name,'flags':flags,'color':color,'relations':relations,'ranks_encoded':ranks},line_no,' '.join(raw_tokens)))
        records[-1]['preservation']['raw_tokens']=raw_tokens
    if cursor!=len(tokens): raise TXTFormatError(f'factions: {len(tokens)-cursor} trailing tokens after {count} records')
    return records,version

def parse_sounds(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos, sample_count, version = _header_count(lines,'soundsfile')
    if version != 3: raise TXTFormatError(f'sounds: unsupported version {version}')
    if pos+sample_count >= len(lines): raise TXTFormatError('sounds: truncated sample table')
    samples=[]
    for i,line in enumerate(lines[pos:pos+sample_count]):
        parts=line.split()
        if len(parts)!=2: raise TXTFormatError(f'sounds:{pos+i+1}: malformed sample row')
        try: flags=int(parts[1])
        except ValueError as exc: raise TXTFormatError(f'sounds:{pos+i+1}: invalid sample flags') from exc
        samples.append({'filename':parts[0],'flags':flags})
    pos2=pos+sample_count
    try: sound_count=int(lines[pos2].strip())
    except (ValueError,IndexError) as exc: raise TXTFormatError('sounds: missing sound count') from exc
    body=lines[pos2+1:]
    if len(body)!=sound_count: raise TXTFormatError(f'sounds: declared {sound_count} sounds, found {len(body)} rows')
    records=[]
    for i,line in enumerate(body):
        parts=line.split()
        if len(parts)<3: raise TXTFormatError(f'sounds:{pos2+i+2}: malformed sound row')
        ident=parts[0];
        try: flags=int(parts[1]); n=int(parts[2])
        except ValueError as exc: raise TXTFormatError(f'sounds:{pos2+i+2}: invalid sound header') from exc
        tail=parts[3:]
        if len(tail)!=2*n: raise TXTFormatError(f'sounds:{pos2+i+2}: sample pair count mismatch')
        pairs=[]
        for j in range(n):
            try: pairs.append({'sample_index':int(tail[2*j]),'sample_flags':int(tail[2*j+1])})
            except ValueError as exc: raise TXTFormatError(f'sounds:{pos2+i+2}: invalid sample pair') from exc
        if not ident.startswith('snd_'): raise TXTFormatError(f'sounds:{pos2+i+2}: expected snd_ identity')
        records.append(_record('sounds',ident,i,{'flags':flags,'samples':pairs},pos2+i+2,line))
    return records,version, samples

PARSERS = {
    'strings': parse_strings,
    'skills': parse_skills,
    'quests': parse_quests,
    'info_pages': parse_info_pages,
    'tracks': parse_tracks,
    'meshes': parse_meshes,
    'sounds': parse_sounds,
    'factions': parse_factions,
}

def _number(token, where, integer=False):
    try:
        value = int(token) if integer else float(token)
    except ValueError as exc:
        raise TXTFormatError('%s: invalid %s value %r' % (where, 'integer' if integer else 'numeric', token)) from exc
    return value

def parse_postfx_params(module_dir, entry):
    """Parse the fixed-width postfx writer format (1 header + 2 ints + 12 floats)."""
    p = Path(module_dir) / entry['txt_file']
    lines = _read(p)
    pos, count, version = _header_count(lines, 'postfx_paramsfile')
    if version != 1:
        raise TXTFormatError('postfx_params: unsupported format version %r' % version)
    body = lines[pos:]
    if len(body) != count:
        raise TXTFormatError('postfx_params: declared %d records, found %d lines' % (count, len(body)))
    records=[]
    for i, line in enumerate(body):
        parts=line.split()
        if len(parts) != 15:
            raise TXTFormatError('postfx_params:%d: expected 15 tokens, found %d' % (pos+i+1, len(parts)))
        ident=parts[0]
        if not ident.startswith('pfx_'):
            raise TXTFormatError('postfx_params:%d: expected pfx_ identity' % (pos+i+1))
        payload={
            'flags': _number(parts[1], 'postfx flags', True),
            'tonemap_operator': _number(parts[2], 'postfx tonemap operator', True),
            'parameter_groups': [
                [_number(x, 'postfx parameter') for x in parts[3:7]],
                [_number(x, 'postfx parameter') for x in parts[7:11]],
                [_number(x, 'postfx parameter') for x in parts[11:15]],
            ],
        }
        records.append(_record('postfx_params', ident, i, payload, pos+i+1, line))
    return records, version

def parse_particle_systems(module_dir, entry):
    """Parse process_particle_sys.py's fixed eight-line record layout."""
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'particle_systemsfile')
    if version != 1:
        raise TXTFormatError('particle_systems: unsupported format version %r' % version)
    expected=count*8
    body=lines[pos:]
    if len(body) != expected:
        raise TXTFormatError('particle_systems: expected %d record lines (%d x 8), found %d' % (expected,count,len(body)))
    records=[]
    key_names=('alpha','red','green','blue','scale')
    for i in range(count):
        base=i*8; chunk=body[base:base+8]; line_no=pos+base+1
        h=chunk[0].split()
        if len(h)!=9: raise TXTFormatError('particle_systems:%d: expected 9 header tokens, found %d' % (line_no,len(h)))
        ident, flags_s, mesh, n_s, life_s, damping_s, gravity_s, turb_size_s, turb_weight_s=h
        if not ident.startswith('psys_'): raise TXTFormatError('particle_systems:%d: expected psys_ identity' % line_no)
        flags=_number(flags_s,'particle flags',True); n=_number(n_s,'particle count',True)
        if n<0: raise TXTFormatError('particle_systems:%d: negative particle count' % line_no)
        keys={}
        for j,key_name in enumerate(key_names, start=1):
            vals=chunk[j].split()
            if len(vals)!=4: raise TXTFormatError('particle_systems:%d: %s key row must have four numbers' % (line_no+j,key_name))
            keys[key_name]=[[_number(vals[0],'key time'),_number(vals[1],'key value')],[_number(vals[2],'key time'),_number(vals[3],'key value')]]
        emit=chunk[6].split()
        if len(emit)!=7: raise TXTFormatError('particle_systems:%d: emission row must have seven numbers' % (line_no+6))
        angular=chunk[7].split()
        if len(angular)!=2: raise TXTFormatError('particle_systems:%d: angular row must have two numbers' % (line_no+7))
        payload={
            'flags':flags,'mesh':mesh,'particle_count':n,
            'lifetime':_number(life_s,'lifetime'),'damping':_number(damping_s,'damping'),
            'gravity':_number(gravity_s,'gravity'),'turbulence_size':_number(turb_size_s,'turbulence size'),
            'turbulence_weight':_number(turb_weight_s,'turbulence weight'),
            'color_scale_keys':keys,
            'emission_box_size':[_number(x,'emission box') for x in emit[0:3]],
            'emission_velocity':[_number(x,'emission velocity') for x in emit[3:6]],
            'emission_randomness':_number(emit[6],'emission randomness'),
            'angular_speed':_number(angular[0],'angular speed'),
            'angular_damping':_number(angular[1],'angular damping'),
        }
        raw='\n'.join(chunk)
        rec=_record('particle_systems',ident,i,payload,line_no,raw)
        rec['preservation']['raw_tokens']=[t for row in chunk for t in row.split()]
        rec['preservation']['format_hints']={'angular_style':'compact' if angular == ['0.0','0.0'] else 'fixed6'}
        records.append(rec)
    return records,version

PARSERS.update({
    'postfx_params': parse_postfx_params,
    'particle_systems': parse_particle_systems,
})


# ---- Additional strict readers (Batch 3) ----

class _Cursor:
    def __init__(self, tokens, where): self.tokens=list(tokens); self.i=0; self.where=where
    def take(self, label):
        if self.i >= len(self.tokens): raise TXTFormatError('%s: truncated while reading %s' % (self.where,label))
        x=self.tokens[self.i]; self.i+=1; return x
    def integer(self,label):
        x=self.take(label)
        try: return int(x)
        except ValueError as e: raise TXTFormatError('%s: invalid integer for %s: %r' % (self.where,label,x)) from e
    def number(self,label):
        x=self.take(label)
        try: return float(x)
        except ValueError as e: raise TXTFormatError('%s: invalid number for %s: %r' % (self.where,label,x)) from e
    def peek(self): return self.tokens[self.i] if self.i < len(self.tokens) else None
    def done(self): return self.i == len(self.tokens)
    def remaining(self): return len(self.tokens)-self.i


def _parse_operation_block(cur, label):
    # Share the authoritative opcode + modifier decoder with MS-origin IR.
    # This guarantees the two source paths use the same canonical operation identity.
    from .ms_to_ir import opcode_name
    count=cur.integer(label+' operation count')
    if count < 0 or count > 100000: raise TXTFormatError('%s: unreasonable operation count %d' % (label,count))
    out=[]
    for order in range(count):
        raw_opcode=cur.integer(label+' opcode')
        argc=cur.integer(label+' parameter count')
        if argc < 0 or argc > 256: raise TXTFormatError('%s: invalid parameter count %d' % (label,argc))
        params=[]
        for j in range(argc):
            token=cur.take(label+' parameter')
            try: value=int(token)
            except ValueError:
                try: value=float(token)
                except ValueError: value=token
            params.append(value)
        opname=opcode_name(raw_opcode)
        out.append({'opcode':opname,'parameters':params,'source_order':order})
    return out


def parse_simple_triggers(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'simple_triggers_file')
    body=[(n,l) for n,l in enumerate(lines[pos:],start=pos+1) if l.strip()]
    if len(body)!=count: raise TXTFormatError('simple_triggers: declared %d records, found %d nonblank rows' % (count,len(body)))
    records=[]
    for i,(line_no,line) in enumerate(body):
        cur=_Cursor(line.split(),'simple_triggers:%d'%line_no)
        interval=cur.number('interval')
        operations=_parse_operation_block(cur,'simple trigger')
        if not cur.done(): raise TXTFormatError('simple_triggers:%d: %d trailing tokens' % (line_no,cur.remaining()))
        records.append({'identity':_identity('simple_triggers','simple_trigger_%04d'%i,i),'semantic':{'interval':interval,'operations':operations},
                        'preservation':{'source_record':line,'source_line':line_no,'source_record_index':i,'raw_tokens':line.split(),'unavailable_fields':[],'notes':['Operation operands are preserved as compiled numeric values; symbolic decoding requires matching build sidecars.']}})
    return records,version


def parse_triggers(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'triggersfile')
    body=[(n,l) for n,l in enumerate(lines[pos:],start=pos+1) if l.strip()]
    if len(body)!=count: raise TXTFormatError('triggers: declared %d records, found %d nonblank rows' % (count,len(body)))
    records=[]
    for i,(line_no,line) in enumerate(body):
        cur=_Cursor(line.split(),'triggers:%d'%line_no)
        check=cur.number('check interval'); delay=cur.number('delay'); rearm=cur.number('rearm interval')
        conditions=_parse_operation_block(cur,'trigger conditions')
        consequences=_parse_operation_block(cur,'trigger consequences')
        if not cur.done(): raise TXTFormatError('triggers:%d: %d trailing tokens' % (line_no,cur.remaining()))
        records.append({'identity':_identity('triggers','trigger_%04d'%i,i),'semantic':{'check_interval':check,'delay':delay,'rearm_interval':rearm,'conditions':conditions,'consequences':consequences},
                        'preservation':{'source_record':line,'source_line':line_no,'source_record_index':i,'raw_tokens':line.split(),'unavailable_fields':[],'notes':['Compiled operation operands retained; symbolic resource/variable decoding is a separate binding pass.']}})
    return records,version


def _payload_record(module_id, ident, index, line_no, raw, payload, notes=None, unavailable=None):
    return {'identity':_identity(module_id,ident,index),'semantic':{'payload':payload},
            'preservation':{'source_record':raw,'source_line':line_no,'source_record_index':index,'raw_tokens':raw.split(),
                            'unavailable_fields':unavailable or [],'notes':notes or []}}


def parse_map_icons(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'map_icons_file')
    tokens=[]
    for ln,line in enumerate(lines[pos:],start=pos+1):
        for token in line.split(): tokens.append((token,ln))
    cur=_Cursor([x[0] for x in tokens],'map_icons'); records=[]
    for i in range(count):
        begin=cur.i
        ident=cur.take('id'); flags=cur.integer('flags'); mesh=cur.take('mesh'); scale=cur.number('scale'); frame=cur.integer('frame')
        offset_tokens = [cur.take('offset x'), cur.take('offset y'), cur.take('offset z')]
        try: x, y, z = [float(value) for value in offset_tokens]
        except ValueError as exc: raise TXTFormatError('map_icons: invalid offset numeric value') from exc
        zero_style = ['integer' if token in ('0', '-0') else 'decimal' for token in offset_tokens]
        ntr=cur.integer('map icon trigger count')
        if ntr<0 or ntr>100000: raise TXTFormatError('map_icons: invalid trigger count')
        triggers=[]
        for ti in range(ntr):
            interval=cur.number('map icon trigger interval'); ops=_parse_operation_block(cur,'map icon trigger')
            triggers.append({'interval':interval,'operations':ops})
        raw_tokens=cur.tokens[begin:cur.i]; line_no=tokens[begin][1]
        records.append(_payload_record('map_icons',ident,i,line_no,' '.join(raw_tokens),{'flags':flags,'mesh':mesh,'scale':scale,'frame':frame,'offset':[x,y,z],'triggers':triggers}))
        records[-1]['preservation']['raw_tokens']=raw_tokens
        records[-1]['preservation']['format_hints']={'offset_zero_style':zero_style}
    if not cur.done(): raise TXTFormatError('map_icons: %d trailing tokens after %d records' % (cur.remaining(),count))
    return records,version


def parse_party_templates(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'partytemplatesfile')
    body=[(n,l) for n,l in enumerate(lines[pos:],start=pos+1) if l.strip()]
    if len(body)!=count: raise TXTFormatError('party_templates: declared %d records, found %d rows' % (count,len(body)))
    records=[]
    for i,(ln,line) in enumerate(body):
        c=_Cursor(line.split(),'party_templates:%d'%ln)
        ident=c.take('id'); name=c.take('name'); flags=c.integer('flags'); menu=c.integer('menu'); faction=c.integer('faction'); personality=c.integer('personality')
        members=[]
        for j in range(6):
            troop=c.integer('member %d troop'%j)
            if troop == -1:
                members.append({'troop_index':-1,'number':0,'flags':0,'upgrade_troop_index':-1})
            else:
                number=c.integer('member %d number'%j); member_flags=c.integer('member %d flags'%j); upgrade=c.integer('member %d upgrade'%j)
                members.append({'troop_index':troop,'number':number,'flags':member_flags,'upgrade_troop_index':upgrade})
        if not c.done(): raise TXTFormatError('party_templates:%d: trailing tokens' % ln)
        records.append(_payload_record('party_templates',ident,i,ln,line,{'display_name_encoded':name,'flags':flags,'menu':menu,'faction_index':faction,'personality':personality,'members':members},
                       notes=['TXT stores troop references as build indices; resolve against matching troops.txt before semantic identity comparison.']))
    return records,version


def parse_tableaus(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines)
    body=[(n,l) for n,l in enumerate(lines[pos:],start=pos+1) if l.strip()]
    if len(body)!=count: raise TXTFormatError('tableaus: declared %d records, found %d rows' % (count,len(body)))
    records=[]
    for i,(ln,line) in enumerate(body):
        toks=line.split()
        if len(toks)<2 or not toks[0].startswith('tab_'): raise TXTFormatError('tableaus:%d: expected tab_ record and payload' % ln)
        ident=toks[0]
        # Tableau records contain an opaque operation program. Keep all tokens
        # in order until the dedicated tableau operation decoder is implemented.
        payload={'compiled_tokens':toks[1:]}
        records.append(_payload_record('tableaus',ident,i,ln,line,payload,
            notes=['Tableau header and compiled token stream are losslessly preserved; operation-level semantic decoding remains pending.']))
    return records,version


def parse_animations(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    if not lines: raise TXTFormatError('animations: empty file')
    try: code_count=int(lines[0].strip())
    except ValueError as e: raise TXTFormatError('animations: invalid action-code count') from e
    if code_count<0: raise TXTFormatError('animations: negative action-code count')
    i=1; records=[]; slots=0; seen=set()
    while i<len(lines):
        line_no=i+1; line=lines[i]; i+=1
        if not line.strip(): continue
        toks=line.split()
        if len(toks)!=4: raise TXTFormatError('animations:%d: expected name flags priority frame_count' % line_no)
        ident=toks[0]
        try: flags=int(toks[1]); priority=int(toks[2]); frame_count=int(toks[3])
        except ValueError as e: raise TXTFormatError('animations:%d: invalid header integer' % line_no) from e
        if frame_count<0: raise TXTFormatError('animations:%d: negative frame count' % line_no)
        frames=[]; frame_source_lines=[]; frame_hints=[]
        for j in range(frame_count):
            while i<len(lines) and not lines[i].strip(): i+=1
            if i>=len(lines): raise TXTFormatError('animations:%d: truncated frame list' % line_no)
            row_no=i+1; row=lines[i]; i+=1; frame_source_lines.append(row); ft=row.split()
            if len(ft)!=10: raise TXTFormatError('animations:%d: expected 10 frame fields, got %d' % (row_no,len(ft)))
            try:
                frame={'duration':float(ft[0]),'animation_name':ft[1],'start_frame':int(ft[2]),'end_frame':int(ft[3]),'flags':int(ft[4]),'blend_in':int(ft[5]),'offset':[float(ft[6]),float(ft[7]),float(ft[8])],'weight':float(ft[9])}
            except ValueError as e: raise TXTFormatError('animations:%d: invalid frame value' % row_no) from e
            frames.append(frame)
            frame_hints.append({'offset_style':'compact' if ft[6:9] == ['0.0','0.0','0.0'] else 'fixed6','weight_style':'compact' if ft[9] == '0.0' else 'fixed6'})
        if ident=='none':
            # Processor emits explicit empty placeholders for unused action codes.
            records.append(_payload_record('animations','none_slot_%04d'%slots,slots,line_no,'\n'.join([line]+frame_source_lines),{'flags':flags,'priority':priority,'frames':[]},notes=['Synthetic placeholder emitted by process_animations.py for an unused action code.']))
        else:
            if ident in seen: raise TXTFormatError('animations:%d: duplicate action code %s' % (line_no,ident))
            seen.add(ident)
            records.append(_payload_record('animations',ident,slots,line_no,'\n'.join([line]+frame_source_lines),{'flags':flags,'priority':priority,'frames':frames}))
            records[-1]['preservation']['format_hints']={'frame_styles':frame_hints}
        slots+=1
    if slots!=code_count: raise TXTFormatError('animations: header declares %d action codes, parsed %d slots' % (code_count,slots))
    return records, None


def parse_skins(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'skins_file')
    i=pos; records=[]
    current_skin_raw=[]
    def row(label):
        nonlocal i
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): raise TXTFormatError('skins: truncated while reading '+label)
        n=i+1; s=lines[i]; i+=1
        current_skin_raw.append(s)
        return n,s.split(),s
    def read_count_row(label):
        n,t,s=row(label)
        if not t: raise TXTFormatError('skins:%d: missing count for %s' % (n,label))
        try:v=int(t[0])
        except ValueError as e: raise TXTFormatError('skins:%d: invalid %s count' % (n,label)) from e
        if v<0 or v>100000: raise TXTFormatError('skins:%d: unreasonable %s count' % (n,label))
        return n,v,t[1:],s
    def read_count(label):
        n,t,s=row(label)
        if len(t)!=1: raise TXTFormatError('skins:%d: expected one count token for %s' % (n,label))
        try: v=int(t[0])
        except ValueError as e: raise TXTFormatError('skins:%d: invalid %s count' % (n,label)) from e
        if v<0 or v>100000: raise TXTFormatError('skins:%d: unreasonable %s count' % (n,label))
        return v
    for idx in range(count):
        current_skin_raw.clear()
        ln,h,raw=row('skin header')
        if len(h)!=2: raise TXTFormatError('skins:%d: expected skin name and flags' % ln)
        ident=h[0]
        try: flags=int(h[1])
        except ValueError as e: raise TXTFormatError('skins:%d: invalid flags' % ln) from e
        _,body,_=row('body meshes')
        if len(body)!=3: raise TXTFormatError('skins:%d: expected body/calf/hand meshes' % i)
        _,head,_=row('head and face keys')
        if len(head)<2: raise TXTFormatError('skins:%d: malformed head/face key row' % i)
        head_mesh=head[0]
        try:nkeys=int(head[1])
        except ValueError as e: raise TXTFormatError('skins:%d: invalid face key count' % i) from e
        if len(head)!=2+nkeys*6: raise TXTFormatError('skins:%d: face key count/token mismatch' % i)
        face_keys=[]
        for k in range(nkeys):
            x=head[2+k*6:8+k*6]
            try: face_keys.append({'id':x[0],'min':int(x[1]),'max':int(x[2]),'min_value':float(x[3]),'max_value':float(x[4]),'label_encoded':x[5]})
            except ValueError as e: raise TXTFormatError('skins:%d: invalid face key' % i) from e
        nhair=read_count('hair meshes'); _,hair,_=row('hair mesh names')
        if len(hair)!=nhair: raise TXTFormatError('skins:%d: hair mesh count mismatch' % i)
        nbeard=read_count('beard meshes'); beard=[]
        for _ in range(nbeard):
            _,bt,_=row('beard mesh')
            if len(bt)!=1: raise TXTFormatError('skins:%d: malformed beard mesh' % i)
            beard.append(bt[0])
        texture_sets=[]
        for label in ('hair textures','beard textures'):
            _,n,t,_=read_count_row(label)
            if len(t)!=n: raise TXTFormatError('skins:%d: %s count mismatch' % (i,label))
            texture_sets.append(t)
        _,nface,ft,_=read_count_row('face textures'); j=0; face_textures=[]
        for _ in range(nface):
            if j+4>len(ft): raise TXTFormatError('skins:%d: truncated face texture tuple' % i)
            tex,color,nmat,ncolor=ft[j:j+4]; j+=4
            try: color=int(color); nmat=int(nmat); ncolor=int(ncolor)
            except ValueError as e: raise TXTFormatError('skins:%d: invalid face texture counts' % i) from e
            if j+nmat+ncolor>len(ft): raise TXTFormatError('skins:%d: truncated face texture values' % i)
            mats=ft[j:j+nmat]; j+=nmat
            try: colors=[int(x) for x in ft[j:j+ncolor]]
            except ValueError as e: raise TXTFormatError('skins:%d: invalid face texture color' % i) from e
            j+=ncolor; face_textures.append({'texture':tex,'color':color,'hair_materials':mats,'hair_colors':colors})
        if j!=len(ft): raise TXTFormatError('skins:%d: trailing face texture tokens' % i)
        _,nvoices,vt,_=read_count_row('voices')
        if len(vt)!=2*nvoices: raise TXTFormatError('skins:%d: voice count mismatch' % i)
        voices=[]
        for k in range(nvoices):
            try: voices.append({'id':int(vt[2*k]),'name':vt[2*k+1]})
            except ValueError as e: raise TXTFormatError('skins:%d: invalid voice id' % i) from e
        _,sk,_=row('skeleton and scale')
        if len(sk)!=2: raise TXTFormatError('skins:%d: malformed skeleton/scale' % i)
        try: scale=float(sk[1])
        except ValueError as e: raise TXTFormatError('skins:%d: invalid scale' % i) from e
        _,blood,_=row('blood particles')
        if len(blood)!=2: raise TXTFormatError('skins:%d: malformed blood particle row' % i)
        try: blood=[int(x) for x in blood]
        except ValueError as e: raise TXTFormatError('skins:%d: invalid blood particle index' % i) from e
        nconstraints=read_count('constraints'); constraints=[]
        for _ in range(nconstraints):
            _,ct,_=row('constraint')
            if len(ct)<3: raise TXTFormatError('skins:%d: malformed constraint' % i)
            try: duration=float(ct[0]); ctype=int(ct[1]); pairs=int(ct[2])
            except ValueError as e: raise TXTFormatError('skins:%d: invalid constraint header' % i) from e
            if len(ct)!=3+pairs*2: raise TXTFormatError('skins:%d: constraint pair count mismatch' % i)
            vals=[]
            for z in range(pairs):
                try: vals.append([float(ct[3+2*z]),int(ct[4+2*z])])
                except ValueError as e: raise TXTFormatError('skins:%d: invalid constraint pair' % i) from e
            constraints.append({'duration':duration,'type':ctype,'pairs':vals})
        payload={'flags':flags,'body_meshes':body,'head_mesh':head_mesh,'face_keys':face_keys,'hair_meshes':hair,'beard_meshes':beard,'hair_textures':texture_sets[0],'beard_textures':texture_sets[1],'face_textures':face_textures,'voices':voices,'skeleton':sk[0],'scale':scale,'blood_particles':blood,'constraints':constraints}
        records.append(_payload_record('skins',ident,idx,ln,'\n'.join(current_skin_raw),payload))
        records[-1]['preservation']['raw_tokens']=[t for row_text in current_skin_raw for t in row_text.split()]
    if len([x for x in lines[i:] if x.strip()])>0: raise TXTFormatError('skins: trailing nonblank data after declared records')
    return records,version

PARSERS.update({
    'simple_triggers': parse_simple_triggers,
    'triggers': parse_triggers,
    'map_icons': parse_map_icons,
    'party_templates': parse_party_templates,
    'tableaus': parse_tableaus,
    'animations': parse_animations,
    'skins': parse_skins,
})


# ---- Additional structured readers (Batch 4) ----

def _ref(namespace, name, index=None):
    return {'domain':'native','namespace':namespace,'name':str(name),'build_index':index}

def _simple_trigger_group(cur, label):
    n=cur.integer(label+' count')
    if n<0 or n>100000: raise TXTFormatError('%s: invalid trigger count %d' % (label,n))
    out=[]
    for i in range(n):
        interval=cur.number(label+' interval')
        ops=_parse_operation_block(cur,label+' operations')
        out.append({'interval':interval,'operations':ops})
    return out

def parse_presentations(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'presentationsfile')
    tokens=[]
    for ln,line in enumerate(lines[pos:],start=pos+1):
        for token in line.split(): tokens.append((token,ln))
    c=_Cursor([x[0] for x in tokens],'presentations'); records=[]
    for i in range(count):
        begin=c.i; ident=c.take('presentation id'); flags=c.integer('flags'); mesh=c.integer('background mesh index')
        triggers=_simple_trigger_group(c,'presentation triggers')
        raw_tokens=c.tokens[begin:c.i]; ln=tokens[begin][1]
        records.append({'semantic':{'id':_ref('presentations',ident,i),'flags':flags,'background_mesh':_ref('meshes','compiled-index-%d'%mesh,mesh),'triggers':triggers},
            'preservation':{'source_record':' '.join(raw_tokens),'source_line':ln,'source_record_index':i,'raw_tokens':raw_tokens,'unavailable_fields':[],'notes':['background_mesh is a compiled resource index; resolve through matching build resource tables for stable resource identity.']}})
    if not c.done(): raise TXTFormatError('presentations: %d trailing tokens after %d records' % (c.remaining(),count))
    return records,version


def parse_scene_props(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'scene_propsfile')
    tokens=[]
    for ln,line in enumerate(lines[pos:],start=pos+1):
        for token in line.split(): tokens.append((token,ln))
    c=_Cursor([x[0] for x in tokens],'scene_props'); records=[]
    for i in range(count):
        begin=c.i; ident=c.take('id'); flags=c.integer('flags'); hitpoints=c.integer('hitpoints'); name=c.take('name'); mesh=c.take('mesh')
        triggers=_simple_trigger_group(c,'scene prop triggers')
        raw_tokens=c.tokens[begin:c.i]; ln=tokens[begin][1]
        records.append(_payload_record('scene_props',ident,i,ln,' '.join(raw_tokens),{'flags':flags,'hitpoints':hitpoints,'name':name,'mesh':mesh,'triggers':triggers}))
        records[-1]['preservation']['raw_tokens']=raw_tokens
    if not c.done(): raise TXTFormatError('scene_props: %d trailing tokens after %d records' % (c.remaining(),count))
    return records,version


def parse_dialogs(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'dialogsfile')
    states_path=Path(module_dir)/'dialog_states.txt'
    if not states_path.is_file(): raise TXTFormatError('dialogs: required dialog_states.txt sidecar is missing')
    states=[x.strip() for x in _read(states_path) if x.strip()]
    body=[(n,l) for n,l in enumerate(lines[pos:],start=pos+1) if l.strip()]
    if len(body)!=count: raise TXTFormatError('dialogs: declared %d records, found %d rows' % (count,len(body)))
    records=[]
    for i,(ln,line) in enumerate(body):
        c=_Cursor(line.split(),'dialogs:%d'%ln)
        ident=c.take('dialog id'); partner=c.integer('partner'); input_idx=c.integer('input state')
        conds=_parse_operation_block(c,'dialog conditions')
        text_encoded=c.take('dialog text'); output_idx=c.integer('output state')
        consequences=_parse_operation_block(c,'dialog consequences')
        voice=c.take('voice over') if c.remaining() else 'NO_VOICEOVER'
        if not c.done(): raise TXTFormatError('dialogs:%d: trailing tokens' % ln)
        if not ident.startswith('dlga_'): raise TXTFormatError('dialogs:%d: expected dlga_ id' % ln)
        if not (0<=input_idx<len(states)) or not (0<=output_idx<len(states)):
            raise TXTFormatError('dialogs:%d: dialog state index outside dialog_states.txt' % ln)
        voice_ref=_ref('sounds','NO_VOICEOVER') if voice=='NO_VOICEOVER' else _ref('sounds',voice)
        records.append({'identity':_ref('dialogs',ident,i),'semantic':{'partner':partner,'input_state':_ref('dialog_states',states[input_idx],input_idx),'conditions':conds,'text':text_encoded,'output_state':_ref('dialog_states',states[output_idx],output_idx),'consequences':consequences,'voice_over':voice_ref},
            'preservation':{'source_record':line,'source_line':ln,'source_record_index':i,'raw_tokens':line.split(),'unavailable_fields':[],'notes':['Dialog text retains TXT underscore encoding; voice-over is resolved as a sound identity when present.']}})
    return records,version,{'sidecar_files':['dialog_states.txt']}

def parse_game_menus(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'menusfile')
    i=pos; records=[]
    while i<len(lines) and len(records)<count:
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): break
        ln=i+1; line=lines[i]; i+=1
        c=_Cursor(line.split(),'game_menus:%d'%ln)
        ident=c.take('menu id')
        if not ident.startswith('menu_'): raise TXTFormatError('game_menus:%d: expected menu_ id' % ln)
        flags=c.integer('flags'); text=c.take('text'); mesh=c.take('mesh')
        operations=_parse_operation_block(c,'menu operations')
        option_count=c.integer('option count')
        if option_count<0 or option_count>100000: raise TXTFormatError('game_menus:%d: invalid option count' % ln)
        opt_tokens=[]; opt_lines=[]
        while i<len(lines) and not lines[i].strip().startswith('menu_'):
            if lines[i].strip(): opt_tokens.extend(lines[i].split()); opt_lines.append(lines[i])
            i+=1
        oc=_Cursor(opt_tokens,'game_menus options for '+ident); options=[]
        for oi in range(option_count):
            oid=oc.take('option id')
            if not oid.startswith('mno_'): raise TXTFormatError('game_menus:%d: expected mno_ option id' % ln)
            conds=_parse_operation_block(oc,'menu option conditions')
            otext=oc.take('menu option text')
            consequences=_parse_operation_block(oc,'menu option consequences')
            door=oc.take('option door/separator') if oc.remaining() else '.'
            options.append({'id':oid,'conditions':conds,'text':otext,'consequences':consequences,'door':door})
        if not oc.done(): raise TXTFormatError('game_menus:%d: %d trailing option tokens' % (ln,oc.remaining()))
        if not c.done(): raise TXTFormatError('game_menus:%d: trailing menu header tokens' % ln)
        try: mesh_value=int(mesh)
        except ValueError:
            if mesh != 'none': raise TXTFormatError('game_menus:%d: invalid mesh index %r' % (ln,mesh))
            mesh_value=-1
        records.append({'semantic':{'id':_ref('game_menus',ident,len(records)),'flags':flags,'text':text,'mesh':mesh_value,'operations':operations,'options':options},
            'preservation':{'source_record':line+'\n'+'\n'.join(opt_lines),'source_line':ln,'source_record_index':len(records),'raw_tokens':line.split()+opt_tokens,'unavailable_fields':[],'notes':['Menu and option operation operands are compiled values; symbolic decoding is deferred to resource/variable binding.']}})
    if len(records)!=count: raise TXTFormatError('game_menus: declared %d menus, parsed %d' % (count,len(records)))
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('game_menus: trailing nonblank data after declared menus')
    return records,version

def parse_scenes(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'scenesfile')
    i=pos; records=[]
    def next_nonblank(label):
        nonlocal i
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): raise TXTFormatError('scenes: truncated while reading '+label)
        n=i+1; row=lines[i]; i+=1; return n,row
    for idx in range(count):
        ln,head=next_nonblank('scene header'); h=head.split()
        if len(h)!=11: raise TXTFormatError('scenes:%d: expected 11 header tokens, got %d' % (ln,len(h)))
        ident,display,flags,terrain,wall,x1,y1,x2,y2,water,hexdata=h
        try: flags=int(flags); bounds=[float(x) for x in (x1,y1,x2,y2)]; water=float(water)
        except ValueError as e: raise TXTFormatError('scenes:%d: invalid header numeric' % ln) from e
        pl,prow=next_nonblank('passages'); pt=prow.split()
        if not pt: raise TXTFormatError('scenes:%d: missing passage count' % pl)
        try: np=int(pt[0]); passages=[int(x) for x in pt[1:]]
        except ValueError as e: raise TXTFormatError('scenes:%d: invalid passages' % pl) from e
        while len(passages)<np:
            _,more=next_nonblank('passage indices')
            try: passages.extend(int(x) for x in more.split())
            except ValueError as e: raise TXTFormatError('scenes:%d: invalid passage index' % i) from e
        if len(passages)!=np: raise TXTFormatError('scenes:%d: passage count mismatch' % pl)
        cl,crow=next_nonblank('chest troops'); ct=crow.split()
        try: nc=int(ct[0]); chests=[int(x) for x in ct[1:]]
        except (ValueError,IndexError) as e: raise TXTFormatError('scenes:%d: invalid chest troop list' % cl) from e
        while len(chests)<nc:
            _,more=next_nonblank('chest troop indices')
            try: chests.extend(int(x) for x in more.split())
            except ValueError as e: raise TXTFormatError('scenes:%d: invalid chest troop index' % i) from e
        if len(chests)!=nc: raise TXTFormatError('scenes:%d: chest troop count mismatch' % cl)
        tl,terrain_row=next_nonblank('outer terrain'); terrain_tokens=terrain_row.split()
        if len(terrain_tokens)!=1: raise TXTFormatError('scenes:%d: expected one outer terrain token' % tl)
        payload={'display_name_encoded':display,'flags':flags,'terrain':terrain,'wall_mesh':wall,'bounds':bounds,'water_level':water,'compiled_hex_data':hexdata,'passages':passages,'chest_troop_indices':chests,'outer_terrain':terrain_tokens[0]}
        raw='\n'.join([head,prow,crow,terrain_row])
        records.append(_payload_record('scenes',ident,idx,ln,raw,payload,notes=['Passage and chest troop references are compiled indices; resolve against the matching build registry.']))
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('scenes: trailing nonblank data')
    return records,version

PARSERS.update({
    'presentations': parse_presentations,
    'scene_props': parse_scene_props,
    'dialogs': parse_dialogs,
    'game_menus': parse_game_menus,
    'scenes': parse_scenes,
})


# ---- Remaining complex readers (Batch 5) ----

def parse_scripts(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'scriptsfile')
    i=pos; records=[]
    for idx in range(count):
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): raise TXTFormatError('scripts: truncated before script %d' % idx)
        ln=i+1; name_line=lines[i]; i+=1; name_parts=name_line.split()
        if len(name_parts)!=2 or name_parts[1]!='-1': raise TXTFormatError('scripts:%d: expected script_name -1 header' % ln)
        if i>=len(lines) or not lines[i].strip(): raise TXTFormatError('scripts:%d: missing operation block' % (i+1))
        op_line=lines[i]; op_ln=i+1; i+=1; c=_Cursor(op_line.split(),'scripts:%s'%name_parts[0])
        ops=_parse_operation_block(c,'script operations')
        if not c.done(): raise TXTFormatError('scripts:%d: trailing operation tokens' % op_ln)
        records.append({'identity':_ref('scripts',name_parts[0],idx),'semantic':{'payload':{'operations':ops}},
            'preservation':{'source_record':name_line+'\n'+op_line,'source_line':ln,'source_record_index':idx,'raw_tokens':name_parts+op_line.split(),'unavailable_fields':[],'notes':['Compiled numeric operands are preserved; decoding to symbols requires matching build sidecars.']}})
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('scripts: trailing nonblank data after declared records')
    return records,version


def parse_items(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'itemsfile')
    if version!=3: raise TXTFormatError('items: unsupported version %r'%version)
    i=pos; records=[]
    def next_line(label, allow_blank=False):
        nonlocal i
        while i<len(lines) and not lines[i].strip() and not allow_blank: i+=1
        if i>=len(lines): raise TXTFormatError('items: truncated while reading '+label)
        ln=i+1; row=lines[i]; i+=1
        if not allow_blank and not row.strip(): raise TXTFormatError('items:%d: blank %s row'%(ln,label))
        return ln,row
    for idx in range(count):
        ln,line=next_line('item header'); c=_Cursor(line.split(),'items:%d'%ln)
        ident=c.take('item id'); singular=c.take('singular name'); plural=c.take('plural name'); nmesh=c.integer('mesh variation count')
        if nmesh<0 or nmesh>10000: raise TXTFormatError('items:%d: invalid mesh variation count'%ln)
        meshes=[]
        for j in range(nmesh): meshes.append({'mesh':c.take('mesh name'),'flags':c.integer('mesh flags')})
        flags=c.integer('flags'); capabilities=c.integer('capabilities'); value=c.integer('value'); modifier=c.integer('modifier flags')
        stat_names=('weight','abundance','head_armor','body_armor','leg_armor','difficulty','hit_points','speed_rating','missile_speed','weapon_length','max_ammo','thrust_damage','swing_damage')
        stats={}
        for sn in stat_names:
            tok=c.take(sn)
            try: stats[sn]=float(tok) if '.' in tok else int(tok)
            except ValueError as e: raise TXTFormatError('items:%d: invalid %s'% (ln,sn)) from e
        if not c.done(): raise TXTFormatError('items:%d: trailing header tokens'%ln)
        ml,mline=next_line('merchandise faction count'); mc=_Cursor(mline.split(),'items merchandise')
        nf=mc.integer('merchandise faction count')
        if not mc.done(): raise TXTFormatError('items:%d: merchandise count line has extra tokens'%ml)
        factions=[]
        if nf:
            fl,fline=next_line('merchandise faction indices'); fc=_Cursor(fline.split(),'items merchandise factions')
            for _ in range(nf): factions.append(fc.integer('faction index'))
            if not fc.done(): raise TXTFormatError('items:%d: extra merchandise faction tokens'%fl)
        else:
            # Some builds emit an explicit blank faction line only for nonzero counts.
            pass
        tl,tline=next_line('item trigger count'); tc=_Cursor(tline.split(),'items triggers')
        ntr=tc.integer('trigger count')
        triggers=[]
        for ti in range(ntr):
            trl,trline=next_line('item trigger row'); trc=_Cursor(trline.split(),'items trigger')
            interval=trc.number('trigger interval'); ops=_parse_operation_block(trc,'item trigger operations')
            if not trc.done(): raise TXTFormatError('items:%d: trailing trigger tokens'%trl)
            triggers.append({'interval':interval,'operations':ops})
        token_matches=list(re.finditer(r'\S+',line))
        mesh_flag_gaps=[token_matches[5+2*j].start()-token_matches[4+2*j].end() for j in range(nmesh)]
        records.append({'semantic':{'id':_ref('items',ident,idx),'name':singular,'mesh_variations':meshes,'flags':flags,'capabilities':capabilities,'value':value,'stats':stats,'modifier_flags':modifier,'triggers':triggers,'merchandise_factions':factions},
            'preservation':{'source_record':line,'source_line':ln,'source_record_index':idx,'raw_tokens':line.split(),'format_hints':{'mesh_flag_gap_spaces':mesh_flag_gaps},'unavailable_fields':[],'notes':['Plural item name is emitted identically to singular name by process_items.py; source distinction is not represented in this TXT format.']}})
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('items: trailing nonblank data after declared records')
    return records,version


def parse_troops(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'troopsfile')
    if version!=2: raise TXTFormatError('troops: unsupported version %r'%version)
    i=pos; records=[]
    def next_nonblank(label):
        nonlocal i
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): raise TXTFormatError('troops: truncated while reading '+label)
        n=i+1; row=lines[i]; i+=1; return n,row
    for idx in range(count):
        ln,head=next_nonblank('troop header'); h=head.split()
        if len(h)!=10: raise TXTFormatError('troops:%d: expected 10 header tokens, got %d'%(ln,len(h)))
        ident,name,plural,image=h[:4]
        try: flags,scene,reserved,faction,aux1,aux2=[int(x) for x in h[4:]]
        except ValueError as e: raise TXTFormatError('troops:%d: invalid header integer'%ln) from e
        il,invline=next_nonblank('inventory'); invt=invline.split()
        if len(invt)!=128: raise TXTFormatError('troops:%d: expected 128 inventory tokens, got %d'%(il,len(invt)))
        inventory=[]
        for j in range(64):
            try: item=int(invt[2*j]); imod=int(invt[2*j+1])
            except ValueError as e: raise TXTFormatError('troops:%d: invalid inventory pair'%il) from e
            inventory.append({'item_index':item,'modifier_flags':imod})
        al,attrline=next_nonblank('attributes'); at=attrline.split()
        if len(at)!=5: raise TXTFormatError('troops:%d: expected five attributes'%al)
        try: strength,agility,intelligence,charisma,level=[int(x) for x in at]
        except ValueError as e: raise TXTFormatError('troops:%d: invalid attributes'%al) from e
        attributes=(strength&255)|((agility&255)<<8)|((intelligence&255)<<16)|((charisma&255)<<24)|((level&255)<<32)
        wl,wpline=next_nonblank('weapon proficiencies'); wp=wpline.split()
        if len(wp)!=7: raise TXTFormatError('troops:%d: expected seven weapon proficiencies'%wl)
        try: weapon=sum((int(x)&0x3ff)<<(10*j) for j,x in enumerate(wp))
        except ValueError as e: raise TXTFormatError('troops:%d: invalid weapon proficiency'%wl) from e
        sl,skillline=next_nonblank('skill words'); sw=skillline.split()
        if len(sw)!=6: raise TXTFormatError('troops:%d: expected six skill words'%sl)
        try: skills=sum((int(x)&0xffffffff)<<(32*j) for j,x in enumerate(sw))
        except ValueError as e: raise TXTFormatError('troops:%d: invalid skill word'%sl) from e
        fl,faceline=next_nonblank('face keys'); fw=faceline.split()
        if len(fw)!=8: raise TXTFormatError('troops:%d: expected eight face-key words'%fl)
        try: face=[int(x) for x in fw]
        except ValueError as e: raise TXTFormatError('troops:%d: invalid face key word'%fl) from e
        records.append({'semantic':{'id':_ref('troops',ident,idx),'name':name,'plural_name':plural,'flags':flags,'scene':scene,'reserved':reserved,'faction':faction,'aux1':int(h[8]),'aux2':int(h[9]),'inventory':inventory,'attributes':attributes,'weapon_proficiencies':weapon,'skills':skills,'face_key_1':face,'face_key_2':None,'face_key_3':None,'face_key_4':None,'face_key_5':None,'face_key_6':None,'image':image},
            'preservation':{'source_record':'\n'.join([head,invline,attrline,wpline,skillline,faceline]),'source_line':ln,'source_record_index':idx,'raw_tokens':h+invt+at+wp+sw+fw,'unavailable_fields':[],'notes':['The two 256-bit face keys are retained as eight ordered 32/64-bit source words in face_key_1; the historical schema face_key_2..6 slots are not independently represented by Native TXT.','Header auxiliary fields are preserved in raw_tokens because the current semantic contract has no named slots for them.']}})
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('troops: trailing nonblank data after declared records')
    return records,version


def parse_parties(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    if len(lines)<2 or not re.fullmatch(r'partiesfile version 1',lines[0].strip()): raise TXTFormatError('parties: invalid header')
    counts=lines[1].split()
    if len(counts)!=2: raise TXTFormatError('parties: expected two header counts')
    try: count_a,count_b=[int(x) for x in counts]
    except ValueError as e: raise TXTFormatError('parties: invalid header counts') from e
    if count_a!=count_b or count_a<0: raise TXTFormatError('parties: inconsistent header counts')
    count=count_a; version=1; i=2; records=[]
    def next_nonblank(label):
        nonlocal i
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): raise TXTFormatError('parties: truncated while reading '+label)
        n=i+1; row=lines[i]; i+=1; return n,row
    for idx in range(count):
        ln,head=next_nonblank('party header'); h=head.split()
        if len(h)<22: raise TXTFormatError('parties:%d: too few header tokens'%ln)
        if h[0]!='1': raise TXTFormatError('parties:%d: unexpected leading party marker'%ln)
        ident=h[3]; name=h[4]
        try:
            flags=int(h[5]); menu=int(h[6]); party_template=int(h[7]); faction=int(h[8]); personality=int(h[11]); ai_behavior=int(h[12]); ai_target=int(h[13]); x=float(h[18]); y=float(h[19]); nstacks=int(h[21])
        except (ValueError,IndexError) as e: raise TXTFormatError('parties:%d: malformed fixed party fields'%ln) from e
        if len(h)!=22+nstacks*4: raise TXTFormatError('parties:%d: stack count/token mismatch'%ln)
        stacks=[]
        for j in range(nstacks):
            z=22+j*4
            try: stacks.append({'troop_index':int(h[z]),'number':int(h[z+1]),'reserved':int(h[z+2]),'flags':int(h[z+3])})
            except ValueError as e: raise TXTFormatError('parties:%d: invalid stack'%ln) from e
        dl,directionline=next_nonblank('party direction')
        try: direction=float(directionline.strip())
        except ValueError as e: raise TXTFormatError('parties:%d: invalid direction'%dl) from e
        semantic={'id':_ref('parties',ident,idx),'name':name,'flags':flags,'menu':menu,'party_template':_ref('party_templates','compiled-index-%d'%party_template,party_template),'faction':_ref('factions','compiled-index-%d'%faction,faction),'personality':personality,'ai_behavior':ai_behavior,'ai_target':_ref('parties','compiled-index-%d'%ai_target,ai_target),'position':[x,y],'stacks':stacks,'direction':direction}
        records.append({'semantic':semantic,'preservation':{'source_record':head+'\n'+directionline,'source_line':ln,'source_record_index':idx,'raw_tokens':h+directionline.split(),'unavailable_fields':[],'notes':['Party template/faction/AI target numeric references are build indices and require matching module ID tables for stable-name resolution.']}})
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('parties: trailing nonblank data after declared records')
    return records,version


def parse_mission_templates(module_dir, entry):
    p=Path(module_dir)/entry['txt_file']; lines=_read(p)
    pos,count,version=_header_count(lines,'missionsfile')
    i=pos; records=[]
    def next_nonblank(label):
        nonlocal i
        while i<len(lines) and not lines[i].strip(): i+=1
        if i>=len(lines): raise TXTFormatError('mission_templates: truncated while reading '+label)
        n=i+1; row=lines[i]; i+=1; return n,row
    for idx in range(count):
        ln,head=next_nonblank('mission header'); h=head.split()
        if len(h)!=4: raise TXTFormatError('mission_templates:%d: expected id name flags mission_types'%ln)
        ident,source_name,flags_s,types_s=h
        try: flags=int(flags_s); mission_types=int(types_s)
        except ValueError as e: raise TXTFormatError('mission_templates:%d: invalid flags/mission types'%ln) from e
        dl,desc=next_nonblank('description'); description=desc.strip()
        payload_start=i
        token_rows=[]
        for row_idx in range(i,len(lines)):
            if lines[row_idx].strip():
                for tok in lines[row_idx].split(): token_rows.append((tok,row_idx+1))
        cur=_Cursor([x[0] for x in token_rows],'mission_templates:%s'%ident)
        ng=cur.integer('group count')
        if ng<0 or ng>100000: raise TXTFormatError('mission_templates:%d: invalid group count'%token_rows[0][1])
        groups=[]
        for gi in range(ng):
            base=[cur.integer('group field %d'%j) for j in range(6)]; no=base[5]
            if no<0 or no>8: raise TXTFormatError('mission_templates:%s: invalid item override count'%ident)
            overrides=[cur.integer('item override') for _ in range(no)]
            groups.append({'fields':base[:5],'item_override_indices':overrides})
        nt=cur.integer('trigger count')
        if nt<0 or nt>100000: raise TXTFormatError('mission_templates:%s: invalid trigger count'%ident)
        triggers=[]
        for ti in range(nt):
            check=cur.number('trigger check interval'); delay=cur.number('trigger delay'); rearm=cur.number('trigger rearm interval')
            cond=_parse_operation_block(cur,'mission trigger conditions'); cons=_parse_operation_block(cur,'mission trigger consequences')
            triggers.append({'check_interval':check,'delay':delay,'rearm_interval':rearm,'conditions':cond,'consequences':cons})
        if cur.i==0: raise TXTFormatError('mission_templates:%s: no payload tokens'%ident)
        last_line=token_rows[cur.i-1][1]
        i=last_line  # zero-based next line after the last consumed physical line
        records.append({'semantic':{'id':_ref('mission_templates',ident,idx),'flags':flags,'mission_types':mission_types,'description':description,'groups':groups,'triggers':triggers},
            'preservation':{'source_record':'\n'.join([head,desc]+lines[payload_start:last_line]),'source_line':ln,'source_record_index':idx,'raw_tokens':head.split()+desc.split()+[x[0] for x in token_rows[:cur.i]],'unavailable_fields':[],'notes':['Mission group item references are compiled indices; resolve against the matching item build registry.']}})
    if any(x.strip() for x in lines[i:]): raise TXTFormatError('mission_templates: trailing nonblank data')
    return records,version


PARSERS.update({
    'scripts': parse_scripts,
    'items': parse_items,
    'troops': parse_troops,
    'parties': parse_parties,
    'mission_templates': parse_mission_templates,
})
