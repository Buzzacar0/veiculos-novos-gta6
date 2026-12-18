"""Copia objetos de um recurso PSO (0DRP) para outro, por inteiro: cada objeto com as listas e as referencias
que ele tem dentro (copia profunda), com os nomes trocados por um Mapa (novo_veiculo.py). Formato: docs/FORMAT.md
do vicerpf ("Text tables and other PSO resources") e src/pso.rs, src/pso/resource.rs.

Recurso: +0x20 ref da raiz, +0x28 schemas (n u16 +0x48), +0x30 enums, +0x38 regioes (n u16 +0x4C), +0x4E tamanho usado.
Schema 32 bytes {u32 nome, .., +16 ptr membros, +24 u32 tamanho, +30 u16 n}; membro 16 bytes {u32 nome, u32 off,
u8 tipo, u8, u16 indice do elemento, u32 extra}. Regiao 16 bytes {u32 tipo, u32 bytes, u64 ptr}.
Referencia u64 = regiao (1..) nos 20 bits baixos | deslocamento << 20.
Tipos: 5 struct embutida, 7 referencia, 80 lista fixa, 82 {ref, u16 n, u16 cap}, 92 {u32 n, u32 cap, ref},
113 mapa {.., ref +8, u16 n +16}; folhas: 74/75 joaat, o resto valores (u64 em hex).
"""
import struct

VB = 0x50000000


class Pso:
    def __init__(self, d):
        self.d = bytearray(d)
        self.virt = len(d)                 # recursos de metadados sem bloco fisico
        u16 = lambda o: struct.unpack_from('<H', self.d, o)[0]
        self.structs = {}
        st = self.ptr(0x28)
        for i in range(u16(0x48)):
            s = st + 32 * i
            name, = struct.unpack_from('<I', self.d, s)
            mp = self.ptr(s + 16); n = u16(s + 30); size, = struct.unpack_from('<I', self.d, s + 24)
            mems = [struct.unpack_from('<IIBBHI', self.d, mp + 16 * k) for k in range(n)]
            self.structs[name] = (size, mems)
        self.reg_tab = self.ptr(0x38)
        self.regions = []
        for i in range(u16(0x4C)):
            t, n, p = struct.unpack_from('<IIQ', self.d, self.reg_tab + 16 * i)
            self.regions.append([t, (p - VB) if n else 0, n])
        self.extra = {}                    # regiao -> bytes novos (vao para depois da regiao)

    def ptr(self, o):
        p, = struct.unpack_from('<Q', self.d, o)
        assert VB <= p < VB + self.virt, hex(p)
        return p - VB

    def deref(self, r):
        if r << 8 & 0xFFFFFFFFFFFFFFFF == 0:
            return None
        ri, off = r & 0xFFFFF, (r >> 20) & 0xFFFFFFFFF
        t, at, n = self.regions[ri - 1]
        return ri, t, at + off

    def root(self):
        r, = struct.unpack_from('<Q', self.d, 0x20)
        ri, t, at = self.deref(r)
        return t, at

    def region_of_kind(self, kind):
        for i, (t, at, n) in enumerate(self.regions):
            if t == kind:
                return i + 1
        self.regions.append([kind, 0, 0])
        return len(self.regions)

    def alloc(self, ri, data, al=1):
        """bytes novos no fim da regiao ri (a regiao inteira muda de lugar ao gravar); devolve a ref"""
        t, at, n = self.regions[ri - 1]
        ex = self.extra.setdefault(ri, bytearray())
        base = n   # objetos colados: a regiao e lida como uma fila de objetos do seu tipo
        while (base + len(ex)) % al:
            ex.append(0)
        off = base + len(ex)
        ex += data
        return ri | (off << 20)

    def bytes_at(self, ri, off, n):
        t, at, ln = self.regions[ri - 1]
        if off + n <= ln:
            return bytes(self.d[at + off:at + off + n])
        ex = self.extra[ri]; base = ln
        return bytes(ex[off - base:off - base + n])

    def save(self):
        """regioes que cresceram (e a tabela de regioes, se ganhou regioes) vao para o fim do bloco virtual"""
        out = bytearray(self.d)
        nreg0 = struct.unpack_from('<H', self.d, 0x4C)[0]
        for ri, ex in sorted(self.extra.items()):
            t, at, n = self.regions[ri - 1]
            blob = bytearray(self.d[at:at + n]) if n else bytearray()
            blob += ex
            while len(out) % 16:
                out.append(0)
            self.regions[ri - 1] = [t, len(out), len(blob)]
            out += blob
        tab = bytearray()
        for t, at, n in self.regions:
            tab += struct.pack('<IIQ', t, n, (VB + at) if n else 0)
        if len(self.regions) == nreg0:
            out[self.reg_tab:self.reg_tab + len(tab)] = tab
        else:
            while len(out) % 16:
                out.append(0)
            struct.pack_into('<Q', out, 0x38, VB + len(out))
            struct.pack_into('<H', out, 0x4C, len(self.regions))
            out += tab
        while len(out) % 16:
            out.append(0)
        out[0x4E:0x50] = b'\0\0'           # tamanho usado: zero (vicerpf pso.rs append)
        return bytes(out)


