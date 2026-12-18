"""Arquivos PSIN do GTA VI: secoes, blocos e o checksum CHKS (regravados ao salvar)."""
import struct


class Psin:
    """Arquivo PSIN: secoes + tabela de blocos. Permite trocar blocos e regravar."""

    def __init__(self, data):
        self.secs = []
        p = 0
        while p + 8 <= len(data):
            tag = data[p:p + 4]
            n = struct.unpack('>I', data[p + 4:p + 8])[0]
            self.secs.append([tag, bytearray(data[p + 8:p + n])])
            p += n
        assert self.secs[0][0] == b'PSIN'
        body = self.secs[0][1]
        heads = []
        q = 0
        while body[q + 8:q + 16] == b'\xaa' * 8:
            heads.append(struct.unpack('<II', body[q:q + 8]))
            q += 16
        off = (8 + len(heads) * 16 + 15) & ~15
        self.blocks = []
        for t, s in heads:
            self.blocks.append([t, bytearray(body[off - 8:off - 8 + s])])
            off = (off + s + 15) & ~15

    def bytes(self):
        n = len(self.blocks)
        body = bytearray()
        for t, b in self.blocks:
            body += struct.pack('<II', t, len(b)) + b'\xaa' * 8
        off = 8 + len(body)
        for t, b in self.blocks:
            pad = ((off + 15) & ~15) - off
            body += b'\x70' * pad
            off += pad
            body += b
            off += len(b)
        self.secs[0][1] = body
        for s in self.secs:
            if s[0] == b'LRSC':
                struct.pack_into('<H', s[1], 0x3C, n)
        out = bytearray()
        for tag, b in self.secs:
            out += tag + struct.pack('>I', len(b) + 8) + b
        # CHKS: {u32 BE tamanho, u32 BE joaat(semente 0x3FAC7125) de bytes com sinal, 0x7A707070}
        i = out.rfind(b'CHKS')
        out[i + 8:i + 16] = b'\0' * 8
        h = 0x3FAC7125
        for c in out:
            c = c - 256 if c > 127 else c
            h = (h + c) & 0xFFFFFFFF
            h = (h + (h << 10)) & 0xFFFFFFFF
            h ^= h >> 6
        h = (h + (h << 3)) & 0xFFFFFFFF
        h ^= h >> 11
        h = (h + (h << 15)) & 0xFFFFFFFF
        out[i + 8:i + 12] = struct.pack('>I', len(out))
        out[i + 12:i + 16] = struct.pack('>I', h)
        return bytes(out)
