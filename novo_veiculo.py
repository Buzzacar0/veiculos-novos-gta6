#!/usr/bin/env python3
"""novo_veiculo.py - cadastra VEICULOS NOVOS no GTA VI (1.0.2.1) clonando um existente, sem mexer nele.

Um veiculo novo "buzz_sherman" clonado de "rhino" ganha uma copia propria de tudo que o jogo tem do base:
  arquivos do rpf do veiculo     levels.rpf/levels/americas/vehicles/vehicles_<cat>.rpf/<base>*.zft|zdr -> <novo>*
  arquetipos do rpf (PSIN)       vehicles_<cat>.zmt: objetos com o nome do base (rodas, caixa, ossos)
  lista de conteudo (PSIN)       vehicle_metadata.rpf/vehiclecontent.zmt: joaat do nome (Priority_1)
  pasta de metadados (PSO)       vehicle_metadata.rpf/<novo>/{vehicleinfo,handlinginfo,hullinfo,vehicleinfostr,lights}.zmt
  metadados juntos (PSO, XML)    vehicle_metadata.rpf/lights_and_vehicleinfo.zmt: os objetos do vehicleinfo e lights do base
  transporte (PSIN)              transport_metadata.rpf/transportarchetypedata/transportinfo.zmt: assentos/entradas
  handling (PSIN)                data.rpf/data/vehiclehandling.zmt
  limites de interacao (PSIN)    interaction_bounds/vehicle_interaction_bounds.rpf/dd71f678902a46d2.zmt
  tintas e luzes (texto)         common.rpf/data/vehicles/compressedrecipetints.meta, distantlights.meta
Os nomes do base viram nomes do novo em tudo que foi copiado: o nome (joaat e name64), os nomes que comecam com
"<base>_" (receitas RHINO_MAIN, pecas rhino_turret_2mod...) e os nomes proprios dos objetos do vehicleinfo do base
(pecas, conjuntos, elementos), que ganham um hash novo; assim nada do clone colide com o original.
Precisa do vicerpf estendido (entradas-recurso novas): github.com/Buzzacar0/vicerpf-buzzacaro.

Uso: novo_veiculo --jogo <pasta do GTA VI> [--vicerpf vicerpf.exe] [--nomes names.txt] <pasta_mod> novo=base [novo=base ...] [--pintura FFFFFFFF]
"""
import json, os, re, struct, subprocess, sys
from collections import defaultdict

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from psin import Psin  # noqa: E402

# caminhos: --jogo / --vicerpf / --nomes, ou as variaveis GTA6_JOGO, VICERPF, VICERPF_NAMES
def _opcao(nome, env, padrao):
    if nome in sys.argv:
        i = sys.argv.index(nome); v = sys.argv[i + 1]; del sys.argv[i:i + 2]; return v
    return os.environ.get(env, padrao)
BASEDIR = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else AQUI
G = _opcao('--jogo', 'GTA6_JOGO', '')
VIC = _opcao('--vicerpf', 'VICERPF', os.path.join(BASEDIR, 'vicerpf.exe'))
NAMES = _opcao('--nomes', 'VICERPF_NAMES', '')
EXE = os.path.join(G, 'game_scarlett_master.exe')
CACHE = os.path.join(BASEDIR, 'cache_jogo')
META = 'packs.rpf/packs/base/data/vehicles/vehicle_metadata.rpf'
F_CONTENT = META + '/vehiclecontent.zmt'
F_MERGED = META + '/lights_and_vehicleinfo.zmt'
F_TRANSPORT = 'packs.rpf/packs/base/data/transport/transport_metadata.rpf/transportarchetypedata/transportinfo.zmt'
F_HANDLING = 'data.rpf/data/vehiclehandling.zmt'
F_BOUNDS = 'packs.rpf/packs/base/interaction_bounds/vehicle_interaction_bounds.rpf/dd71f678902a46d2.zmt'
F_TINTS = 'common.rpf/data/vehicles/compressedrecipetints.meta'
F_LIGHTS = 'common.rpf/data/vehicles/distantlights.meta'
PASTA = ('vehicleinfo', 'handlinginfo', 'hullinfo', 'vehicleinfostr', 'lights')


def vic(*a, binary=False):
    r = subprocess.run([VIC, *(['--names', NAMES] if NAMES else []), '--exe', EXE, *a], capture_output=True, text=not binary)
    if r.returncode != 0:
        raise RuntimeError(f"vicerpf {' '.join(a)}: {r.stderr if not binary else r.stderr.decode(errors='replace')}")
    return r.stdout