class Clonador:
    """copia objetos de src (Pso) para dst (Pso) trocando nomes com o mapa m"""

    def __init__(self, src, dst, m, pintura=None):
        self.s, self.t, self.m, self.pintura = src, dst, m, pintura
        self.feitos = {}                   # (regiao src, off) -> ref no destino (objetos repetidos)

    def leaf(self, b, ty):
        m = self.m
        if ty in (74, 75) and len(b) == 4:
            v, = struct.unpack('<I', b)
            return struct.pack('<I', m.h32.get(v, v))
        return m.bin(b)

    def struct_(self, name, at, buf=None):
        """bytes da struct `name` em src[at], com o que ela aponta ja copiado no destino"""
        size, mems = self.s.structs[name]
        out = bytearray(self.s.d[at:at + size]) if buf is None else bytearray(buf)
        reais = sorted(m[1] for m in mems if m[0] != 0x100)
        for mem in mems:
            nome, off, ty, _, refi, extra = mem
            if nome == 0x100:
                continue
            room = min([o for o in reais if o > off] + [size]) - off
            sub = self.member(mem, mems, at + off, bytes(out[off:off + room]))
            out[off:off + len(sub)] = sub
        return bytes(out)

    def stride(self, el):
        if el[2] == 5:
            return self.s.structs[el[5]][0]
        return {1: 1, 16: 1, 17: 1, 96: 1, 18: 2, 19: 2, 32: 2, 97: 2, 20: 4, 21: 4, 33: 4, 74: 4, 75: 4, 98: 4,
                22: 8, 23: 8, 48: 8, 7: 8, 50: 12, 49: 16, 51: 16, 52: 16, 53: 48, 54: 64,
                77: 4, 79: 8, 82: 16, 92: 16}.get(el[2])   # 77 e 79: medidos nos arquivos do jogo

    def element(self, el, mems, at, b):
        return self.member(el, mems, at, b)

    def ref(self, r):
        """copia o objeto apontado por r (src) e devolve a ref nova (dst)"""
        x = self.s.deref(r)
        if x is None:
            return r
        ri, kind, at = x
        if (ri, at) in self.feitos:
            return self.feitos[(ri, at)]
        if kind not in self.s.structs:
            raise ValueError(f'referencia {r:#x} para uma regiao sem struct ({kind:#x}): nao sei copiar')
        dri = self.t.region_of_kind(kind)
        nr_ = self.t.alloc(dri, bytes(self.s.structs[kind][0]))
        self.feitos[(ri, at)] = (r & 0xFF00000000000000) | (nr_ & 0xFFFFFFFFFFFFF)
        data = self.struct_(kind, at)
        off = nr_ >> 20
        ex = self.t.extra[dri]; base = self.t.regions[dri - 1][2]
        ex[off - base:off - base + len(data)] = data
        return self.feitos[(ri, at)]

    def array(self, el, mems, base, count, kind_region):
        st = self.stride(el)
        if st is None:
            return None
        items = bytearray()
        for i in range(count):
            a = base + i * st
            items += self.element(el, mems, a, bytes(self.s.d[a:a + st]))
        dri = self.t.region_of_kind(kind_region)
        return self.t.alloc(dri, bytes(items))

    def member(self, mem, mems, at, b):
        nome, off, ty, _, refi, extra = mem
        s = self.s
        if ty == 5 and extra in s.structs:
            return self.struct_(extra, at, b[:s.structs[extra][0]])
        if ty == 7:
            r, = struct.unpack_from('<Q', b, 0)
            return struct.pack('<Q', self.ref(r)) + b[8:]
        if ty in (80, 82, 92, 113):
            el = mems[refi] if refi < len(mems) and mems[refi][0] == 0x100 else None
            b = bytearray(b)
            if ty == 80:
                st = self.stride(el) if el else None
                if not st:
                    raise ValueError(f'lista fixa de elementos do tipo {el and el[2]}: tamanho desconhecido')
                for i in range(extra):
                    a = at + i * st
                    b[i * st:(i + 1) * st] = self.element(el, mems, a, bytes(s.d[a:a + st]))
                return bytes(b)
            if ty == 82:
                r, n, cap = struct.unpack_from('<QHH', b, 0); ro = 0
            elif ty == 92:
                n, cap, r = struct.unpack_from('<IIQ', b, 0); ro = 8
            else:
                r, = struct.unpack_from('<Q', b, 8); n, = struct.unpack_from('<H', b, 16); ro = 8
            x = s.deref(r)
            if x is None or n == 0:
                return bytes(b)
            ri, kind, base = x
            if ty == 113:
                el = (0x100, 0, 5, 0, 0, kind)
            if el is None:
                raise ValueError(f'lista {ty} sem elemento no schema')
            nr = self.array(el, mems, base, n, kind)
            if nr is None:
                raise ValueError(f'lista de elementos do tipo {el[2]}: tamanho desconhecido')
            struct.pack_into('<Q', b, ro, (r & 0xFF00000000000000) | nr)
            return bytes(b)
        if nome == 0x5BDC13E3 and self.pintura is not None and len(b) >= 4:   # colour da receita
            return struct.pack('<I', self.pintura) + b[4:]
        return self.leaf(b, ty)


