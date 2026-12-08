"""Dump what a block definition itself says: texts (recursively through nested blocks) and entity layers."""
import sys, re, collections, ezdxf
def walk(doc, name, depth=0, seen=()):
    b = doc.blocks.get(name)
    texts, layers, nested = [], collections.Counter(), collections.Counter()
    if b is None or name in seen: return texts, layers, nested
    for e in b:
        t = e.dxftype()
        layers[e.dxf.layer] += 1
        if t == 'TEXT': texts.append(e.dxf.text)
        elif t == 'MTEXT': texts.append(e.plain_text() if hasattr(e,'plain_text') else e.text)
        elif t in ('ATTDEF',): texts.append('ATTDEF:' + str(e.dxf.get('tag')) + '=' + str(e.dxf.get('text')))
        elif t == 'INSERT':
            nested[(e.dxf.name, e.dxf.layer)] += 1
            a, l2, n2 = walk(doc, e.dxf.name, depth+1, seen+(name,))
            texts += a
    return texts, layers, nested
doc = ezdxf.readfile(sys.argv[1])
for name in sys.argv[2:]:
    names = [b.name for b in doc.blocks if re.fullmatch(name, b.name, re.I)] or [name]
    for n in names:
        b = doc.blocks.get(n)
        if b is None: print('MISSING', repr(n)); continue
        tx, ly, ne = walk(doc, n)
        tx = [re.sub(r'\s+',' ',x).strip() for x in tx if x and x.strip()]
        print(f"== {n!r} handle={b.block_record.dxf.handle} ents={len(b)}")
        print('   texts:', dict(collections.Counter(tx)))
        print('   layers:', dict(ly))
        if ne: print('   nested:', {f'{k[0]}@{k[1]}':v for k,v in ne.items()})