def game(p):
    return G + '\\' + p.replace('/', '\\')


def raw(p):
    """bytes decodificados de uma entrada do jogo (cache em raw/)"""
    c = os.path.join(CACHE, p.replace('/', '__'))
    if not os.path.exists(c):
        os.makedirs(CACHE, exist_ok=True)
        open(c, 'wb').write(vic('cat', game(p), binary=True))
    return open(c, 'rb').read()


def xml(p):
    c = os.path.join(CACHE, p.replace('/', '__') + '.xml')
    if not os.path.exists(c):
        tmp = os.path.join(CACHE, '_conv')
        vic('convert', game(p), '-o', tmp)
        src = os.path.join(tmp, p.replace('/', os.sep) + '.xml')
        os.replace(src, c)
    return open(c, encoding='utf-8').read()


def joaat(s):
    h = 0
    for ch in s.lower().encode():
        h = (h + ch) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


_n64 = {}
def name64(*ss):
    falta = [s for s in ss if s.lower() not in _n64]
    for i in range(0, len(falta), 200):
        parte = falta[i:i + 200]
        out = vic('hash', 'name64', *parte).split()
        for s, h in zip(parte, out):
            _n64[s.lower()] = int(h, 16)
    return [_n64[s.lower()] for s in ss]


# ------------------------------------------------------------------ nomes
class Mapa:
    """hashes do base -> hashes do novo (u32 joaat e u64 name64), e as palavras de texto"""

    def __init__(self, base, novo):
        self.base, self.novo = base.lower(), novo.lower()
        self.h32, self.h64, self.txt = {}, {}, {}
        self.chave32 = set()   # nomes de verdade do base (nao os hashes proprios dos objetos)

    def nome(self, s):
        """um nome do base (o proprio ou <base>_...): o nome do novo"""
        s = s.lower()
        if s == self.base:
            return self.novo
        if s.startswith(self.base + '_'):
            return self.novo + s[len(self.base):]
        return None

    def add_nomes(self, nomes):
        pares = [(s, self.nome(s)) for s in set(n.lower() for n in nomes) if self.nome(s)]
        if not pares:
            return
        hs = name64(*[a for a, _ in pares], *[b for _, b in pares])
        k = len(pares)
        for i, (a, b) in enumerate(pares):
            self.h32[joaat(a)] = joaat(b)
            self.chave32.add(joaat(a))
            self.h64[hs[i]] = hs[k + i]
            self.txt[a] = b

    def add_proprio(self, h):
        """um nome sem texto conhecido (objeto do vehicleinfo do base): hash novo derivado"""
        if h and h not in self.h32:
            self.h32[h] = joaat(f'{self.novo}#{h:08x}')

    def bin(self, b):
        """troca os hashes nos u32/u64 alinhados de um bloco binario"""
        b = bytearray(b)
        for o in range(0, len(b) - 7, 8):
            v = struct.unpack_from('<Q', b, o)[0]
            if v in self.h64:
                struct.pack_into('<Q', b, o, self.h64[v])
        for o in range(0, len(b) - 3, 4):
            v = struct.unpack_from('<I', b, o)[0]
            if v in self.h32:
                struct.pack_into('<I', b, o, self.h32[v])
        return bytes(b)

    def tem(self, b):
        for o in range(0, len(b) - 7, 8):
            if struct.unpack_from('<Q', b, o)[0] in self.h64:
                return True
        for o in range(0, len(b) - 3, 4):
            if struct.unpack_from('<I', b, o)[0] in self.chave32:
                return True
        return False

    def xml(self, t):
        """troca os hashes num pedaco de XML do vicerpf: 0xXXXXXXXX, nomes em texto, blocos hex"""
        def rep32(m):
            v = int(m.group(1), 16)
            return f'0x{self.h32[v]:08X}' if v in self.h32 else m.group(0)
        t = re.sub(r'0x([0-9A-Fa-f]{8})\b', rep32, t)
        def reptxt(m):
            s = m.group(1)
            n = self.nome(s)
            return f'>0x{joaat(n):08X}<' if n and joaat(s) in self.h32 else m.group(0)
        t = re.sub(r'>([A-Za-z][A-Za-z0-9_]*)<', reptxt, t)
        le64 = {struct.pack('<Q', a).hex(): struct.pack('<Q', b).hex() for a, b in self.h64.items()}
        le32 = {struct.pack('<I', a).hex(): struct.pack('<I', b).hex() for a, b in self.h32.items()}
        def rephex(m):
            h = m.group(2)
            out = []
            for i in range(0, len(h), 8):
                out.append(h[i:i + 8])
            s = ''.join(out)
            for i in range(0, len(s) - 15, 16):
                if s[i:i + 16] in le64:
                    s = s[:i] + le64[s[i:i + 16]] + s[i + 16:]
            for i in range(0, len(s) - 7, 8):
                if s[i:i + 8] in le32:
                    s = s[:i] + le32[s[i:i + 8]] + s[i + 8:]
            return m.group(1) + s + m.group(3)
        return re.sub(r'(hex="1">)([0-9a-f]+)(<)', rephex, t)