def clonar(dst_bytes, fontes, pintura=None):
    """fontes: lista de (bytes do recurso de origem, mapa). Copia os objetos da lista-raiz de cada origem para o
    fim da lista-raiz do destino. Devolve os bytes novos e quantos objetos entraram."""
    t = Pso(dst_bytes)
    rt, rat = t.root()
    size, mems = t.structs[rt]
    lista = next(m for m in mems if m[0] != 0x100 and m[2] in (82, 92))
    total = 0
    novos = []
    for src_bytes, mapa in fontes:
        s = Pso(src_bytes)
        srt, srat = s.root()
        smem = next(m for m in s.structs[srt][1] if m[0] == lista[0])
        if smem[2] == 82:
            r, n, _ = struct.unpack_from('<QHH', s.d, srat + smem[1])
        else:
            n, _, r = struct.unpack_from('<IIQ', s.d, srat + smem[1])
        ri, kind, base = s.deref(r)
        c = Clonador(s, t, mapa, pintura)
        for i in range(n):
            rr, = struct.unpack_from('<Q', s.d, base + 8 * i)
            novos.append(c.ref(rr))
        total += n
    # a lista-raiz do destino, com os novos no fim, numa copia no fim da sua regiao
    off = rat + lista[1]
    if lista[2] == 82:
        r, n, _ = struct.unpack_from('<QHH', t.d, off)
    else:
        n, _, r = struct.unpack_from('<IIQ', t.d, off)
    ri, kind, base = t.deref(r)
    arr = bytes(t.d[base:base + 8 * n]) + b''.join(struct.pack('<Q', x) for x in novos)
    nr = t.alloc(ri, arr)
    n2 = n + len(novos)
    if lista[2] == 82:
        struct.pack_into('<QHH', t.d, off, (r & 0xFF00000000000000) | nr, n2, n2)
    else:
        struct.pack_into('<IIQ', t.d, off, n2, n2, (r & 0xFF00000000000000) | nr)
    return t.save(), total
