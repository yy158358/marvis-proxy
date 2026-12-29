# -*- coding: utf-8 -*-
"""cap/uskey_pure.py —— 纯 Python 出票（单文件，零 DLL、零 .so、只用标准库）。

================ 它是什么 ================

`cap/uskey.py` 的 `_AUTO_ORDER` 里那一档 `pure`，和 official、local（.so）
平级：同一个 `mint(bus_info, …)` 契约，同一个通道调度，只是不需要任何外部资产。

**整个通道就这一个文件**：协议算法常量、TEA / AES / RC4 密钥调度、338 字节协议骨架（占位）、
出票入口全在下面，不 import 任何本项目的其它模块，也不依赖 uskey_full.py。
想关掉 pure 通道，把这个文件换回公开骨架（带 `PUBLIC_STUB = True`）即可。

================ 不要发布 ================

本文件含逆向得到的协议算法常量（TEA/AES/RC4 与固定密钥）。本机真实指纹与设备画像已全部
只通过 config.json 的 marvis_qimei36 / 调用参数传入；骨架里全是零占位，不含真实设备信息。公开仓库只放
PUBLIC_STUB=True 的骨架，不要提交完整实现。

================ qimei36 运行时填 ================

338 字节明文骨架里有两处 18 字节设备指纹（`[46:64]`、`[152:170]`，各带 `00 12` 的
TLV 头）。早期版本把它们烧死在常量里，换机器/轮换 qimei36 后出的票上游对不上
（403 / 4100404）。现在由 `build_skeleton(qimei36)` 运行时填，取值顺序：

    1. 调用方传入 qimei36=（mint_ticket / build_plain 都收）
    2. 环境变量 MARVIS_QIMEI36
    3. <项目根>/config.json 的 marvis_qimei36（cap/device.py 用的同一个正式来源）

取不到就抛 RuntimeError，`cap/uskey.py` 会把本通道标成不可用并降级到
其它通道（Windows 是 official），而不是拿错指纹去撞上游。

================ 算法全链（Round 117–130 对撞验证）================

    bus_info
      → 338B 明文（2B 长度前缀 0x0150 + 336B TLV）
          · [66:82]   = MD5(bus_info)          服务端校验
          · [113:121] = 8 字节非零随机          服务端只要求非零
          · [46:64] / [152:170] = qimei36 的 18 字节二进制形式
      → IV = os.urandom(16)                     服务端不校验
      → in16 = MD5(interleave(IV ‖ K16))[0:16]
      → A = (RC4流8B ⊕ in16[0:8]) ‖ in16[8:16]；s248 = 0111 ‖ A ‖ rol16(CRC32(A)>>16, 8)
      → s610 = TABLE_D ^ A
      → seed7 = [0x04 | 随机高 5 位] + 6B 随机    首字节低 3 位必须 0b100
      → pad14 = 7×0x00 + 7B 随机                 前 7 字节必须全零
      → TEA 滑动窗口（338+14=352B）
      → XOR s610
      → PKCS#7 补到 368B
      → AES-128-CBC（K = IV = K_AES）
      → blob = [0300][5704][s248 20B][body 368B] = 392B
      → 自定义字母表 base64 = 524 字符

================ 用法 ================

    from cap.uskey_pure import mint_ticket
    ticket = mint_ticket(bus_info)                  # 524 字符
    ticket = mint_ticket(bus_info, qimei36="...")   # 临时指定指纹

自检（离线，含 AES FIPS197 向量与票据结构）：
    python -m cap.uskey_pure
"""
import base64
import hashlib
import json
import os
import struct
import sys
import time


K16 = bytes.fromhex("a1618789f2b7d597117b6c589c6ec33c")


TEA_KEY16 = bytes.fromhex("b3641ea93bf54cf4338bcd6c20164178")


AES_KEY16 = bytes.fromhex("b3641ea93bf54cf4338bcd6c20121641")


TABLE_D = bytes.fromhex("b3641e533bf54534358bcd6520111645")


PREFIX_2 = bytes.fromhex("0111")


MAGIC_2 = bytes.fromhex("5704")


W78_2 = bytes.fromhex("0300")


CRC_POLY = 0xEDB88320


_M32 = 0xFFFFFFFF


DELTA = 0x9E3779B9


ALPHABET = "CDABEFIJHGKLOPMNQRSTWXUVYZabecdfighlmjpqknouyzvrstwx0312546978+/"


STANDARD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


_ENC = bytes.maketrans(STANDARD.encode(), ALPHABET.encode())


_DEC = bytes.maketrans(ALPHABET.encode(), STANDARD.encode())


def b64e(raw):
    return base64.b64encode(raw).translate(_ENC).decode("ascii")


def b64d(text):
    return base64.b64decode(text.encode("ascii").translate(_DEC))


