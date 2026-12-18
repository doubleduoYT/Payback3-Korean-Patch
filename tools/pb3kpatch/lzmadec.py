"""Pure-Python LZMA1 ("LZMA alone") decoder.

Python's built-in ``lzma`` module (liblzma) refuses ``lc + lp > 4``, but the
game's FE.amct texture uses lc=5, lp=1, pb=1.  This decoder follows the
reference LzmaSpec decoder and accepts any valid properties.  It stops after
the size given in the header (like the engine's ``LZMA_FINISH_ANY``).
"""

from __future__ import annotations

import struct

_kNumBitModelTotalBits = 11
_kBitModelTotal = 1 << 11
_kNumMoveBits = 5
_kTopValue = 1 << 24


class LzmaDecodeError(Exception):
    pass


def decode_alone(blob: bytes, out_size: int | None = None) -> bytes:
    if len(blob) < 13:
        raise LzmaDecodeError("stream too short")
    props = blob[0]
    if props >= 9 * 5 * 5:
        raise LzmaDecodeError("bad properties byte")
    lc = props % 9
    props //= 9
    lp = props % 5
    pb = props // 5
    dict_size, = struct.unpack_from("<I", blob, 1)
    size, = struct.unpack_from("<Q", blob, 5)
    if out_size is None:
        if size == 0xFFFFFFFFFFFFFFFF:
            raise LzmaDecodeError("unknown size not supported")
        out_size = size
    return _decode(blob, 13, lc, lp, pb, out_size)


def _decode(src: bytes, pos: int, lc: int, lp: int, pb: int, out_size: int) -> bytes:  # noqa: C901
    out = bytearray(out_size)
    olen = 0
    src_len = len(src)

    # range decoder state
    if src[pos] != 0:
        raise LzmaDecodeError("bad range coder start")
    code = int.from_bytes(src[pos + 1:pos + 5], "big")
    rng = 0xFFFFFFFF
    pos += 5

    lit_probs = [1024] * (0x300 << (lc + lp))
    pb_mask = (1 << pb) - 1
    lp_mask = (1 << lp) - 1
    is_match = [1024] * (12 << 4)
    is_rep = [1024] * 12
    is_rep_g0 = [1024] * 12
    is_rep_g1 = [1024] * 12
    is_rep_g2 = [1024] * 12
    is_rep0_long = [1024] * (12 << 4)
    pos_slot = [[1024] * 64 for _ in range(4)]
    pos_decoders = [1024] * (1 + 114)
    align = [1024] * 16

    def new_len():
        return {"choice": [1024, 1024], "low": [[1024] * 8 for _ in range(16)],
                "mid": [[1024] * 8 for _ in range(16)], "high": [1024] * 256}

    len_dec = new_len()
    rep_len_dec = new_len()
    state = 0
    rep0 = rep1 = rep2 = rep3 = 0

    # The bit decoder is inlined via closures over mutable state lists for speed.
    st = [rng, code, pos]

    def bit(probs, i):
        r, c, p = st
        prob = probs[i]
        bound = (r >> 11) * prob
        if c < bound:
            r = bound
            probs[i] = prob + ((2048 - prob) >> 5)
            b = 0
        else:
            r -= bound
            c -= bound
            probs[i] = prob - (prob >> 5)
            b = 1
        if r < 0x1000000:
            r = (r << 8) & 0xFFFFFFFF
            c = ((c << 8) | (src[p] if p < src_len else 0)) & 0xFFFFFFFF
            p += 1
        st[0], st[1], st[2] = r, c, p
        return b

    def bittree(probs, num_bits):
        m = 1
        for _ in range(num_bits):
            m = (m << 1) + bit(probs, m)
        return m - (1 << num_bits)

    def bittree_rev(probs, num_bits, base=0):
        m = 1
        sym = 0
        for i in range(num_bits):
            b = bit(probs, base + m)
            m = (m << 1) + b
            sym |= b << i
        return sym

    def direct(num_bits):
        r, c, p = st
        res = 0
        for _ in range(num_bits):
            r >>= 1
            if c >= r:
                c -= r
                res = (res << 1) | 1
            else:
                res <<= 1
            if r < 0x1000000:
                r = (r << 8) & 0xFFFFFFFF
                c = ((c << 8) | (src[p] if p < src_len else 0)) & 0xFFFFFFFF
                p += 1
        st[0], st[1], st[2] = r, c, p
        return res

    def decode_len(ld, pos_state):
        if bit(ld["choice"], 0) == 0:
            return bittree(ld["low"][pos_state], 3)
        if bit(ld["choice"], 1) == 0:
            return 8 + bittree(ld["mid"][pos_state], 3)
        return 16 + bittree(ld["high"], 8)

    while olen < out_size:
        pos_state = olen & pb_mask
        if bit(is_match, (state << 4) + pos_state) == 0:
            prev = out[olen - 1] if olen else 0
            base = 0x300 * (((olen & lp_mask) << lc) + (prev >> (8 - lc)))
            if state >= 7:
                match_byte = out[olen - rep0 - 1]
                sym = 1
                while sym < 0x100:
                    mbit = (match_byte >> 7) & 1
                    match_byte = (match_byte << 1) & 0xFF
                    b = bit(lit_probs, base + ((1 + mbit) << 8) + sym)
                    sym = (sym << 1) | b
                    if mbit != b:
                        while sym < 0x100:
                            sym = (sym << 1) | bit(lit_probs, base + sym)
                        break
            else:
                sym = 1
                while sym < 0x100:
                    sym = (sym << 1) | bit(lit_probs, base + sym)
            out[olen] = sym & 0xFF
            olen += 1
            state = 0 if state < 4 else (state - 3 if state < 10 else state - 6)
            continue

        if bit(is_rep, state):
            if olen == 0:
                raise LzmaDecodeError("rep match at start")
            if bit(is_rep_g0, state) == 0:
                if bit(is_rep0_long, (state << 4) + pos_state) == 0:
                    state = 9 if state < 7 else 11
                    out[olen] = out[olen - rep0 - 1]
                    olen += 1
                    continue
            else:
                if bit(is_rep_g1, state) == 0:
                    dist = rep1
                else:
                    if bit(is_rep_g2, state) == 0:
                        dist = rep2
                    else:
                        dist = rep3
                        rep3 = rep2
                    rep2 = rep1
                rep1 = rep0
                rep0 = dist
            length = decode_len(rep_len_dec, pos_state)
            state = 8 if state < 7 else 11
        else:
            rep3, rep2, rep1 = rep2, rep1, rep0
            length = decode_len(len_dec, pos_state)
            state = 7 if state < 7 else 10
            lstate = length if length < 3 else 3
            slot = bittree(pos_slot[lstate], 6)
            if slot < 4:
                dist = slot
            else:
                nd = (slot >> 1) - 1
                dist = (2 | (slot & 1)) << nd
                if slot < 14:
                    dist += bittree_rev(pos_decoders, nd, dist - slot)
                else:
                    dist += direct(nd - 4) << 4
                    dist += bittree_rev(align, 4)
                if dist == 0xFFFFFFFF:
                    break  # end marker
            rep0 = dist
            if rep0 >= olen:
                raise LzmaDecodeError("distance beyond output")
        length += 2
        n = min(length, out_size - olen)
        s = olen - rep0 - 1
        if rep0 + 1 >= n:
            out[olen:olen + n] = out[s:s + n]
        else:
            for k in range(n):
                out[olen + k] = out[s + k]
        olen += n
    if olen != out_size:
        raise LzmaDecodeError(f"stream ended early ({olen}/{out_size})")
    return bytes(out)
