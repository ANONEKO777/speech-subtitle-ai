"""Mach-O files built for tests: only the header and the load commands that are read."""

from __future__ import annotations

import struct

ARM64, X86_64 = 0x0100000C, 0x01000007


def _packed(version: str) -> int:
    major, minor, patch = (*map(int, version.split(".")), 0)[:3]
    return major << 16 | minor << 8 | patch


def mach_o(minos: str | None, *, cpu: int = ARM64, old_command: bool = False) -> bytes:
    """A Mach-O file of load commands only: the one that says the oldest macOS, in the form of a
    new or an old linker, and one that says something else."""
    commands = [struct.pack("<II16x", 0x1B, 24)]
    if minos is not None:
        commands.append(
            struct.pack("<IIII", 0x24, 16, _packed(minos), _packed("15.5"))
            if old_command
            else struct.pack("<IIIIII", 0x32, 24, 1, _packed(minos), _packed("15.5"), 0)
        )
    body = b"".join(commands)
    header = struct.pack("<IIIIIIII", 0xFEEDFACF, cpu, 0, 6, len(commands), len(body), 0, 0)
    return header + body


def universal(*slices: tuple[int, bytes]) -> bytes:
    """A universal file that holds each (processor, Mach-O file) of `slices`."""
    table, body, offset = b"", b"", 4096
    for cpu, data in slices:
        table += struct.pack(">IIIII", cpu, 0, offset, len(data), 12)
        body += data.ljust(4096, b"\0")
        offset += 4096
    return (struct.pack(">II", 0xCAFEBABE, len(slices)) + table).ljust(4096, b"\0") + body