# ------------------------------------------------------------------ PSIN
def ref(blk, off):
    return blk | (off << 20)


def deref(r):
    return (r & 0xFFFFF) - 1, r >> 20


def psin_lista(p, raiz_tipo, at, fmt):
    """cabecalho de uma lista: (bloco, offset do cabecalho) e (ref, n, cap)"""
    bi = [i for i, b in enumerate(p.blocks) if b[0] == raiz_tipo][0]
    b = p.blocks[bi][1]
    if fmt == 'A':                       # {u32 n, u32 cap, u64 ref}
        n, cap, r = struct.unpack_from('<IIQ', b, at)
    else:                                # {u64 ref, u16 n, u16 cap}
        r, n, cap = struct.unpack_from('<QHH', b, at)
    return bi, r, n, cap


def psin_set_lista(p, bi, at, fmt, r, n):
    b = p.blocks[bi][1]
    if fmt == 'A':
        struct.pack_into('<IIQ', b, at, n, n, r)
    else:
        struct.pack_into('<QHH', b, at, r, n, n)


def anexar(p, bi, dados, al=16):
    b = p.blocks[bi][1]
    while len(b) % al:
        b.append(0)
    off = len(b)
    b += dados
    return off


def psin_clonar(data, mapas, raiz_tipo, at, fmt, inline=None):
    """Lista de ponteiros (ou de itens `inline` de N bytes) na raiz: clona os itens de cada base para o novo."""
    p = Psin(data)
    bi, r, n, cap = psin_lista(p, raiz_tipo, at, fmt)
    ab, ao = deref(r)
    passo = inline or 8
    arr = bytes(p.blocks[ab][1][ao:ao + n * passo])
    novos = []
    if inline:
        itens = [arr[i * passo:(i + 1) * passo] for i in range(n)]
        for m in mapas:
            for it in itens:
                if m.tem(it):
                    novos.append(m.bin(it))
    else:
        refs = [struct.unpack_from('<Q', arr, 8 * i)[0] for i in range(n)]
        offs = defaultdict(list)
        for x in refs:
            b_, o_ = deref(x)
            offs[b_].append(o_)
        tam = {}
        for b_, os_ in offs.items():
            s = sorted(set(os_))
            d = [s[i + 1] - s[i] for i in range(len(s) - 1)]
            tam[b_] = min(d) if d else len(p.blocks[b_][1]) - s[0]
        for m in mapas:
            for x in refs:
                b_, o_ = deref(x)
                obj = bytes(p.blocks[b_][1][o_:o_ + tam[b_]])
                if m.tem(obj):
                    no = anexar(p, b_, m.bin(obj))
                    novos.append(struct.pack('<Q', ref(b_ + 1, no)))
    if not novos:
        return None, 0
    # a lista vai inteira para o fim do seu bloco, com os novos no fim (as refs para o resto do bloco nao mudam)
    no = anexar(p, ab, arr + b''.join(novos))
    psin_set_lista(p, bi, at, fmt, ref(ab + 1, no), n + len(novos))
    return p.bytes(), len(novos)


def psin_ordenar(data, raiz_tipo, at, fmt, passo, chave):
    """reordena uma lista inline pela chave (u64 no inicio do item), se ela vinha ordenada"""
    p = Psin(data)
    bi, r, n, cap = psin_lista(p, raiz_tipo, at, fmt)
    ab, ao = deref(r)
    b = p.blocks[ab][1]
    itens = [bytes(b[ao + i * passo:ao + (i + 1) * passo]) for i in range(n)]
    ks = [chave(x) for x in itens]
    if ks[:-1] != sorted(ks[:-1]):
        return data
    itens.sort(key=chave)
    b[ao:ao + n * passo] = b''.join(itens)
    return p.bytes()