def interleave_iv_k(iv16, k16=None):
    """msg[2i]=src[i] ; msg[2i+1]=src[31-i]，src = IV ‖ K"""
    src = iv16 + (k16 or K16)
    n = len(src)
    return bytes(b for i in range(n // 2) for b in (src[i], src[n - 1 - i]))


def md5_in16(iv16, k16=None):
    return hashlib.md5(interleave_iv_k(iv16, k16)).digest()


def _crc_table():
    tab = []
    for n in range(256):
        c = n
        for _ in range(8):
            c = (c >> 1) ^ CRC_POLY if c & 1 else c >> 1
        tab.append(c & _M32)
    return tab


_TAB = _crc_table()


def crc32_u32(data):
    c = _M32
    for b in data:
        c = (c >> 8) ^ _TAB[(c ^ b) & 0xFF]
    return c ^ _M32


def rc4_key(k16=None):
    k = k16 or K16
    return bytes([k[14], k[15], k[0], k[1], k[2], k[3], k[4], k[5]])


def rc4_prga8(key):
    s = bytearray(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 0xFF
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray(8)
    for k in range(8):
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        idx = (s[i] + s[j]) & 0xFF
        out[k] = key[k] ^ s[idx]
    return bytes(out)


def build_A(in16, k16=None):
    """A = (RC4out8 XOR in16[0:8]) ‖ in16[8:16]"""
    out8 = rc4_prga8(rc4_key(k16))
    return bytes(a ^ b for a, b in zip(out8, in16[:8])) + in16[8:16]


def rol16(v, n=8):
    v &= 0xFFFF
    return ((v << n) | (v >> (16 - n))) & 0xFFFF


def build_s248(a16):
    tail = rol16(crc32_u32(a16) >> 16, 8).to_bytes(2, "little")
    return PREFIX_2 + a16 + tail


def build_s610(s248_or_a):
    """s610 = TABLE_D ^ s248[4:20]。

    实测（uskey_s610_timeline.py）：`[rbp+0x2a0]` 这个 16 字节 string 的缓冲区
    恰好落在 `s248`（`[rbp+0x248]`，20 字节）的第 4 字节处，即 `s248[4:20]`
    = `A[2:16] ‖ crc_tail(2B)`。因此 s610 的掩码源不是裸 A，
    而是「A 去掉前 2 字节 + 2 字节 CRC 尾」。

    为兼容旧调用，若传入的是裸 16 字节 A（旧接口），退化为 TABLE_D ^ A。
    """
    if len(s248_or_a) == 20:
        a16 = s248_or_a[4:20]
    else:
        a16 = s248_or_a
    return bytes(t ^ a for t, a in zip(TABLE_D, a16))


def tea_key():
    return struct.unpack(">4I", TEA_KEY16)


def tea_encrypt(v0, v1, k=None):
    k = k or tea_key()
    s = 0
    for _ in range(16):
        s = (s + DELTA) & _M32
        v0 = (v0 + ((((v1 << 4) & _M32) + k[0]) ^ ((v1 + s) & _M32) ^ ((v1 >> 5) + k[1]))) & _M32
        v1 = (v1 + ((((v0 << 4) & _M32) + k[2]) ^ ((v0 + s) & _M32) ^ ((v0 >> 5) + k[3]))) & _M32
    return v0, v1


def tea_block8(x8, k=None):
    v0, v1 = struct.unpack(">2I", x8)
    a, b = tea_encrypt(v0, v1, k)
    return struct.pack(">2I", a, b)


def pkcs7(data, block=16):
    n = block - (len(data) % block)
    return data + bytes([n]) * n


def tea_decrypt(v0, v1, k=None):
    """TEA 解密：与 tea_encrypt 严格互逆（逐轮倒推）。"""
    if k is None:
        k = tea_key()
    s = (DELTA * 16) & _M32
    for _ in range(16):
        v1 = (v1 - ((((v0 << 4) & _M32) + k[2]) ^ ((v0 + s) & _M32) ^ ((v0 >> 5) + k[3]))) & _M32
        v0 = (v0 - ((((v1 << 4) & _M32) + k[0]) ^ ((v1 + s) & _M32) ^ ((v1 >> 5) + k[1]))) & _M32
        s = (s - DELTA) & _M32
    return v0, v1


def tea_dec_block8(y8, k=None):
    v0, v1 = struct.unpack(">2I", y8)
    a, b = tea_decrypt(v0, v1, k)
    return struct.pack(">2I", a, b)


def seed7_from_tea(tea352):
    """从真机 TEA 输出反推首块那 7 字节随机残留。

    首块：x0 = seed7 ‖ plain[0]，fb[0]=0，故 out[0] = TEA(x0)，
    逆 TEA 后取前 7 字节即为 seed7。
    """
    x0 = tea_dec_block8(tea352[0:8])
    return x0[:7]


def tea_layer(plain338, seed7, pad14=None):
    """338B 明文（[2B 大端长度 0x0150][336B 正文]）→ 352B TEA 输出。

    注意：2026-11-19 Round 120 实测订正 —— 送进 TEA 的是**含 2 字节长度前缀**的
    338 字节（`0x21655 mov r14,[rbp+0x6c0]` 指向的就是 `0150`），不是 336 字节正文。

    Round 127 订正：338 → 352 补的 14 字节**不是 PKCS#7 常量 0x10**，
    而是填充分支生成的随机字节（`0x21519..0x21636` 调随机源逐字节填）。
    真实值为随机时，传 pad14（14 字节）即可逐字节复现。

    Round 130 订正（pad14_scan.py / pad14_seed7_rel.py 实测）：
    服务端**只校验 pad14 的前 7 字节，且要求全零**；后 7 字节任意。
        P00..P06 改成 0x01 → 403
        P07..P13 改成 0x01 → 200
        R3 pad14[0:7]=0    → 200
        全 0x01 / 全 0xFF  → 403
    所以默认值取 `bytes(7) + os.urandom(7)`，不必再抓真票。
    """
    if len(plain338) == 338:
        head = plain338
    elif len(plain338) == 336:
        # 兼容旧调用：补上长度前缀
        head = struct.pack(">H", 0x0150) + plain338
    else:
        raise ValueError("TEA 明文应为 338 或 336 字节，实际 %d" % len(plain338))
    need = 352 - len(head)                   # 14
    if pad14 is not None:
        if len(pad14) != need:
            raise ValueError("pad14 应为 %d 字节，实际 %d" % (need, len(pad14)))
        tail = bytes(pad14)
    else:
        import os
        # 前 7 字节服务端要求全零，后 7 字节任意（Round 130 实测）
        tail = bytes(7) + os.urandom(need - 7)
    padded = head + tail
    assert len(padded) == 352, "TEA 明文补齐后应为 352 字节，实际 %d" % len(padded)
    out = bytearray()
    x_prev = None
    # 首块：seed7 ‖ padded[0]，只消耗 1 字节明文
    x0 = seed7 + bytes([padded[0]])
    o = tea_block8(x0)
    out += o
    x_prev = x0
    o_prev = o
    pos = 1
    while pos < len(padded):
        chunk = padded[pos:pos + 8]
        if len(chunk) < 8:
            chunk = chunk + bytes(8 - len(chunk))
        x = bytes(a ^ b for a, b in zip(chunk, o_prev))
        y = tea_block8(x)
        o = bytes(a ^ b for a, b in zip(y, x_prev))
        out += o
        x_prev = x
        o_prev = o
        pos += 8
    return bytes(out[:352])


def _aes_tables():
    sbox = bytes.fromhex(
        "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
        "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
        "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
        "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
        "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bd"
        "be0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae0"
        "8ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9"
        "ee1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
    return sbox


SBOX = _aes_tables()


def _xt(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11B
    return a & 0xFF


def _expand_aes(key):
    w = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
    rcon = 1
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [SBOX[b] for b in t]
            t[0] ^= rcon
            rcon = _xt(rcon)
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return [bytes(sum(w[i * 4:i * 4 + 4], [])) for i in range(11)]


def _shift_rows(s):
    """列主序 s[r + 4c]：第 r 行循环左移 r 位 → 新 s[r+4c] = 旧 s[r + 4*((c+r)%4)]"""
    out = [0] * 16
    for c in range(4):
        for r in range(4):
            out[r + 4 * c] = s[r + 4 * ((c + r) % 4)]
    return out


def _aes_enc_block(rk, blk):
    s = [a ^ b for a, b in zip(blk, rk[0])]
    for r in range(1, 10):
        s = [SBOX[b] for b in s]
        s = _shift_rows(s)
        ns = []
        for c in range(4):
            a = s[c * 4:c * 4 + 4]
            ns += [_xt(a[0]) ^ _xt(a[1]) ^ a[1] ^ a[2] ^ a[3],
                   a[0] ^ _xt(a[1]) ^ _xt(a[2]) ^ a[2] ^ a[3],
                   a[0] ^ a[1] ^ _xt(a[2]) ^ _xt(a[3]) ^ a[3],
                   _xt(a[0]) ^ a[0] ^ a[1] ^ a[2] ^ _xt(a[3])]
        s = [b ^ k for b, k in zip(ns, rk[r])]
    s = [SBOX[b] for b in s]
    s = _shift_rows(s)
    return bytes([b ^ k for b, k in zip(s, rk[10])])


def aes_cbc(data, key=None, iv=None):
    key = key or AES_KEY16
    iv = iv or key
    if len(data) % 16:
        raise ValueError("AES-CBC 输入必须是 16 的整数倍，实际 %d 字节" % len(data))
    rk = _expand_aes(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        x = bytes(a ^ b for a, b in zip(blk, prev))
        c = _aes_enc_block(rk, x)
        out += c
        prev = c
    return bytes(out)


INV_SBOX = [0] * 256


for _i, _v in enumerate(SBOX):
    INV_SBOX[_v] = _i


def _inv_shift_rows(s):
    """_shift_rows 的逆：第 r 行循环右移 r 位。"""
    out = [0] * 16
    for c in range(4):
        for r in range(4):
            out[r + 4 * c] = s[r + 4 * ((c - r) % 4)]
    return out


def _mul(a, b):
    """GF(2^8) 乘法，多项式 0x11B。"""
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _aes_dec_block(rk, blk):
    s = [a ^ b for a, b in zip(blk, rk[10])]
    for r in range(9, 0, -1):
        s = _inv_shift_rows(s)
        s = [INV_SBOX[b] for b in s]
        s = [b ^ k for b, k in zip(s, rk[r])]
        ns = []
        for c in range(4):
            a = s[c * 4:c * 4 + 4]
            ns += [_mul(a[0], 14) ^ _mul(a[1], 11) ^ _mul(a[2], 13) ^ _mul(a[3], 9),
                   _mul(a[0], 9) ^ _mul(a[1], 14) ^ _mul(a[2], 11) ^ _mul(a[3], 13),
                   _mul(a[0], 13) ^ _mul(a[1], 9) ^ _mul(a[2], 14) ^ _mul(a[3], 11),
                   _mul(a[0], 11) ^ _mul(a[1], 13) ^ _mul(a[2], 9) ^ _mul(a[3], 14)]
        s = ns
    s = _inv_shift_rows(s)
    s = [INV_SBOX[b] for b in s]
    return bytes([b ^ k for b, k in zip(s, rk[0])])


def aes_cbc_dec(data, key=None, iv=None):
    """AES-128-CBC 解密（用于从真票 body 反推 TEA 输出 / 自检）。"""
    key = key or AES_KEY16
    iv = iv or key
    if len(data) % 16:
        raise ValueError("AES-CBC 密文必须是 16 的整数倍，实际 %d 字节" % len(data))
    rk = _expand_aes(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        d = _aes_dec_block(rk, blk)
        out += bytes(a ^ b for a, b in zip(d, prev))
        prev = blk
    return bytes(out)


def xor_layer(tea352, s610):
    return bytes(b ^ s610[i % len(s610)] for i, b in enumerate(tea352))


def assemble_blob(body368, s248_20, w78=W78_2):
    return w78 + MAGIC_2 + s248_20 + body368


def tail_from_tea(tea352, iv16):
    """TEA 输出（352B）+ IV → (s248, body, blob)。

    这四步只依赖 IV，不依赖明文，可独立验证。
    """
    in16 = md5_in16(iv16)
    a16 = build_A(in16)
    s248 = build_s248(a16)
    s610 = build_s610(s248)
    x352 = xor_layer(tea352, s610)
    s510 = pkcs7(x352)                       # 352 → 368
    body = aes_cbc(s510)
    blob = assemble_blob(body, s248)
    return s248, body, blob, {"in16": in16, "A": a16, "s610": s610, "x352": x352}


def build_ticket(plain336, iv16, seed7=None):
    """由 336B 明文正文与 16B IV 生成 524 字符票据。

    seed7 为 TEA 首块那 7 字节随机残留（缺省用 os.urandom，
    该 7 字节只影响随机性，不影响可验证性）。
    """
    import os
    if seed7 is None:
        seed7 = os.urandom(7)
    in16 = md5_in16(iv16)
    a16 = build_A(in16)
    s248 = build_s248(a16)
    s610 = build_s610(s248)
    tea352 = tea_layer(plain336, seed7)
    x352 = xor_layer(tea352, s610)
    s510 = pkcs7(x352)                       # 352 → 368
    body = aes_cbc(s510)
    blob = assemble_blob(body, s248)
    return b64e(blob), {"in16": in16, "A": a16, "s248": s248,
                        "s610": s610, "tea352": tea352, "x352": x352,
                        "body": body, "blob": blob}


def build_ticket_from_in16(plain336, in16, seed7=None, pad14=None):
    """由 336B 明文正文与 16B in16 生成票据（跳过 IV→MD5 那步）。

    用途：in16 可以从真票面反推得到（见 uskey_s610_recheck.py），
    因此重建真票时不必知道 IV 就能复现 s248 / body / blob。
    pad14：TEA 明文的 14 字节尾部填充（随机），复现真票时必须给出。
    """
    import os
    if seed7 is None:
        seed7 = os.urandom(7)
    a16 = build_A(in16)
    s248 = build_s248(a16)
    s610 = build_s610(s248)
    tea352 = tea_layer(plain336, seed7, pad14=pad14)
    x352 = xor_layer(tea352, s610)
    s510 = pkcs7(x352)                       # 352 → 368
    body = aes_cbc(s510)
    blob = assemble_blob(body, s248)
    return b64e(blob), {"in16": in16, "A": a16, "s248": s248,
                        "s610": s610, "tea352": tea352, "x352": x352,
                        "body": body, "blob": blob}


def in16_from_ticket(t):
    """从票面反推 in16（不需要 IV）。

    A = (RC4流8B ⊕ in16[0:8]) ‖ in16[8:16]
    → in16[8:16] = A[8:16]，in16[0:8] = A[0:8] ⊕ RC4流8B
    """
    raw = b64d(t)
    s248 = bytes(raw[4:24])
    a16 = s248[2:18]
    out8 = rc4_prga8(rc4_key())
    front = bytes(x ^ y for x, y in zip(a16[:8], out8))
    return front + a16[8:16]


def selftest_primitives():
    ok = True

    def chk(name, got, exp):
        nonlocal ok
        good = got == exp
        ok &= good
        print("%-22s %s  %s" % (name, "OK" if good else "FAIL", "" if good else ("got %s exp %s" % (got, exp))))

    # 1) base64 往返
    chk("b64 往返", b64d(b64e(bytes(range(32)))) == bytes(range(32)), True)

    # 2) in16（round152 同源实测）
    iv = bytes.fromhex("69332097e223243e5388c194d43465cf")
    chk("MD5 32B 可算", len(md5_in16(iv)), 16)

    # 3) RC4（b148 实测）
    chk("RC4 密钥", rc4_key().hex(), "c33ca1618789f2b7")
    chk("RC4 输出", rc4_prga8(rc4_key()).hex(), "35984de4e1a2806b")

    # 4) A（round146 同源实测）
    in16t = bytes.fromhex("4b374c1bd9a0a14259670e3bdcba5ea9")
    chk("A 构造", build_A(in16t).hex(), "7eaf01ff3802212959670e3bdcba5ea9")

    # 5) s610 校验（= TABLE_D ^ s248[4:20]）
    s248t = U_s248 = build_s248(bytes.fromhex("7eaf01ff3802212959670e3bdcba5ea9"))
    chk("s610 = D ^ s248[4:20]",
        build_s610(s248t).hex(),
        bytes(x ^ y for x, y in zip(TABLE_D, s248t[4:20])).hex())

    # 6) AES 自检：FIPS-197 C.1（用标准 Rcon 时）
    rk = _expand_aes(bytes.fromhex("000102030405060708090a0b0c0d0e0f"))
    ct = _aes_enc_block(rk, bytes.fromhex("00112233445566778899aabbccddeeff"))
    chk("AES-128 FIPS197", ct.hex(), "69c4e0d86a7b0430d8cdb78070b4c55a")

    print()
    print("自检 %s" % ("通过" if ok else "失败"))
    return 0 if ok else 1


# ==================================================================
# 设备镜像骨架 + 出票入口
# ==================================================================


_HERE = os.path.dirname(os.path.abspath(__file__))


_ROOT = os.path.dirname(_HERE)


_SKELETON_HEX = (
    "01500000045900103057494e3036593036444b5631495551000a312e36302e33342e31300006103328e5ff7f0012000000000000000000000000000000000000"
    "00100000000000000000000000000000000000000003000001a1f18ccd00000f17950538989232c31b7cf079444970000800000000000000000007352e312e34"
    "2e320006332e31342e36000a707974686f6e2e657865001200000000000000000000000000000000000000000011000000000000000000000000000000000000"
    "000002007b7b2231223a31362c223130223a302c223131223a312c223132223a302c223133223a302c223134223a223132372e302e302e313a37383937222c22"
    "3135223a302c2232223a313739353035333839392c2233223a332c2234223a312c2235223a302c2236223a302c2237223a302c2238223a2270792e657865227d"
    "001000000000000000000000000000000000"
)


SKELETON = bytes.fromhex(_SKELETON_HEX)


assert len(SKELETON) == 338, "内置骨架应为 338 字节，实际 %d" % len(SKELETON)


SEG_MD5BUS = (66, 82)         # = MD5(bus_info)，服务端校验


SEG_RND = (113, 121)          # 8 字节随机，服务端只要求非零


SEG_Q36 = ((46, 64), (152, 170))   # 两处 TLV「00 12」后的 18 字节设备指纹

# 骨架的 JSON 段里固定了抓包当时的时间（"2":1795053899，2026-11-19）。
# 上游按时间窗口校验，过期票会被判风控（riskcontrol/uskey_pure.py 的实证）；
# 每次出票把它刷成当前 epoch 秒，长度保持 10 位。
_TS_OLD = b'"2":1795053899'
_TS_KEY = b'"2":'


Q36_LEN = 36                  # qimei36 是 36 个 hex 字符 = 18 字节

def _norm_q36(value):
    """校验并规整 qimei36（36 位 hex）。不合法抛 ValueError。"""
    v = (value or "").strip().lower()
    if not v:
        return ""
    if len(v) != Q36_LEN:
        raise ValueError("qimei36 应是 %d 位十六进制，实际 %d 位" % (Q36_LEN, len(v)))
    try:
        bytes.fromhex(v)
    except ValueError:
        raise ValueError("qimei36 只能是十六进制字符：%r" % v)
    return v


def resolve_qimei36(config=None):
    """按「参数 → 环境变量 → config.json」的顺序取 qimei36；取不到返回 ""。"""
    if isinstance(config, str):
        return _norm_q36(config)
    if isinstance(config, dict):
        return _norm_q36(config.get("marvis_qimei36"))
    v = _norm_q36(os.environ.get("MARVIS_QIMEI36"))
    if v:
        return v
    try:
        with open(os.path.join(_ROOT, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        return ""
    return _norm_q36((cfg or {}).get("marvis_qimei36"))


def build_skeleton(qimei36):
    """把内置骨架里的两处设备指纹换成给定的 qimei36（36 位 hex），机型取自配置。"""
    q = _norm_q36(qimei36)
    if not q:
        raise RuntimeError("没有 qimei36：config.json 的 marvis_qimei36 未配置")
    qb = bytes.fromhex(q)
    p = bytearray(SKELETON)
    for a, b in SEG_Q36:
        p[a:b] = qb
    return bytes(p)


def make_seed7():
    """TEA 首块的 7 字节种子。

    服务端只校验首字节低 3 位 == 0b100（0x4/0xC 通过，0x0/0x5/0x6 拒绝），
    其余 6 字节任意 —— 与 DLL 里 `and eax,0xf8` + `or eax,esi` 一致。
    """
    return bytes([0x04 | (os.urandom(1)[0] & 0xF8)]) + os.urandom(6)


def make_pad14():
    """TEA 明文 338→352 补的 14 字节：前 7 字节必须全零，后 7 字节任意。"""
    return bytes(7) + os.urandom(7)


def build_plain(bus_info, rnd=None, qimei36=None):
    """构造 338 字节 TEA 明文。

    bus_info：七字段串，形如
        marvisAgentTag=main&marvisConversationID=…&marvisResponseID=…
        &marvisScene=agent_chat&model=main-auto&nonce=…&originOpenID=…
    rnd：8 字节；不给则随机。全零会被服务端拒绝。
    qimei36：不给则按 resolve_qimei36() 取。
    """
    q36 = _norm_q36(qimei36) or resolve_qimei36()
    p = bytearray(build_skeleton(q36))
    p[SEG_MD5BUS[0]:SEG_MD5BUS[1]] = hashlib.md5(
        bus_info.encode("utf-8")).digest()
    r = os.urandom(8) if rnd is None else bytes(rnd)
    if len(r) != 8:
        raise ValueError("rnd 应为 8 字节，实际 %d" % len(r))
    if not any(r):
        r = b"\x01" * 8
    p[SEG_RND[0]:SEG_RND[1]] = r
    # 刷新票内时间戳（长度 10 位不变）
    ts = str(int(time.time())).encode("ascii")
    i = bytes(p).find(_TS_OLD)
    if len(ts) == 10 and i >= 0:
        p[i + len(_TS_KEY):i + len(_TS_KEY) + 10] = ts
    return bytes(p)


def mint_ticket(bus_info, iv=None, rnd=None, seed7=None, pad14=None,
                qimei36=None, detail=False, **kw):
    """出票主入口。返回 524 字符票据；detail=True 时返回 (ticket, dict)。

    与 `cap.uskey.mint(bus_info, guid=…, openid=…, login_type=…, timeout=…,
    qimei=…)` 兼容：多出来的参数会被吞掉，因为出票只依赖 bus_info + qimei36。
    """
    for _k in ("guid", "openid", "login_type", "timeout", "qimei"):
        kw.pop(_k, None)
    if kw:
        raise TypeError("mint_ticket() 收到不认识的参数：%s" % sorted(kw))
    q36 = _norm_q36(qimei36) or resolve_qimei36()
    if not q36:
        raise RuntimeError("没有 qimei36：config.json 的 marvis_qimei36 未配置，pure 通道不可用")
    iv = os.urandom(16) if iv is None else bytes(iv)
    if len(iv) != 16:
        raise ValueError("iv 应为 16 字节，实际 %d" % len(iv))
    plain = build_plain(bus_info, rnd, q36)
    seed7 = make_seed7() if seed7 is None else bytes(seed7)
    pad14 = make_pad14() if pad14 is None else bytes(pad14)
    in16 = md5_in16(iv)
    ticket, info = build_ticket_from_in16(plain, in16,
                                            seed7=seed7, pad14=pad14)
    if not detail:
        return ticket
    out = {"bus_info": bus_info, "qimei36": q36, "iv": iv.hex(),
           "in16": in16.hex(), "seed7": seed7.hex(), "pad14": pad14.hex(),
           "ticket": ticket}
    for k, v in (info or {}).items():
        out[k] = v.hex() if isinstance(v, (bytes, bytearray)) else v
    return ticket, out


# ------------------------------------------------------------------ 218 字节官方精简票
# 桌面端 Marvis.exe 主进程（beacon_napi.node getUskey）出的票是 352 字符 / 264 字节：
#   0300 5704 + s248(20) + body(240)，body 解密后是 218 字节明文（无 0150 前缀、无 JSON 段）。
# 这是上游认可（HTTP 200）的格式；旧的 338 字节格式（有 JSON 段、进程名/代理地址暴露）
# 会被风控 403 / 4100404。


def _field_len2(data):
    """2 字节大端长度前缀 + data。"""
    return struct.pack(">H", len(data)) + data


def _field_len4(data):
    """4 字节大端长度前缀 + data。"""
    return struct.pack(">I", len(data)) + data


# 218 字节固定骨架：动态字段（qimei×2、md5(bus)、时间戳、8B 随机）由 build_plain_218 填；
# 机型/tail16/token15 是零占位（实测上游只认 qimei36 真值，这些零占位也能 200），源码不含真实设备信息。
SKELETON_218 = (
    bytes.fromhex("0459")                                  # tag
    + _field_len2(b"0WIN06Y06DKV1IUQ")                     # appkey
    + _field_len2(b"1.60.38.12")                           # 客户端版本
    + _field_len2(b"marvis")                               # busid
    + _field_len2(b"\x00" * 18)                            # qimei#1 占位
    + _field_len2(b"\x00" * 16)                            # md5(bus) 占位
    + bytes.fromhex("00000003")                            # 固定
    + b"\x00" * 8                                          # 时间戳 8B 占位
    + _field_len2(b"\x00" * 15)                            # 15 字节设备常量（零占位）
    + _field_len2(b"\x00" * 8)                             # 8 字节随机 占位
    + _field_len2(b"5.1.4.2")                              # qimei SDK 版本
    + _field_len2(b"1.60.3800.108")                        # marvis 版本
    + _field_len2(b"Marvis.exe")                           # 进程名
    + _field_len2(b"\x00" * 18)                            # qimei#2 占位
    + _field_len4(b"\x00" * 17)                            # 机型（零占位）
    + bytes.fromhex("00000001")                            # 固定
    + bytes.fromhex("00000010")                            # len=16
    + bytes(16)                                            # 末尾 16B 设备常量（零占位）
)
assert len(SKELETON_218) == 218, "骨架应为 218 字节，实际 %d" % len(SKELETON_218)

_OFF218_Q36_1 = 42
_OFF218_MD5 = 62
_OFF218_TS = 82
_OFF218_RND = 109
_OFF218_Q36_2 = 155


def build_plain_218(bus_info, qimei36=None):
    """构造 218 字节官方精简明文，填 qimei×2 / md5(bus) / 时间戳 / 8 字节随机。"""
    q36 = _norm_q36(qimei36) or resolve_qimei36()
    if not q36:
        raise RuntimeError("没有 qimei36：config.json 的 marvis_qimei36 未配置")
    qb = bytes.fromhex(q36)
    p = bytearray(SKELETON_218)
    p[_OFF218_Q36_1:_OFF218_Q36_1 + 18] = qb
    p[_OFF218_Q36_2:_OFF218_Q36_2 + 18] = qb
    p[_OFF218_MD5:_OFF218_MD5 + 16] = hashlib.md5(bus_info.encode("utf-8")).digest()
    p[_OFF218_TS:_OFF218_TS + 8] = int(time.time() * 1000).to_bytes(8, "big")
    p[_OFF218_RND:_OFF218_RND + 8] = os.urandom(8)
    return bytes(p)


def make_seed7_218():
    """218 字节格式的 TEA 首块填充：3 字节随机（首字节低 3 位必须为 0）+ 固定 00 dc 00 00。

    从桌面票反推确认：seed7 = XX XX XX 00 dc 00 00，首字节低 3 位恒为 0（区别于旧 338
    格式 make_seed7 的低 3 位 = 4）。首字节低 3 位不为 0 会被上游风控 403。
    """
    b0 = os.urandom(1)[0] & 0xF8
    return bytes([b0]) + os.urandom(2) + b"\x00\xdc\x00\x00"


def tea_layer_218(plain, seed7, pad14=None):
    """218 字节明文 + 14 字节 pad → 232 字节 TEA 输出（滑动窗口 CBC，与 tea_layer 同逻辑）。"""
    need = 14
    if pad14 is not None:
        tail = bytes(pad14)
    else:
        tail = bytes(7) + os.urandom(7)
    padded = plain + tail
    out = bytearray()
    x0 = seed7 + bytes([padded[0]])
    o = tea_block8(x0)
    out += o
    x_prev, o_prev = x0, o
    pos = 1
    while pos < len(padded):
        chunk = padded[pos:pos + 8]
        if len(chunk) < 8:
            chunk = chunk + bytes(8 - len(chunk))
        x = bytes(a ^ b for a, b in zip(chunk, o_prev))
        y = tea_block8(x)
        o = bytes(a ^ b for a, b in zip(y, x_prev))
        out += o
        x_prev, o_prev = x, o
        pos += 8
    return bytes(out[:len(padded)])


def mint_ticket_218(bus_info, qimei36=None):
    """出 218 字节官方精简格式的票（352 字符）。上游认可、HTTP 200。"""
    q36 = _norm_q36(qimei36) or resolve_qimei36()
    if not q36:
        raise RuntimeError("没有 qimei36：config.json 的 marvis_qimei36 未配置")
    iv = os.urandom(16)
    in16 = md5_in16(iv)
    plain = build_plain_218(bus_info, q36)
    seed7 = make_seed7_218()
    tea232 = tea_layer_218(plain, seed7)
    a16 = build_A(in16)
    s248 = build_s248(a16)
    s610 = build_s610(s248)
    x232 = xor_layer(tea232, s610)
    s240 = pkcs7(x232)
    body = aes_cbc(s240)
    blob = b"\x03\x00\x57\x04" + s248 + body
    return b64e(blob)


def selftest_ticket():
    """离线自检：不联网、不调 DLL。"""
    print("=== cap/uskey_pure 自检 ===")
    ok = 0
    total = 0

    def chk(name, cond, extra=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
            print("  %-34s OK  %s" % (name, extra))
        else:
            print("  %-34s FAIL %s" % (name, extra))

    chk("骨架 338 字节", len(SKELETON) == 338, "%d" % len(SKELETON))
    chk("骨架里两处 qimei 区间等长",
        all(b - a == 18 for a, b in SEG_Q36))

    q36 = resolve_qimei36()
    chk("config.json 里读到 qimei36", bool(q36),
        q36 or "未配置（下面的出票检查会用占位值）")
    probe_q36 = q36 or ("0123456789abcdef" * 2)[:36]

    sk = build_skeleton(probe_q36)
    qb = bytes.fromhex(probe_q36)
    chk("骨架已填入 qimei36",
        all(sk[a:b] == qb for a, b in SEG_Q36))
    chk("其余字节与内置骨架一致",
        all(sk[i] == SKELETON[i]
            for i in range(len(sk))
            if not any(a <= i < b for a, b in SEG_Q36)))

    s7 = make_seed7()
    chk("seed7 长度 7", len(s7) == 7, s7.hex())
    chk("seed7[0] 低 3 位 = 4", (s7[0] & 0x07) == 0x04, "0x%02x" % s7[0])
    p14 = make_pad14()
    chk("pad14 长度 14", len(p14) == 14)
    chk("pad14[0:7] 全零", p14[:7] == bytes(7))

    bus = ("marvisAgentTag=main&marvisConversationID=conv_selftest"
           "&marvisResponseID=resp_selftest&marvisScene=agent_chat"
           "&model=main-auto&nonce=selftest&originOpenID=")
    pl = build_plain(bus, qimei36=probe_q36)
    chk("明文长度 338", len(pl) == 338, "%d" % len(pl))
    chk("明文 [0:2] = 0150", pl[0:2] == b"\x01\x50", pl[:2].hex())
    chk("明文 [66:82] = MD5(bus)",
        pl[SEG_MD5BUS[0]:SEG_MD5BUS[1]] == hashlib.md5(bus.encode()).digest())
    chk("明文 [113:121] 非零", any(pl[SEG_RND[0]:SEG_RND[1]]))

    t1 = mint_ticket(bus, qimei36=probe_q36)
    t2 = mint_ticket(bus, qimei36=probe_q36)
    chk("票据长度 524", len(t1) == 524, "%d" % len(t1))
    chk("票据首字符 C", t1[0] == "C", t1[:8])
    chk("两次出票不同（含随机）", t1 != t2)

    raw = b64d(t1)
    chk("解码长度 392", len(raw) == 392, "%d" % len(raw))
    chk("魔数 0300 5704", raw[0:4] == bytes.fromhex("03005704"), raw[:4].hex())
    chk("s248 前缀 0111", raw[4:6] == bytes.fromhex("0111"), raw[4:6].hex())
    chk("body 长度 368", len(raw[24:]) == 368, "%d" % len(raw[24:]))

    s248 = bytes(raw[4:24])
    chk("s248 CRC 自洽", s248[18:20] == build_s248(s248[2:18])[18:20],
        "%s" % s248[18:20].hex())

    print("\n自检 %s（%d/%d）" % ("通过" if ok == total else "失败", ok, total))
    return 0 if ok == total else 1


# ------------------------------------------------------------------ 自检入口
def selftest():
    """跑两段自检：先原语（标准向量），再出票（票据结构）。"""
    rc1 = selftest_primitives()
    print()
    rc2 = selftest_ticket()
    return 0 if (rc1 == 0 and rc2 == 0) else 1


if __name__ == "__main__":
    sys.exit(selftest())
