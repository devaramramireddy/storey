import os
import threading
import time
import uuid

_lock = threading.Lock()
_last = 0


def uuid7() -> uuid.UUID:
    """RFC 9562 UUID version 7: 48-bit Unix milliseconds, then random bits.

    Monotonic within a process: if two ids fall in the same millisecond, the
    second is the first plus one in the random field (RFC 9562 §6.2, method 2),
    so primary-key inserts stay ordered. Replace with uuid.uuid7 on Python 3.14.
    """
    global _last
    ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")  # 80 random bits
    value = (ms & ((1 << 48) - 1)) << 80 | rand
    value = (value & ~(0xF << 76)) | (0x7 << 76)  # version 7
    value = (value & ~(0x3 << 62)) | (0x2 << 62)  # RFC 4122 variant
    with _lock:
        if value <= _last:
            value = _last + 1  # carries out of the low 62 bits with probability 2**-62
        _last = value
    return uuid.UUID(int=value)