# ------------------------------------------------------------------ texto (.meta)
def meta_clonar(texto, mapas, tag):
    """clona os <Item> de primeiro nivel cujo <tag> e o nome do base"""
    linhas = texto.split('\n')
    out = list(linhas)
    add = defaultdict(list)
    i = 0
    while i < len(linhas):
        m = re.match(r'(\s*)<' + tag + r'>([^<]+)</' + tag + '>', linhas[i])
        if m:
            ind = len(m.group(1)) - 2
            a = i
            while a > 0 and not re.match(r'\s{%d}<Item>\s*$' % ind, linhas[a]):
                a -= 1
            z = i
            while z < len(linhas) and not re.match(r'\s{%d}</Item>\s*$' % ind, linhas[z]):
                z += 1
            for mp in mapas:
                if mp.nome(m.group(2)) == mp.novo:
                    bloco = '\n'.join(linhas[a:z + 1])
                    def rp(mm):
                        n = mp.nome(mm.group(0))
                        return n.upper() if n and mm.group(0).isupper() else (n or mm.group(0))
                    add[z].append(re.sub(r'\b' + re.escape(mp.base) + r'(?:_[A-Za-z0-9_]+)?\b', rp, bloco, flags=re.I))
            i = z
        i += 1
    if not add:
        return None
    res = []
    for k, l in enumerate(linhas):
        res.append(l)
        for b in add.get(k, []):
            res.append(b)
    return '\n'.join(res)


# ------------------------------------------------------------------ principal
def arquivo_do_base(base):
    """o rpf de veiculos que tem <base>.zft"""
    for l in vic('ls', game('levels.rpf')).splitlines():
        if re.search(r'/americas/vehicles/vehicles_[^/]+\.rpf$', l) and 'metadata' not in l and 'interiors' not in l:
            nomes = [x.rsplit('/', 1)[-1] for x in vic('ls', game(l)).splitlines()]
            if base + '.zft' in nomes:
                return l, nomes
    raise SystemExit(f'{base}.zft nao esta em nenhum rpf de veiculos')


