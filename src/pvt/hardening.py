"""Binary hardening checks on the release build (3.8, R17-R19), using pyelftools.

Properties: PIE, NX, RELRO (none/partial/full), Stack Canary — each with the concrete ELF evidence
(header field, program header, dynamic tag or symbol). We compare base vs patched and warn if a
protection got weaker; the warning never changes the exit code. We explicitly state the limits: PIE
does not prove ASLR is enabled at runtime, and the canary symbol does not mean every function is
protected (R19).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from elftools.elf.elffile import ELFFile

PF_X = 0x1
DF_BIND_NOW = 0x08
DF_1_NOW = 0x1
DF_1_PIE = 0x08000000

CAVEATS = [
    "PIE enables ASLR for the executable but does not prove ASLR is enabled at runtime "
    "(that depends on the OS/kernel setting).",
    "A stack-canary symbol means the stack protector is linked, not that every function is "
    "instrumented.",
]


@dataclass
class Property:
    name: str
    value: str                 # e.g. "yes"/"no" or "none"/"partial"/"full"
    evidence: str

    def as_dict(self) -> dict:
        return {"value": self.value, "evidence": self.evidence}


@dataclass
class HardeningReport:
    binary: str
    properties: dict[str, Property]
    error: str | None = None

    def as_dict(self) -> dict:
        return {
            "binary": self.binary,
            "error": self.error,
            "properties": {k: v.as_dict() for k, v in self.properties.items()},
        }


def _dynamic_flags(elf) -> tuple[int, int, bool, bool]:
    """Return (DT_FLAGS, DT_FLAGS_1, has_DT_BIND_NOW, has_DT_DEBUG-ish)."""
    flags = flags1 = 0
    bind_now = False
    dyn = elf.get_section_by_name(".dynamic")
    if dyn is None:
        return 0, 0, False, False
    for tag in dyn.iter_tags():
        if tag.entry.d_tag == "DT_FLAGS":
            flags = tag.entry.d_val
        elif tag.entry.d_tag == "DT_FLAGS_1":
            flags1 = tag.entry.d_val
        elif tag.entry.d_tag == "DT_BIND_NOW":
            bind_now = True
    return flags, flags1, bind_now, False


def _has_symbol(elf, name: str) -> bool:
    for secname in (".dynsym", ".symtab"):
        sec = elf.get_section_by_name(secname)
        if sec is None:
            continue
        try:
            if sec.get_symbol_by_name(name):
                return True
        except Exception:
            for sym in sec.iter_symbols():
                if sym.name == name:
                    return True
    # relocations referencing the symbol
    for sec in elf.iter_sections():
        if sec.header["sh_type"] in ("SHT_RELA", "SHT_REL"):
            symtab = elf.get_section(sec["sh_link"])
            try:
                for reloc in sec.iter_relocations():
                    sym = symtab.get_symbol(reloc["r_info_sym"])
                    if sym.name == name:
                        return True
            except Exception:
                pass
    return False


def analyze(binary: Path) -> HardeningReport:
    binary = Path(binary)
    props: dict[str, Property] = {}
    try:
        with open(binary, "rb") as f:
            elf = ELFFile(f)
            e_type = elf.header["e_type"]

            has_interp = any(seg["p_type"] == "PT_INTERP" for seg in elf.iter_segments())
            flags, flags1, bind_now, _ = _dynamic_flags(elf)

            # PIE
            if e_type == "ET_DYN" and (has_interp or (flags1 & DF_1_PIE)):
                pie = Property("pie", "yes",
                               f"ET_DYN with {'PT_INTERP' if has_interp else 'DF_1_PIE'}")
            elif e_type == "ET_EXEC":
                pie = Property("pie", "no", "ET_EXEC (fixed load address)")
            else:
                pie = Property("pie", "no", f"e_type={e_type}, no PIE evidence")
            props["pie"] = pie

            # NX (PT_GNU_STACK not executable)
            gnu_stack = next((s for s in elf.iter_segments() if s["p_type"] == "PT_GNU_STACK"), None)
            if gnu_stack is None:
                props["nx"] = Property("nx", "unknown", "no PT_GNU_STACK segment")
            elif gnu_stack["p_flags"] & PF_X:
                props["nx"] = Property("nx", "no", "PT_GNU_STACK is executable (PF_X set)")
            else:
                props["nx"] = Property("nx", "yes", "PT_GNU_STACK present and non-executable")

            # RELRO
            has_relro = any(s["p_type"] == "PT_GNU_RELRO" for s in elf.iter_segments())
            now = bind_now or (flags & DF_BIND_NOW) or (flags1 & DF_1_NOW)
            if not has_relro:
                props["relro"] = Property("relro", "none", "no PT_GNU_RELRO segment")
            elif now:
                how = "DT_BIND_NOW" if bind_now else ("DF_BIND_NOW" if flags & DF_BIND_NOW else "DF_1_NOW")
                props["relro"] = Property("relro", "full", f"PT_GNU_RELRO + {how}")
            else:
                props["relro"] = Property("relro", "partial", "PT_GNU_RELRO without BIND_NOW")

            # Stack canary
            if _has_symbol(elf, "__stack_chk_fail"):
                props["canary"] = Property("canary", "yes", "__stack_chk_fail referenced in symbols/relocations")
            else:
                props["canary"] = Property("canary", "no", "no __stack_chk_fail reference")

        return HardeningReport(binary=str(binary), properties=props)
    except Exception as e:  # unreadable / not an ELF -> the check is incomplete (-> inconclusive)
        return HardeningReport(binary=str(binary), properties={}, error=f"{type(e).__name__}: {e}")


# Order of protection strength for the weakening comparison.
_RELRO_RANK = {"none": 0, "partial": 1, "full": 2, "unknown": -1}
_BOOL_RANK = {"no": 0, "yes": 1, "unknown": -1}


def compare(base: HardeningReport, patched: HardeningReport) -> list[str]:
    """Return warnings for any protection that got weaker from base to patched."""
    warnings: list[str] = []
    if base.error or patched.error:
        return warnings
    for name in ("pie", "nx", "canary"):
        b = base.properties.get(name)
        p = patched.properties.get(name)
        if b and p and _BOOL_RANK.get(p.value, -1) < _BOOL_RANK.get(b.value, -1) and \
                _BOOL_RANK.get(p.value, -1) >= 0:
            warnings.append(f"{name.upper()} weakened: base={b.value}, patched={p.value}")
    b = base.properties.get("relro"); p = patched.properties.get("relro")
    if b and p and _RELRO_RANK.get(p.value, -1) < _RELRO_RANK.get(b.value, -1) and \
            _RELRO_RANK.get(p.value, -1) >= 0:
        warnings.append(f"RELRO weakened: base={b.value}, patched={p.value}")
    return warnings