def main():
    args = sys.argv[1:]
    if not G or len(args) < 2:
        print(__doc__); sys.exit(1)
    pintura = None
    if '--pintura' in args:
        i = args.index('--pintura'); pintura = int(args[i + 1], 16); del args[i:i + 2]
    mod = args[0]
    pares = [a.split('=') for a in args[1:]]
    nomes_txt = [l.strip() for l in open(NAMES, encoding='utf-8', errors='ignore')] if NAMES else []
    mapas, por_arq = [], defaultdict(list)
    for novo, base in pares:
        m = Mapa(base, novo)
        arq, entradas = arquivo_do_base(base)
        # nomes conhecidos: lista do vicerpf, entradas do rpf, receitas dos .meta
        recs = re.findall(r'<Item>(' + re.escape(base.upper()) + r'_[A-Z0-9_]+)</Item>', raw(F_LIGHTS).decode('utf-8', 'ignore'), re.I)
        m.add_nomes([s for s in nomes_txt if s.lower() == base or s.lower().startswith(base + '_')] +
                    [e.rsplit('.', 1)[0] for e in entradas if e.lower().startswith(base)] + recs + [base])
        # nomes proprios dos objetos do vehicleinfo do base (pecas, conjuntos...): hashes novos
        vi = xml(f'{META}/{base}/vehicleinfo.zmt')
        for h in re.findall(r'^      <name>0x([0-9A-F]{8})</name>', vi, re.M):
            m.add_proprio(int(h, 16))
        mapas.append(m)
        por_arq[arq].append((m, entradas))
        print(f'{novo} <- {base}: {arq}; {len(m.h32)} nomes de 32 bits e {len(m.h64)} de 64 trocados')

    def grava(p, dados):
        d = os.path.join(mod, p.replace('/', os.sep))
        os.makedirs(os.path.dirname(d), exist_ok=True)
        open(d, 'wb' if isinstance(dados, bytes) else 'w', **({} if isinstance(dados, bytes) else {'encoding': 'utf-8', 'newline': '\n'})).write(dados)

    # 1. arquivos do rpf e arquetipos
    for arq, lst in por_arq.items():
        for m, entradas in lst:
            for e in entradas:
                st, ext = e.rsplit('.', 1)
                if ext in ('zft', 'zdr', 'zdd') and m.nome(st):
                    grava(f'{arq}/{m.nome(st)}.{ext}', raw(f'{arq}/{e}'))
        cat = arq.rsplit('/', 1)[-1][:-4]
        z = f'{arq}/{cat}.zmt'
        novo, k = psin_clonar(raw(z), [m for m, _ in lst], 0x70A06C31, 0x28, 'A')
        if novo:
            grava(z, novo); print(f'  {z}: {k} arquetipos')
    # 2. pasta de metadados (copia com os nomes trocados)
    for m in mapas:
        for f in PASTA:
            try:
                b = raw(f'{META}/{m.base}/{f}.zmt')
            except RuntimeError:
                continue
            grava(f'{META}/{m.novo}/{f}.zmt', m.bin(b))
    # 3. lista de conteudo: joaat no grupo Priority_1
    p = Psin(raw(F_CONTENT))
    gi = [i for i, b in enumerate(p.blocks) if b[0] == 0xBD74776B][0]
    n, cap, r = struct.unpack_from('<IIQ', p.blocks[gi][1], 8)
    ab, ao = deref(r)
    arr = bytes(p.blocks[ab][1][ao:ao + 4 * n]) + b''.join(struct.pack('<I', joaat(m.novo)) for m in mapas)
    no = anexar(p, ab, arr, 4)
    struct.pack_into('<IIQ', p.blocks[gi][1], 8, n + len(mapas), n + len(mapas), ref(ab + 1, no))
    grava(F_CONTENT, p.bytes())
    # 4. transporte, handling, limites de interacao
    for f, tipo, at, fmt in ((F_TRANSPORT, 0x70A06C31, 0x28, 'A'), (F_HANDLING, 0xC182020B, 0, 'B')):
        novo, k = psin_clonar(raw(f), mapas, tipo, at, fmt)
        if novo:
            grava(f, novo); print(f'  {f}: {k} itens')
    # (limites de interacao, F_BOUNDS: tabela de hash de dois blocos, ainda nao clonada)
    # 5. metadados juntos (XML): os objetos do vehicleinfo e do lights de cada base, renomeados, no fim da lista
    texto = xml(F_MERGED)
    a = texto.index('  <_0xB411FA7E n="')
    n0 = int(re.match(r'  <_0xB411FA7E n="(\d+)"', texto[a:]).group(1))
    fim = texto.index('\n  </_0xB411FA7E>', a)
    extra, k = [], 0
    for m in mapas:
        for f in ('vehicleinfo', 'lights'):
            t = xml(f'{META}/{m.base}/{f}.zmt')
            a2 = t.index('  <_0xB411FA7E n="'); z2 = t.index('\n  </_0xB411FA7E>', a2)
            corpo = t[t.index('\n', a2) + 1:z2]
            itens = re.findall(r'(    <Item type=.*?\n    </Item>)', corpo, re.S)
            k += len(itens)
            c = m.xml('\n'.join(itens))
            if pintura is not None:
                c = re.sub(r'<_0x5BDC13E3>\d+</_0x5BDC13E3>', f'<_0x5BDC13E3>{pintura}</_0x5BDC13E3>', c)
            extra.append(c)
    cab_velho = f'  <_0xB411FA7E n="{n0}"'
    texto = texto[:a] + f'  <_0xB411FA7E n="{n0 + k}"' + texto[a + len(cab_velho):fim] + '\n' + '\n'.join(extra) + texto[fim:]
    grava(F_MERGED + '.xml', texto); print(f'  {F_MERGED}: {k} objetos')
    if pintura is not None:
        for m in mapas:
            b = bytearray(open(os.path.join(mod, f'{META}/{m.novo}/vehicleinfo.zmt'.replace('/', os.sep)), 'rb').read())
            for c in set(int(x) for x in re.findall(r'<_0x5BDC13E3>(\d+)</', xml(f'{META}/{m.base}/vehicleinfo.zmt'))):
                b = bytearray(bytes(b).replace(struct.pack('<I', c), struct.pack('<I', pintura)))
            grava(f'{META}/{m.novo}/vehicleinfo.zmt', bytes(b))
    # 6. .meta de texto
    for f, tag in ((F_TINTS, 'vehicleName'), (F_LIGHTS, 'vehicleModelName')):
        t = meta_clonar(raw(f).decode('utf-8'), mapas, tag)
        if t:
            grava(f, t.encode('utf-8')); print(f'  {f}: clonado')
    json.dump({m.novo: dict(base=m.base, joaat=f'0x{joaat(m.novo):08X}', name64=f'0x{name64(m.novo)[0]:016X}') for m in mapas},
              open(os.path.join(mod, 'veiculos_novos.json'), 'w'), indent=1)
    print('PRONTO:', mod)


if __name__ == '__main__':
    main()
