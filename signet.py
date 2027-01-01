#!/usr/bin/env python3

# signet.py:      SIGNET PROGRAMMING LANGUAGE SPECIFICATION
# AUTHOR:         DANIEL DESAI
# UPDATED:        2027-01-01
# VERSION:        27.1.0.1
#

"""
Signet: the language of Starfire's Signals boxes, and the .sig files modules pass between them.
Standard library only. See Starfire's README.md, Signals and Signet.

    python3 signet.py runner.signet (or runner.sg) [--param NAME=VALUE ...] [--check]

Code runs against a host object (API 2): resolve, param and optionally echo; a Sequence also uses
point_param, autorun, run, state and break_runs. FolderHost is a complete example.

Module helpers for Python, Julia, shell, C, C++, Rust, Ada, Fortran, ALGOL 68 and Haskell are inside this file; a module in C,
C++, Rust, Ada, Fortran or Haskell is built by Signet itself (build_module), and --export-helpers DIR writes the helpers out.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import itertools
import json
import cmath
import decimal
import math
import os
import platform
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from collections import namedtuple
import dataclasses
from dataclasses import dataclass
from datetime import datetime, timezone

VERSION = "27.1.0.1"
UPDATED = "2027-01-01"
API = 2                       # the interface Starfire uses; raised when it changes
AST = 1                       # the shape of parse_signals() nodes; raised when it changes

# The REPL's banner. Lettering: FIGlet "slant" font (Glenn Chappell)
_LOGO = (
    r"   _____ _                  __ ",
    r"  / ___/(_)___ _____  ___  / /_",
    r"  \__ \/ / __ `/ __ \/ _ \/ __/",
    r" ___/ / / /_/ / / / /  __/ /_  ",
    r"/____/_/\__, /_/ /_/\___/\__/  ",
    r"       /____/                  ",
)
_DOCS = "signet-lang.org/documentation"

_PARAM_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


_SIG_MAX = 200_000_000        # bytes, one .sig
_STEM = re.compile(r"[A-Za-z0-9_-]+\Z")
_OUTNAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_KEYWORDS = {"let", "where", "connect", "if", "then", "else", "end", "and", "or", "not",
             "break", "multiplex", "demultiplex", "true", "false", "echo", "run",
             "when", "within", "by", "finish", "delay", "escape", "complete", "failed", "broken",
             "running", "column", "autorun", "for", "next", "index", "route", "exit", "merge", "interchange", "output",
             "function", "subprocess", "return", "in", "belongs", "befits", "comment", "xor", "lineage", "ex", "ab", "ad",
             "elseif", "while", "per", "last", "celerity", "sync", "status", "plot", "logo"}    # while and per are reserved for a future version
_NEWLY_RESERVED = {"celerity", "sync", "status", "plot", "logo"}      # names until 26.b.0.1.9.7 (plot, logo: 26.b.0.1.9.9)
_PLOT_OPTIONS = {"title": None, "style": ("auto", "3D", "line", "scatter", "xy", "heat", "mesh"), "panel": ("L", "R"),
                 "theme": ("Dark", "B/W", "Retro", "NVIS", "Tetra"), "label": None, "units": None}
_MAX_NEST = 32                  # deepest vector of vectors that can be written
_TYPE_WORDS = {"int", "float", "real", "num", "bool", "text", "complex", "vector", "series", "bus", "hex", "stream", "tuple",
               "range", "bits", "fixed", "quaternion", "units", "hypercomplex", "tessar", "matrix", "tensor"}      # fixed and units are reserved for a future version
_RANK_WORD = {2: "matrix", 3: "tensor", 4: "tessar"}      # a named array, by its number of axes
_WORD_RANK = {w: r for r, w in _RANK_WORD.items()}
_RESERVED_PORTS = {"write", "series", "stream", "status", "tessar", "matrix", "tensor", "bridge"}   # the helpers' own names; point:status!
_AFFIX = {"sta": "ex", "lta": "ab", "lle": "ad"}      # Finnish case endings and the Latin prefixes they stand for
_SIG_TOKEN = re.compile(r"""
   (?P<ws>\s+)
 | (?P<string>'[^'\n]*'|"[^"\n]*")
 | (?P<comment>\#.*)
 | (?P<type>[A-Za-z_][A-Za-z0-9_]*::(?:[A-Za-z0-9_]+::)*)
 | (?P<pparam>[A-Za-z0-9_-]+:\$[A-Za-z_][A-Za-z0-9_]*)
 | (?P<ref>[A-Za-z0-9_-]+:[A-Za-z0-9_.-]+)
 | (?P<hexval>(?<=hex::)(?:0[xX])?[0-9A-Fa-f]+(?![A-Za-z0-9_]))
 | (?P<bitsval>0[bB][01]+(?![A-Za-z0-9_.]))
 | (?P<imag>(?:\d+(?:\.(?![*/+\-])\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?:im|i)(?![A-Za-z0-9_]))
 | (?P<num>(?:\d+(?:\.(?![*/+\-])\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?![A-Za-z0-9_]|\.(?![*/+\-])))
 | (?P<path>[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.[A-Za-z0-9_-]*[A-Za-z][A-Za-z0-9_-]*)
 | (?P<param>\$[A-Za-z_][A-Za-z0-9_]*(?:\.(?:sta|lta|lle)(?![A-Za-z0-9_]))?)
 | (?P<bang>!)
 | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
 | (?P<op>\.[*/+\-]|\*\*|\\\\|‾|==|/=|<=|>=|<<|>>|[-+*/()<>=,\[\]:|@{};&~])
""", re.X)


class SignalError(Exception):
    def __init__(self, line, msg):
        super().__init__(f"line {line}: {msg}")
        self.line, self.msg = line, msg


class _Pending(SignalError):
    """A value that isn't there yet: a `when` keeps waiting on it; anywhere else it is an error."""


class Break(Exception):
    def __init__(self, line):
        super().__init__(f"break at line {line} of the Signet code")
        self.line = line


class Hex(int):
    """An unsigned 32-bit whole number written in hexadecimal: an int, shown in base 16. Two hex values give a hex; with anything else it counts as the plain int."""
    __slots__ = ()


_HEX_MAX = 0xFFFFFFFF


class Bits(int):
    """A fixed-width field of bits, 1 to 64 wide, as an unsigned int with its width. Bit 0 is the lowest."""

    def __new__(cls, value, width):
        o = int.__new__(cls, value)
        o.width = width
        return o


_BITS_MAX = 64


def _bits_type(width) -> str:
    return f"bits::{width}"


def _bits_from(t: str, v):
    """A stored int as Bits when its type says bits::<n>."""
    m = re.fullmatch(r"bits::(\d+)", t)
    if m and type(v) is int and 1 <= int(m.group(1)) <= _BITS_MAX and 0 <= v < 1 << int(m.group(1)):
        return Bits(v, int(m.group(1)))
    return v


@dataclass
class _SV:
    """A value in Signet code: its data, its type string, and where it came from."""
    value: object
    type: str = ""
    source: str = ""
    file: bool = False
    path: str = ""                # the file it was read from
    stamp: str = ""               # that Signal's stamp hash
    trace: dict = None            # the Signals, files and parameters it was worked out from: {name: hash or value}
    warp: object = 1.0            # how far sync has stretched its domain axis on the way; None after warp() of its own


def _code_part(text: str) -> str:
    """A line without its comment; a # inside a quoted text isn't one."""
    out, i = [], 0
    while i < len(text):
        m = _SIG_TOKEN.match(text, i)
        if not m or m.lastgroup == "comment":
            break
        out.append(m.group())
        i = m.end()
    return "".join(out)


def _sig_tokens(text: str, line: int) -> list:
    out, i = [], 0
    while i < len(text):
        m = _SIG_TOKEN.match(text, i)
        if not m:
            raise SignalError(line, f"can't read this line (at {text[i:i + 12]!r})")
        i = m.end()
        kind, tok = m.lastgroup, m.group()
        if kind in ("ws", "comment"):
            continue
        if kind == "bang":              # name! is name.sig
            if text[i:i + 1] == "=":
                raise SignalError(line, "not equal is /=")
            if not out or out[-1][0] not in ("name", "path", "ref") or text[m.start() - 1:m.start()].isspace():
                raise SignalError(line, "! goes straight after a Signal's name, as in messenger.output!")
            k, t = out.pop()
            out.append(("ref" if k == "ref" else "path", t + ".sig"))
            continue
        if kind in ("path", "ref") and tok.endswith(".sig"):
            raise SignalError(line, f"write {_bang(tok)} (.sig is the file name)")
        if kind == "type" and "real" in tok.split("::"):
            raise SignalError(line, "real is float: write float::")
        if kind == "name" and tok != tok.lower() and tok.lower() in _KEYWORDS:
            raise SignalError(line, f"keywords are lower case: {tok.lower()}")
        out.append((kind, tok))
    for kind, tok in out:
        if kind in ("path", "ref", "param") and re.search(r"\.(?:sta|lta|lle)(?![A-Za-z0-9_])", tok):
            _case_ending(tok, line)
    return out


def _case_ending(tok: str, line: int):
    """The Finnish case endings (.sta, .lta, .lle), removed in 26.b.0.1.9.9: an ending before a port or the
    .sig stops, naming the Latin prefix. x.sta! alone is module x's port sta."""
    head, sep, rest = tok.rpartition(":") if ":" in tok else ("", "", tok)
    parts = rest.split(".")
    names = parts[:-1] if parts[-1] == "sig" else parts
    found = [k for k, p in enumerate(names) if k and p in _AFFIX]
    if tok.startswith("$") or any(k < len(names) - 1 or len(names) > 2 for k in found):
        k = found[0] if found else len(names) - 1
        prefix = _AFFIX[parts[k]]
        parts.pop(k)
        raise SignalError(line, f"case endings are gone: write {prefix} {_bang(head + sep + '.'.join(parts))}")


class _LineParser:
    """Recursive descent over one line's tokens. Expressions are tuples:
    (num v) (bool v) (ref text) (param name) (name n) (bin op a b) (not a) (neg a)
    (typed words a) (mux [(field, a)]) (demux bus field)."""

    def __init__(self, toks, line, text=""):
        self.t, self.i, self.line, self.text = toks, 0, line, text

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else (None, None)

    def kw(self, word, k=0):
        kind, text = self.peek(k)
        return kind == "name" and text.lower() == word

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def err(self, msg="can't read this line"):
        return SignalError(self.line, msg)

    def expect_op(self, op):
        if self.peek() != ("op", op):
            raise self.err(f"expected {op}")
        self.i += 1

    def done(self):
        if self.i != len(self.t):
            raise self.err(f"unexpected {self.peek()[1]!r}")

    def ident(self, what="a name"):
        kind, text = self.take()
        if kind == "name" and text.lower() in _NEWLY_RESERVED:
            raise self.err(f"{text} is a reserved word: choose another name")
        if kind != "name" or text.lower() in _KEYWORDS or text in _TYPE_WORDS:
            raise self.err(f"expected {what}, got {text!r}" if text else f"expected {what}")
        return text

    def plot_options(self):
        """[name='value', ...] after plot's values: {name: value}, checked against _PLOT_OPTIONS."""
        self.expect_op("[")
        out = {}
        while True:
            kind, name = self.take()
            if kind != "name" or name not in _PLOT_OPTIONS:
                raise self.err(f"plot has no option {name} ({', '.join(_PLOT_OPTIONS)})")
            if name in out:
                raise self.err(f"plot has {name} twice")
            self.expect_op("=")
            kind, text = self.take()
            if kind != "string":
                raise self.err(f"plot's {name} is a text, such as {name}='...'")
            v, allowed = text[1:-1], _PLOT_OPTIONS[name]
            if allowed:
                hit = [a for a in allowed + (("Garnet",) if name == "theme" else ()) if a.lower() == v.lower()]
                if not hit:
                    raise self.err(f"plot's {name} is one of {', '.join(allowed)}, not {v!r}")
                v = hit[0]
            out[name] = v
            if self.peek() != ("op", ","):
                break
            self.take()
        self.expect_op("]")
        return out

    def point(self):
        """A point: a number or name as written, or ("pexpr", expr) such as test_points[k]."""
        kind, text = self.peek()
        if kind is None:
            raise self.err("expected a point")
        if ((kind == "num" and text.isdigit()) or (kind == "name" and text.lower() not in _KEYWORDS and text not in _TYPE_WORDS)) \
                and self.peek(1) in (("op", ")"), ("op", ",")):
            self.take()
            return text
        return ("pexpr", self.expr())

    def params(self):
        """(type:: name, ...) of a function or subprocess: [(type words, name)]."""
        self.expect_op("(")
        out = []
        while self.peek() != ("op", ")"):
            words = self.types()
            name = self.ident("an argument name")
            if any(n == name for _, n in out):
                raise self.err(f"{name} is used twice")
            out.append((words, name))
            if self.peek() != ("op", ","):
                break
            self.take()
        self.expect_op(")")
        return out

    def args(self):
        self.expect_op("(")
        out = []
        while self.peek() != ("op", ")"):
            out.append(self.expr())
            if self.peek() != ("op", ","):
                break
            self.take()
        self.expect_op(")")
        return out

    def callable_name(self):
        kind, text = self.peek()
        return kind == "name" and text.lower() not in _KEYWORDS and text not in _TYPE_WORDS and self.peek(1) == ("op", "(")

    def case_marked(self):
        """ex <Signal> (elative) or ab <parameter, file or value> (ablative): a check on what the source is; the value is the same."""
        word = self.take()[1].lower()
        if word == "ad":
            raise self.err("ad marks a module input, which only connect and route take")
        a = self.unary()
        n = a[2] if a[0] == "typed" else a
        sig = n[0] == "ref" and n[1].endswith(".sig") or n[0] == "pref" and n[2].endswith(".sig")
        given = n[0] in ("param", "pparam", "num", "imag", "str", "bool", "bits", "hexraw", "vec", "quat", "range", "torange") \
            or n[0] in ("ref", "pref") and not sig
        if word == "ex" and not sig:
            raise self.err("ex marks a Signal (the elative, out of): such as ex messenger.output!")
        if word == "ab" and not given:
            raise self.err("ab marks a parameter, a file or a value written in the code (the ablative, from)" +
                           (": a Signal takes ex" if sig else ""))
        return a

    def target(self):
        """An input to connect or route to: (words, module, port, point). ad before it marks it (the allative, toward)."""
        if self.kw("ad"):
            self.take()
        elif self.kw("ex") or self.kw("ab"):
            raise self.err(f"{self.peek()[1]} marks a source, which goes first: connect(source, input), or mark both")
        words = self.types()
        kind, text = self.peek()
        if kind == "ref" and re.fullmatch(r"[A-Za-z0-9_-]+:[A-Za-z_][A-Za-z0-9_]*", text):
            self.take()
            point, port = text.split(":")
            mod = None
        elif kind == "path":
            self.take()
            point, parts = None, text.split(".")
            if len(parts) != 2 or not _STEM.match(parts[0]) or not _PARAM_NAME.match(parts[1]):
                raise self.err(f"expected an input, module.port or point:port, got {text!r}")
            mod, port = parts
            if mod in ("plot", "logo"):
                raise self.err(f"{mod} is reserved: rename the module, such as chart")
        elif (kind == "name" and self.peek(1) == ("op", "[") and text.lower() not in _KEYWORDS) or (kind, text) == ("op", "("):
            a = self.atom()
            while self.peek() == ("op", "["):
                self.take()
                a = ("index", a, self.index())
                self.expect_op("]")
            self.expect_op(":")
            port = self.ident("an input name")
            point, mod = ("pexpr", a), None
        else:
            raise self.err(f"expected an input, module.port or point:port, got {text!r}")
        if port in _RESERVED_PORTS:
            raise self.err(f"{port} can't be a port name")
        return words, mod, port, point

    def is_where_item(self):
        i = 1 if self.peek()[0] == "type" else 0
        return self.peek(i)[0] == "name" and self.peek(i + 1) == ("op", "=")

    def where_item(self):
        words = self.types()
        name = self.ident()
        self.expect_op("=")
        node = ("let", self.line, words, name, self.expr(), True)
        self.done()
        return node

    def types(self):
        if self.peek()[0] == "type":
            words = [w for w in self.take()[1].split("::") if w]
            if words[-1] == "bits" and self.peek()[0] == "num" and self.peek()[1].isdigit():   # bits::8
                words.append(self.take()[1])
            return words
        return []

    def statement(self):
        if self.kw("let") or self.kw("where"):
            const = self.take()[1].lower() == "where"
            words = self.types()
            name = self.ident()
            self.expect_op("=")
            node = ("let", self.line, words, name, self.expr(), const)
        elif self.kw("connect"):
            self.take()
            self.expect_op("(")
            if self.kw("ad"):                   # connect(ad input, ex source): both marked, in either order
                words, mod, port, point = self.target()
                self.expect_op(",")
                if not (self.kw("ex") or self.kw("ab")):
                    raise self.err("arguments out of order: the input is marked ad, so mark the source too "
                                   "(ex for a Signal, ab for a parameter, file or value), or put the source first")
                src = self.expr()
            else:
                src = self.expr()
                self.expect_op(",")
                words, mod, port, point = self.target()
            self.expect_op(")")
            node = ("connect", self.line, src, words, mod, port, point)
        elif self.kw("if"):
            self.take()
            cond = self.expr()
            if self.kw("then"):
                self.take()
            node = ("if", self.line, cond)
        elif self.kw("elseif"):
            self.take()
            cond = self.expr()
            if self.kw("then"):
                self.take()
            node = ("elseif", self.line, cond)
        elif self.kw("when"):
            self.take()
            cond, within, by = self.expr(), None, None
            while self.kw("within") or self.kw("by"):
                word = self.take()[1].lower()
                if (within if word == "within" else by) is not None:
                    raise self.err(f"{word} given twice")
                value = self.expr()
                within, by = (value, by) if word == "within" else (within, value)
            if self.kw("then"):
                self.take()
            node = ("when", self.line, cond, within, by, _code_part(self.text).strip())
        elif self.kw("for"):
            self.take()
            name = self.ident("a loop variable")
            self.expect_op("=")
            node = ("for", self.line, name) + self.loop_range()
            self.i = len(self.t)
        elif self.kw("next"):
            self.take()
            node = ("next", self.line, self.ident("the loop variable"))
        elif self.kw("index"):
            self.take()
            self.expect_op("(")
            n = self.expr()
            self.expect_op(")")
            node = ("setindex", self.line, n)
        elif self.kw("route"):
            self.take()
            self.expect_op("(")
            src = self.expr()
            self.expect_op(",")
            kind, word = self.take()
            mode = word.lower() if kind == "name" else ""
            if mode == "interchange":
                raise self.err("interchange isn't built yet: use exit or merge")
            if mode not in ("exit", "merge"):
                raise self.err("expected exit or merge")
            self.expect_op(",")
            if self.kw("exit") or self.kw("merge"):
                raise self.err("exit and merge can't be used in the same route")
            self.expect_op("[")
            items = []
            while True:
                items.append(self.target() if mode == "exit" else self.expr())
                if self.peek() != ("op", ","):
                    break
                self.take()
            self.expect_op("]")
            self.expect_op(")")
            if mode == "merge" and not (src[0] == "ref" and src[1].endswith(".sig")):
                raise self.err("merge needs a live signal first, such as route(20:voltage!, merge, [30:voltage!])")
            node = ("route", self.line, mode, src, items)
        elif self.kw("output"):
            self.take()
            self.expect_op("(")
            words = self.types()
            if self.kw("output") and self.peek(1) == ("op", ","):
                name = self.take()[1]
            else:
                name = self.ident("an output name")
            self.expect_op(",")
            value = self.expr()
            self.expect_op(")")
            node = ("output", self.line, words, name, value)
        elif self.kw("function") or self.kw("subprocess"):
            kind = self.take()[1].lower()
            name = self.ident("a name")
            node = (kind, self.line, name, self.params())
        elif self.kw("return"):
            self.take()
            node = ("return", self.line, None if self.i >= len(self.t) else self.expr())
        elif self.kw("lineage") and self.peek(1) == ("op", "("):
            self.take()
            self.expect_op("(")
            kind, text = self.take()
            if kind not in ("ref", "path") or not text.endswith(".sig"):
                raise self.err("lineage takes a Signal, such as lineage(report.pass!)")
            self.expect_op(")")
            node = ("lineage", self.line, text)
        elif self.kw("celerity") and self.peek(1) == ("op", "("):     # celerity(1000), or celerity(gain, 50) for one module
            self.take()
            self.expect_op("(")
            mod = None
            if self.peek()[0] == "name" and self.peek(1) == ("op", ","):
                mod = self.ident("a module")
                self.take()
            v = self.expr()
            self.expect_op(")")
            if v[0] != "num" or not v[1] > 0:
                raise self.err("celerity takes a number above 0, such as celerity(1000) or celerity(gain, 50)")
            node = ("celerity", self.line, mod, v[1])
        elif self.kw("sync") and self.peek(1) == ("op", "("):         # sync(sensor.volts!), just before its connect or route
            self.take()
            self.expect_op("(")
            kind, text = self.take()
            if kind not in ("ref", "path") or not re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*\.sig", text):
                raise self.err("sync takes a module's Signal, such as sync(sensor.volts!)")
            self.expect_op(")")
            node = ("sync", self.line, text)
        elif self.callable_name():
            name, depth, j = self.take()[1], 0, self.i
            while j < len(self.t):
                depth += (self.t[j] == ("op", "(")) - (self.t[j] == ("op", ")"))
                if depth == 0:
                    break
                j += 1
            if j + 1 < len(self.t) and self.t[j + 1] == ("op", "="):
                params = self.params()
                self.expect_op("=")
                node = ("fshort", self.line, name, params, self.expr())
            else:
                node = ("callstmt", self.line, name, self.args())
        elif self.kw("finish"):
            self.take()
            node = ("finish", self.line)
        elif self.kw("delay"):
            self.take()
            self.expect_op("(")
            seconds = self.expr()
            self.expect_op(")")
            node = ("delay", self.line, seconds)
        elif self.kw("escape"):
            self.take()
            self.expect_op("(")
            point, seconds = self.point(), None
            if self.peek() == ("op", ","):
                self.take()
                seconds = self.expr()
            self.expect_op(")")
            node = ("escape", self.line, point, seconds)
        elif self.kw("else"):
            self.take()
            if self.kw("if"):
                raise self.err("write elseif")
            node = ("else", self.line)
        elif self.kw("end"):
            self.take()
            which = self.peek()[1].lower() if self.peek()[0] == "name" else ""
            if which not in ("if", "when", "function", "subprocess", ""):
                raise self.err("expected end if, end when, end function or end subprocess")
            if which:
                self.take()
            node = ("end", self.line, which)
        elif self.kw("break"):
            self.take()
            node = ("break", self.line)
        elif self.kw("logo") and self.peek(1) == ("op", "("):          # logo(), logo('mark.png'), logo('mark.png', 1024)
            self.take()
            self.expect_op("(")
            args = []
            while self.peek() != ("op", ")") and len(args) < 2:
                args.append(self.expr())
                if self.peek() == ("op", ","):
                    self.take()
            self.expect_op(")")
            node = ("logo", self.line, args)
        elif self.kw("plot") and self.peek(1) == ("op", "("):          # plot(a [, b] [, [title='...', ...]])
            self.take()
            self.expect_op("(")
            args, opts = [], {}
            while True:
                if self.peek() == ("op", "[") and self.peek(1)[0] == "name" and self.peek(2) == ("op", "="):
                    opts = self.plot_options()
                    break
                if len(args) == 2:
                    raise self.err("plot takes one or two values, then an option list")
                args.append(self.expr())
                if self.peek() != ("op", ","):
                    break
                self.take()
            self.expect_op(")")
            if not args:
                raise self.err("plot takes one or two values, such as plot(20:x!)")
            node = ("plot", self.line, args, opts)
        elif self.kw("echo"):
            self.take()
            self.expect_op("(")
            args = [self.expr()]
            while self.peek() == ("op", ","):
                self.take()
                args.append(self.expr())
            self.expect_op(")")
            code = _code_part(self.text)
            node = ("echo", self.line, args, code[code.index("(") + 1:code.rindex(")")].strip())
        elif self.kw("run"):
            self.take()
            self.expect_op("(")
            target = self.point()
            self.expect_op(")")
            node = ("run", self.line, target)
        elif self.peek()[0] == "name" and self.peek(1) == ("op", "="):
            name = self.ident()
            self.take()
            node = ("set", self.line, name, self.expr())
        else:
            raise self.err("can't read this line")
        self.done()
        return node

    def loop_range(self):
        # start:stop or start:step:stop. The colons are found in the text, since 1:100 reads as one token.
        text, parts, depth, cur, quote = _code_part(self.text), [], 0, "", ""
        text = text[text.index("=") + 1:]
        for ch in text:
            if quote:
                quote = "" if ch == quote else quote
            elif ch in "'\"":
                quote = ch
            elif ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            elif ch == ":" and depth == 0:
                parts.append(cur)
                cur = ""
                continue
            cur += ch
        parts.append(cur)
        if len(parts) not in (2, 3):
            raise self.err("expected for k = start:stop or start:step:stop")
        exprs = []
        for seg in parts:
            p = _LineParser(_sig_tokens(seg, self.line), self.line, seg)
            if not p.t:
                raise self.err("expected for k = start:stop or start:step:stop")
            exprs.append(p.expr())
            p.done()
        return (exprs[0], exprs[1] if len(exprs) == 3 else None, exprs[-1])

    def expr(self):
        a = self.and_expr()
        while self.kw("or"):
            self.take()
            a = ("bin", "or", a, self.and_expr())
        return a

    def and_expr(self):
        a = self.not_expr()
        while self.kw("and"):
            self.take()
            a = ("bin", "and", a, self.not_expr())
        return a

    def not_expr(self):
        if self.kw("not"):
            self.take()
            return ("not", self.not_expr())
        return self.compare()

    def compare(self):
        a = self.bit_or()
        if self.kw("belongs") or self.kw("befits"):
            op = self.take()[1].lower()
            a = ("bin", op, a, self.bit_or())
        elif self.kw("in"):
            raise self.err("use belongs for a range: x belongs {lo, hi}")
        elif self.peek()[0] == "op" and self.peek()[1] in ("<", "<=", ">", ">=", "==", "/="):
            a = ("bin", self.take()[1], a, self.bit_or())
        return a

    def bit_or(self):
        a = self.bit_xor()
        while self.peek() == ("op", "|"):
            self.take()
            a = ("bin", "|", a, self.bit_xor())
        return a

    def bit_xor(self):
        a = self.bit_and()
        while self.kw("xor"):
            self.take()
            a = ("bin", "xor", a, self.bit_and())
        return a

    def bit_and(self):
        a = self.shift()
        while self.peek() == ("op", "&"):
            self.take()
            a = ("bin", "&", a, self.shift())
        return a

    def shift(self):
        a = self.sum()
        while self.peek() in (("op", "<<"), ("op", ">>")):
            a = ("bin", self.take()[1], a, self.sum())
        return a

    def sum(self):
        a = self.product()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-", ".+", ".-"):
            a = ("bin", self.take()[1], a, self.product())
        return a

    def product(self):
        a = self.unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", ".*", "./"):
            a = ("bin", self.take()[1], a, self.unary())
        return a

    def unary(self):
        if self.kw("ex") or self.kw("ab") or self.kw("ad"):
            return self.case_marked()
        if self.peek() == ("op", "-"):
            self.take()
            return ("neg", self.unary())
        if self.peek() == ("op", "~"):
            self.take()
            return ("bnot", self.unary())
        words, lit, outer = self.types(), None, []
        if words == ["hex"] and self.peek()[0] == "hexval":
            return ("hexraw", self.take()[1])
        if "bits" in words[1:]:                        # int::bits::4::1010: a cast of a bits value
            k = words.index("bits")
            outer, words = words[:k], words[k:]
        if words[:1] == ["bits"]:
            nxt = self.peek()
            if len(words) != 2 or nxt[0] in ("end", "op") and nxt[1] in ("", ")", ",", "]", "}"):
                raise self.err("write bits as bits::<n>::<value>, such as bits::8::5 or bits::4::1010")
            if nxt[0] == "num" and re.fullmatch(r"[01]+", nxt[1]) and len(nxt[1]) == int(words[1]):
                self.take()
                lit, words = ("bits", nxt[1]), []           # bits::4::1010: the bits themselves
        if words and self.peek()[0] == "type":          # int::hex::FF, bits::12 hex::FF
            return ("typed", words, self.unary())
        if lit:
            a = lit
        elif self.peek() == ("op", "|"):                # |z|: the absolute value
            self.take()
            inner = self.sum()
            self.expect_op("|")
            a = ("call", "abs", inner)
        elif self.peek() == ("op", ">"):              # >z<: the argument (angle)
            self.take()
            inner = self.sum()
            self.expect_op("<")
            a = ("call", "arg", inner)
        else:
            a = self.atom()
        while self.peek() == ("op", "[") or (self.peek() == ("op", ":") and self.peek(1)[0] in ("param", "path")):
            if self.take() == ("op", "["):
                a = ("index", a, self.index())
                self.expect_op("]")
            else:                      # test_points[k]:$name, test_points[k]:hotfire.txt
                kind, text = self.take()
                if kind not in ("param", "path"):
                    raise self.err("expected $name or a file after the point")
                a = ("pref", a, text)
        while self.peek() == ("op", "‾"):             # z‾: the conjugate
            self.take()
            a = ("call", "conj", a)
        if self.peek() in (("op", "**"), ("op", "\\\\")):     # x**p and x\\n, right to left
            op = self.take()[1]
            a = ("call", "power" if op == "**" else "root", a, self.unary())
        a = ("typed", words, a) if words else a
        return ("typed", outer, a) if outer else a

    def index(self):
        depth, j = 0, self.i
        while j < len(self.t):         # v[0:3] and v[k:last] read 0:3 and k:last as one token: split them
            kind, text = self.t[j]
            if (kind, text) in (("op", "["), ("op", "(")):
                depth += 1
            elif (kind, text) in (("op", "]"), ("op", ")")):
                if depth == 0:
                    break
                depth -= 1
            elif kind == "ref" and depth == 0 and re.fullmatch(r"[A-Za-z0-9_-]+:[A-Za-z0-9_-]+", text):
                parts = _sig_tokens(text.replace(":", " : "), self.line)
                self.t[j:j + 1] = parts
                j += len(parts) - 1
            j += 1
        specs = [self.index_one()]
        while self.peek() == ("op", ","):          # A[i, j]: row, column
            self.take()
            specs.append(self.index_one())
        return specs[0] if len(specs) == 1 else ("multi",) + tuple(specs)

    def index_one(self):
        if self.peek() == ("op", ":") and self.peek(1) in (("op", ","), ("op", "]")):
            self.take()
            return ("all",)
        lo = self.index_end()
        if self.peek() == ("op", ":"):
            self.take()
            return ("slice", lo, self.index_end())
        return lo

    def index_end(self):
        if self.kw("last"):
            self.take()
            off = None
            if self.peek() == ("op", "-"):
                self.take()
                off = self.product()
            return ("end", off)
        return self.expr()

    def atom(self):
        kind, text = self.peek()
        if (kind, text) in (("name", "sample"), ("param", "$sample")) and self.peek(1) == ("op", "("):
            self.take()
            return ("sample", "$" if kind == "param" else "") + tuple(self.args())
        if (kind, text) == ("op", "@"):
            self.take()
            if self.peek() != ("name", "sample") or self.peek(1) != ("op", "("):
                raise self.err("@ goes before sample: @sample(stream)")
            self.take()
            return ("sample", "@") + tuple(self.args())
        if kind == "name" and text == "input" and self.peek(1) == ("op", "(") and self.peek(2)[0] == "type":
            raise self.err("unknown function input" + _LISTEN["input"])
        if kind == "name" and text == "listen" and self.peek(1) == ("op", "("):
            self.take()
            self.take()
            words = self.types()
            prompt = None
            if words and self.peek() == ("op", ","):
                self.take()
            if self.peek() != ("op", ")"):
                prompt = self.expr()
            self.expect_op(")")
            return ("listen", words, prompt)
        if self.callable_name():
            name = self.take()[1]
            return ("call", name) + tuple(self.args())
        if kind == "string":
            self.take()
            return ("str", text[1:-1])
        if kind == "num":
            self.take()
            return ("num", float(text) if re.search(r"[.eE]", text) else int(text))
        if kind == "imag":
            self.take()
            return ("imag", float(text[:-2] if text.endswith("im") else text[:-1]))
        if kind == "bitsval":
            raise self.err(f"write bits as bits::<n>::<value>: bits::{len(text) - 2}::{text[2:]}")
        if (kind, text) == ("op", "{"):
            self.take()
            lo = self.expr()
            if self.peek() == ("op", "}"):            # {v}: a vector of two numbers as a range
                self.take()
                return ("torange", lo)
            self.expect_op(",")
            hi = self.expr()
            self.expect_op("}")
            return ("range", lo, hi)
        if kind == "name" and text == "im":          # the imaginary unit, as in Julia
            self.take()
            return ("imag", 1.0)
        if kind in ("ref", "path"):
            self.take()
            return ("ref", text)
        if kind == "param":
            self.take()
            return ("param", text[1:])
        if kind == "pparam":
            self.take()
            point, name = text.split(":$")
            return ("pparam", point, name)
        if self.kw("autorun"):
            self.take()
            return ("autorun",)
        if kind == "name" and text.lower() in ("complete", "failed", "broken", "running") and self.peek(1) == ("op", "("):
            self.take()
            self.take()
            point = self.point()
            self.expect_op(")")
            return ("state", text.lower(), point)
        if self.kw("column"):
            self.take()
            self.expect_op("(")
            f = self.expr()
            self.expect_op(",")
            col = self.take()
            if col[0] != "name":
                raise self.err("expected column(file, name)")
            self.expect_op(")")
            return ("column", f, col[1])
        if (kind, text) == ("op", "["):
            self.take()
            self.depth = getattr(self, "depth", 0) + 1
            if self.depth > _MAX_NEST:
                raise self.err(f"vectors can nest {_MAX_NEST} deep at most")
            rows = [[]]                # [1, 2; 3, 4]: rows of a 2-D array
            while self.peek() != ("op", "]"):
                rows[-1].append(self.expr())
                if self.peek() == ("op", ";"):
                    self.take()
                    rows.append([])
                    continue
                if self.peek() != ("op", ","):
                    break
                self.take()
            self.expect_op("]")
            self.depth -= 1
            if len(rows) == 1:
                return ("vec",) + tuple(rows[0])
            if len(rows) > 1 and not rows[-1]:     # [1, 2, 3;] is a matrix of one row
                rows.pop()
            if any(not r for r in rows):
                raise self.err("a row of a matrix is empty")
            if len({len(r) for r in rows}) > 1:
                raise self.err("the rows of a matrix must all be the same length, got " + ", ".join(str(len(r)) for r in rows))
            # written row by row, kept column by column, as Julia and Fortran
            return ("vec",) + tuple(("vec",) + tuple(r[j] for r in rows) for j in range(len(rows[0])))
        if (kind, text) == ("op", "("):
            self.take()
            a = self.expr()
            if self.peek() == ("op", ","):          # (w, x, y, z): a quaternion
                parts = [a]
                while self.peek() == ("op", ","):
                    self.take()
                    parts.append(self.expr())
                if len(parts) != 4:
                    raise self.err(f"a quaternion is written (w, x, y, z), got {len(parts)} values")
                self.expect_op(")")
                return ("quat",) + tuple(parts)
            self.expect_op(")")
            return a
        if self.kw("true") or self.kw("false"):
            return ("bool", self.take()[1].lower() == "true")
        if self.kw("multiplex"):
            self.take()
            self.expect_op("(")
            fields = []
            while True:
                k, t = self.peek()
                a = self.atom()
                if a[0] == "ref" and t.endswith(".sig"):
                    fields.append((t.split(":", 1)[-1][:-4], a))     # sensor.watts! is field sensor.watts
                elif a[0] == "name":
                    fields.append((t, a))
                else:
                    raise self.err("multiplex takes live signals and variables")
                if self.peek() != ("op", ","):
                    break
                self.take()
            self.expect_op(")")
            return ("mux", fields)
        if self.kw("demultiplex"):
            self.take()
            self.expect_op("(")
            k, t = self.take()
            bus, _, fld = (t or "").partition(".")
            if k == "path" and fld.endswith(".sig"):
                raise self.err(f"a bus field is {t[:-4]}, without !")
            if k != "path" or not _PARAM_NAME.match(bus) or not fld:
                raise self.err("expected demultiplex(bus.field)")
            self.expect_op(")")
            return ("demux", bus, fld)
        if kind == "name" and text.lower() not in _KEYWORDS:
            self.take()
            return ("name", text)
        raise self.err(f"expected a value, got {text!r}" if text else "expected a value")


def parse_signals(code: str, inputs=(), known=None) -> list:
    """Signet code as a list of statements, blocks nested as ("if", line, cond, then, else) and
    ("when", line, cond, within, by, text, body). `inputs` are names already declared (a module's input ports).
    Raises ValueError listing every bad line."""
    errors, flat = [], []
    in_where, cblock = False, 0                      # cblock: the line a comment block opened on
    for n, text in enumerate(str(code or "").splitlines(), 1):
        raw = " ".join(_code_part(text).split())
        word = raw.lower()
        if word in ("comment", "end comment") and raw != word and (not cblock or word == "end comment"):
            errors.append(f"line {n}: keywords are lower case: {word}")
        if cblock:
            cblock = 0 if word == "end comment" else cblock
            continue
        if word in ("comment", "end comment"):
            if word == "comment":
                cblock = n
            else:
                errors.append(f"line {n}: end comment without a comment before it")
            continue
        try:
            toks = _sig_tokens(text, n)
            if not toks:
                in_where = in_where and bool(text.strip())    # a blank line ends a where block
                continue
            parser = _LineParser(toks, n, text)
            if in_where and text[:1] in (" ", "\t") and parser.is_where_item():
                node = parser.where_item()
            else:
                node = parser.statement()
                in_where = node[0] == "let" and node[5]
            flat.append(node)
        except SignalError as e:
            errors.append(str(e))
            in_where = False
        except RecursionError:
            errors.append(f"line {n}: too deeply nested to read")
            in_where = False
    if cblock:
        errors.append(f"line {cblock}: comment has no end comment")
    root = []
    stack = [(None, root)]
    inside = {"if": "an if", "when": "a when", "for": "a loop", "function": "a function", "subprocess": "a subprocess"}
    opened = {}                        # an elseif's if -> the line of the if that began the chain
    celerity = {}                      # None (the System) or a module -> the line that set it
    for i, node in enumerate(flat):
        if node[0] == "sync":
            nxt = flat[i + 1] if i + 1 < len(flat) else ("",)
            if not (nxt[0] == "connect" and nxt[2] == ("ref", node[2]) or nxt[0] == "route" and nxt[2] == "exit" and nxt[3] == ("ref", node[2])):
                errors.append(f"line {node[1]}: sync({node[2][:-4]}!) must come just before a connect or route of {node[2][:-4]}!")
    for node in flat:
        kind, line = node[0], node[1]
        if kind == "if":
            block = ["if", line, node[2], [], None]
            stack[-1][1].append(block)
            stack.append((block, block[3]))
        elif kind == "when":
            block = ["when", line, node[2], node[3], node[4], node[5], []]
            stack[-1][1].append(block)
            stack.append((block, block[6]))
        elif kind == "for":
            block = ["for", line, node[2], node[3], node[4], node[5], []]
            stack[-1][1].append(block)
            stack.append((block, block[6]))
        elif kind in ("function", "subprocess", "fshort"):
            if len(stack) > 1:
                errors.append(f"line {line}: a {kind.replace('fshort', 'function')} can only be defined at the top, not inside {inside[stack[-1][0][0]]}")
            if kind == "fshort":
                stack[-1][1].append(["function", line, node[2], node[3], None, None, [("return", line, node[4])]])
            else:
                block = [kind, line, node[2], node[3], None, None, []]
                stack[-1][1].append(block)
                stack.append((block, block[6]))
        elif kind == "next":
            block = stack[-1][0]
            if block is None or block[0] != "for":
                errors.append(f"line {line}: next without for")
                continue
            if block[2] != node[2]:
                errors.append(f"line {line}: next {node[2]} doesn't match for {block[2]} on line {block[1]}")
            stack.pop()
        elif kind == "else":
            block = stack[-1][0]
            if block is None or block[0] != "if" or block[4] is not None:
                errors.append(f"line {line}: else without if")
                continue
            block[4] = []
            stack[-1] = (block, block[4])
        elif kind == "elseif":         # an if inside the else, closed by the same end if
            block = stack[-1][0]
            if block is None or block[0] != "if" or block[4] is not None:
                errors.append(f"line {line}: elseif without if")
                continue
            inner = ["if", line, node[2], [], None]
            block[4] = [inner]
            stack[-1] = (inner, inner[3])
            opened[id(inner)] = opened.get(id(block), block[1])
        elif kind == "end":
            block = stack[-1][0]
            if node[2] == "":              # a bare end names its block (26.b.0.1.9.7)
                errors.append(f"line {line}: end needs its block word: " + (f"end {block[0]}" if block is not None and block[0] != "for"
                              else f"next {block[2]}" if block is not None else "end if, end when, end function or end subprocess"))
                if block is not None:      # closes it all the same, so the error isn't repeated below
                    stack.pop()
                continue
            elif block is None or block[0] != node[2]:
                errors.append(f"line {line}: end {node[2]} without {node[2]}")
                continue
            stack.pop()
        elif kind == "celerity":
            if len(stack) > 1:
                errors.append(f"line {line}: celerity can only be set at the top, not inside {inside[stack[-1][0][0]]}")
            elif node[2] in celerity:
                errors.append(f"line {line}: the celerity{'' if node[2] is None else ' of ' + node[2]} is already set on line {celerity[node[2]]}")
            celerity.setdefault(node[2], line)
            stack[-1][1].append(node)
        else:
            if kind == "let" and len(stack) > 1 and stack[-1][0][0] in ("if", "when", "for"):
                errors.append(f"line {line}: let and where can't be inside " + inside[stack[-1][0][0]])
            stack[-1][1].append(node)
    for block, _ in stack[1:]:
        errors.append(f"line {opened.get(id(block), block[1])}: {block[0]} without {'next' if block[0] == 'for' else 'end ' + block[0]}")
    names = {n: False for n in inputs}
    funcs = {}                         # name -> (kind, argument count), in order of definition
    if known is not None:              # the REPL: names and functions from earlier entries
        names.update(known.get("names", {}))
        funcs.update(known.get("funcs", {}))
    scope = {"kind": None, "locals": None, "name": None}
    banned = {"connect": "connect", "route": "route", "run": "run", "when": "when", "finish": "finish", "delay": "delay",
              "escape": "escape", "echo": "echo", "break": "break", "setindex": "index", "output": "output", "lineage": "lineage", "plot": "plot", "logo": "logo",
              "callstmt": "a subprocess call", "sync": "sync"}
    unpure = {"ref": "signals and files", "pref": "signals and files", "param": "parameters", "pparam": "parameters",
              "column": "files", "state": "run states", "autorun": "AUTORUN", "listen": "answers"}
    def define(nd):
        name, params, body = nd[2], nd[3], nd[6]
        if name in _BUILTINS:
            errors.append(f"line {nd[1]}: {name} is built in and can't be redefined")
        if name in names:
            errors.append(f"line {nd[1]}: {name} is already declared")
        backup, old = dict(names), dict(scope)
        scope["kind"], scope["locals"], scope["name"] = nd[0], set(), name
        for _, p in params:
            names[p] = False
            scope["locals"].add(p)
        walk(body)
        if nd[0] == "function" and not any(x[0] == "return" for x in _walk(body)):
            errors.append(f"line {nd[1]}: function {name} has no return")
        names.clear()
        names.update(backup)
        scope.update(old)
        funcs[name] = (nd[0], len(params))
        names[name] = "function"
    def walk(nodes):
        for nd in nodes:
            if scope["kind"] == "function" and nd[0] in banned:
                errors.append(f"line {nd[1]}: {banned[nd[0]]} isn't allowed in a function; use a subprocess")
                continue
            if nd[0] in ("function", "subprocess"):
                define(nd)
            elif nd[0] == "return":
                if scope["kind"] is None:
                    errors.append(f"line {nd[1]}: return is only for functions and subprocesses")
                elif scope["kind"] == "function" and nd[2] is None:
                    errors.append(f"line {nd[1]}: return needs a value")
                elif scope["kind"] == "subprocess" and nd[2] is not None:
                    errors.append(f"line {nd[1]}: a subprocess returns nothing")
                if nd[2] is not None:
                    check(nd[2], nd[1])
            elif nd[0] == "callstmt":
                f = funcs.get(nd[2])
                if f is None and nd[2] == scope["name"]:
                    errors.append(f"line {nd[1]}: {nd[2]} can't call itself")
                elif f is None:
                    errors.append(f"line {nd[1]}: unknown subprocess {nd[2]}" if nd[2] not in names else f"line {nd[1]}: {nd[2]} isn't a subprocess")
                elif f[0] != "subprocess":
                    errors.append(f"line {nd[1]}: {nd[2]} is a function and returns a value: use it in an expression")
                elif f[1] != len(nd[3]):
                    errors.append(f"line {nd[1]}: {nd[2]} takes {f[1]} value{'s' * (f[1] != 1)}, got {len(nd[3])}")
                for a in nd[3]:
                    check(a, nd[1])
            elif nd[0] == "output":
                check(nd[4], nd[1])
            elif nd[0] == "let":
                check(nd[4], nd[1])
                if nd[3] in _BUILTINS:
                    errors.append(f"line {nd[1]}: {nd[3]} is built in and can't be a variable")
                if scope["locals"] is not None:
                    if nd[5]:
                        errors.append(f"line {nd[1]}: where can't be inside a {scope['kind']}; use let")
                    if nd[3] in scope["locals"] or names.get(nd[3]) == "function":
                        errors.append(f"line {nd[1]}: {nd[3]} is already declared")
                    scope["locals"].add(nd[3])
                elif nd[3] in names:
                    errors.append(f"line {nd[1]}: {nd[3]} is already declared")
                names[nd[3]] = nd[5]
            elif nd[0] == "set":
                check(nd[3], nd[1])
                if nd[2] not in names:
                    errors.append(f"line {nd[1]}: unknown name {nd[2]}")
                elif names[nd[2]] == "loop":
                    errors.append(f"line {nd[1]}: {nd[2]} is a loop variable and can't be changed")
                elif names[nd[2]] == "function":
                    errors.append(f"line {nd[1]}: {nd[2]} is a function")
                elif names[nd[2]]:
                    errors.append(f"line {nd[1]}: {nd[2]} is a constant")
                elif scope["locals"] is not None and nd[2] not in scope["locals"]:
                    errors.append(f"line {nd[1]}: a {scope['kind']} can't change {nd[2]}, which is declared outside it")
            elif nd[0] == "connect":
                check(nd[2], nd[1])
                if isinstance(nd[6], tuple):
                    check(nd[6], nd[1])
            elif nd[0] == "route":
                check(nd[3], nd[1])
                for it in nd[4]:
                    if nd[2] == "merge":
                        check(it, nd[1])
                    elif isinstance(it[3], tuple):
                        check(it[3], nd[1])
            elif nd[0] == "setindex":
                check(nd[2], nd[1])
            elif nd[0] in ("run", "escape") and isinstance(nd[2], tuple):
                check(nd[2], nd[1])
                if nd[0] == "escape" and nd[3] is not None:
                    check(nd[3], nd[1])
            elif nd[0] == "for":
                for e in (nd[3], nd[4], nd[5]):
                    if e is not None:
                        check(e, nd[1])
                clash = nd[2] in names or (scope["locals"] is not None and nd[2] in scope["locals"])   # as at run time
                if clash:
                    errors.append(f"line {nd[1]}: {nd[2]} is already declared")
                missing = object()
                shadowed = names.get(nd[2], missing)        # a global of the same name, inside a function
                names[nd[2]] = "loop"
                if scope["locals"] is not None:
                    scope["locals"].add(nd[2])
                walk(nd[6])
                if shadowed is missing:
                    names.pop(nd[2], None)
                else:
                    names[nd[2]] = shadowed
                if scope["locals"] is not None:
                    scope["locals"].discard(nd[2])
            elif nd[0] in ("echo", "plot", "logo"):
                for a in nd[2]:
                    check(a, nd[1])
            elif nd[0] == "delay":
                check(nd[2], nd[1])
            elif nd[0] == "if":
                check(nd[2], nd[1])
                walk(nd[3])
                walk(nd[4] or [])
            elif nd[0] == "when":
                for e in nd[2:5]:
                    if e is not None:
                        check(e, nd[1])
                walk(nd[6])
    def check_builtin(e, line):
        who, nf, args = e[1], _FNARGS[e[1]], e[2:]
        if who == "warp" and len(args) != 3:
            errors.append(f"line {line}: warp takes two functions and a series: warp(fx, fy, series)")
            args = args[:0]
        elif who == "map" and len(args) < 2:
            errors.append(f"line {line}: map takes a function and a vector: map(f, vector)")
            args = args[:0]
        for a in args[:nf]:
            n = a[1] if a[0] == "name" else None
            f = funcs.get(n)
            if n == "unity":
                if who == "map" and len(args) != 2:
                    errors.append(f"line {line}: unity takes 1 value, map gives it {len(args) - 1}")
            elif n in _ELEMENTWISE and f is None:
                if who == "map" and len(args) != 2:
                    errors.append(f"line {line}: {n} takes 1 value, map gives it {len(args) - 1}")
            elif n is None:
                errors.append(f"line {line}: {who} needs a function name where a function goes")
            elif f is None and n == scope["name"]:
                errors.append(f"line {line}: {n} can't call itself")
            elif f is None:
                errors.append(f"line {line}: unknown function {n}{_LISTEN.get(n, '')}" if n not in names else f"line {line}: {n} isn't a function")
            elif f[0] != "function":
                errors.append(f"line {line}: {n} is a subprocess and returns nothing: {who} needs a function")
            else:
                want = len(args) - 1 if who == "map" else 1
                if f[1] != want:
                    errors.append(f"line {line}: {n} takes {f[1]} value{'s' * (f[1] != 1)}, {who} gives it {want}")
        for a in args[nf:]:
            check(a, line)
    def check(e, line):
        if e[0] == "hexraw":
            return
        if e[0] == "pexpr":
            return check(e[1], line)
        if e[0] == "sample" and len(e) != 3:
            errors.append(f"line {line}: {e[1]}sample takes one stream, got {len(e) - 2}")
        if e[0] == "call" and e[1] in ("freeze", "melt"):
            if len(e) != 3:
                errors.append(f"line {line}: {e[1]} takes one {'stream' if e[1] == 'freeze' else 'series'}, got {len(e) - 2}")
            if scope["kind"] == "function":
                errors.append(f"line {line}: {_NO_STREAMS}")
            for a in e[2:]:
                check(a, line)
            return
        if e[0] == "call" and e[1] in _FNARGS:
            return check_builtin(e, line)
        if e[0] == "call" and e[1] in _MATH:
            n = _MATH[e[1]]
            if len(e) - 2 not in (n if isinstance(n, tuple) else (n,)):       # (2, 3): either
                many = " or ".join(map(str, n)) if isinstance(n, tuple) else str(n)
                errors.append(f"line {line}: {e[1]} takes {many} value{'s' * (n != 1)}, got {len(e) - 2}")
            for a in e[2:]:
                check(a, line)
            return
        if scope["kind"] == "function" and e[0] == "sample":
            errors.append(f"line {line}: {_NO_STREAMS}")
        elif scope["kind"] == "function" and e[0] in unpure:
            errors.append(f"line {line}: a function can't read {unpure[e[0]]}; pass them in as arguments")
        if e[0] == "name" and e[1] not in names:
            errors.append(f"line {line}: unknown name {e[1]}")
        elif e[0] == "name" and names[e[1]] == "function":
            errors.append(f"line {line}: {e[1]} is a function: call it as {e[1]}(...)")
        elif e[0] == "call":
            f = funcs.get(e[1])
            if f is None and e[1] == scope["name"]:
                errors.append(f"line {line}: {e[1]} can't call itself")
            elif f is None:
                errors.append(f"line {line}: unknown function {e[1]}{_LISTEN.get(e[1], '')}" if e[1] not in names else f"line {line}: {e[1]} isn't a function")
            elif f[0] != "function":
                errors.append(f"line {line}: {e[1]} is a subprocess and returns nothing: call it on a line of its own")
            elif f[1] != len(e) - 2:
                errors.append(f"line {line}: {e[1]} takes {f[1]} value{'s' * (f[1] != 1)}, got {len(e) - 2}")
        elif e[0] == "demux" and e[1] not in names:
            errors.append(f"line {line}: unknown name {e[1]}")
        elif e[0] == "mux":
            for _, a in e[1]:
                check(a, line)
        for sub in e[1:]:
            if isinstance(sub, tuple):
                check(sub, line)
    walk(root)
    if errors:
        raise ValueError("\n".join(sorted(set(errors), key=lambda s: int(s.split()[1].rstrip(":")))))
    if known is not None:
        known["names"], known["funcs"] = names, funcs
    return root


# Types
def _is_num(v) -> bool:
    return type(v) in (int, float)


def _real_array(a, depth: int):
    """Shape of a nested list of numbers/null `depth` deep, or None."""
    if depth == 0:
        return () if (a is None or _is_num(a)) else None
    if not isinstance(a, list):
        return None
    shapes = {_real_array(e, depth - 1) for e in a}
    if None in shapes or len(shapes) > 1:
        return None
    return (len(a),) + (shapes.pop() if shapes else ())


def _complex_depth(v):
    # Depth of a {"re", "im"} value, or None.
    if not (isinstance(v, dict) and "re" in v and "im" in v):
        return None
    d, a = 0, v["re"]
    while isinstance(a, list):
        d += 1
        a = a[0] if a else None
    sr, si = _real_array(v["re"], d), _real_array(v["im"], d)
    return d if sr is not None and sr == si else None


_QPARTS = ("w", "x", "y", "z")


def _quat_depth(v):
    # Depth of a {"w", "x", "y", "z"} value, or None.
    if not (isinstance(v, dict) and set(v) == set(_QPARTS)):
        return None
    d, a = 0, v["w"]
    while isinstance(a, list):
        d += 1
        a = a[0] if a else None
    shapes = {_real_array(v[k], d) for k in _QPARTS}
    return d if len(shapes) == 1 and None not in shapes else None


class _Q4(tuple):
    """A quaternion as (w, x, y, z) floats, with Hamilton's product; a real or complex number promotes."""
    def __new__(cls, q):
        if isinstance(q, _Q4):
            return q
        if isinstance(q, complex):
            q = (q.real, q.imag, 0.0, 0.0)
        elif not isinstance(q, (tuple, list)):
            q = (q, 0.0, 0.0, 0.0)
        return super().__new__(cls, (float(c) for c in q))

    def __add__(a, b):
        return _Q4([p + q for p, q in zip(a, _Q4(b))])
    __radd__ = __add__

    def __neg__(a):
        return _Q4([-p for p in a])

    def __sub__(a, b):
        return a + -_Q4(b)

    def __rsub__(a, b):
        return _Q4(b) - a

    def __mul__(a, b):
        (w1, x1, y1, z1), (w2, x2, y2, z2) = a, _Q4(b)
        return _Q4((w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                    w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2))

    def __rmul__(a, b):
        return _Q4(b) * a

    def __abs__(a):
        return math.sqrt(sum(p * p for p in a))

    def conj(a):
        return _Q4((a[0], -a[1], -a[2], -a[3]))

    def inv(a):
        n = sum(p * p for p in a)
        if n == 0:
            raise ZeroDivisionError
        return _Q4([p / n for p in a.conj()])

    def __truediv__(a, b):              # a times the inverse of b
        return a * _Q4(b).inv()

    def __rtruediv__(a, b):
        return _Q4(b) * a.inv()


def _q4(v) -> _Q4:
    return _Q4([math.nan if v[k] is None else v[k] for k in _QPARTS])


def _qres(q) -> _SV:
    return _SV({k: None if math.isnan(c) else c for k, c in zip(_QPARTS, q)}, "quaternion")


_SCALAR_KINDS = ("float", "complex", "quaternion")
_KIND_MEMO = []                 # (values, (kind, n)): a series of named arrays is checked once


def _grid_shape(g):
    """What every sample of a series of named arrays must share: axis names, coordinates and units, and the lattice."""
    return tuple((a["name"].lower(), tuple(a["coords"]), a.get("units", "")) for a in g["axes"]), \
        json.dumps(g.get("lattice") or {}, sort_keys=True)


def _sample_kind(vals):
    """(kind, n) of a series' or stream's values, or None. A sample is a number (float, complex, quaternion), a
    vector of one length (vector::float, vector::complex, vector::quaternion) or a named array of one shape
    (matrix::, tensor::, tessar:: float or complex). Values are kept as a vector of the samples."""
    if _real_array(vals, 1) is not None:
        return "float", len(vals)
    d = _complex_depth(vals)
    if d in (1, 2):
        return ("complex" if d == 1 else "vector::complex"), len(vals["re"])
    d = _quat_depth(vals)
    if d in (1, 2):
        return ("quaternion" if d == 1 else "vector::quaternion"), len(vals["w"])
    if not isinstance(vals, list) or not vals:
        return None
    if _real_array(vals, 2) is not None:
        return "vector::float", len(vals)
    if not all(isinstance(g, dict) for g in vals):
        return None
    for v0, got in _KIND_MEMO:
        if v0 is vals:
            return got
    t, got = _tessar_parts(vals[0]), None
    if t:
        shape = _grid_shape(vals[0])
        if all(_tessar_parts(g) == t and _grid_shape(g) == shape for g in vals[1:]):
            got = (f"{_RANK_WORD[len(t[0])]}::{t[1]}", len(vals))
    _KIND_MEMO[:] = _KIND_MEMO[-7:] + [(vals, got)]
    return got


def _cells_per(kind: str, vals) -> int:
    """How many numbers one sample holds: 1, a vector's length, or a named array's cells."""
    if kind in _SCALAR_KINDS or not _sample_kind(vals)[1]:
        return 1
    if kind.startswith("vector::"):
        v = vals if isinstance(vals, list) else vals.get("re", vals.get("w"))
        return max(1, len(v[0]))
    return max(1, math.prod(len(a["coords"]) for a in vals[0]["axes"]))


def _window_for(kind: str, vals) -> int:
    """A stream's window for this kind of sample: 1,024 samples, or as many as fit in 4,000,000 numbers."""
    return max(1, min(STREAM_WINDOW, _STREAM_MAX // _cells_per(kind, vals)))


def _split_samples(vals) -> list:
    """A series' or stream's values as one JSON value per sample."""
    if isinstance(vals, dict):
        keys = list(vals)
        return [{k: vals[k][i] for k in keys} for i in range(len(vals[keys[0]]))]
    return list(vals)


def _join_samples(kind: str, samples: list):
    """The values of a series of this kind, from one JSON value per sample (the reverse of _split_samples)."""
    keys = ("re", "im") if kind.endswith("complex") else _QPARTS if kind.endswith("quaternion") else None
    if keys and not kind.startswith(("matrix", "tensor", "tessar")):
        return {k: [e.get(k) if isinstance(e, dict) else None for e in samples] for k in keys}
    if kind == "float":
        return [float(e) if _is_num(e) else None for e in samples]
    return list(samples)


def _series_parts(v):
    """(domain, kind) of a valid series, or None: kind "float", "complex", "quaternion", "vector::<float|complex|
    quaternion>" or "<matrix|tensor|tessar>::<float|complex>", the type of each sample."""
    if not isinstance(v, dict) or not isinstance(v.get("domain"), str) or "values" not in v:
        return None
    dom, vals = v["domain"], v["values"]
    if not _PARAM_NAME.match(dom) or dom.lower() in _TYPE_WORDS:
        return None
    got = _sample_kind(vals)
    if not got:
        return None
    kind, n = got
    has_x, has_step = "x" in v, ("start" in v or "step" in v)
    if has_x == has_step:
        return None
    if has_x:
        x = v["x"]
        if not (isinstance(x, list) and len(x) == n and all(_is_num(e) and math.isfinite(e) for e in x)):
            return None
    elif not (_is_num(v.get("start")) and _is_num(v.get("step")) and v["step"] != 0):
        return None
    return dom.lower(), kind


_TESS_MAX = 16_000_000         # cells in one matrix, tensor or tessar, kept in its .sig; larger ones wait for a .npy sidecar
_STREAM_MAX = 4_000_000        # numbers in a stream's window, which is rewritten whole at every write


def _tessar_parts(v):
    """(axis names, kind) of a valid named array, kind "float" or "complex", or None: a matrix, tensor or tessar
    (2, 3 or 4 axes; len(names) is its rank). The first axis is its domain. Only a tessar takes a lattice."""
    if not isinstance(v, dict) or not {"axes", "values"} <= set(v) <= {"axes", "values", "regions", "lattice"} \
            or not isinstance(v["axes"], list) or len(v["axes"]) not in _RANK_WORD \
            or ("lattice" in v and (len(v["axes"]) != 4 or not _lattice_ok(v["lattice"]))):
        return None
    vals, r = v["values"], len(v["axes"])
    if isinstance(vals, list):
        kind, shape = "float", _real_array(vals, r)
    elif _complex_depth(vals) == r:
        kind, shape = "complex", _real_array(vals["re"], r)
    else:
        return None
    if shape is None or len(shape) != r:
        return None
    names = []
    for a, n in zip(v["axes"], shape):
        if not (isinstance(a, dict) and {"name", "coords"} <= set(a) <= {"name", "coords", "units"}
                and isinstance(a["name"], str) and _PARAM_NAME.match(a["name"]) and a["name"].lower() not in _TYPE_WORDS
                and isinstance(a.get("units", ""), str) and isinstance(a["coords"], list) and len(a["coords"]) == n
                and all(_is_num(e) and math.isfinite(e) for e in a["coords"])):
            return None
        names.append(a["name"].lower())
    if "regions" in v and not _regions_ok(v["regions"], vals["re"] if kind == "complex" else vals, shape):
        return None
    return (names, kind) if len(set(names)) == r else None


def _grid_word(v) -> str:
    """matrix, tensor or tessar: a named array's word, by its rank."""
    return _RANK_WORD[len(v["axes"])]


def _cell_at(vals, idx):
    for i in idx:
        vals = vals[i]
    return vals


def _unravel(n: int, shape) -> tuple:
    """Flat index n (row-major) as an index per axis."""
    out = []
    for m in reversed(shape):
        n, i = divmod(n, m)
        out.append(i)
    return tuple(reversed(out))


def _ravel(idx, shape) -> int:
    n = 0
    for i, m in zip(idx, shape):
        n = n * m + i
    return n


def _lattice_ok(m) -> bool:
    """A tessar's lattice marker: {"type": "Z4"} (every cell, the default) or {"type": "D4", "parity": 0 or 1}."""
    return isinstance(m, dict) and m.get("type") in ("Z4", "D4") and set(m) <= {"type", "parity"} \
        and ("parity" in m or m["type"] == "Z4") and m.get("parity", 0) in (0, 1) and type(m.get("parity", 0)) is int


def _d4(v):
    """A D4 tessar's parity (the index sum of its occupied cells, mod 2), else None."""
    m = v.get("lattice") if isinstance(v, dict) else None
    return m["parity"] if isinstance(m, dict) and m.get("type") == "D4" else None


def _lattice_bad(v):
    """The first occupied cell of a D4 tessar with the wrong parity, as [i, j, k, l], else None."""
    p = _d4(v)
    if p is None:
        return None
    shape, cells = _tess_cells(v)
    for n, c in enumerate(cells):
        if c is not None and sum(_unravel(n, shape)) % 2 != p:
            return list(_unravel(n, shape))
    return None


def _lattice_check(v, what: str) -> None:
    """Refuses a D4 tessar with an occupied cell of the wrong parity: ValueError, naming what and the cell."""
    bad = _lattice_bad(v)
    if bad is not None:
        raise ValueError(f"{what} is D4 (parity {_d4(v)}) but cell {bad} is occupied")


def _regions_ok(regions, vals, shape) -> bool:
    """A named array's regions, [{"id", "cells": [[i, j, k, l], ...]}]: named, each cell occupied and in one region only."""
    if not isinstance(regions, list):
        return False
    ids, seen = set(), set()
    for t in regions:
        if not (isinstance(t, dict) and set(t) == {"id", "cells"} and isinstance(t["id"], str) and _PARAM_NAME.match(t["id"])
                and t["id"] not in ids and isinstance(t["cells"], list) and t["cells"]):
            return False
        ids.add(t["id"])
        for c in t["cells"]:
            if not (isinstance(c, list) and len(c) == len(shape) and all(type(x) is int and 0 <= x < n for x, n in zip(c, shape))) \
                    or tuple(c) in seen or _cell_at(vals, c) is None:
                return False
            seen.add(tuple(c))
    return True


def _tess_cap(n: int, line: int, d4: bool = False, word: str = "tessar") -> None:
    if (n + 1) // 2 > _TESS_MAX if d4 else n > _TESS_MAX:          # a D4 tessar counts its lattice cells, half of them
        raise SignalError(line, f"a {word} holds at most {_TESS_MAX:,} cells{' on its D4 lattice' if d4 else ''}, got "
                                f"{(n + 1) // 2 if d4 else n:,} (larger ones need a .npy sidecar, which isn't supported yet)")


def _reshape(flat: list, shape) -> list:
    if len(shape) == 1:
        return list(flat)
    k = len(flat) // shape[0]
    return [_reshape(flat[i * k:(i + 1) * k], shape[1:]) for i in range(shape[0])]


def _tess_cells(v: dict) -> tuple:
    """(shape, flat cells) of a named array, row-major; a cell is a float, a complex or None."""
    vals, r = v["values"], len(v["axes"])
    flat = lambda a, d=r: a if d == 1 else [x for p in a for x in flat(p, d - 1)]
    if isinstance(vals, dict):
        cells = [None if a is None or b is None else complex(a, b) for a, b in zip(flat(vals["re"]), flat(vals["im"]))]
        return _real_array(vals["re"], r), cells
    return _real_array(vals, r), flat(vals)


def _tess_value(axes: list, shape, cells: list) -> dict:
    """A named array from its axes and flat cells; complex if any cell is."""
    if any(isinstance(c, complex) for c in cells):
        part = lambda f: _reshape([None if c is None else f(complex(c)) for c in cells], shape)
        return {"axes": axes, "values": {"re": part(lambda c: c.real), "im": part(lambda c: c.imag)}}
    return {"axes": axes, "values": _reshape(cells, shape)}


def _flipn(vals, r: int):
    """A named array's nested values (axis 0 outermost) as a Signet vector of r dimensions (stored column by column:
    the last axis outermost), or back: m at (i, j) is v[i, j], t at (i, j, k, l) is v[i, j, k, l]."""
    if isinstance(vals, dict):
        return {"re": _flipn(vals["re"], r), "im": _flipn(vals["im"], r)}
    shape = _real_array(vals, r)
    def build(idx):
        if len(idx) == r:
            return _cell_at(vals, idx[::-1])
        return [build(idx + (i,)) for i in range(shape[r - 1 - len(idx)])]
    return build(())


def _vec_depth(v):
    """How many dimensions a real or complex Signet vector has, or None."""
    if isinstance(v, dict):
        return _complex_depth(v)
    a, d = v, 0
    while isinstance(a, list):
        d += 1
        a = a[0] if a else None
    return d


def _as_tessar(sv: _SV, line: int, who: str, rank=4) -> dict:
    """A named array from a named array or a vector of `rank` dimensions (rank None: 2 to 4) v, its axes axis0, axis1, ...,
    indexed from 0: v[i, j, k, l] is cell i, j, k, l."""
    v, want = sv.value, (rank,) if rank else tuple(_RANK_WORD)
    words = _RANK_WORD[want[0]] if len(want) == 1 else "matrix, tensor or tessar"
    if not sv.file and _tessar_parts(v):
        if len(v["axes"]) not in want:
            raise SignalError(line, f"{who} takes a {words}, got {_show_type(sv)}")
        try:
            _lattice_check(v, f"{who}: {sv.source or 'this tessar'}")
        except ValueError as e:
            raise SignalError(line, str(e))
        return v
    r = None if sv.file or not isinstance(v, (list, dict)) else _vec_depth(v)
    shape = None if r not in want else _real_array(v, r) if isinstance(v, list) else _real_array(v["re"], r)
    if not shape or len(shape) != r or 0 in shape:
        dims = f"{rank}-D" if rank else "2-D to 4-D"
        raise SignalError(line, f"{who} takes a {words}, or a {dims} vector, got {_show_type(sv)}")
    _tess_cap(math.prod(shape), line, word=_RANK_WORD[r])
    return {"axes": [{"name": f"axis{i}", "coords": list(range(n))} for i, n in enumerate(shape[::-1])], "values": _flipn(v, r)}


def _tess_axis(v: dict, sv: _SV, line: int, who: str) -> int:
    """The axis an argument names: its name as text, or its index from 0."""
    names = _tessar_parts(v)[0]
    if not sv.file and type(sv.value) is int and 0 <= sv.value < len(names):
        return sv.value
    if not sv.file and isinstance(sv.value, str) and sv.value.lower() in names:
        return names.index(sv.value.lower())
    raise SignalError(line, f"{who}: no axis {_show_value(sv) if not sv.file else _show_type(sv)}; this {_grid_word(v)} has {', '.join(names)}")


def _strength(c) -> float:
    return -1.0 if c is None or (isinstance(c, float) and math.isnan(c)) else abs(c)


_GRID_MAKE = {"series2mat": 2, "series2tens": 3, "series2tess": 4}      # a named array from rank-many series
_GRID_SPLIT = {"mat2series": 2, "tens2series": 3, "tess2series": 4}     # a series out of one


def _line_peak(name, args, line, ctx) -> _SV:
    """peak and support on a series (along its domain) or a vector (along its index): peak, the strongest value's
    coordinate; support, [lo, hi], how far the occupied values reach (a series' out to their edges, as a named array's)."""
    v = args[0].value
    if isinstance(v, dict):
        dom, vals = v["domain"], v["values"]
        if isinstance(vals, dict):
            if "re" not in vals:
                raise SignalError(line, f"{name} takes a float or complex series, not a quaternion one")
            vals = [complex(a, b) for a, b in zip(vals["re"], vals["im"])]
        x = v.get("x") or [v["start"] + k * v["step"] for k in range(len(vals))]
    elif isinstance(v, list) and all(e is None or isinstance(e, (int, float, complex)) for e in v):
        dom, vals = "index", v
        x = [k + (ctx or {}).get("first", 0) for k in range(len(v))]
    else:
        raise SignalError(line, f"{name} takes a series, a vector of numbers, a matrix, tensor or tessar, got {_show_type(args[0])}")
    if len(args) == 2 and (args[1].file or args[1].value != dom):
        raise SignalError(line, f"{name}: this {'series' if dom != 'index' else 'vector'} has one axis, {dom}")
    held = [k for k, c in enumerate(vals) if _strength(c) >= 0]
    if name == "peak":
        at = x[max(held, key=lambda k: _strength(vals[k]))] if held else None
        return _SV(at, "int") if dom == "index" and held else _SV(None if at is None else float(at), "float")
    if not held:
        return _SV([None, None], "vector::float")
    if dom == "index":
        return _SV([x[held[0]], x[held[-1]]], "vector::int")
    return _SV(_tess_span(x, held[0], held[-1]), "vector::float")


def _tessar_fn(name, args, line, ctx=None) -> _SV:
    """series2mat(a, b), series2tens(a, b, c), series2tess(a, b, c, d): the outer product of 2, 3 or 4 series, their
    domains its axes, a's first (the domain). mat2series, tens2series, tess2series(t, axis): the strongest cell along an
    axis; (t, axis, at): the line through the cells nearest at, the other axes' coordinates in order.
    On a matrix, tensor or tessar: peak(t, axis), the strongest cell's coordinate on an axis; support(t, axis), [lo, hi],
    how far the occupied cells reach on an axis, to their edges ([null, null] if none); support(t), that for each axis;
    signature(t), the occupied cells' values, cropped to their bounding box; regions(t), the IDs of its regions;
    region(t, id), the same array holding only that region's cells."""
    if name in ("peak", "support") and not args[0].file and ((_series_parts(args[0].value) or ("", ""))[1] in ("float", "complex") or isinstance(args[0].value, list)
                                                              and all(e is None or _is_num(e) or isinstance(e, complex) for e in args[0].value)):
        return _line_peak(name, args, line, ctx)
    if name == "peak" and len(args) == 1:
        raise SignalError(line, "peak of a matrix, tensor or tessar takes an axis: peak(t, axis)")
    if name in _GRID_MAKE:
        r, axes, rows = _GRID_MAKE[name], [], []
        word = ("two", "three", "four")[r - 2]
        for sv in args:
            p = None if sv.file else _series_parts(sv.value)
            if not p or p[1] not in ("float", "complex"):
                raise SignalError(line, f"{name} takes {word} float or complex series, got {_show_type(sv)}")
            vals = sv.value["values"]
            rows.append([None if a is None or b is None else complex(a, b) for a, b in zip(vals["re"], vals["im"])]
                        if isinstance(vals, dict) else list(vals))
            axes.append({"name": p[0], "coords": _series_x(sv.value)})
        if len({a["name"] for a in axes}) != r:
            raise SignalError(line, f"{name} needs {word} different domains, got {', '.join(a['name'] for a in axes)}")
        shape = tuple(len(x) for x in rows)
        _tess_cap(math.prod(shape), line, word=_RANK_WORD[r])
        cells = []
        for combo in itertools.product(*rows):
            c = combo[0]
            for x in combo[1:]:
                c = None if c is None or x is None else c * x
            cells.append(c)
        v = _tess_value(axes, shape, cells)
        return _SV(v, infer_type(v))
    v = _as_tessar(args[0], line, name, _GRID_SPLIT.get(name))
    r, word = len(v["axes"]), _grid_word(v)
    if name == "regions":
        return _SV([t["id"] for t in v.get("regions", [])], "vector::text")
    shape, cells = _tess_cells(v)
    if name == "region":
        hit = next((t for t in v.get("regions", []) if not args[1].file and t["id"] == args[1].value), None)
        if hit is None:
            raise SignalError(line, f"region: no region {_show_value(args[1]) if not args[1].file else _show_type(args[1])}; "
                                    f"this {word} has {', '.join(t['id'] for t in v.get('regions', [])) or 'none'}")
        keep = {_ravel(c, shape) for c in hit["cells"]}
        one = _tess_value(v["axes"], shape, [c if n in keep else None for n, c in enumerate(cells)])
        one["regions"] = [hit]
        if "lattice" in v:
            one["lattice"] = dict(v["lattice"])
        return _SV(one, infer_type(one))
    if name in ("support", "signature") and len(args) == 1:
        box = _tess_bounds(shape, cells)
        if name == "support":
            spans = [_tess_span(a["coords"], *b) for a, b in zip(v["axes"], box)]       # a rank x 2 matrix: row k is axis k
            return _SV([[x[0] for x in spans], [x[1] for x in spans]], "vector::vector::float")
        if box[0][0] is None:                # nothing occupied
            return _SV(None, "float")
        keep = [range(lo, hi + 1) for lo, hi in box]
        sub = [cells[_ravel(idx, shape)] for idx in itertools.product(*keep)]
        sig = _tess_value([dict(a, coords=[a["coords"][j] for j in k]) for a, k in zip(v["axes"], keep)],
                          tuple(len(k) for k in keep), sub)
        if v.get("regions"):              # their cells, counted from the crop's corner
            lo = [b[0] for b in box]
            sig["regions"] = [{"id": t["id"], "cells": [[x - o for x, o in zip(c, lo)] for c in t["cells"]]} for t in v["regions"]]
        if "lattice" in v:                # cells keep their meaning: an odd corner flips the parity
            sig["lattice"] = dict(v["lattice"])
            if _d4(v) is not None and sum(b[0] for b in box) % 2:
                sig["lattice"]["parity"] = 1 - sig["lattice"]["parity"]
        return _SV(sig, infer_type(sig))
    i = _tess_axis(v, args[1], line, name)
    ax = v["axes"][i]
    if name == "support":
        return _SV(_tess_span(ax["coords"], *_tess_bounds(shape, cells)[i]), "vector::float")
    stride = math.prod(shape[i + 1:])
    if name in _GRID_SPLIT and len(args) == 3:
        at = args[2]
        others = [k for k in range(r) if k != i]
        if at.file or not isinstance(at.value, list) or len(at.value) != r - 1 or not all(_is_num(e) for e in at.value):
            raise SignalError(line, f"{name}: at is the other {'axis' if r == 2 else 'axes'}' coordinates "
                                    f"({', '.join(v['axes'][k]['name'] for k in others)}), got {_show_type(at)}")
        base = 0
        for k, x in zip(others, at.value):
            c = v["axes"][k]["coords"]
            base += min(range(len(c)), key=lambda j: abs(c[j] - x)) * math.prod(shape[k + 1:])
        line_cells = [cells[base + j * stride] for j in range(shape[i])]
    else:
        best = [None] * shape[i]
        for n, c in enumerate(cells):
            j = (n // stride) % shape[i]
            if _strength(c) > _strength(best[j]):
                best[j] = c
        line_cells = best
    if name in _GRID_SPLIT:
        vals = line_cells
        if any(isinstance(c, complex) for c in vals):
            vals = {"re": [None if c is None else c.real for c in vals], "im": [None if c is None else c.imag for c in vals]}
        s = {"domain": ax["name"].lower(), "x": list(ax["coords"]), "values": vals}
        return _SV(s, infer_type(s))
    occupied = [j for j, c in enumerate(line_cells) if _strength(c) >= 0]       # peak
    if not occupied:
        return _SV(None, "float")
    return _SV(float(ax["coords"][max(occupied, key=lambda j: _strength(line_cells[j]))]), "float")


def _tess_bounds(shape, cells) -> list:
    """Per axis, (first, last) index of the occupied cells, or (None, None) if none is."""
    r = len(shape)
    lo, hi = [None] * r, [None] * r
    for n, c in enumerate(cells):
        if _strength(c) < 0:
            continue
        idx = _unravel(n, shape)
        for a in range(r):
            lo[a] = idx[a] if lo[a] is None else min(lo[a], idx[a])
            hi[a] = idx[a] if hi[a] is None else max(hi[a], idx[a])
    return list(zip(lo, hi))


def _tess_span(c: list, lo, hi) -> list:
    """[lo, hi] coordinates of cells lo to hi, out to their edges; [null, null] for none."""
    if lo is None:
        return [None, None]
    edge = lambda j, s: (c[j] + c[j + s]) / 2 if 0 <= j + s < len(c) else \
        c[j] + (c[j] - c[j - s]) / 2 if len(c) > 1 else c[j] + s / 2      # midway to the neighbour; past the ends, as far
    return [float(x) for x in sorted((edge(lo, -1), edge(hi, 1)))]


def _is_bus(v) -> bool:
    return isinstance(v, dict) and bool(v) and all(isinstance(e, dict) and "value" in e for e in v.values())


def infer_type(v) -> str:
    """The narrowest type string for a JSON value ("" if none fits)."""
    if isinstance(v, Hex):
        return "hex"
    if isinstance(v, Bits):
        return _bits_type(v.width)
    if type(v) is bool:
        return "bool"
    if type(v) is int:
        return "int"
    if v is None or type(v) is float:
        return "float"
    if isinstance(v, str):
        return "text"
    if isinstance(v, dict):
        if _is_range(v):
            return _range_type(v)
        d = _complex_depth(v)
        if d is not None:
            return "vector::" * d + "complex"
        d = _quat_depth(v)
        if d is not None:
            return "vector::" * d + "quaternion"
        s = _series_parts(v)
        if s:
            return f"series::{s[0]}::{s[1]}"
        t = _tessar_parts(v)
        if t:
            return f"{_RANK_WORD[len(t[0])]}::{t[1]}"
        if _stream_paths(v) is not None:
            return "stream"
        return "bus" if _is_bus(v) else ""
    if isinstance(v, list):
        inner = {infer_type(e) for e in v}
        heads = {t.rpartition("::")[0] for t in inner}
        if inner and len(heads) == 1 and {t.rpartition("::")[2] for t in inner} <= {"int", "float"}:
            head = heads.pop()                 # ints and floats together are floats, at any depth
            inner = {(head + "::" if head else "") + ("float" if any(t.endswith("float") for t in inner) else "int")}
        return "vector::" + inner.pop() if len(inner) == 1 and "" not in inner else "vector"
    return ""


def _kind_ok(want: list, kind: str) -> bool:
    """A series' or stream's sample kind against the type words a port gives for it: float, num, vector::complex,
    tessar (any element), tessar::float ..."""
    if not want:
        return True
    have = kind.split("::")
    if len(have) == 1:
        return len(want) == 1 and (want[0] == "hypercomplex" or want[0] == "num" and kind != "quaternion"
                                   or (want[0] if want[0] != "real" else "float") == kind)
    return want[0] == have[0] and (len(want) == 1 or _kind_ok(want[1:], have[1]))


def _kind_words_ok(rest: list, domain: str, kind: str) -> bool:
    """series:: or stream:: words after the first: the domain (any word that isn't a type word) and the sample kind."""
    dom = [r for r in rest if r.lower() not in _TYPE_WORDS]
    return all(r.lower() == domain for r in dom) and _kind_ok([r for r in rest if r.lower() in _TYPE_WORDS], kind)


def type_ok(words, sv: _SV) -> bool:
    """Whether a value matches a type, given as its :: words."""
    if not words:
        return True
    w, rest, v = words[0], words[1:], sv.value
    if w == "text":
        return True
    if sv.file:
        return len(words) == 1 and w not in _TYPE_WORDS and str(v).lower().endswith("." + w.lower())
    if w in ("int", "float", "real", "num", "bool", "complex", "bus", "hex", "tuple", "quaternion", "hypercomplex") and rest:
        return False
    if w == "quaternion":
        return _quat_depth(v) == 0
    if w == "hypercomplex":            # a real, complex or quaternion number
        return v is None or _is_num(v) or isinstance(v, Hex) or _complex_depth(v) == 0 or _quat_depth(v) == 0
    if w == "tuple":
        return isinstance(v, list) and sv.type in ("", "tuple")
    if w == "bits":
        return isinstance(v, Bits) and (not rest or rest == [str(v.width)])
    if w == "range":
        return _is_range(v) and (not rest or rest in (["float"], ["real"], ["num"]) or rest == ["int"] and _range_type(v) == "range::int")
    if w == "stream":
        if _stream_paths(v) is None:
            return False
        have = sv.type.split("::")[1:]          # empty while the stream has no header yet
        return not have or _kind_words_ok(rest, have[0], "::".join(have[1:]))
    if w == "hex":
        return isinstance(v, Hex)
    if w == "int":
        return type(v) is int or isinstance(v, Hex)
    if w in ("float", "real"):
        return v is None or _is_num(v) or isinstance(v, Hex)
    if w == "num":                     # a real or a complex number
        return v is None or _is_num(v) or isinstance(v, Hex) or _complex_depth(v) == 0
    if w == "bool":
        return type(v) is bool
    if w == "complex":
        return _complex_depth(v) == 0
    if w == "bus":
        return _is_bus(v)
    if w == "vector":
        k = 0
        while k < len(words) and words[k] == "vector":
            k += 1
        if words[k:] == ["complex"]:
            return _complex_depth(v) == k
        if words[k:] == ["num"] and isinstance(v, dict):
            return _complex_depth(v) == k
        if words[k:] == ["quaternion"]:
            return _quat_depth(v) == k
        if words[k:] == ["hypercomplex"] and isinstance(v, dict):
            return k in (_complex_depth(v), _quat_depth(v))
        if not words[k:] and isinstance(v, dict):     # vector:: alone takes a complex or quaternion vector, as a port does
            return max(_complex_depth(v) or 0, _quat_depth(v) or 0) >= k
        return isinstance(v, list) and all(type_ok(rest, _SV(e)) for e in v)
    if w == "series":
        s = _series_parts(v)
        return bool(s) and _kind_words_ok(rest, s[0], s[1])
    if w in _WORD_RANK:                # matrix, tensor, tessar: a named array of 2, 3 or 4 axes
        t = _tessar_parts(v)
        return bool(t) and len(t[0]) == _WORD_RANK[w] and \
            all(r in ("num", "hypercomplex") or (r if r != "real" else "float") == t[1] for r in rest)
    return False                       # a file extension, but not a file


# Live signals and files
def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sig_hash(obj: dict) -> str:
    return hashlib.sha256(_canonical({k: v for k, v in obj.items() if k != "hash"}).encode()).hexdigest()


def _denan(v):
    # NaN and infinity -> None, at any depth, so a .sig is strict JSON.
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, list):
        return [_denan(e) for e in v]
    if isinstance(v, dict):
        return {k: _denan(e) for k, e in v.items()}
    return v


def read_sig(path: str):
    """A stamped .sig as a dict, or raises ValueError saying why not."""
    try:
        if os.path.getsize(path) > _SIG_MAX:
            raise ValueError("is over 200 MB")
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("can't be read")
    if not isinstance(obj, dict) or "value" not in obj or not obj.get("hash"):
        raise ValueError("has no valid stamp")
    if obj["hash"] != _sig_hash(obj):
        raise ValueError("has no valid stamp")
    return obj


# Running Signet code
def _show_type(sv: _SV) -> str:
    return sv.type or infer_type(sv.value) or "a value"


def _typed(words, sv: _SV, line: int) -> _SV:
    if sv.type == "text" and sv.source.startswith("$") and words == ["bool"] and sv.value in ("True", "False"):
        sv = _SV(sv.value == "True", "bool", sv.source)
    if words == ["int"] and isinstance(sv.value, (Hex, Bits)):
        return _SV(int(sv.value), "int", sv.source)
    if words[:1] == ["bits"] and not sv.file and (type(sv.value) is int or isinstance(sv.value, (Hex, Bits))):
        return _to_bits(words, sv, line)
    if words == ["hex"] and isinstance(sv.value, Bits):
        if sv.value.width > 32:
            raise SignalError(line, f"bits::{sv.value.width} is too wide for hex (32 bits)")
        return _SV(Hex(int(sv.value)), "hex", sv.source)
    if words == ["range", "float"] and _is_range(sv.value) and not sv.file:
        return _SV({"lo": float(sv.value["lo"]), "hi": float(sv.value["hi"])}, "range::float", sv.source)
    if words == ["hex"] and type(sv.value) is int and not sv.file and 0 <= sv.value <= _HEX_MAX:
        return _SV(Hex(sv.value), "hex", sv.source)
    if words == ["tuple"] and isinstance(sv.value, list) and not sv.file and sv.type.count("::") <= 1:
        return _SV(sv.value, "tuple", sv.source)
    rank = _WORD_RANK.get(words[0]) if words else None
    if rank and not sv.file and not _tessar_parts(sv.value) and (isinstance(sv.value, (list, dict))):
        sv = _SV(_as_tessar(sv, line, "::".join(words), rank), "", sv.source)      # a 2-D to 4-D vector, with indexed axes
    if rank and not sv.file and _tessar_parts(sv.value):
        _tess_cap(math.prod(_tess_cells(sv.value)[0]), line, _d4(sv.value) is not None, words[0])
    t = None if sv.file else _tessar_parts(sv.value)
    if t and words[:len(t[0])] == ["vector"] * len(t[0]) and words[len(t[0]):len(t[0]) + 1] != ["vector"]:
        sv = _SV(_flipn(sv.value["values"], len(t[0])), "", sv.source)          # a named array's cells, as a vector
    if not type_ok(words, sv):
        raise SignalError(line, f"expected {'::'.join(words)}, got {_show_type(sv)}")
    return sv if sv.type else _SV(sv.value, "::".join(words), sv.source, sv.file)


def _to_bits(words, sv: _SV, line: int) -> _SV:
    """bits::8 x: an int, hex or bits as a bit field; a hex is 32 wide unless a width is given."""
    v = sv.value
    if len(words) > 2 or (len(words) == 2 and not words[1].isdigit()):
        raise SignalError(line, f"expected bits::<width>, such as bits::8, got {'::'.join(words)}")
    w = int(words[1]) if len(words) == 2 else None
    if w is not None and not 1 <= w <= _BITS_MAX:
        raise SignalError(line, f"bits are 1 to {_BITS_MAX} wide, got bits::{w}")
    if isinstance(v, Bits):
        if w is None or w >= v.width:             # a wider field fills with zeros
            return _SV(Bits(int(v), w or v.width), _bits_type(w or v.width), sv.source)
        raise SignalError(line, f"bits::{v.width} doesn't fit in bits::{w}")
    width = w or (32 if isinstance(v, Hex) else None)
    if width is None:
        raise SignalError(line, "give bits a width, such as bits::8")
    if not 0 <= int(v) < 1 << width:
        raise SignalError(line, f"{int(v)} doesn't fit in bits::{width}")
    return _SV(Bits(int(v), width), _bits_type(width), sv.source)


def _unhex(sv: _SV) -> _SV:
    """A hex as the plain int it is, for working with anything that isn't a hex."""
    return _SV(int(sv.value), "int", sv.source) if isinstance(sv.value, Hex) else sv


def _hex_arith(op, a: _SV, b: _SV, line: int) -> _SV:
    x, y = int(a.value), int(b.value)
    if op == "/" and y == 0:
        raise SignalError(line, "division by zero")
    r = x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x // y
    if not 0 <= r <= _HEX_MAX:
        raise SignalError(line, f"hex result {r} is out of range (0 to FFFFFFFF)")
    return _SV(Hex(r), "hex")


def _complex_arith(op, a: _SV, b: _SV, line: int) -> _SV:
    def num(x):
        v = x.value
        if x.type == "complex" and isinstance(v, dict):
            return complex(math.nan if v["re"] is None else v["re"], math.nan if v["im"] is None else v["im"])
        if x.file or not _is_num(v) and not isinstance(v, Hex):
            raise SignalError(line, f"{op} needs numbers, got {_show_type(x)}")
        return complex(int(v) if isinstance(v, Hex) else v)
    x, y = num(a), num(b)
    if op == "/" and y == 0:
        raise SignalError(line, "division by zero")
    r = x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x / y
    part = lambda f: None if math.isnan(f) else f
    return _SV({"re": part(r.real), "im": part(r.imag)}, "complex")


def _hyper(sv: _SV, who: str, line: int) -> _Q4:
    """A real, complex or quaternion number as a _Q4."""
    if sv.type == "quaternion" and _quat_depth(sv.value) == 0:
        return _q4(sv.value)
    try:
        return _Q4(_real_or_complex(who, sv, line))
    except SignalError:
        raise SignalError(line, f"{who} needs numbers, got {_show_type(sv)}")


def _quat_arith(op, a: _SV, b: _SV, line: int) -> _SV:
    x, y = _hyper(a, op, line), _hyper(b, op, line)
    try:
        return _qres(x + y if op == "+" else x - y if op == "-" else x * y if op == "*" else x / y)
    except ZeroDivisionError:
        raise SignalError(line, "division by zero")


def _is_vec(sv: _SV) -> bool:
    return isinstance(sv.value, list) or (sv.type in ("vector::complex", "vector::quaternion") and isinstance(sv.value, dict))


def _is_array(sv: _SV) -> bool:
    """A vector or array, real or complex."""
    return _is_vec(sv) or (sv.type.startswith("vector::") and sv.type.endswith("complex") and isinstance(sv.value, dict))


def _items(sv: _SV) -> list:
    v = sv.value
    if isinstance(v, dict) and "w" in v:
        return [dict(zip(_QPARTS, q)) for q in zip(*(v[k] for k in _QPARTS))]
    return [{"re": r, "im": i} for r, i in zip(v["re"], v["im"])] if isinstance(v, dict) else v


def _wrap(x) -> _SV:
    if isinstance(x, dict):
        return _SV(x, "quaternion" if "w" in x else "complex")
    if isinstance(x, list):
        return _SV(x, infer_type(x) or "vector")
    return _SV(x, infer_type(x))


def _broadcast(op, shown, a: _SV, b: _SV, line: int) -> _SV:
    """op (+ - * /) elementwise over vectors, or a scalar against each element. `shown` is what was written."""
    va, vb = _is_vec(a), _is_vec(b)
    if not va and not vb:
        return _arith(op, a, b, line)
    if va and vb:
        la, lb = _items(a), _items(b)
        if len(la) != len(lb):
            raise SignalError(line, f"{shown} needs vectors of the same length, got {len(la)} and {len(lb)} values")
        out = [_broadcast(op, shown, _wrap(x), _wrap(y), line) for x, y in zip(la, lb)]
    elif va:
        out = [_broadcast(op, shown, _wrap(x), b, line) for x in _items(a)]
    else:
        out = [_broadcast(op, shown, a, _wrap(y), line) for y in _items(b)]
    return _gather(out, shown, line)


def _gather(out: list, shown: str, line: int) -> _SV:
    """A vector from a list of scalar results."""
    vals = [o.value for o in out]
    if vals and all(o.type == "complex" for o in out):
        return _SV({"re": [v["re"] for v in vals], "im": [v["im"] for v in vals]}, "vector::complex")
    if vals and all(o.type == "quaternion" for o in out):
        return _SV({k: [v[k] for v in vals] for k in _QPARTS}, "vector::quaternion")
    if any(o.type in ("complex", "quaternion") for o in out):
        raise SignalError(line, f"{shown} gives a mix of {'quaternion' if any(o.type == 'quaternion' for o in out) else 'complex'} and other values")
    t = infer_type(vals) or "vector"
    if t == "vector::float":
        vals = [float(v) if type(v) is int else v for v in vals]
    return _SV(vals, t)


def _re_im(which: str, a: _SV, line: int) -> _SV:
    """Re(z) or Im(z): the real or imaginary part of a complex number, vector or array. A real value has Im 0."""
    v = a.value
    a = _unhex(a)
    v = a.value
    if a.file or a.type == "bool" or isinstance(v, str):
        raise SignalError(line, f"{which} needs a complex or real number, got {_show_type(a)}")
    if a.type in ("quaternion", "vector::quaternion") and _quat_depth(v) in (0, 1):     # Re: w; Im: [x, y, z]
        if which == "Re":
            return _SV(v["w"], "vector::float" if isinstance(v["w"], list) else "float")
        if isinstance(v["w"], list):
            return _SV([list(t) for t in zip(v["x"], v["y"], v["z"])], "vector::vector::float")
        return _SV([v["x"], v["y"], v["z"]], "vector::float")
    if isinstance(v, dict) and a.type.endswith("complex"):
        part = v["re" if which == "Re" else "im"]
        return _SV(part, "vector::" * _complex_depth(v) + "float")
    def conv(x):
        if isinstance(x, list):
            return [conv(e) for e in x]
        if x is not None and not _is_num(x):
            raise SignalError(line, f"{which} needs a complex or real number, got {_show_type(a)}")
        return None if x is None else float(x) if which == "Re" else 0.0
    out = conv(v)
    return _SV(out, a.type.replace("int", "float") if a.type.startswith("vector") else "float")


def _real_or_complex(name, sv, line):
    """A Python int, float or complex (NaN for a missing value) from a scalar, or an error."""
    sv = _unhex(sv)
    v = sv.value
    if sv.type == "complex" and isinstance(v, dict) and not isinstance(v["re"], list):
        return complex(math.nan if v["re"] is None else v["re"], math.nan if v["im"] is None else v["im"])
    if sv.file or sv.type == "bool" or not (v is None or _is_num(v)):
        raise SignalError(line, f"{name} needs a real or complex number, got {_show_type(sv)}")
    return math.nan if v is None else v


def _cres(z) -> _SV:
    part = lambda f: None if math.isnan(f) else f
    return _SV({"re": part(z.real), "im": part(z.imag)}, "complex")


def _fres(x) -> _SV:
    return _SV(None if isinstance(x, float) and math.isnan(x) else x, "int" if type(x) is int else "float")


def _isnan(x) -> bool:
    return cmath.isnan(x) if isinstance(x, complex) else isinstance(x, float) and math.isnan(x)


def _qpow(q: _Q4, p: float) -> _Q4:
    """q to a real power: by products for a whole power up to 64, else in polar form (principal value)."""
    if p == int(p) and abs(p) <= 64:
        out, b = _Q4(1), (q if p >= 0 else q.inv())
        for _ in range(abs(int(p))):
            out = out * b
        return out
    n = abs(q)
    if n == 0:
        if p > 0:
            return _Q4(0)
        raise ZeroDivisionError
    v = math.hypot(*q[1:])
    axis = [c / v for c in q[1:]] if v else [1.0, 0.0, 0.0]     # a negative real takes i, as complex does
    t = math.atan2(v, q[0]) * p
    return _Q4([n ** p * math.cos(t)] + [n ** p * math.sin(t) * c for c in axis])


def _quat_maths(name, args, line) -> _SV:
    if args[0].type != "quaternion":
        raise SignalError(line, f"{name} takes a real number for the {'exponent' if name == 'power' else 'root'}, not a quaternion")
    q = _hyper(args[0], name, line)
    if name not in ("abs", "arg", "conj", "power", "root"):
        raise SignalError(line, f"{name} needs a real or complex number, got quaternion")
    if name == "abs":
        return _fres(abs(q))
    if name == "arg":                  # the angle from the real axis, 0 to pi
        return _fres(math.atan2(math.hypot(*q[1:]), q[0]))
    if name == "conj":
        return _qres(q.conj())
    p = _real_or_complex(name, args[1], line)
    if isinstance(p, complex):
        raise SignalError(line, f"{name} of a quaternion takes a real {'exponent' if name == 'power' else 'root'}")
    if name == "root" and p == 0:
        raise SignalError(line, "root 0 isn't defined")
    try:
        return _qres(_qpow(q, p if name == "power" else 1 / p))
    except ZeroDivisionError:
        raise SignalError(line, "division by zero")
    except OverflowError:
        raise SignalError(line, f"{name} gives a result too large to hold")


def _maths_scalar(name, args, line) -> _SV:
    if any(a.type == "quaternion" for a in args):
        return _quat_maths(name, args, line)
    x = _real_or_complex(name, args[0], line)
    if name in _TRIG:                 # radians; a complex result where a real one doesn't exist, as for root
        if _isnan(x):
            return _SV(None, "float")
        try:
            if isinstance(x, complex) or (name in ("asin", "acos") and abs(x) > 1):
                return _cres(getattr(cmath, name)(x))
            return _fres(getattr(math, name)(x))
        except (OverflowError, ValueError):
            raise SignalError(line, f"{name} gives a result too large to hold")
    if name in _MATH1 or name in _MATH2:
        return _maths_more(name, x, args, line)
    if name in ("abs", "arg", "conj"):
        if name == "abs":
            return _fres(abs(x))
        if name == "arg":
            return _fres(math.atan2(x.imag, x.real) if isinstance(x, complex) else math.atan2(0.0, x))
        return _cres(x.conjugate()) if isinstance(x, complex) else args[0]
    p = _real_or_complex(name, args[1], line)
    if _isnan(x) or _isnan(p):
        return _SV(None, "float")
    try:
        return _power(x, p) if name == "power" else _root(x, p, line)
    except OverflowError:
        raise SignalError(line, f"{name} gives a result too large to hold")
    except ZeroDivisionError:
        raise SignalError(line, "division by zero")


_MATH1 = ("exp", "ln", "sinh", "cosh", "tanh", "asinh", "acosh", "atanh", "floor", "ceil", "round")      # 26.b.0.1.9.8
_MATH2 = {"log": "base", "atan2": "x", "mod": "divisor"}       # the second argument, by name


def _maths_more(name, x, args, line) -> _SV:
    """exp, ln, the hyperbolics (complex where a real result doesn't exist, as for asin); floor, ceil and round (half away
    from zero) of a real, as an int; log(x, b), atan2(y, x), mod(a, b) (the sign of b, as in Julia)."""
    y = _real_or_complex(name, args[1], line) if name in _MATH2 else None
    if _isnan(x) or (y is not None and _isnan(y)):
        return _SV(None, "float")
    if name in ("floor", "ceil", "round", "atan2", "mod") and (isinstance(x, complex) or isinstance(y, complex)):
        raise SignalError(line, f"{name} needs real numbers, got complex")
    try:
        if name in ("floor", "ceil", "round"):
            if type(x) is int:
                return _SV(x, "int")
            r = math.floor(x) if name == "floor" else math.ceil(x) if name == "ceil" else math.copysign(math.floor(abs(x)) + (abs(x) - math.floor(abs(x)) >= 0.5), x)
            return _SV(int(r), "int")
        if name == "atan2":
            return _fres(math.atan2(x, y))
        if name == "mod":
            if y == 0:
                raise ZeroDivisionError
            r = x % y
            return _SV(r, "int") if type(r) is int else _fres(float(r))
        if name in ("ln", "log") and x == 0:
            raise SignalError(line, f"{name} of 0 isn't defined")
        if name == "log":
            if isinstance(y, complex) or y <= 0 or y == 1:
                raise SignalError(line, f"log needs a positive base other than 1, got {_show_value(args[1])}")
            r = (cmath.log(x) if isinstance(x, complex) or x < 0 else math.log(x)) / math.log(y)
            return _cres(r) if isinstance(r, complex) else _fres(r)
        if name == "atanh" and not isinstance(x, complex) and abs(x) == 1:
            raise SignalError(line, "atanh of 1 or -1 isn't defined")
        real = not isinstance(x, complex) and not (name == "ln" and x < 0) and not (name == "acosh" and x < 1) \
            and not (name == "atanh" and abs(x) > 1)
        f = {"ln": "log"}.get(name, name)
        return _fres(getattr(math, f)(x)) if real else _cres(getattr(cmath, f)(complex(x)))
    except OverflowError:
        raise SignalError(line, f"{name} gives a result too large to hold")
    except ZeroDivisionError:
        raise SignalError(line, "division by zero")
    except ValueError:
        raise SignalError(line, f"{name} of {_show_value(args[0])} isn't defined")


def _power(x, p) -> _SV:
    if type(x) is int and type(p) is int and p >= 0:
        r = x ** p if p < 4096 else float(x) ** p
        return _SV(r, "int") if type(r) is int and abs(r) <= 2 ** 63 - 1 else _fres(float(r))
    if isinstance(x, complex) or isinstance(p, complex) or (x < 0 and p != int(p)):
        if x == 0:
            if complex(p).real > 0:
                return _cres(0j)
            raise ZeroDivisionError
        return _cres(complex(x) ** p)
    return _fres(float(x) ** p)


def _root(x, n, line) -> _SV:
    if isinstance(n, complex):
        raise SignalError(line, "root needs a real root, such as 2 or 3")
    if n == 0:
        raise SignalError(line, "root 0 isn't defined")
    if n == 2 and (isinstance(x, complex) or x < 0):
        return _cres(cmath.sqrt(x))
    if isinstance(x, complex):
        return _cres(x ** (1 / n))
    if x < 0:
        if n == int(n) and int(n) % 2:
            return _fres(-((-x) ** (1 / n)))
        return _cres(complex(x) ** (1 / n))
    r = float(x) ** (1 / n)
    if n == int(n) and n > 0 and round(r) ** int(n) == x:     # 64 \\ 3 is 4.0, not 3.9999999999999996
        r = float(round(r))
    return _fres(r)


def _maths(name, args, line) -> _SV:
    """Re, Im, abs, arg, conj, power, root, the trig, exponential and hyperbolic functions, log, atan2, floor, ceil, round
    and mod, on a real or complex number; on every value of a vector."""
    if name in _ELEMENTWISE and isinstance(args[0].value, dict) and _series_parts(args[0].value):
        raise SignalError(line, f"{name} works on numbers and vectors; for a series use warp(unity, {name}, series)")
    if name in ("Re", "Im"):
        return _re_im(name, args[0], line)
    if len(args) > 1 and _is_vec(args[1]):
        what = _MATH2.get(name) or ('exponent' if name == 'power' else 'root')
        raise SignalError(line, f"{name} takes one number for the {what}, not a vector")
    if not _is_vec(args[0]):
        return _maths_scalar(name, args, line)
    if isinstance(args[0].value, dict) and any(isinstance(r, list) for r in args[0].value.get("re", args[0].value.get("w"))):
        raise SignalError(line, f"{name} takes a vector, not a complex array")
    out = [_maths(name, [_wrap(item)] + args[1:], line) for item in _items(args[0])]
    if out and all(o.type == "complex" for o in out):
        return _SV({"re": [o.value["re"] for o in out], "im": [o.value["im"] for o in out]}, "vector::complex", "vector")
    if out and all(o.type == "quaternion" for o in out):
        return _SV({k: [o.value[k] for o in out] for k in _QPARTS}, "vector::quaternion", "vector")
    if any(o.type == "complex" for o in out):
        raise SignalError(line, f"{name} gives complex and real values for one vector; make them all complex first")
    vals = [o.value for o in out]
    return _SV(vals, infer_type(vals) or "vector::float")


# Ranges, bits, signal shaping, vector functions and matrices
def _is_range(v) -> bool:
    return isinstance(v, dict) and set(v) == {"lo", "hi"} and all(_is_num(v[k]) for k in ("lo", "hi"))


def _range_type(v) -> str:
    return "range::int" if type(v["lo"]) is int and type(v["hi"]) is int else "range::float"


def _make_range(lo: _SV, hi: _SV, line: int) -> _SV:
    ends = []
    for x in (_unhex(lo), _unhex(hi)):
        if x.file or not _is_num(x.value):
            raise SignalError(line, f"a range's ends must be numbers, got {_show_type(x)}")
        ends.append(x.value)
    if ends[0] > ends[1]:
        raise SignalError(line, f"a range's low end is above its high end: {{{ends[0]}, {ends[1]}}}")
    v = {"lo": ends[0], "hi": ends[1]}
    return _SV(v, _range_type(v))


def _range_arg(name: str, sv: _SV, line: int):
    if sv.file or not _is_range(sv.value):
        raise SignalError(line, f"{name} needs a range such as {{0, 5}}, got {_show_type(sv)}")
    return sv.value["lo"], sv.value["hi"]


_RANK = {"hex": 0, "int": 1, "float": 2, "real": 2, "complex": 3, "num": 4, "quaternion": 5, "hypercomplex": 6}


def _type_of(sv: _SV) -> str:
    return (_bits_type(sv.value.width) if isinstance(sv.value, Bits) else sv.type) or infer_type(sv.value) or ""


def _fits_in(a: str, b: str) -> bool:
    """Type a is type b or a subtype of it, read as sets: Z within R within C."""
    if a == b:
        return True
    pa, pb = a.split("::"), b.split("::")
    if len(pa) == len(pb) == 1 and pa[0] in _RANK and pb[0] in _RANK:
        return _RANK[pa[0]] <= _RANK[pb[0]]
    if pa[0] == pb[0] == "bits" and len(pa) == len(pb) == 2:
        return int(pa[1]) <= int(pb[1])
    if pa[0] == pb[0] and pa[0] in ("vector", "range", "stream", "matrix", "tensor", "tessar"):
        return len(pb) == 1 or len(pa) > 1 and _fits_in("::".join(pa[1:]), "::".join(pb[1:]))
    if pa[0] == pb[0] == "series" and len(pa) >= 3 and len(pb) >= 3:
        return pa[1] == pb[1] and _fits_in("::".join(pa[2:]), "::".join(pb[2:]))
    return False


def _befits(a: _SV, b: _SV) -> bool:
    """a befits b: b's type can express a, as itself or as one of b's elements."""
    ta, tb = _type_of(a), _type_of(b)
    if _fits_in(ta, tb):
        return True
    pb = tb.split("::")
    if pb[0] in ("vector", "range"):
        return len(pb) == 1 or _fits_in(ta, "::".join(pb[1:]))
    if pb[0] == "series" and len(pb) >= 3:
        return _fits_in(ta, "::".join(pb[2:]))
    return False


def _in_range(a: _SV, r: _SV, line: int) -> _SV:
    """x belongs {lo, hi}: true when x is within the range, ends included; a vector or series only if every value is."""
    lo, hi = _range_arg("belongs", r, line)
    v = _unhex(a).value
    if isinstance(v, dict) and _series_parts(v):
        if _series_parts(v)[1] != "float":
            raise SignalError(line, "belongs needs real values, not complex ones")
        v = v["values"]
    def ok(x):
        if isinstance(x, list):
            return all(ok(e) for e in x)
        if isinstance(x, Hex):
            x = int(x)
        if x is not None and not _is_num(x):
            raise SignalError(line, f"belongs needs numbers, got {_show_type(a)}")
        return x is not None and lo <= x <= hi
    if a.file or type(v) is bool or isinstance(v, dict):
        raise SignalError(line, f"belongs needs numbers, got {_show_type(a)}")
    return _SV(ok(v), "bool")


def _each_real(name: str, sv: _SV, line: int, f) -> _SV:
    """f on a real number, on every value of a vector or array, or on the values of a real series."""
    sv = _unhex(sv)
    v = sv.value
    if isinstance(v, dict) and _series_parts(v):
        dom, kind = _series_parts(v)
        if kind != "float":
            raise SignalError(line, f"{name} works on real values, not complex ones")
        new = dict(v)
        new["values"] = [None if y is None else float(f(y)) for y in v["values"]]
        return _SV(new, f"series::{dom}::float", sv.source)
    def go(x):
        if isinstance(x, list):
            return [go(e) for e in x]
        if x is None:
            return None
        if not _is_num(x):
            raise SignalError(line, f"{name} needs real numbers, got {_show_type(sv)}")
        return f(x)
    if sv.file or type(v) is bool or isinstance(v, dict) or isinstance(v, str):
        raise SignalError(line, f"{name} needs real numbers, got {_show_type(sv)}")
    out = go(v)
    if not isinstance(out, list):
        return _fres(out)
    t = infer_type(out)
    if t.endswith("float"):
        out = _floats(out)
    return _SV(out, t or "vector::float")


def _floats(x):
    return [_floats(e) for e in x] if isinstance(x, list) else float(x) if type(x) is int else x


def _saturate(name, args, line, ctx=None) -> _SV:
    lo, hi = _range_arg(name, args[1], line)
    ints = type(lo) is int and type(hi) is int
    def f(x):
        r = lo if x < lo else hi if x > hi else x
        return r if ints and type(x) is int else float(r)
    return _each_real(name, args[0], line, f)


def _excess(name, args, line, ctx=None) -> _SV:
    lo, hi = _range_arg(name, args[1], line)
    ints = type(lo) is int and type(hi) is int
    def f(x):
        r = x - lo if x < lo else x - hi if x > hi else 0
        return r if ints and type(x) is int else float(r)
    return _each_real(name, args[0], line, f)


def _quantize(name, args, line, ctx=None) -> _SV:
    q = _unhex(args[1])
    if q.file or not _is_num(q.value) or q.value <= 0:
        raise SignalError(line, f"quantize needs a step above 0, got {_show_value(q) if _is_num(q.value) else _show_type(q)}")
    q = q.value
    step = decimal.Decimal(repr(q))
    def f(x):
        k = math.floor(abs(x) / q + 0.5) * (1 if x >= 0 else -1)      # halfway goes away from zero
        if type(x) is int and type(q) is int:
            return k * q
        return float(step * k)
    return _each_real(name, args[0], line, f)


def _hamming(name, args, line, ctx=None) -> _SV:
    """The Hamming weight: how many bits are 1."""
    v = args[0].value
    if not isinstance(v, Bits):
        raise SignalError(line, f"hamming needs bits, got {_show_type(args[0])}")
    return _SV(bin(v).count("1"), "int")


def _vec_values(name: str, sv: _SV, line: int, complex_ok=True):
    """(values, complex?) of a vector or a series' values; NaN is None."""
    v = sv.value
    if isinstance(v, dict) and _series_parts(v):
        if _series_parts(v)[1] not in _SCALAR_KINDS:
            raise SignalError(line, f"{name} needs a series of numbers, got {_show_type(sv)}: take one sample, s[i]")
        vals = v["values"]
    elif isinstance(v, list) or (isinstance(v, dict) and sv.type.endswith(("complex", "quaternion")) and isinstance(v.get("re", v.get("w")), list)):
        vals = v
    else:
        raise SignalError(line, f"{name} needs a vector or series, got {_show_type(sv)}")
    if isinstance(vals, dict) and "w" in vals:
        if any(isinstance(r, list) for r in vals["w"]):
            raise SignalError(line, f"{name} takes a vector, not an array")
        if not complex_ok:
            raise SignalError(line, f"{name} can't order quaternions; use abs first")
        return [None if None in q else _Q4(q) for q in zip(*(vals[k] for k in _QPARTS))], True
    if isinstance(vals, dict):
        if any(isinstance(r, list) for r in vals["re"]):
            raise SignalError(line, f"{name} takes a vector, not an array")
        if not complex_ok:
            raise SignalError(line, f"{name} can't order complex numbers; use abs, Re or Im first")
        return [None if r is None or i is None else complex(r, i) for r, i in zip(vals["re"], vals["im"])], True
    out = []
    for x in vals:
        if isinstance(x, list):
            raise SignalError(line, f"{name} takes a vector, not an array")
        if isinstance(x, Hex):
            x = int(x)
        if x is not None and not _is_num(x):
            raise SignalError(line, f"{name} needs numbers, got {_show_type(sv)}")
        out.append(x)
    return out, False


def _num_sv(x) -> _SV:
    if isinstance(x, _Q4):
        return _qres(x)
    if isinstance(x, complex):
        return _cres(x)
    return _fres(x)


def _reduce(name, args, line, ctx=None) -> _SV:
    vals, _ = _vec_values(name, args[0], line)
    if name == "sum":
        return _SV(None, "float") if None in vals else _num_sv(sum(vals, 0))
    if name == "product":
        if None in vals:
            return _SV(None, "float")
        r = 1
        for x in vals:
            r *= x
        return _num_sv(r)
    if not vals:
        raise SignalError(line, f"{name} needs at least one value")
    if None in vals:
        return _SV(None, "float")
    n = len(vals)
    if name == "mean":
        m = sum(vals, 0) / n
        return _num_sv(m if isinstance(m, (complex, _Q4)) else float(m))
    if name == "rms":
        return _fres(math.sqrt(sum(abs(x) ** 2 for x in vals) / n))
    if name == "norm":
        return _fres(math.sqrt(sum(abs(x) ** 2 for x in vals)))
    if n < 2:
        raise SignalError(line, "std needs at least two values")
    m = sum(vals, 0) / n
    return _fres(math.sqrt(sum(abs(x - m) ** 2 for x in vals) / (n - 1)))      # n - 1, as MATLAB and Julia


def _extreme(name, args, line, ctx=None) -> _SV:
    vals, _ = _vec_values(name, args[0], line, complex_ok=False)
    if not vals:
        raise SignalError(line, f"{name} needs at least one value")
    known = [(x, i) for i, x in enumerate(vals) if x is not None]       # NaN is skipped, as in MATLAB
    if not known:
        return _SV(None, "float")
    x, i = (min if name in ("min", "argmin") else max)(known, key=lambda p: p[0])
    if name.startswith("arg"):
        return _SV(i + (ctx or {}).get("first", 0), "int")
    return _fres(x)


def _sort(name, args, line, ctx=None) -> _SV:
    vals, _ = _vec_values(name, args[0], line, complex_ok=False)
    out = sorted(x for x in vals if x is not None) + [x for x in vals if x is None]      # NaN last
    return _SV(out, infer_type(out) or "vector::float")


def _length(name, args, line, ctx=None) -> _SV:
    sv = args[0]
    v = sv.value
    if isinstance(v, Bits):
        return _SV(v.width, "int")
    if isinstance(v, dict) and _series_parts(v):
        vals = v["values"]
        return _SV(len(vals.get("re", vals.get("w"))) if isinstance(vals, dict) else len(vals), "int")
    if not sv.file and _tessar_parts(v):              # a matrix, tensor or tessar: its axis lengths, or its cells
        dims = [len(a["coords"]) for a in v["axes"]]
        return _SV(dims, "vector::int") if name == "size" else _SV(math.prod(dims), "int")
    if isinstance(v, dict) and sv.type == "vector::quaternion" and _quat_depth(v) == 1 and not sv.file:
        return _SV([len(v["w"])] if name == "size" else len(v["w"]), "vector::int" if name == "size" else "int")
    if (isinstance(v, list) or (isinstance(v, dict) and sv.type.endswith("complex") and isinstance(v.get("re"), list))) \
            and not sv.file:
        dims = _dims(_nest(sv)[0])
        if name == "size":
            return _SV(dims, "vector::int")
        return _SV(math.prod(dims), "int")              # every value, as Julia's length
    raise SignalError(line, f"{name} needs a vector, array, series or bits, got {_show_type(sv)}")


def _nest(sv: _SV):
    """(nested list, complex?) of a vector or array: a complex one with {"re", "im"} leaves."""
    v = sv.value
    if isinstance(v, dict) and isinstance(v.get("re"), list):
        def z(r, i):
            return [z(a, b) for a, b in zip(r, i)] if isinstance(r, list) else {"re": r, "im": i}
        return z(v["re"], v["im"]), True
    return v, False


def _dims(n) -> list:
    """An array's size in mathematical order, rows first. It is stored column by column, so the outer list is
    the last dimension."""
    out = []
    while isinstance(n, list):
        out.append(len(n))
        n = n[0] if n else None
    return out[::-1]


def _ragged(n):
    """For an array whose columns (at any depth) differ in length: the two lengths that differ, else None."""
    if not isinstance(n, list) or not n or not isinstance(n[0], list):
        return None
    lens = [len(e) if isinstance(e, list) else None for e in n]
    if len(set(lens)) > 1:
        a = lens[0]
        return a, next(x for x in lens if x != a)
    for e in n:
        r = _ragged(e)
        if r:
            return r
    return None


def _flat(n) -> list:
    return [x for e in n for x in _flat(e)] if isinstance(n, list) else [n]


def _unnest(n, cplx: bool, leaf_type: str, src: str) -> _SV:
    if not isinstance(n, list):
        return _SV(n, "complex" if cplx else (leaf_type or infer_type(n)), src)
    if cplx:
        def side(x, k):
            return [side(e, k) for e in x] if isinstance(x, list) else x[k]
        v = {"re": side(n, "re"), "im": side(n, "im")}
        return _SV(v, "vector::" * len(_dims(n)) + "complex", src)
    return _SV(n, infer_type(n) or "vector", src)


def _dot(name, args, line, ctx=None) -> _SV:
    a, ca = _vec_values(name, args[0], line)
    b, cb = _vec_values(name, args[1], line)
    if len(a) != len(b):
        raise SignalError(line, f"{name} needs vectors of the same length, got {len(a)} and {len(b)} values")
    if name == "cross":
        if len(a) != 3 or ca or cb:
            raise SignalError(line, "cross needs two real vectors of 3 values")
        if None in a or None in b:
            return _SV([None] * 3, "vector::float")
        out = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
        return _SV(out, infer_type(out))
    if None in a or None in b:
        return _SV(None, "float")
    return _num_sv(sum(((x.conjugate() if isinstance(x, complex) else x) * y for x, y in zip(a, b)), 0))   # conj(a), as Julia


def _matrix(sv: _SV, line: int, what: str):
    """(rows, 2-D?) of a real or complex vector or 2-D array, as Python numbers (NaN as nan)."""
    v = sv.value
    def num(x):
        if isinstance(x, Hex):
            x = int(x)
        if x is None:
            return math.nan
        if not _is_num(x):
            raise SignalError(line, f"{what} needs numbers, got {_show_type(sv)}")
        return x
    if isinstance(v, dict) and sv.type.endswith("complex") and isinstance(v.get("re"), list):
        re_, im_ = v["re"], v["im"]
        if re_ and isinstance(re_[0], list):
            if any(isinstance(e, list) for r in re_ for e in r):
                raise SignalError(line, f"{what} works on vectors and 2-D arrays")
            cols = [[complex(num(a), num(b)) for a, b in zip(r, i)] for r, i in zip(re_, im_)]
            return [list(r) for r in zip(*cols)], True
        return [complex(num(a), num(b)) for a, b in zip(re_, im_)], False
    if not isinstance(v, list) or sv.file:
        raise SignalError(line, f"{what} needs a vector or 2-D array, got {_show_type(sv)}")
    if v and isinstance(v[0], list):
        if any(isinstance(e, list) for r in v for e in r):
            raise SignalError(line, f"{what} works on vectors and 2-D arrays")
        return [list(r) for r in zip(*[[num(e) for e in c] for c in v])], True     # stored by column
    return [num(e) for e in v], False


def _from_matrix(rows) -> _SV:
    """A vector, or a 2-D array given as rows and stored by column."""
    flat = [x for r in rows for x in (r if isinstance(r, list) else [r])]
    if rows and isinstance(rows[0], list):
        rows = [list(c) for c in zip(*rows)]
    if any(isinstance(x, complex) for x in flat):
        part = lambda f: None if math.isnan(f) else f
        def side(x, which):
            if isinstance(x, list):
                return [side(e, which) for e in x]
            z = complex(x)
            return part(z.real if which else z.imag)
        v = {"re": side(rows, True), "im": side(rows, False)}
        return _SV(v, "vector::" * _complex_depth(v) + "complex")
    def clean(x):
        if isinstance(x, list):
            return [clean(e) for e in x]
        return None if isinstance(x, float) and math.isnan(x) else x
    out = clean(rows)
    t = infer_type(out)
    if t.endswith("float"):
        out = _floats(out)
    return _SV(out, t or "vector::float")


def _matmul(a: _SV, b: _SV, line: int) -> _SV:
    """A * B: the matrix product of 2-D arrays, or of an array and a vector."""
    A, a2 = _matrix(a, line, "*")
    B, b2 = _matrix(b, line, "*")
    if not a2 and not b2:
        raise SignalError(line, "* of two vectors isn't defined; use dot(a, b), or .* for each pair of values")
    Am = A if a2 else [[x] for x in A]          # a vector is a column, as in Julia
    Bm = B if b2 else [[x] for x in B]
    n = len(Am[0]) if Am else 0
    if n != len(Bm):
        shape = lambda m: f"{len(m)}x{len(m[0]) if m else 0}"
        hint = "; a vector is a column: transpose(v) * A multiplies by a row" if not a2 else ""
        raise SignalError(line, f"* needs the columns of the first to match the rows of the second, got "
                                f"{shape(Am)} and {shape(Bm)}{hint}")
    out = [[sum((Am[i][k] * Bm[k][j] for k in range(n)), 0) for j in range(len(Bm[0]))] for i in range(len(Am))]
    if not b2:
        out = [r[0] for r in out]
    return _from_matrix(out)


def _named2(sv: _SV):
    """A named matrix's (axes, its cells as a Signet 2-D array), or None."""
    t = None if sv.file else _tessar_parts(sv.value)
    if not t or len(t[0]) != 2:
        return None
    return sv.value["axes"], _SV(_flipn(sv.value["values"], 2), "vector::vector::" + t[1], sv.source)


def _named_matmul(a: _SV, b: _SV, line: int) -> _SV:
    """A * B with a named matrix: two named ones give one named by A's first axis and B's second."""
    na, nb = _named2(a), _named2(b)
    out = _matmul(na[1] if na else a, nb[1] if nb else b, line)
    if not (na and nb):
        return out
    v = {"axes": [na[0][0], nb[0][1]], "values": _flipn(out.value, 2)}
    return _SV(v, infer_type(v))


def _transpose(name, args, line, ctx=None) -> _SV:
    sv = args[0]
    v = sv.value
    n2 = _named2(sv)
    if n2:                             # a named matrix: its axes swap, names and all
        flip = lambda m: [list(r) for r in zip(*m)]
        vals = v["values"]
        out = {"axes": [n2[0][1], n2[0][0]], "values": {"re": flip(vals["re"]), "im": flip(vals["im"])} if isinstance(vals, dict) else flip(vals)}
        return _SV(out, infer_type(out))
    if isinstance(v, dict) and sv.type.endswith("complex") and isinstance(v.get("re"), list):
        t = lambda m: [list(r) for r in zip(*m)] if m and isinstance(m[0], list) else [[e] for e in m]
        if any(isinstance(e, list) for r in v["re"] if isinstance(r, list) for e in r):
            raise SignalError(line, "transpose works on vectors and 2-D arrays")
        out = {"re": t(v["re"]), "im": t(v["im"])}
        return _SV(out, "vector::vector::complex")
    if not isinstance(v, list) or sv.file:
        raise SignalError(line, f"transpose needs a vector or 2-D array, got {_show_type(sv)}")
    if v and isinstance(v[0], list):
        if any(isinstance(e, list) for r in v for e in r):
            raise SignalError(line, "transpose works on vectors and 2-D arrays")
        out = [list(r) for r in zip(*v)]
    else:
        out = [[e] for e in v]
    return _SV(out, infer_type(out) or "vector")


def _bits_not(a: _SV, line: int) -> _SV:
    v = a.value
    if not isinstance(v, Bits):
        raise SignalError(line, f"~ needs bits, got {_show_type(a)}")
    return _SV(Bits(~int(v) & ((1 << v.width) - 1), v.width), _bits_type(v.width))


def _bits_op(op: str, a: _SV, b: _SV, line: int) -> _SV:
    x, y = a.value, b.value
    if not isinstance(x, Bits):
        raise SignalError(line, f"{op} needs bits, got {_show_type(a)}")
    w = x.width
    if op in ("<<", ">>"):
        if type(y) is not int or y < 0:
            raise SignalError(line, f"{op} shifts by a whole number from 0 up, got {_show_value(b) if type(y) is int else _show_type(b)}")
        r = (int(x) << y) & ((1 << w) - 1) if op == "<<" else int(x) >> y
        return _SV(Bits(r, w), _bits_type(w))
    if not isinstance(y, Bits):
        raise SignalError(line, f"{op} needs bits, got {_show_type(b)}")
    if y.width != w:
        raise SignalError(line, f"{op} needs bits of the same width, got bits::{w} and bits::{y.width}")
    r = int(x) & int(y) if op == "&" else int(x) | int(y) if op == "|" else int(x) ^ int(y)
    return _SV(Bits(r, w), _bits_type(w))


_UNUM_RE = r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
_NUM_RE = r"[+-]?" + _UNUM_RE


def _read_number(text: str):
    """Text read as a number, the way it is written in code: 2, 3.5, 1e3, 1 + 2i, 3i, hex::FF. None if it isn't one."""
    t = str(text).strip()
    if re.fullmatch(_NUM_RE, t):
        return _SV(float(t) if re.search(r"[.eE]", t) else int(t), "float" if re.search(r"[.eE]", t) else "int")
    m = re.fullmatch(rf"({_NUM_RE})\s*([+-])\s*({_UNUM_RE})(?:i|im)", t) or re.fullmatch(rf"()()({_NUM_RE})(?:i|im)", t)
    if m:
        re_, im = float(m.group(1) or 0), float(m.group(3)) * (-1 if m.group(2) == "-" else 1)
        return _SV({"re": re_, "im": im}, "complex")
    m = re.fullmatch(r"hex::(?:0[xX])?([0-9A-Fa-f]{1,8})", t)
    if m:
        return _SV(Hex(int(m.group(1), 16)), "hex")
    return None


def _text2num(name, args, line, ctx=None) -> _SV:
    """text2num('2.5') is 2.5: text read as an int, float, complex or hex, as it would be written in code."""
    t = args[0]
    if t.file or t.type != "text" or not isinstance(t.value, str):
        raise SignalError(line, f"text2num takes text, got {_show_type(t)}")
    n = _read_number(t.value)
    if n is None:
        raise SignalError(line, f"text2num can't read {t.value!r} as a number")
    return n


def _num2text(name, args, line, ctx=None) -> _SV:
    """num2text(2.5) is '2.5': a number as text, written as echo shows it, so text2num reads it back."""
    x = args[0]
    if x.file or not (_is_num(x.value) or isinstance(x.value, Hex) or x.type == "complex" and _complex_depth(x.value) == 0):
        raise SignalError(line, f"num2text takes a number, got {_show_type(x)}")
    return _SV(_show_value(x), "text")


def _quat_fn(name, args, line, ctx=None) -> _SV:
    """ang2quat(Z, Y, X): the unit quaternion of a rotation by Z, Y and X in turn (yaw, pitch, roll; radians);
    quat2ang(q): [Z, Y, X] back (at pitch +-pi/2, X is 0 and Z takes the rest); versor(q): q over its norm."""
    if name == "ang2quat":
        a = []
        for sv in args:
            x = _real_or_complex(name, sv, line)
            if isinstance(x, complex):
                raise SignalError(line, "ang2quat takes real angles, in radians")
            a.append(x / 2)
        (cz, sz), (cy, sy), (cx, sx) = ((math.cos(t), math.sin(t)) for t in a)
        return _qres((cx * cy * cz + sx * sy * sz, sx * cy * cz - cx * sy * sz,
                      cx * sy * cz + sx * cy * sz, cx * cy * sz - sx * sy * cz))
    if args[0].file or args[0].type != "quaternion" or _quat_depth(args[0].value) != 0:
        raise SignalError(line, f"{name} needs a quaternion, got {_show_type(args[0])}")
    q = _q4(args[0].value)
    n = abs(q)
    if n == 0:
        raise SignalError(line, f"{name} needs a quaternion that isn't zero")
    w, x, y, z = (c / n for c in q)
    if name == "versor":
        return _qres((w, x, y, z))
    if math.isnan(n):
        return _SV([None, None, None], "vector::float")
    s = 2 * (w * y - z * x)
    if abs(s) >= 1 - 1e-12:            # gimbal lock
        Z, Y, X = -2 * math.copysign(1, s) * math.atan2(x, w), math.copysign(math.pi / 2, s), 0.0
        Z = math.atan2(math.sin(Z), math.cos(Z))
    else:
        Z, Y, X = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)), math.asin(s), \
            math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    return _SV([Z, Y, X], "vector::float")


_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _base(name, args, line, ctx=None) -> _SV:
    """base(255, 10, 16) is 'FF': an integer's digits read in one base and written in another (2 to 36),
    as an int in base 10 and text otherwise. A hex or bits value gives its own digits."""
    x, frm, to = args
    for b in (frm, to):
        if b.file or type(b.value) is not int or not 2 <= b.value <= 36:
            raise SignalError(line, f"base takes bases from 2 to 36, got {_show_type(b) if b.file else _show_value(b)}")
    v = x.value
    if x.file or not (isinstance(v, str) and x.type == "text" or type(v) is int or isinstance(v, (Hex, Bits))):
        raise SignalError(line, f"base takes an integer, or its digits as text, got {_show_type(x)}")
    digits = format(v, "b").zfill(v.width) if isinstance(v, Bits) else format(v, "X") if isinstance(v, Hex) else str(v).strip()
    try:
        n = int(digits, frm.value)
    except ValueError:
        raise SignalError(line, f"{digits} isn't a number in base {frm.value}")
    if to.value == 10:
        return _SV(n, "int")
    out, m = "", abs(n)
    while True:
        m, d = divmod(m, to.value)
        out = _DIGITS[d] + out
        if not m:
            return _SV("-" * (n < 0) + out, "text")


def _signal_warp(path: str, index: dict, depth: int = 0) -> float:
    """How far a stamped Signal's domain axis has been stretched from the System's: its module's celerity override,
    times what its warped inputs carried (sync's factor, times their own Signal's). Raises ValueError if that isn't one number."""
    if depth > 32:
        raise ValueError("its lineage is too deep to follow")
    obj = read_sig(path)
    w = obj.get("warp") if isinstance(obj.get("warp"), (int, float)) else 1.0
    seen = set()
    for port, e in (obj.get("inputs") or {}).items():
        e = e or {}
        k = e.get("warp", 1.0)
        if k is None:
            raise ValueError(f"its input {port} went through warp() with an axis function of its own")
        each = set()
        for ref, h in (e.get("sources") or {}).items():
            if "$" in ref or not h or str(h).startswith("sha256:"):
                continue                 # a parameter or file has no warp
            where = os.path.join(os.path.dirname(path), index.get(h, ref))
            if os.path.isfile(where):
                each.add(round(_signal_warp(where, index, depth + 1), 12))
        if len(each) > 1:
            raise ValueError(f"its input {port} combines Signals stretched by different amounts (" + ", ".join(f"x{w:g}" for w in sorted(each)) + ")")
        k *= each.pop() if each else 1.0
        if k != 1.0:
            seen.add(round(k, 12))
    if len(seen) > 1:
        raise ValueError("its inputs reached it stretched by different amounts (" + ", ".join(f"x{k:g}" for k in sorted(seen)) + ")")
    return w * (seen.pop() if seen else 1.0)


def _proper(name, args, line, ctx=None) -> _SV:
    """proper(s!): a stamped Signal back on the System's own domain axis, undoing what sync and celerity overrides did:
    proper time on a time series, proper length on a distance series; a named array's first axis."""
    sv = args[0]
    if not sv.path or sv.file or not (_series_parts(sv.value) or _tessar_parts(sv.value)):
        raise SignalError(line, f"proper takes a stamped Signal holding a series, matrix, tensor or tessar, such as logger.trace!, got {_show_type(sv)}")
    try:
        w = _signal_warp(sv.path, _sig_index(os.path.dirname(sv.path) or "."))
    except ValueError as e:
        raise SignalError(line, f"proper can't undo {_bang(os.path.basename(sv.path))}: {e}")
    if w == 1.0:
        return dataclasses.replace(sv, source=f"line {line}: proper({sv.source})", path="", stamp="")
    return _SV(_scale_axis(sv.value, 1 / w), sv.type, f"line {line}: proper({sv.source})", trace=sv.trace)


_DISPATCH = {"text2num": _text2num, "num2text": _num2text, "base": _base, "versor": _quat_fn, "quat2ang": _quat_fn, "ang2quat": _quat_fn, "saturate": _saturate, "excess": _excess, "quantize": _quantize, "hamming": _hamming,
         "min": _extreme, "max": _extreme, "argmin": _extreme, "argmax": _extreme,
         "sum": _reduce, "product": _reduce, "mean": _reduce, "std": _reduce, "rms": _reduce, "norm": _reduce,
         "sort": _sort, "length": _length, "size": _length, "dot": _dot, "cross": _dot, "transpose": _transpose,
         "series2tess": _tessar_fn, "tess2series": _tessar_fn, "peak": _tessar_fn, "support": _tessar_fn,
         "series2mat": _tessar_fn, "mat2series": _tessar_fn, "series2tens": _tessar_fn, "tens2series": _tessar_fn,
         "signature": _tessar_fn, "regions": _tessar_fn, "region": _tessar_fn, "proper": _proper}

_TRIG = ("sin", "cos", "tan", "asin", "acos", "atan")
_ELEMENTWISE = ("Re", "Im", "abs", "arg", "conj") + _TRIG + _MATH1     # one value in, one out: map and warp can use them too
_MATH = {"Re": 1, "Im": 1, "abs": 1, "arg": 1, "conj": 1, "power": 2, "root": 2}     # built-in maths, and their argument counts
_MATH.update({n: 1 for n in _TRIG + _MATH1})
_MATH.update({n: 2 for n in _MATH2})
_MATH.update({n: (2 if n in ("saturate", "excess", "quantize", "dot", "cross", "region") else 3 if n in ("base", "ang2quat")
                  else _GRID_MAKE[n] if n in _GRID_MAKE else (2, 3) if n in _GRID_SPLIT else (1, 2) if n in ("support", "peak") else 1)
              for n in _DISPATCH})
_NO_STREAMS = "a function can't read streams: sample or freeze the stream first and pass in the value"
_FUTURE = ()                    # built-ins reserved for a future version
_LISTEN = {"input": ": listen(...) asks for a value",     # the old name, before a port could be called input
           **{n: ": reserved for a future version" for n in _FUTURE}}
_FNARGS = {"map": 1, "warp": 2}      # built-in calls and how many function arguments they start with
_BUILTINS = ("map", "warp", "unity", "Re", "Im", "im", "listen", "abs", "arg", "conj", "power", "root", "sample", "freeze", "melt") \
    + _TRIG + _MATH1 + tuple(_MATH2) + tuple(_DISPATCH) + _FUTURE


def _fn_name(node) -> str:
    """The function a map/warp argument names; "unity" leaves values as they are."""
    return node[1]


def _apply(name: str, args: list, line: int, ctx) -> _SV:
    if name == "unity":
        return args[0]
    if name in _ELEMENTWISE and name not in ctx.get("funcs", {}):
        return _maths(name, args, line)
    return _call_function(name, args, line, ctx)


def _scalar(r: _SV, who: str, line: int) -> _SV:
    if _is_vec(r) or r.file or r.type.startswith(("series", "vector", "bus")):
        raise SignalError(line, f"{who} must give one value for each, got {_show_type(r)}")
    return r


def _map(name: str, vecs: list, line: int, ctx) -> _SV:
    lists = []
    for v in vecs:
        if isinstance(v.value, dict) and _series_parts(v.value):
            raise SignalError(line, "map works on vectors; for a series use warp(unity, f, series) to change its values")
        if not _is_vec(v):
            raise SignalError(line, f"map needs vectors, got {_show_type(v)}")
        lists.append(_items(v))
    if len({len(x) for x in lists}) > 1:
        raise SignalError(line, "map needs vectors of the same length, got " + " and ".join(str(len(x)) for x in lists) + " values")
    out = [_scalar(_apply(name, [_wrap(x) for x in row], line, ctx), f"the function given to map ({name})", line)
           for row in zip(*lists)]
    return _gather(out, "map", line)


def _warp(fx: str, fy: str, s: _SV, line: int, ctx) -> _SV:
    if isinstance(s.value, dict) and _series_parts(s.value):
        parts = _series_parts(s.value)
    elif _is_vec(s) and fx == "unity":      # a plain vector has no axis: warp is map of the values
        return s if fy == "unity" else _map(fy, [s], line, ctx)
    elif _is_vec(s):
        raise SignalError(line, "a vector has no axis: give unity as the first argument of warp, or use map")
    else:
        raise SignalError(line, f"warp needs a series, got {_show_type(s)}")
    if parts[1] != "float":
        raise SignalError(line, "warp works on real series, not complex ones")
    if fx == fy == "unity":
        return s
    v = s.value
    def number(r, what):
        r = _scalar(r, f"the {what} function given to warp", line)
        if r.type not in ("int", "float") and r.value is not None or isinstance(r.value, bool):
            raise SignalError(line, f"the {what} function given to warp must give numbers, got {_show_type(r)}")
        if r.value is not None and not math.isfinite(r.value):
            raise SignalError(line, f"the {what} function given to warp gave a value that is not finite")
        return r.value
    new = dict(v)
    if fx != "unity":
        xs = [number(_apply(fx, [_SV(float(x), "float")], line, ctx), "axis") for x in _series_x(v)]
        if any(x is None for x in xs):
            raise SignalError(line, "the axis function given to warp must give numbers")
        for i in range(1, len(xs)):
            if xs[i] == xs[i - 1] or (i > 1 and (xs[i] > xs[i - 1]) != (xs[1] > xs[0])):
                raise SignalError(line, f"the axis must keep rising or keep falling after warp, but value {i + 1} "
                                        f"({xs[i]:g}) doesn't follow value {i} ({xs[i - 1]:g})")
        for k in ("start", "step"):
            new.pop(k, None)
        new["x"] = [float(x) for x in xs]
    if fy != "unity":
        ys = [number(_apply(fy, [_SV(None if y is None else float(y), "float")], line, ctx), "value") for y in v["values"]]
        new["values"] = [None if y is None else float(y) for y in ys]
    return _SV(new, f"series::{parts[0]}::float", f"line {line}: warp()", trace=s.trace,
               warp=None if fx != "unity" else s.warp)


def _arith(op, a: _SV, b: _SV, line: int) -> _SV:
    if a.type == "quaternion" or b.type == "quaternion":
        return _quat_arith(op, a, b, line)
    if a.type == "complex" or b.type == "complex":
        return _complex_arith(op, a, b, line)
    if isinstance(a.value, Hex) and isinstance(b.value, Hex):
        return _hex_arith(op, a, b, line)
    a, b = _unhex(a), _unhex(b)
    for x in (a, b):
        if x.file or not (x.value is None or _is_num(x.value)):
            raise SignalError(line, f"{op} needs numbers, got {_show_type(x)}")
    x, y = a.value, b.value
    if op == "/" and y == 0:
        raise SignalError(line, "division by zero")
    if x is None or y is None:
        return _SV(None, "float")
    if op == "+":
        r = x + y
    elif op == "-":
        r = x - y
    elif op == "*":
        r = x * y
    elif type(x) is int and type(y) is int:
        q = abs(x) // abs(y)          # as in Fortran: the fraction is dropped
        r = q if (x >= 0) == (y >= 0) else -q
    else:
        r = x / y
    return _SV(r, "int" if type(r) is int else "float")


class _Return(Exception):
    def __init__(self, value):
        super().__init__("return")
        self.value = value


class _Blocked:
    """A variable a function can't read, such as one bound to a live signal."""


class _Scope(dict):
    """A subprocess's own variables, with the caller's globals behind them to read."""

    def __init__(self, parent):
        super().__init__()
        self.parent = parent

    def __missing__(self, key):
        return self.parent[key]

    def __contains__(self, key):
        return dict.__contains__(self, key) or key in self.parent


class _Live:
    """A let bound to something that changes while a sequence waits: worked out again at every use."""

    def __init__(self, expr, line, words):
        self.expr, self.line, self.words = expr, line, words


def _is_live(e, ctx) -> bool:
    if e[0] in ("ref", "column", "state"):
        return True
    if e[0] == "sample":                     # a sample is taken once, when its line runs
        return False
    if e[0] == "name":
        return isinstance(ctx["vars"].get(e[1], (None,))[0], _Live)
    if e[0] == "mux":
        return any(_is_live(a, ctx) for _, a in e[1])
    return any(_is_live(sub, ctx) for sub in e[1:] if isinstance(sub, tuple))


def _param_value(text, source) -> _SV:
    t = str(text).strip()
    m = re.fullmatch(r"bits::(\d+)::(\d+)", t)
    if m and 1 <= int(m.group(1)) <= _BITS_MAX:
        n, d = int(m.group(1)), m.group(2)
        v = int(d, 2) if re.fullmatch(r"[01]+", d) and len(d) == n else int(d)
        if v < 1 << n:
            return _SV(Bits(v, n), _bits_type(n), source)
    m = re.fullmatch(r"\{\s*([^,{}]+?)\s*,\s*([^,{}]+?)\s*\}", t)
    if m:
        try:
            lo, hi = json.loads(m.group(1)), json.loads(m.group(2))
        except ValueError:
            lo = hi = None
        if _is_num(lo) and _is_num(hi) and lo <= hi:
            v = {"lo": lo, "hi": hi}
            return _SV(v, _range_type(v), source)
    try:
        v = json.loads(text)
    except ValueError:
        n = _read_number(t)             # 1 + 2i, hex::FF
        if n is not None:
            return _SV(n.value, n.type, source)
        v = text
    v = _denan(v)
    return _SV(v, infer_type(v), source)


def _domain_of(header: str) -> str:
    # "time_s" -> time: the name before a trailing _unit, made safe to use as a series domain.
    d = re.sub(r"_[A-Za-z0-9%]+\Z", "", header.strip()) if "_" in header else header.strip()
    d = re.sub(r"[^A-Za-z0-9_]", "_", d)
    if not d or d[0].isdigit():
        d = "x" + d
    return d + "_" if d.lower() in _TYPE_WORDS else d.lower()


def _num_or_none(text):
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _read_column(path: str, name: str, line: int) -> dict:
    """One column of a CSV file as a series against its first column. The file may still be written:
    a half-written last line is ignored, and anything before the header (such as echo lines) is skipped."""
    shown = os.path.basename(path)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            raw = f.read()
    except OSError:
        raise _Pending(line, f"{shown} can't be read yet")
    rows = raw.split("\n")
    if not raw.endswith("\n"):
        rows = rows[:-1]
    header, x, values = None, [], []
    for row in rows:
        s = row.strip()
        if not s or s.startswith("#"):
            continue
        cells = [c.strip() for c in s.split(",")]
        if header is None:
            if name in cells:
                header, col = cells, cells.index(name)
            continue
        if len(cells) < len(header):
            continue
        xv = _num_or_none(cells[0])
        if xv is not None:
            x.append(xv)
            values.append(_num_or_none(cells[col]))
    if header is None:
        raise _Pending(line, f"{shown} has no column {name} yet")
    return {"domain": _domain_of(header[0]), "x": x, "values": values}


# Streams: a stream is a Signal still being written, <module>.<port>.sig with type stream::<domain>::<kind>.
# Its value is {"domain", "x", "values", "window", "count", "ended"}: the last `window` samples (values as in a
# series), how many were ever written, and whether its module has ended. The module rewrites the whole file at
# each sample; Signet marks it ended when the module stops, and stamps it if the run went well. A stream's value
# in Signet code is {"stream": [path, ...]}, read again at each use: more than one path after a merge.
STREAM_WINDOW = 1024


def _stream_paths(v):
    if isinstance(v, dict) and len(v) == 1 and isinstance(v.get("stream"), list) and v["stream"] \
            and all(isinstance(p, str) for p in v["stream"]):
        return v["stream"]
    return None


def stream_sig(path: str):
    """A stream's .sig as a dict, or None if it isn't one: stamped, or unstamped while its module still writes it."""
    try:
        if os.path.getsize(path) > _SIG_MAX:
            return None
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not (isinstance(obj, dict) and str(obj.get("type", "")).split("::")[0] == "stream" and isinstance(obj.get("value"), dict)):
        return None
    if obj.get("hash"):
        return obj if obj["hash"] == _sig_hash(obj) else None
    return None if obj["value"].get("ended") else obj


def _stream_type(paths, line=None) -> str:
    """stream::<domain>::<kind> of one stream or a merge of them; just "stream" before any sample."""
    kinds = {o["type"] for o in map(stream_sig, paths) if o and o["type"] != "stream"}
    if len(kinds) > 1:
        raise SignalError(line, "merged streams differ: " + ", ".join(sorted(kinds)))
    return kinds.pop() if kinds else "stream"


def _stream_rows(obj):
    """[(t, value)] of a stream's window, each value one sample's JSON: a complex one is {"re", "im"}."""
    v = obj["value"]
    x, vals = v.get("x") or [], v.get("values") or []
    return [(t, y) for t, y in zip(x, _split_samples(vals)) if _is_num(t)]


def _stream_arg(fn: str, arg, line: int, ctx):
    s = _eval(arg, line, ctx)
    paths = _stream_paths(s.value)
    if paths is None:
        raise SignalError(line, f"{fn} needs a stream, got {_show_type(s)}")
    kind = _stream_type(paths, line)
    rows = sorted((r for o in map(stream_sig, paths) if o for r in _stream_rows(o)), key=lambda r: r[0])
    return kind, rows


def _sample(mode: str, arg, line: int, ctx) -> _SV:
    """sample(s): the latest [t, value] as a tuple; $sample(s) the value; @sample(s) its t."""
    kind, rows = _stream_arg(f"{mode}sample", arg, line, ctx)
    if not rows:
        raise _Pending(line, f"{arg[1] if arg[0] in ('name', 'ref') else 'the stream'} has no samples yet")
    t, v = rows[-1]
    k = kind.split("::", 2)[2]
    if k == "complex":
        vv = _SV(v if isinstance(v, dict) else {"re": None, "im": None}, "complex")
    elif k == "float":
        vv = _SV(float(v) if _is_num(v) else None, "float")
    else:
        vv = _SV(v, k)
    src = f"line {line}: {mode}sample"
    if mode == "$":
        return _SV(vv.value, vv.type, src)
    if mode == "@":
        return _SV(t, "int" if type(t) is int else "float", src)
    return _SV([t, vv.value], "tuple", src)


def _freeze(arg, line: int, ctx) -> _SV:
    """freeze(s): the stream's window as it is now, a series; the stream goes on."""
    kind, rows = _stream_arg("freeze", arg, line, ctx)
    if kind == "stream":
        raise _Pending(line, f"{arg[1] if arg[0] in ('name', 'ref') else 'the stream'} has no samples yet")
    _, domain, k = kind.split("::", 2)
    x = [r[0] for r in rows]
    vals = _join_samples(k, [r[1] for r in rows])
    if not _series_parts({"domain": domain, "x": x, "values": vals}):
        raise SignalError(line, f"freeze: the merged streams' samples differ in shape")
    return _SV({"domain": domain, "x": x, "values": vals}, f"series::{domain}::{k}", f"line {line}: freeze")


def _melt(s: _SV, line: int, ctx) -> _SV:
    """melt(series): the series written at once as an ended, stamped stream (its last window of samples: 1,024, or
    fewer for big samples)."""
    parts = _series_parts(s.value) if not s.file else None
    if not parts:
        raise SignalError(line, f"melt needs a series, got {_show_type(s)}")
    v, n = s.value, len(_series_x(s.value))
    w = _window_for(parts[1], v["values"])
    keep = slice(max(0, n - w), n)
    vals = {k: list(c[keep]) for k, c in v["values"].items()} if isinstance(v["values"], dict) else list(v["values"][keep])
    obj = {"value": {"domain": parts[0], "x": _series_x(v)[keep], "values": vals, "window": w, "count": n, "ended": True},
           "type": f"stream::{parts[0]}::{parts[1]}", "origin": f"line {line}: melt"}
    obj = _denan(obj)
    obj["hash"] = _sig_hash(obj)
    folder, path = getattr(ctx["host"], "folder", ""), f"melt.{obj['hash'][:12]}.sig"
    path = os.path.join(folder, path) if folder else path
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    _replace(path + ".tmp", path)
    return _SV({"stream": [path]}, obj["type"], f"line {line}: melt")


_END_LOCK = threading.Lock()


def end_stream(path: str) -> None:
    """Mark an unstamped stream ended: its module has stopped. A stream with no samples is removed."""
    with _END_LOCK:
        _end_stream(path)


def _end_stream(path: str) -> None:
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return
    if not isinstance(obj, dict) or obj.get("hash") or not isinstance(obj.get("value"), dict) \
            or str(obj.get("type", "")).split("::")[0] != "stream":
        return
    if "domain" not in obj["value"]:
        os.remove(path)
        return
    obj["value"]["ended"] = True
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    _replace(path + ".tmp", path)


def _replace(src: str, dst: str) -> None:
    """os.replace, retried briefly on Windows, where a reader holding dst open blocks it."""
    for k in range(50):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if os.name != "nt" or k == 49:
                raise
            time.sleep(0.02)


def _note(ctx, sv: _SV) -> _SV:
    """Adds what a variable was worked out from to the expression being traced."""
    if sv.trace and ctx.get("touched") is not None:
        ctx["touched"].update(sv.trace)
    return sv


def _traced(e, line: int, ctx) -> _SV:
    """_eval, keeping on the result the Signals, files and parameters it was worked out from (for lineage)."""
    outer, ctx["touched"] = ctx.get("touched"), {}
    try:
        sv = _eval(e, line, ctx)
        got = ctx["touched"]
    finally:
        ctx["touched"] = outer
    if outer is not None:
        outer.update(got)
    if got:
        sv = dataclasses.replace(sv, trace={**(sv.trace or {}), **got})
    return sv


_FILE_HASHES = {}


def _file_hash(path: str) -> str:
    """"sha256:<hex>" of a file's bytes, kept while the file is unchanged; "" if it can't be read."""
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
        if key not in _FILE_HASHES:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            _FILE_HASHES[key] = "sha256:" + h.hexdigest()
        return _FILE_HASHES[key]
    except OSError:
        return ""


def _cmp(op, x, y) -> bool:
    return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y, "==": x == y, "/=": x != y}[op]


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _bind(params, args, name, line, ctx) -> dict:
    if len(args) != len(params):
        raise SignalError(line, f"{name} takes {len(params)} value{'s' * (len(params) != 1)}, got {len(args)}")
    out = {}
    for (words, p), sv in zip(params, args):
        try:
            out[p] = (_typed(words, sv, line) if words else sv, words)
        except SignalError as e:
            raise SignalError(e.line, f"{e.msg} (argument {p} of {name})")
    return out


def _define_fn(nd, ctx) -> None:
    """Make a function or subprocess known from here on. A function keeps a read-only snapshot of the
    variables declared before it; a subprocess reads the caller's globals when it is called."""
    snap = None
    if nd[0] == "function":
        snap = {k: ((_Blocked(), w) if isinstance(v, _Live) else (v, w)) for k, (v, w) in ctx["vars"].items()}
    funcs = ctx.setdefault("funcs", {})
    funcs[nd[2]] = {"kind": nd[0], "name": nd[2], "params": nd[3], "body": nd[6], "snap": snap, "funcs": dict(funcs)}


def _call_function(name, args, line, ctx) -> _SV:
    fn = ctx.get("funcs", {}).get(name)
    if fn is None or fn["kind"] != "function":
        raise SignalError(line, f"unknown function {name}{_LISTEN.get(name, '')}")
    frame = dict(fn["snap"])
    frame.update(_bind(fn["params"], args, name, line, ctx))
    ex = _Exec(ctx["host"], None)
    ex.ctx.update({"vars": frame, "root": frame, "funcs": fn["funcs"], "first": ctx.get("first", 0)})
    try:
        for _ in ex.block(fn["body"]):
            pass
    except _Return as r:
        out = r.value
    except SignalError as e:
        raise SignalError(e.line, f"{e.msg} (in {name}, called at line {line})")
    else:
        raise SignalError(line, f"{name} ended without return")
    if not out.source:
        out.source = f"line {line}: {name}()"
    return out


def _point_str(p, line: int, ctx) -> str:
    """A point as text: a number or module name as written, a variable's value, or an expression's."""
    if isinstance(p, tuple):
        v = _eval(p[1], line, ctx)
    elif _IDENT.match(p) and p in ctx["vars"]:
        v = _eval(("name", p), line, ctx)
    else:
        return p
    if type(v.value) is not int:
        raise SignalError(line, f"a point needs a whole number, got {_show_type(v)}")
    return str(v.value)


def _ref_text(text: str, line: int, ctx) -> str:
    head, colon, rest = text.partition(":")
    return _point_str(head, line, ctx) + colon + rest if colon and _IDENT.match(head) and head in ctx["vars"] else text


def _eval(e, line: int, ctx) -> _SV:
    kind = e[0]
    host = ctx["host"]
    if kind == "num":
        return _SV(e[1], "int" if type(e[1]) is int else "float")
    if kind == "imag":
        return _SV({"re": 0.0, "im": e[1]}, "complex")
    if kind == "bool":
        return _SV(e[1], "bool")
    if kind == "str":
        return _SV(e[1], "text")
    if kind == "hexraw":
        raw = e[1]
        if raw in ctx["vars"]:          # a variable named like hex digits: convert it
            return _typed(["hex"], _eval(("name", raw), line, ctx), line)
        n = int(raw[2:] if raw[:2] in ("0x", "0X") else raw, 16)
        if n > _HEX_MAX:
            raise SignalError(line, f"hex::{raw} is over hex::FFFFFFFF")
        return _SV(Hex(n), "hex")
    if kind == "call" and e[1] in _DISPATCH:
        return _DISPATCH[e[1]](e[1], [_eval(a, line, ctx) for a in e[2:]], line, ctx)
    if kind == "bits":
        return _SV(Bits(int(e[1], 2), len(e[1])), _bits_type(len(e[1])))
    if kind == "range":
        return _make_range(_eval(e[1], line, ctx), _eval(e[2], line, ctx), line)
    if kind == "torange":
        v = _eval(e[1], line, ctx)
        if v.file or not isinstance(v.value, list) or len(v.value) != 2 or v.type.count("::") != 1:
            raise SignalError(line, f"{{v}} makes a range from a vector of 2 numbers, got {_show_value(v) if not v.file else _show_type(v)}")
        return _make_range(_SV(v.value[0], infer_type(v.value[0])), _SV(v.value[1], infer_type(v.value[1])), line)
    if kind == "bnot":
        return _bits_not(_eval(e[1], line, ctx), line)
    if kind == "call" and e[1] in _MATH:
        return _maths(e[1], [_eval(a, line, ctx) for a in e[2:]], line)
    if kind == "call" and e[1] == "map":
        return _map(_fn_name(e[2]), [_eval(a, line, ctx) for a in e[3:]], line, ctx)
    if kind == "call" and e[1] == "freeze":
        return _freeze(e[2], line, ctx)
    if kind == "call" and e[1] == "melt":
        return _melt(_eval(e[2], line, ctx), line, ctx)
    if kind == "call" and e[1] == "warp":
        return _warp(_fn_name(e[2]), _fn_name(e[3]), _eval(e[4], line, ctx), line, ctx)
    if kind == "call":
        return _call_function(e[1], [_eval(a, line, ctx) for a in e[2:]], line, ctx)
    if kind == "quat":
        parts = []
        for a in e[1:]:
            sv = _unhex(_eval(a, line, ctx))
            if sv.file or not (sv.value is None or _is_num(sv.value)):
                raise SignalError(line, f"a quaternion's parts are real numbers, got {_show_type(sv)}")
            parts.append(math.nan if sv.value is None else sv.value)
        return _qres(_Q4(parts))
    if kind == "vec":
        items = [_eval(a, line, ctx) for a in e[1:]]
        if len(items) == 1 and not items[0].file and _is_range(items[0].value):     # [r]: a range as a vector
            v = [items[0].value["lo"], items[0].value["hi"]]
            return _SV(v, infer_type(v), "vector")
        for it in items:
            if it.file or it.type in ("bus",) or isinstance(it.value, (dict, type(None))) and not it.type.endswith(("complex", "quaternion")):
                raise SignalError(line, f"a vector holds numbers, bools, text, hex, complex numbers or quaternions, got {_show_type(it)}")
        vals = [it.value for it in items]
        if items and all(it.type == "quaternion" for it in items):
            return _SV({k: [v[k] for v in vals] for k in _QPARTS}, "vector::quaternion", "vector")
        if items and all(it.type == "complex" for it in items):
            return _SV({"re": [v["re"] for v in vals], "im": [v["im"] for v in vals]}, "vector::complex", "vector")
        if items and len({it.type for it in items}) == 1 and items[0].type.startswith("vector::") and items[0].type.endswith("complex") \
                and all(isinstance(v, dict) for v in vals):
            packed = {"re": [v["re"] for v in vals], "im": [v["im"] for v in vals]}
            if _complex_depth(packed) is None:
                raise SignalError(line, "the columns of an array must all be the same length")
            return _SV(packed, "vector::" + items[0].type, "vector")
        t = infer_type(vals)
        if items and t in ("vector", ""):
            raise SignalError(line, "a vector's values must all be of one type, got " + ", ".join(sorted({_show_type(i) for i in items})))
        bad = _ragged(vals)
        if bad:
            raise SignalError(line, f"the columns of an array must all be the same length, got {bad[0]} and {bad[1]} values")
        if t.endswith("float") and t.count("::") > 1:
            vals = _floats(vals)
        return _SV(vals, t or "vector", "vector")
    if kind == "pref":
        point = _point_str(("pexpr", e[1]), line, ctx)
        if e[2].startswith("$"):
            return _eval(("pparam", point, e[2][1:]), line, ctx)
        return _eval(("ref", f"{point}:{e[2]}"), line, ctx)
    if kind == "ref":
        text = _ref_text(e[1], line, ctx)
        if text in ctx.get("merged", {}):
            return _note(ctx, ctx["merged"][text])
        try:
            sv = host.resolve(text)
        except LookupError as err:
            raise _Pending(line, err.args[0] if err.args else f"nothing live matches {text}")
        if ctx.get("touched") is not None:
            key = getattr(sv, "path", "") or text
            ctx["touched"][key] = _file_hash(key) if sv.file else (getattr(sv, "stamp", "") or None)
        return sv
    if kind == "param":
        try:
            text = host.param(e[1])
        except LookupError as err:
            raise SignalError(line, err.args[0] if err.args else f"no parameter {e[1]}")
        if ctx.get("touched") is not None:
            ctx["touched"]["$" + e[1]] = str(text)
        return _param_value(text, "$" + e[1])
    if kind == "pparam":
        if not hasattr(host, "point_param"):
            raise SignalError(line, f"{e[1]}:${e[2]} needs a host with points")
        point = _point_str(e[1], line, ctx)
        try:
            text = host.point_param(point, e[2])
        except LookupError as err:
            raise SignalError(line, err.args[0] if err.args else f"point {point} has no parameter {e[2]}")
        if ctx.get("touched") is not None:
            ctx["touched"][f"{point}:${e[2]}"] = str(text)
        return _param_value(text, f"{point}:${e[2]}")
    if kind == "autorun":
        if not hasattr(host, "autorun"):
            raise SignalError(line, "AUTORUN needs a sequence")
        return _SV(bool(host.autorun()), "bool")
    if kind == "state":
        if not hasattr(host, "state"):
            raise SignalError(line, f"{e[1]}(...) needs a host that tracks runs")
        return _SV(host.state(_point_str(e[2], line, ctx)) == e[1], "bool")
    if kind == "column":
        f = _eval(e[1], line, ctx)
        if not f.file:
            raise SignalError(line, f"column needs a file, got {_show_type(f)}")
        s = _read_column(f.value, e[2], line)
        return _SV(s, f"series::{s['domain']}::float", f"column({f.source}, {e[2]})")
    if kind == "index":
        return _index(e, line, ctx)
    if kind == "sample":
        return _sample(e[1], e[2], line, ctx)
    if kind == "name":
        sv, words = ctx["vars"][e[1]]
        if isinstance(sv, _Blocked):
            raise SignalError(line, f"{e[1]} is bound to a live signal, so a function can't read it: pass it in as an argument")
        if isinstance(sv, _Live):
            sv = _eval(sv.expr, sv.line, ctx)
            if words:
                sv = _typed(words, sv, line)
        return _note(ctx, sv)
    if kind == "typed":
        return _typed(e[1], _eval(e[2], line, ctx), line)
    if kind == "listen":
        if not hasattr(host, "ask"):
            raise SignalError(line, "listen needs a person to ask, and this host has none")
        prompt = _eval(e[2], line, ctx).value if e[2] else "Value?"
        if not isinstance(prompt, str):
            raise SignalError(line, "the prompt of listen must be text")
        try:
            text = host.ask(prompt, "::".join(e[1]))
        except LookupError as err:
            raise SignalError(line, err.args[0] if err.args else "no answer was given")
        sv = _SV(text, "text", "listen") if e[1] == ["text"] else _param_value(text, "listen")
        return _typed(e[1], sv, line) if e[1] else sv
    if kind == "neg":
        a = _eval(e[1], line, ctx)
        return _arith("-", _SV(0, "int"), _unhex(a), line)
    if kind == "not":
        a = _eval(e[1], line, ctx)
        if type(a.value) is not bool:
            raise SignalError(line, f"not needs a bool, got {_show_type(a)}")
        return _SV(not a.value, "bool")
    if kind == "mux":
        out = {}
        for fld, a in e[1]:
            if fld in out:
                raise SignalError(line, f"multiplex has two fields named {fld}")
            sv = _eval(a, line, ctx)
            out[fld] = {"value": sv.value, "type": sv.type or infer_type(sv.value)}
        return _SV(out, "bus")
    if kind == "demux":
        bus = _eval(("name", e[1]), line, ctx)
        if bus.type != "bus" or not isinstance(bus.value, dict):
            raise SignalError(line, f"{e[1]} isn't a bundle")
        fld = e[2] if e[2] in bus.value else e[2] + ".sig"     # a bus written before 26.b.0.1.9.9
        if fld not in bus.value:
            raise SignalError(line, f"{e[1]} has no field {e[2]}")
        f = bus.value[fld]
        return _SV(f.get("value"), str(f.get("type") or ""), f"{e[1]}.{e[2]}")
    op, a, b = e[1], _eval(e[2], line, ctx), _eval(e[3], line, ctx)
    if op == "*" and (_named2(a) or _named2(b)):
        return _named_matmul(a, b, line)
    if op == "*" and _is_array(a) and _is_array(b):
        return _matmul(a, b, line)
    if op in ("+", "-", "*", "/"):
        if _is_vec(a) or _is_vec(b):
            both = _is_vec(a) and _is_vec(b)
            if op in ("+", "-") and not both:
                raise SignalError(line, f"{op} needs two vectors; use .{op} to apply a number to every value")
            if op == "*" and both:
                return _matmul(a, b, line)
            if op == "/" and (both or _is_vec(b)):
                raise SignalError(line, "/ divides a vector by a number; use ./ for elementwise division")
            return _broadcast(op, op, a, b, line)
        return _arith(op, a, b, line)
    if op in (".+", ".-", ".*", "./"):
        return _broadcast(op[1], op, a, b, line)
    if op in ("&", "|", "xor", "<<", ">>"):
        return _bits_op(op, a, b, line)
    if op == "belongs":
        return _in_range(a, b, line)
    if op == "befits":
        return _SV(_befits(a, b), "bool")
    if op in ("and", "or"):
        for x in (a, b):
            if type(x.value) is not bool:
                raise SignalError(line, f"{op} needs bools, got {_show_type(x)}")
        return _SV(a.value and b.value if op == "and" else a.value or b.value, "bool")
    x, y = a.value, b.value
    if isinstance(x, Bits) or isinstance(y, Bits):
        if op not in ("==", "/=") or not (isinstance(x, Bits) and isinstance(y, Bits)):
            raise SignalError(line, f"{op} can't compare {_show_type(a)} with {_show_type(b)}" if op in ("==", "/=")
                              else f"{op} can't order bits; compare them with == or /=")
        return _SV((int(x) == int(y) and x.width == y.width) == (op == "=="), "bool")
    if isinstance(x, Hex) != isinstance(y, Hex):
        a, b = _unhex(a), _unhex(b)
        x, y = a.value, b.value
    if isinstance(x, Hex):
        return _SV(_cmp(op, int(x), int(y)), "bool")
    if isinstance(x, str) and isinstance(y, str) and not (a.file or b.file):
        if op not in ("==", "/="):
            raise SignalError(line, f"{op} needs numbers, got text")
        return _SV((x == y) == (op == "=="), "bool")
    if op in ("==", "/=") and type(x) is bool and type(y) is bool:
        return _SV((x == y) == (op == "=="), "bool")
    if "quaternion" in (a.type, b.type) and {a.type, b.type} <= {"quaternion", "complex", "int", "float"}:
        if op not in ("==", "/="):
            raise SignalError(line, f"{op} can't order quaternions; compare abs(q) or its parts")
        u, w = _hyper(a, op, line), _hyper(b, op, line)
        return _SV((not any(map(math.isnan, u + w)) and tuple(u) == tuple(w)) == (op == "=="), "bool")
    if a.type == "complex" and b.type in ("complex", "int", "float") or b.type == "complex" and a.type in ("int", "float"):
        if op not in ("==", "/="):
            raise SignalError(line, f"{op} can't order complex numbers; compare Re(z) or Im(z)")
        u, w = _complex_arith("+", a, _SV(0, "int"), line).value, _complex_arith("+", b, _SV(0, "int"), line).value
        same = None not in (u["re"], u["im"], w["re"], w["im"]) and (u["re"], u["im"]) == (w["re"], w["im"])
        return _SV(same == (op == "=="), "bool")
    for s in (a, b):
        if s.file or not (s.value is None or _is_num(s.value)):
            raise SignalError(line, f"{op} needs numbers, got {_show_type(s)}")
    if x is None or y is None:
        return _SV(op == "/=", "bool")   # NaN equals nothing
    return _SV(_cmp(op, x, y), "bool")


def _position(spec, n: int, label: str, line: int, ctx) -> int:
    """The 0-based place an index names: a number (counted from index(), 0 by default) or last, last-k."""
    if spec[0] == "end":
        back = 0
        if spec[1] is not None:
            off = _eval(spec[1], line, ctx)
            if type(off.value) is not int:
                raise SignalError(line, f"an index needs a whole number, got {_show_type(off)}")
            back = off.value
        i = n - 1 - back
        shown = i
    else:
        iv = _eval(spec, line, ctx)
        if type(iv.value) is not int:
            raise SignalError(line, f"an index needs a whole number, got {_show_type(iv)}")
        i = iv.value - ctx.get("first", 0)
        shown = iv.value
    if not 0 <= i < n:
        raise SignalError(line, f"index {shown} is outside {label} ({n} values)")
    return i


def _index(e, line: int, ctx) -> _SV:
    base = _eval(e[1], line, ctx)
    label = e[1][1] if e[1][0] == "name" else "the value"
    v = base.value
    spec = e[2]
    if isinstance(v, Bits):                    # b[0] is the lowest bit
        if spec[0] == "slice":
            lo, hi = (_position(s, v.width, label, line, ctx) for s in spec[1:])
            if lo > hi:
                raise SignalError(line, f"a slice runs from low to high, got [{lo}:{hi}]")
            w = hi - lo + 1
            return _SV(Bits((int(v) >> lo) & ((1 << w) - 1), w), _bits_type(w), f"{base.source or label}[{lo}:{hi}]")
        i = _position(spec, v.width, label, line, ctx)
        return _SV(bool(int(v) >> i & 1), "bool", f"{base.source or label}[{i}]")
    if _is_range(v) and not base.file:
        i = _position(spec, 2, label, line, ctx) if spec[0] != "slice" else None
        if i is None:
            raise SignalError(line, "a range can't be sliced; use r[0] and r[1]")
        x = v["lo" if i == 0 else "hi"]
        return _SV(x, infer_type(x), f"{base.source or label}[{i}]")
    t = None if base.file else _tessar_parts(v)
    if t:                              # a matrix, tensor or tessar: m[i, j] is cell (i, j), as in its vector
        base = _SV(_flipn(v["values"], len(t[0])), "vector::" * len(t[0]) + t[1], base.source)
        v = base.value
    if (isinstance(v, list) and v and isinstance(v[0], list)) or spec[0] == "multi" \
            or (isinstance(v, dict) and isinstance(v.get("re"), list) and v["re"] and isinstance(v["re"][0], list)):
        return _index_array(base, spec, label, line, ctx)
    if spec[0] == "all" and (isinstance(v, list) or (isinstance(v, dict) and isinstance(v.get("re", v.get("w")), list))):
        return base
    if isinstance(v, dict) and _series_parts(v):
        if spec[0] == "slice":
            raise SignalError(line, "a series can't be sliced")
        vals = v["values"]
        n = len(next(iter(vals.values()))) if isinstance(vals, dict) else len(vals)
    elif isinstance(v, list):
        vals, n = v, len(v)
    elif isinstance(v, dict) and base.type.endswith(("complex", "quaternion")) and isinstance(v.get("re", v.get("w")), list):
        vals, n = v, len(next(iter(v.values())))
    else:
        raise SignalError(line, f"can't index {_show_type(base)}")
    if n == 0:
        raise _Pending(line, f"{label} has no values yet")
    if spec[0] == "slice":                     # v[1:3]: both ends included
        lo, hi = (_position(s, n, label, line, ctx) for s in spec[1:])
        if lo > hi:
            raise SignalError(line, f"a slice runs from low to high, got [{lo}:{hi}]")
        src = f"{base.source or label}[{lo}:{hi}]"
        if isinstance(vals, dict):
            return _SV({k: c[lo:hi + 1] for k, c in vals.items()}, base.type, src)
        return _SV(vals[lo:hi + 1], base.type or infer_type(vals), src)
    i = _position(spec, n, label, line, ctx)
    src = f"{base.source or label}[{i}]"
    kind = _series_parts(v)[1] if isinstance(v, dict) and "domain" in v else None
    if isinstance(vals, dict):
        t = kind or base.type[len("vector::"):]
        return _SV({k: c[i] for k, c in vals.items()}, t, src)
    el = vals[i]
    t = base.type[len("vector::"):] if base.type.startswith("vector::") else infer_type(el)
    return _SV(el, kind or t, src)


def _index_array(base: _SV, spec, label: str, line: int, ctx) -> _SV:
    """A[k], A[a:b] and A[:] count down the columns; A[i, j] is row i, column j, and A[:, j] a column."""
    if isinstance(base.value, dict) and _series_parts(base.value) or not (isinstance(base.value, list)
                                                                         or isinstance(base.value, dict) and isinstance(base.value.get("re"), list)):
        raise SignalError(line, f"{_show_type(base)} takes one index")
    n, cplx = _nest(base)
    leaf = re.sub(r"^(vector::)+", "", base.type or "")
    dims = _dims(n)
    src = f"{base.source or label}[...]"
    if spec[0] != "multi":
        flat = _flat(n)
        if not flat:
            raise _Pending(line, f"{label} has no values yet")
        if spec[0] == "all":
            return _unnest(flat, cplx, leaf, src)
        if spec[0] == "slice":
            lo, hi = (_position(x, len(flat), label, line, ctx) for x in spec[1:])
            if lo > hi:
                raise SignalError(line, f"a slice runs from low to high, got [{lo}:{hi}]")
            return _unnest(flat[lo:hi + 1], cplx, leaf, src)
        return _unnest(flat[_position(spec, len(flat), label, line, ctx)], cplx, leaf, src)
    specs = spec[1:]
    if len(specs) != len(dims):
        raise SignalError(line, f"{label} has {len(dims)} dimension{'s' * (len(dims) != 1)}, "
                                f"so it takes 1 or {len(dims)} indexes, got {len(specs)}")
    def pick(node, rest):              # the outer list is the last dimension
        if not rest:
            return node
        sp, more = rest[-1], rest[:-1]
        if sp[0] == "all":
            return [pick(e, more) for e in node]
        if sp[0] == "slice":
            lo, hi = (_position(x, len(node), label, line, ctx) for x in sp[1:])
            if lo > hi:
                raise SignalError(line, f"a slice runs from low to high, got [{lo}:{hi}]")
            return [pick(e, more) for e in node[lo:hi + 1]]
        return pick(node[_position(sp, len(node), label, line, ctx)], more)
    return _unnest(pick(n, list(specs)), cplx, leaf, src)


def _elements(sv: _SV, line: int):
    """(element type, [elements]) of a vector, or (type, [value]) of a scalar, or None if neither."""
    t, v = sv.type or infer_type(sv.value), sv.value
    if sv.file or t in ("bool", "bus", "") or t.startswith("series"):
        return None
    if t in ("vector::complex", "vector::quaternion"):
        return t[len("vector::"):], _items(sv), True
    if t.startswith("vector"):
        return (t[len("vector::"):] or "", list(v), True) if isinstance(v, list) else None
    if t in ("int", "float", "hex", "text", "complex", "quaternion"):
        return t, [v], False
    return None


def _scale_axis(v: dict, k: float) -> dict:
    """A series or tessar with its domain axis multiplied by k (celerity: sync and celerity(module, n)); values unchanged."""
    new = dict(v)
    if "axes" in v:                    # a tessar: its first axis is the domain
        new["axes"] = [dict(v["axes"][0], coords=[x * k for x in v["axes"][0]["coords"]])] + v["axes"][1:]
    elif "x" in v:
        new["x"] = [x * k for x in v["x"]]
    else:
        new["start"], new["step"] = v["start"] * k, v["step"] * k
    return new


def _series_x(v: dict) -> list:
    if "x" in v:
        return list(v["x"])
    n = len(next(iter(v["values"].values()))) if isinstance(v["values"], dict) else len(v["values"])
    return [v["start"] + v["step"] * i for i in range(n)]


def _merge2(a: _SV, b: _SV, line: int) -> _SV:
    ta, tb = a.type or infer_type(a.value), b.type or infer_type(b.value)
    bad = SignalError(line, f"can't merge {ta or 'this'} with {tb or 'this'}")
    if ta.startswith("stream") or tb.startswith("stream"):
        pa, pb = _stream_paths(a.value), _stream_paths(b.value)
        if pa is None or pb is None:
            raise bad
        paths = pa + [p for p in pb if p not in pa]
        return _SV({"stream": paths}, _stream_type(paths, line), "route merge")
    if ta.startswith("series") or tb.startswith("series"):
        if ta != tb or not (_series_parts(a.value) and _series_parts(b.value)):
            raise bad
        va, vb = a.value, b.value
        if isinstance(va["values"], dict):
            vals = {k: c + vb["values"][k] for k, c in va["values"].items()}
        else:
            vals = list(va["values"]) + list(vb["values"])
        out = {"domain": va["domain"], "x": _series_x(va) + _series_x(vb), "values": vals}
        if not _series_parts(out):
            raise SignalError(line, f"can't merge {ta}s whose samples differ in shape")
        return _SV(out, ta, "route merge")
    ea, eb = _elements(a, line), _elements(b, line)
    if ea is None or eb is None or ea[0] != eb[0] or not ea[0]:
        raise bad
    et, items = ea[0], ea[1] + eb[1]
    if et in ("complex", "quaternion"):
        return _SV({k: [c[k] for c in items] for k in items[0]}, "vector::" + et, "route merge")
    if et.startswith("series"):
        raise bad
    return _SV(items, "vector::" + et, "route merge")


def _merge(first: _SV, rest: list, line: int) -> _SV:
    out = first
    for sv in rest:
        out = _merge2(out, sv, line)
    return out


def _expr_sources(e, names: dict, seen=()) -> tuple:
    """(refs, constants, buses) an expression draws on, following names to what they were assigned:
    refs are ref texts, constants are "$param" or literal texts, buses are [(field, refs)] for multiplex."""
    refs, consts, buses = [], [], []
    kind = e[0]
    if kind == "ref":
        refs.append(e[1])
    elif kind == "param":
        consts.append("$" + e[1])
    elif kind == "pparam":
        consts.append(f"{e[1]}:${e[2]}")
    elif kind == "str":
        consts.append(json.dumps(e[1], ensure_ascii=False))
    elif kind in ("vec", "quat"):
        for sub in e[1:]:
            r, c, b = _expr_sources(sub, names, seen)
            refs += r; consts += c; buses += b
    elif kind in ("num", "bool"):
        consts.append(str(e[1]).lower() if kind == "bool" else str(e[1]))
    elif kind == "bits":
        consts.append(f"bits::{len(e[1])}::{e[1]}")
    elif kind == "name" and e[1] not in seen:
        for sub in names.get(e[1], []):
            r, c, b = _expr_sources(sub, names, seen + (e[1],))
            refs += r; consts += c; buses += b
    elif kind == "mux":
        fields = []
        for fld, a in e[1]:
            r, _, _ = _expr_sources(a, names, seen)
            fields.append((fld, r))
        buses.append(fields)
    elif kind == "demux" and e[1] not in seen:
        for sub in names.get(e[1], []):
            for fields in _expr_sources(sub, names, seen + (e[1],))[2]:
                refs += [r for fld, rs in fields if fld == e[2] for r in rs]
    else:
        for sub in e[1:]:
            if isinstance(sub, tuple):
                r, c, b = _expr_sources(sub, names, seen)
                refs += r; consts += c; buses += b
    return refs, consts, buses

def source_value(path: str, label: str, ref: str) -> _SV:
    """A host's answer for a reference: a stamped .sig's value, or any other file as its path."""
    if not path.endswith(".sig"):
        return _SV(path, os.path.splitext(path)[1][1:].lower(), label, file=True, path=path)
    live = stream_sig(path)
    if live is not None:
        return _SV({"stream": [path]}, _stream_type([path]), label, path=path, stamp=live.get("hash", ""))
    try:
        obj = read_sig(path)
    except ValueError as e:
        raise LookupError(f"{ref} {e}")
    v = obj["value"]
    if obj.get("type") == "hex" and type(v) is int and 0 <= v <= _HEX_MAX:
        v = Hex(v)
    v = _bits_from(str(obj.get("type") or ""), v)
    if _tessar_parts(v):
        try:
            _lattice_check(v, _bang(ref))
        except ValueError as e:
            raise LookupError(str(e))
    return _SV(v, str(obj.get("type") or ""), label, path=path, stamp=obj["hash"])


def _cshow(re_, im_) -> str:
    r = "nan" if re_ is None else repr(float(re_))
    if im_ is None:
        return f"{r} + nani"
    im_ = float(im_)
    return f"{r} {'-' if im_ < 0 or (im_ == 0 and math.copysign(1, im_) < 0) else '+'} {abs(im_)!r}i"


def _qshow(v) -> str:
    return "(" + ", ".join("nan" if v[k] is None else repr(float(v[k])) for k in _QPARTS) + ")"


def _show_value(sv: _SV) -> str:
    if sv.type == "tuple" and isinstance(sv.value, list):
        return "[" + ", ".join(_show_value(_SV(x, infer_type(x))) for x in sv.value) + "]"
    if _stream_paths(sv.value) is not None:
        return "stream " + ", ".join(sv.value["stream"])
    if isinstance(sv.value, Hex):
        return f"hex::{sv.value:X}"
    if isinstance(sv.value, Bits):
        return f"bits::{sv.value.width}::" + format(int(sv.value), f"0{sv.value.width}b")
    if _is_range(sv.value):
        return "{" + json.dumps(sv.value["lo"]) + ", " + json.dumps(sv.value["hi"]) + "}"
    if sv.type == "complex" and isinstance(sv.value, dict) and not isinstance(sv.value["re"], list):
        return _cshow(sv.value["re"], sv.value["im"])
    if sv.type == "quaternion" and _quat_depth(sv.value) == 0:
        return _qshow(sv.value)
    if sv.type == "vector::quaternion" and _quat_depth(sv.value) == 1:
        return "[" + ", ".join(_qshow(q) for q in _items(sv)) + "]"
    if sv.type == "vector::complex" and isinstance(sv.value, dict) and not any(isinstance(x, list) for x in sv.value["re"]):
        return "[" + ", ".join(_cshow(r, i) for r, i in zip(sv.value["re"], sv.value["im"])) + "]"
    if isinstance(sv.value, (list, dict)) and sv.type.startswith("vector::vector::") and sv.type.count("vector::") == 2:
        n, cplx = _nest(sv)
        if n and all(isinstance(c, list) and len(c) == len(n[0]) and not any(isinstance(x, list) for x in c) for c in n):
            one = (lambda z: _cshow(z["re"], z["im"])) if cplx else (lambda x: _show_value(_SV(x, infer_type(x))))
            rows = [", ".join(one(x) for x in r) for r in zip(*n)]
            return "[" + "; ".join(rows) + (";" if len(rows) == 1 else "") + "]"      # written as it is typed in
    t = None if sv.file else _tessar_parts(sv.value)
    if t:                              # a named array's shape, not its cells
        g = len(sv.value.get("regions", []))
        return f"{_RANK_WORD[len(t[0])]}::{t[1]} " + "x".join(str(len(a["coords"])) for a in sv.value["axes"]) + \
            f" ({', '.join(t[0])})" + (f", {g} region{'s' * (g != 1)}" if g else "")
    p = None if sv.file else _series_parts(sv.value)
    if p and p[1].split("::")[0] in _WORD_RANK and sv.value["values"]:       # a series of named arrays: each one's shape
        one = re.sub(r", \d+ regions?$", "", _show_value(_SV(sv.value["values"][0], p[1])).split(" ", 1)[1])
        n = len(sv.value["values"])
        return f"series::{p[0]}::{p[1]}, {n} sample{'s' * (n != 1)} of {one}"
    text = json.dumps(sv.value, ensure_ascii=False)
    return text if len(text) <= 200 else text[:200] + " ..."


_SEQ_KINDS = {"when", "run", "finish", "delay", "escape"}
_LOOP_MAX = 100_000


def _walk(nodes):
    for nd in nodes:
        yield nd
        if nd[0] == "if":
            yield from _walk(nd[3])
            yield from _walk(nd[4] or [])
        elif nd[0] in ("when", "for", "function", "subprocess"):
            yield from _walk(nd[6])


def _plot_label(a) -> str:
    return {"ref": lambda: _bang(a[1]), "name": lambda: a[1], "param": lambda: "$" + a[1],
            "pparam": lambda: f"{a[1]}:${a[2]}"}.get(a[0], lambda: "value")()


def _plot_spec(nd, ctx) -> dict:
    """What one plot() line draws: its options and, per value, the Signal file or the value itself."""
    line, vals = nd[1], []
    for a in nd[2]:
        sv = _eval(a, line, ctx)
        v = {"label": _plot_label(a), "type": sv.type or infer_type(sv.value)}
        w = v["type"].split("::")
        if w[0] in ("series", "stream") and len(w) > 3:
            raise SignalError(line, f"plot draws a series of numbers; for a {v['type']} plot one sample, such as plot(s[last])")
        if sv.path and sv.path.endswith(".sig") and not sv.file:
            v["path"] = os.path.abspath(sv.path)
        else:
            v["value"] = _denan(sv.value)
        vals.append(v)
    return {"line": line, **nd[3], "values": vals}


def plots(code: str) -> list:
    """Every plot() in the code, without running it: [{line, refs, values, options}]; refs are the Signals each
    value reads (through lets), values the arguments as written. Raises ValueError."""
    prog = parse_signals(code)
    names = {}
    for nd in _walk(prog):
        if nd[0] in ("let", "set"):
            n, e = (nd[3], nd[4]) if nd[0] == "let" else (nd[2], nd[3])
            names.setdefault(n, []).append(e)
    return [{"line": nd[1], "refs": [_expr_sources(a, names)[0] for a in nd[2]],
             "values": [_plot_label(a) for a in nd[2]], "options": dict(nd[3])}
            for nd in _walk(prog) if nd[0] == "plot"]


def plot_pages(found: list, default: str) -> list:
    """plots() grouped into pages: lines sharing a title make one page; a line with no title is a page of its own,
    named default, or default-1, default-2... when there are several. [{title, lines}] in order of first line."""
    pages, untitled = {}, [p for p in found if not p["options"].get("title")]
    for p in found:
        t = p["options"].get("title") or (default if len(untitled) == 1 else f"{default}-{untitled.index(p) + 1}")
        pages.setdefault(t, []).append(p)
    return [{"title": t, "lines": ls} for t, ls in pages.items()]


def is_sequence(code: str) -> bool:
    """Whether the code is a sequence: it has when, run, finish, delay or escape."""
    try:
        return any(nd[0] in _SEQ_KINDS for nd in _walk(parse_signals(code)))
    except ValueError:      # bad code: judged by its first words, so the right run reports the bad lines
        return bool(re.search(r"^\s*(when|run|finish|delay|escape)\b", str(code or ""), re.I | re.M))


def _assigned(nodes) -> set:
    return {nd[2] for nd in _walk(nodes) if nd[0] == "set"}


def _uses(prog, point) -> list:
    """The points a program uses, found without running it: constants, lets of constants and for loops
    over numbers are followed. A point that depends on anything else is an error."""
    out = set() if point is None else {str(point)}
    ctx = {"host": object(), "vars": {}, "lazy": False}
    ctx["root"] = ctx["vars"]
    declared, subs = set(), {}

    def pt(p, line, what):
        if isinstance(p, str) and p in declared and p not in ctx["vars"]:
            p = ("pexpr", ("name", p))
        try:
            return _point_str(p, line, ctx)
        except Exception:
            raise ValueError(f"line {line}: can't tell which point {what} is before the sequence runs; "
                             "use numbers, lets of numbers and for loops over numbers")

    def walk(nodes):
        for nd in nodes:
            kind, line = nd[0], nd[1]
            if kind in ("let", "set"):
                name, expr, words = (nd[3], nd[4], nd[2]) if kind == "let" else (nd[2], nd[3], [])
                declared.add(name)
                try:
                    sv = _eval(expr, line, ctx)
                    ctx["vars"][name] = (_typed(words, sv, line) if words else sv, words)
                except Exception:
                    ctx["vars"].pop(name, None)
            elif kind in ("function", "subprocess"):
                _define_fn(nd, ctx)
                if kind == "subprocess":
                    subs[nd[2]] = ctx["funcs"][nd[2]]
            elif kind == "callstmt":
                fn = subs[nd[2]]
                frame, outer = _Scope(ctx["root"]), ctx["vars"]
                for (words, p), a in zip(fn["params"], nd[3]):
                    declared.add(p)
                    try:
                        sv = _eval(a, line, ctx)
                        frame[p] = (_typed(words, sv, line) if words else sv, words)
                    except Exception:
                        frame[p] = (_Blocked(), [])
                ctx["vars"], saved_funcs = frame, ctx.get("funcs")
                ctx["funcs"] = fn["funcs"]
                try:
                    walk(fn["body"])
                finally:
                    ctx["vars"], ctx["funcs"] = outer, saved_funcs
            elif kind == "setindex":
                try:
                    ctx["first"] = _eval(nd[2], line, ctx).value
                except Exception:
                    ctx["first"] = 0
            elif kind == "connect" and nd[6] is not None:
                out.add(pt(nd[6], line, "this connect goes to"))
            elif kind == "route" and nd[2] == "exit":
                out.update(pt(it[3], line, "this route goes to") for it in nd[4] if it[3] is not None)
            elif kind == "run":
                out.add(pt(nd[2], line, "run(...) starts"))
            elif kind == "if":
                walk(nd[3])
                walk(nd[4] or [])
                for name in _assigned(nd[3]) | _assigned(nd[4] or []):
                    ctx["vars"].pop(name, None)
            elif kind == "when":
                walk(nd[6])
            elif kind == "for":
                declared.add(nd[2])
                try:
                    vals = [_eval(e, line, ctx).value if e is not None else 1 for e in (nd[3], nd[4], nd[5])]
                    start, step, stop = vals
                    span = (stop - start) / step
                    count = 0 if span < -1e-9 else int(math.floor(span + 1e-9)) + 1
                    if not 0 <= count <= 10_000 or not all(_is_num(v) for v in vals):
                        raise ValueError
                except Exception:
                    count, start, step = None, 0, 1
                if count is None:
                    ctx["vars"].pop(nd[2], None)
                    walk(nd[6])
                else:
                    for i in range(count):
                        ctx["vars"][nd[2]] = (_SV(start + i * step, "int" if type(start + i * step) is int else "float"), [])
                        walk(nd[6])
                ctx["vars"].pop(nd[2], None)

    walk(prog)
    return sorted(out, key=lambda t: (not t.isdigit(), int(t) if t.isdigit() else 0, t))


def uses(code: str, point=None) -> list:
    """The points a sequence uses, as strings: its own `point`, every run(n), and every connect(x, n:input)
    target. Reading another point's parameter or file does not count. Raises ValueError like parse()."""
    return _uses(parse_signals(code), point)


def _short(v) -> str:
    return _show_value(_SV(v))


class _Stop(Exception):
    def __init__(self, kind, reason, line=None):
        super().__init__(reason)
        self.kind, self.reason, self.line = kind, reason, line


class _Done(Exception):
    def __init__(self, kind, line=None):
        super().__init__(kind)
        self.kind, self.line = kind, line


class _Exec:
    """Runs parsed Signet code a statement at a time. block() is a generator, so a Sequence can suspend
    it at a wait. With seq None (a point's own code) the sequence statements are skipped."""

    def __init__(self, host, module, seq=None, lazy=False):
        self.module, self.seq = module, seq
        self.ctx = {"host": host, "vars": {}, "lazy": lazy}
        self.ctx["root"] = self.ctx["vars"]
        self.pending, self.lines = {}, {}      # held connections by module or point; the line of each
        self.root, self._speeds, self._sync, self._warned = [], None, None, set()   # for celerity and sync

    def block(self, nodes):
        ctx, seq = self.ctx, self.seq
        for nd in nodes:
            kind, line = nd[0], nd[1]
            if kind == "let":
                if ctx["lazy"] and _is_live(nd[4], ctx):
                    ctx["vars"][nd[3]] = (_Live(nd[4], line, nd[2]), nd[2])
                else:
                    sv = _traced(nd[4], line, ctx)
                    if nd[2]:
                        sv = _typed(nd[2], sv, line)
                    if not sv.source:
                        sv.source = f"line {line}: {nd[3]}"
                    ctx["vars"][nd[3]] = (sv, nd[2])
            elif kind == "set":
                words = ctx["vars"][nd[2]][1]
                sv = _traced(nd[3], line, ctx)
                if words:
                    sv = _typed(words, sv, line)
                if not sv.source:
                    sv.source = f"line {line}: {nd[2]}"
                ctx["vars"][nd[2]] = (sv, words)
            elif kind == "connect":
                synced, self._sync = self._sync, None
                if self._applies(nd[4]):
                    sv = self._speed(line, nd[2], _traced(nd[2], line, ctx), nd[4], synced)
                    self._hold(line, sv, nd[3], nd[4], nd[5], nd[6])
            elif kind == "route":
                self._route(nd)
                self._sync = None
            elif kind == "sync":
                self._sync = nd[2]
            elif kind in ("function", "subprocess"):
                _define_fn(nd, ctx)
            elif kind == "return":
                raise _Return(_eval(nd[2], line, ctx) if nd[2] is not None else None)
            elif kind == "callstmt":
                yield from self._call(nd)
            elif kind == "setindex":
                v = _eval(nd[2], line, ctx)
                if type(v.value) is not int or not -255 <= v.value <= 255:
                    raise SignalError(line, f"index needs a whole number from -255 to 255, got {_show_value(v)}")
                ctx["first"] = v.value
            elif kind == "for":
                yield from self._for(nd)
            elif kind == "lineage":
                text = _ref_text(nd[2], line, ctx)
                sv = _eval(("ref", nd[2]), line, ctx)
                path = sv.path or text
                if sv.file or not path.endswith(".sig"):
                    raise SignalError(line, f"lineage takes a Signal, got {_show_type(sv)}")
                folder = getattr(ctx["host"], "folder", ".")
                say = seq.say if seq is not None else lambda t, ln: (ctx["host"].echo if hasattr(ctx["host"], "echo") else print)(t)
                say(f"line {line}: lineage of {_bang(text)}", line)
                for ln in lineage(os.path.basename(path), os.path.dirname(path) or folder, getattr(ctx["host"], "module_dirs", ())):
                    say("  " + ln, line)
            elif kind == "logo":
                a = [_eval(e, line, ctx) for e in nd[2]]
                path, size = (a[0].value if a else "logo.svg"), (a[1].value if len(a) > 1 else 512)
                if not isinstance(path, str) or a and a[0].file:
                    raise SignalError(line, "logo takes a file name, such as logo('mark.png')")
                try:
                    logo(os.path.join(getattr(ctx["host"], "folder", ""), path), size)
                except (ValueError, OSError) as err:
                    raise SignalError(line, str(err))
            elif kind == "plot":
                if ctx.get("out") is not None:
                    raise SignalError(line, "plot belongs in wiring or a Signals box, not a module")
                host = ctx["host"]
                if hasattr(host, "plot"):
                    try:
                        spec = _plot_spec(nd, ctx)
                    except SignalError:
                        if not getattr(host, "plots_drawn", False):
                            raise
                        spec = None              # the host finds a plot's Signals itself (Starfire), once they're written
                    try:
                        if spec is not None:
                            host.plot(spec)
                    except LookupError as err:
                        raise SignalError(line, err.args[0] if err.args else "plot failed")
            elif kind == "echo":
                text = ("" if nd[3] is None else f"line {line}: {nd[3]} = ") + ", ".join(_show_value(_eval(a, line, ctx)) for a in nd[2])
                if seq is not None:
                    seq.say(text, line)
                else:
                    (ctx["host"].echo if hasattr(ctx["host"], "echo") else print)(text)
            elif kind == "if":
                c = _eval(nd[2], line, ctx)
                if type(c.value) is not bool:
                    raise SignalError(line, f"the condition is {_show_type(c)}, not a bool")
                yield from self.block(nd[3] if c.value else (nd[4] or []))
            elif kind == "output":
                if ctx.get("out") is None:
                    raise SignalError(line, "output is for a module written in Signet (a .signet or .sg file), not the Signals box")
                sv = _eval(nd[4], line, ctx)
                if nd[2]:
                    sv = _typed(nd[2], sv, line)
                ctx["out"](nd[3], sv, line)
            elif kind == "break":
                raise Break(line)
            elif seq is None:
                continue
            elif kind == "when":
                yield from self._when(nd)
            elif kind == "run":
                yield from self._run(nd)
            elif kind == "finish":
                raise _Done("finish", line)
            elif kind == "delay":
                yield from self._delay(nd)
            elif kind == "escape":
                yield from self._escape(nd)

    def _call(self, nd):
        _, line, name, exprs = nd
        ctx = self.ctx
        fn = ctx.get("funcs", {}).get(name)
        if fn is None or fn["kind"] != "subprocess":
            raise SignalError(line, f"unknown subprocess {name}")
        local = _Scope(ctx["root"])
        local.update(_bind(fn["params"], [_traced(a, line, ctx) for a in exprs], name, line, ctx))
        inner = {"host": ctx["host"], "vars": local, "root": ctx["root"], "lazy": ctx["lazy"], "funcs": fn["funcs"],
                 "merged": ctx.setdefault("merged", {}), "first": ctx.get("first", 0)}
        if "out" in ctx:
            inner["out"] = ctx["out"]
        self.ctx = inner
        try:
            yield from self.block(fn["body"])
        except _Return:
            pass
        finally:
            self.ctx = ctx
            ctx["first"] = inner["first"]

    def _applies(self, mod):
        # In a point's own code only its module's connections count; in a sequence, only the sequence's own;
        # for deliveries(), only those to other points.
        if getattr(self, "points_only", False):
            return mod is None
        if self.seq is None:
            return mod is not None and mod == self.module
        return not (mod is not None and self.module is not None)

    def _celerity(self, module, declared=False):
        """A module's celerity: celerity(module, n) here, else its signet: line, else the System's; None if none.
        With declared, the one it would have without celerity(module, n)."""
        if self._speeds is None:
            system, here = None, {}
            for nd in _walk(self.root):
                if nd[0] == "celerity":
                    if nd[2] is None:
                        system = float(nd[3])
                    else:
                        here[nd[2]] = float(nd[3])
            self._speeds = (system, here, {})
        system, here, own = self._speeds
        if module not in own:
            ports = getattr(self.ctx["host"], "module_ports", None)
            try:
                c = (ports(module) or {}).get("celerity") if ports else None
            except ValueError:
                c = None
            own[module] = None if c is None else float(c)
        base = system if own[module] is None else own[module]
        return base if declared else here.get(module, base)

    def _speed(self, line, src, sv, dst, synced):
        """A Signal from one module to another: warped by sync to dst's celerity; a warning if they differ without it."""
        if dst is None or src[0] != "ref" or not re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*\.sig", src[1]):
            if synced:
                raise SignalError(line, "sync needs a module to connect to, not a point")
            return sv
        mod = src[1].split(".")[0]
        cs, cd = self._celerity(mod), self._celerity(dst)
        if synced:
            if cs is None or cd is None:
                raise SignalError(line, f"sync: {mod if cs is None else dst} has no celerity; set one with celerity(...)")
            if not (_series_parts(sv.value) or _tessar_parts(sv.value)):
                raise SignalError(line, f"sync works on a series or a tessar, got {_show_type(sv)}")
            return dataclasses.replace(sv, value=_scale_axis(sv.value, cs / cd), source=f"line {line}: sync of {_bang(src[1])}",
                                       warp=None if sv.warp is None else sv.warp * cs / cd)
        if cs is not None and cd is not None and cs != cd and (_series_parts(sv.value) or _tessar_parts(sv.value)) and line not in self._warned:
            self._warned.add(line)
            text = f"line {line}: warning: {_bang(src[1])} goes from {mod} ({cs:g}) to {dst} ({cd:g}) without sync"
            if self.seq is not None:
                self.seq.event("warning", line, text=text)
            print("signet: " + text, file=sys.stderr)
        return sv

    def _hold(self, line, sv, words, mod, port, point):
        ctx = self.ctx
        if point is not None:
            point = _point_str(point, line, ctx)
        target = point if mod is None else mod
        name = f"{mod}.{port}" if mod else f"{point}:{port}"
        if (target, port) in self.lines:
            raise SignalError(line, f"{name} is connected twice (lines {self.lines[target, port]} and {line})")
        trace = sv.trace or {}
        if words:
            sv = _typed(words, sv, line)
        entry = {"value": sv.value, "type": sv.type or infer_type(sv.value), "source": sv.source or f"line {line}"}
        if trace:
            entry["sources"] = dict(trace)
        if sv.warp != 1.0:                 # for proper: sync's factor, or None after warp() of its own
            entry["warp"] = sv.warp
        self.pending.setdefault(target, {})[port] = entry
        self.lines[target, port] = line

    def _route(self, nd):
        _, line, mode, src, items = nd
        ctx = self.ctx
        if mode == "merge":
            text = _ref_text(src[1], line, ctx)
            outer, ctx["touched"] = ctx.get("touched"), {}
            try:
                first = _eval(src, line, ctx)
                merged = _merge(first, [_eval(i, line, ctx) for i in items], line)
                merged.trace = ctx["touched"]
            finally:
                ctx["touched"] = outer
            merged.source = f"line {line}: merge of {text}"
            ctx.setdefault("merged", {})[text] = merged
            return
        sv = None
        for words, mod, port, point in items:
            if self._applies(mod):
                sv = sv or _traced(src, line, ctx)
                self._hold(line, self._speed(line, src, sv, mod, self._sync), words, mod, port, point)

    def _for(self, nd):
        _, line, name, a, st, b, body = nd
        ctx = self.ctx
        nums = []
        for e in (a, st, b):
            v = _eval(e, line, ctx) if e is not None else _SV(1, "int")
            if not _is_num(v.value):
                raise SignalError(line, f"a loop range needs numbers, got {_show_type(v)}")
            nums.append(v.value)
        start, step, stop = nums
        if step == 0:
            raise SignalError(line, "a loop's step can't be 0")
        if name in ctx["vars"]:
            raise SignalError(line, f"{name} is already a variable")
        span = (stop - start) / step
        count = 0 if span < -1e-9 else int(math.floor(span + 1e-9)) + 1
        if count > _LOOP_MAX:
            raise SignalError(line, f"the loop would run {count} times; the most is {_LOOP_MAX}")
        kind = "int" if all(type(n) is int for n in nums) else "float"
        try:
            for i in range(count):
                ctx["vars"][name] = (_SV(start + i * step, kind, f"line {line}: {name}"), [])
                yield from self.block(body)
        finally:
            ctx["vars"].pop(name, None)

    def _seconds(self, expr, line, word, floor):
        v = _eval(expr, line, self.ctx)
        if not _is_num(v.value) or v.value < floor or (floor and v.value == floor):
            raise SignalError(line, f"{word} needs a number of seconds{' above 0' if floor else ''}, got {_show_value(v)}")
        return v.value

    def _when(self, nd):
        _, line, cond, within, by, text, body = nd
        seq, ctx = self.seq, self.ctx
        limits = []
        if by is not None:
            s = self._seconds(by, line, "by", 0)
            limits.append((seq.t0 + s, f"by {s:g} s from the start"))
        if within is not None:
            s = self._seconds(within, line, "within", 0)
            limits.append((seq.now + s, f"within {s:g} s"))
        seq.event("when", line, text=text)
        while True:
            seq.check_runs()
            note = ""
            try:
                c = _eval(cond, line, ctx)
            except _Pending as e:
                c, note = None, str(e).split(": ", 1)[-1]
            if c is not None:
                if type(c.value) is not bool:
                    raise SignalError(line, f"the condition is {_show_type(c)}, not a bool")
                if c.value:
                    break
            late = [why for t, why in limits if seq.now > t]
            if late:
                raise _Stop("deadline", f"line {line}: the condition wasn't true {late[0]}" + (f" ({note})" if note else ""), line)
            seq.waiting("when", line, text.removeprefix("when ").strip(), note)
            yield
        seq.event("when_true", line)
        yield from self.block(body)

    def _run(self, nd):
        _, line, point = nd
        seq, host = self.seq, self.ctx["host"]
        point = _point_str(point, line, self.ctx)
        inputs = self.pending.pop(point, {})
        for k in [k for k in self.lines if k[0] == point]:
            del self.lines[k]
        if not hasattr(host, "run"):
            raise SignalError(line, "this host can't start runs")
        if isinstance(getattr(host, "warp", None), dict):      # celerity(module, n) warps what the module writes
            base, now = self._celerity(point, True), self._celerity(point)
            host.warp.pop(point, None)
            if base is not None and now is not None and base != now:
                host.warp[point] = base / now
        if isinstance(getattr(host, "celerity", None), dict):  # SIGNET_CELERITY
            host.celerity[point] = self._celerity(point)
        try:
            host.run(point, inputs)
        except (LookupError, RuntimeError) as err:
            raise SignalError(line, str(err.args[0] if err.args else err))
        seq.started(point, line, inputs)
        state = getattr(host, "state", None)
        while state is not None:
            seq.check_runs()
            if state(point) in ("running", "complete", "failed", "broken"):
                break
            seq.waiting("run", line, f"RUN on point {point}", "")
            yield
        seq.event("run_started", line, point=point)

    def _delay(self, nd):
        _, line, seconds = nd
        seq = self.seq
        s = self._seconds(seconds, line, "delay", -1)
        until = seq.now + s
        seq.event("delay", line, seconds=s)
        while seq.now < until:
            seq.check_runs()
            seq.waiting("delay", line, f"delay({s:g})", "")
            yield

    def _escape(self, nd):
        _, line, point, seconds = nd
        seq, host = self.seq, self.ctx["host"]
        point = _point_str(point, line, self.ctx)
        limit = None if seconds is None else self._seconds(seconds, line, "escape", 0)
        until = None if limit is None else seq.now + limit
        while True:
            seq.check_runs()
            st = host.state(point) if hasattr(host, "state") else "none"
            if st == "complete":
                raise _Done("escape", line)
            if st in ("failed", "broken"):
                raise _Stop("run_failed", f"line {line}: point {point} {st}", line)
            if until is not None and seq.now > until:
                raise _Stop("deadline", f"line {line}: point {point} hadn't finished {limit:g} s after escape", line)
            seq.waiting("escape", line, f"point {point} to end", "")
            yield


Status = namedtuple("Status", "state reason kind line events")
Status.__doc__ = """After step(): state waiting/finished/broken; kind is what it waits on or how it ended."""


class Sequence:
    """Signet code that runs other points in order, waiting for conditions. The caller owns threads, processes
    and the clock: call step(now) about every second and when a run ends, until its state isn't "waiting".
    Events (seq.log, Status.events) are {"t": seconds since start, "event", "line", ...}."""

    def __init__(self, code, point, host, module=None, now=None):
        self.prog = parse_signals(code)
        self.point = None if point is None else str(point)
        self.host, self.module = host, module
        self.points = _uses(self.prog, self.point)
        self.t0 = self.now = now
        self.log, self._new = [], []
        self.status = Status("waiting", "", "", None, [])
        self._watch = {} if self.point is None else {self.point: None}   # point -> line of its run()
        self._wait = ("", None, "", "")
        self._lock = threading.RLock()
        self._exec = _Exec(host, module, self, lazy=True)
        self._exec.root = self.prog
        self._gen = self._exec.block(self.prog)

    def event(self, name, line=None, **fields):
        t = 0.0 if self.t0 is None or self.now is None else round(self.now - self.t0, 3)
        ev = {"t": t, "event": name, "line": line, **fields}
        self.log.append(ev)
        self._new.append(ev)

    def say(self, text, line):
        self.event("echo", line, text=text)
        if hasattr(self.host, "echo"):
            self.host.echo(text)

    def waiting(self, kind, line, text, note):
        self._wait = (kind, line, text, note)

    def started(self, point, line, inputs):
        self._watch[point] = line
        self.event("run", line, point=point, inputs={k: {"type": v["type"], "source": v["source"], "value": _short(v["value"])}
                                                     for k, v in inputs.items()})

    def check_runs(self):
        # A run the sequence started that fails or breaks breaks the sequence.
        state = getattr(self.host, "state", None)
        for point, line in list(self._watch.items()) if state else ():
            st = state(point)
            if st in ("failed", "broken"):
                raise _Stop("run_failed", (f"line {line}: " if line else "") + f"point {point} {st}", line)

    def step(self, now) -> Status:
        with self._lock:
            if self.status.state != "waiting":
                return self.status._replace(events=[])
            self.now = now
            if self.t0 is None:
                self.t0 = now
            self._new = []
            if not self.log:
                self.event("start", None, point=self.point)
            try:
                self.check_runs()
                next(self._gen)
            except StopIteration:
                self._end("finished", "end")
            except _Done as d:
                self._end("finished", d.kind, "", d.line)
            except Break as b:
                self._end("broken", "break", str(b), b.line)
            except _Stop as s:
                self._end("broken", s.kind, s.reason, s.line)
            except SignalError as e:
                self._end("broken", "error", str(e), e.line)
            except Exception as e:      # a host fault must not leave runs going with no sequence
                self._end("broken", "error", f"internal error: {e}")
            else:
                kind, line, text, note = self._wait
                reason = f"line {line}: waiting for {text}" + (f" ({note})" if note else "")
                self.status = Status("waiting", reason, kind, line, list(self._new))
            return self.status

    def break_(self, now=None, reason="broken from outside") -> Status:
        with self._lock:
            if self.status.state != "waiting":
                return self.status._replace(events=[])
            if now is not None:
                self.now = now
                if self.t0 is None:
                    self.t0 = now
            self._new = []
            self._end("broken", "break", reason)
            return self.status

    def _end(self, state, kind, reason="", line=None):
        if state == "broken":
            if hasattr(self.host, "break_runs"):
                try:
                    self.host.break_runs()
                except Exception as e:
                    self.event("error", None, message=f"break_runs failed: {e}")
        else:
            for target in self._exec.pending:
                self.say(f"connections to {target} were never used: no run({target}) after them", None)
        self.event("finish" if state == "finished" else "break", line, kind=kind, reason=reason)
        self.status = Status(state, reason, kind, line, list(self._new))
        self._gen.close()


def evaluate(code: str, module, host, modules=None) -> dict:
    """A point's own code run against a host: the inputs of `module`, {port: {value, type, source}}.
    Other modules' connections and sequence statements are skipped. Raises ValueError or Break."""
    if module is None:
        raise ValueError("evaluate needs the module being run; a plain folder runs code with Sequence")
    prog = parse_signals(code)
    connects = [(nd[1], nd[4]) for nd in _walk(prog) if nd[0] == "connect" and nd[4] is not None]
    connects += [(nd[1], it[1]) for nd in _walk(prog) if nd[0] == "route" and nd[2] == "exit" for it in nd[4] if it[1] is not None]
    if modules is not None:
        stems = [os.path.splitext(m)[0] for m in modules]
        bad = [f"line {ln}: {m} isn't registered for this point" for ln, m in connects if m not in stems]
        if bad:
            raise ValueError("\n".join(bad))
        if any(m == module for _, m in connects) and stems.count(module) > 1:
            raise ValueError(f"two registered modules are named {module}; register only one")
    if any(m == module for _, m in connects) and not _STEM.match(module):
        raise ValueError(f"{module} can't use signals: its name must be letters, digits, _ and -")
    ex = _Exec(host, module, lazy=any(nd[0] in _SEQ_KINDS for nd in _walk(prog)))
    try:
        for _ in ex.block(prog):
            pass
    except SignalError as e:
        raise ValueError(str(e))
    return ex.pending.get(module, {})


def deliveries(code: str, point, host) -> dict:
    """What a point's code gives another point's module: connect(x, 20:volts) and route(x, exit, [20:volts]),
    as {port: {value, type, source}} for `point`. Raises ValueError or Break."""
    prog = parse_signals(code)
    ex = _Exec(host, None, lazy=False)
    ex.points_only = True
    try:
        for _ in ex.block(prog):
            pass
    except SignalError as e:
        raise ValueError(str(e))
    return ex.pending.get(str(point), {})


class _ModuleHost:
    """What a module written in Signet sees: no live signals, no other points; echo goes to its output."""

    def __init__(self, echo):
        self.echo = echo

    def resolve(self, text):
        raise LookupError("a module has no live signals: read its inputs by name")

    def point_param(self, point, name):
        raise LookupError("a module has no point parameters: read its inputs by name")

    def param(self, name):
        raise LookupError("a module has no parameters: read its inputs by name")


def run_module_code(code: str, inputs: dict, head: str, echo=print) -> list:
    """Run a module written in Signet. `inputs` is {port: {value, type, source}}; each is a variable of the
    same name. `output(<name>, <value>)` writes <head><name>.sig (head is "<prefix>-<module>."), and
    echo(...) goes to `echo`. Returns the output names written. Raises ValueError (listing bad lines, or
    the first error) or Break; no output is kept if the code stops."""
    prog = parse_signals(code, inputs)
    bad = [f"line {nd[1]}: {nd[0]} isn't used in a module" for nd in _walk(prog)
           if nd[0] == "connect" or nd[0] == "route" or nd[0] in _SEQ_KINDS]
    if bad:
        raise ValueError("\n".join(bad))
    ex = _Exec(_ModuleHost(echo), None)
    for port, e in inputs.items():
        v = e["value"]
        if e.get("type") == "hex" and type(v) is int:
            v = Hex(v)
        v = _bits_from(str(e.get("type") or ""), v)          # as source_value reads a .sig; a float NaN stays None
        ex.ctx["vars"][port] = (_SV(v, e.get("type") or infer_type(v), e.get("source", "")), [])
    done = {}

    def out(name, sv, line):
        if not _OUTNAME.match(name) or name in _RESERVED_PORTS:
            raise SignalError(line, f"{name!r} can't be an output name")
        if name in done:
            raise SignalError(line, f"output {name} is written twice (lines {done[name]} and {line})")
        if sv.file:
            raise SignalError(line, f"output {name}: a file can't be an output value")
        done[name] = line
        sig = {"value": _denan(sv.value)}
        if sv.type or infer_type(sv.value):
            sig["type"] = sv.type or infer_type(sv.value)
        pending[name] = sig

    pending = {}
    ex.ctx["out"] = out
    try:
        for _ in ex.block(prog):
            pass
    except SignalError as e:
        raise ValueError(str(e))
    for name, sig in pending.items():       # written only when the whole run went well
        path = f"{head}{name}.sig"
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(json.dumps(sig, ensure_ascii=False, allow_nan=False) + "\n")
        os.replace(path + ".tmp", path)
    return list(pending)


def _pshow(p):
    return "expr" if isinstance(p, tuple) else p


def connections(code: str, points: bool = False) -> list:
    """Every connect() in the code, without running it: [{line, module, port, types, refs, constants, buses,
    conditional, point, stepped, sync, status}]; sync is True when sync(...) comes just before it; status lists the points whose
    status (10:status!) it passes on. Stepped refs reach the connect only from a later line of its loop, so
    from the pass before. Cross-point connects (module "") only with points=True. Raises ValueError."""
    prog = parse_signals(code)
    names, out, subs, ahead = {}, [], {}, set()
    def name(n, e):
        ahead.discard((n, id(e)))
        if e not in names.setdefault(n, []):
            names[n].append(e)
    def collect(nodes):     # A loop's sets reach its earlier connects on the next pass
        for nd in nodes:
            if nd[0] in ("let", "set"):
                n, e = (nd[3], nd[4]) if nd[0] == "let" else (nd[2], nd[3])
                if e not in names.setdefault(n, []):
                    names[n].append(e)
                    ahead.add((n, id(e)))
            elif nd[0] == "if":
                collect(nd[3]); collect(nd[4] or [])
            elif nd[0] == "for":
                collect(nd[6])
    def walk(nodes, cond):
        for i, nd in enumerate(nodes):
            synced = i > 0 and nodes[i - 1][0] == "sync"
            if nd[0] == "subprocess":
                subs[nd[2]] = nd
            elif nd[0] == "callstmt":
                d = subs[nd[2]]
                for (_, p), a in zip(d[3], nd[3]):
                    names.setdefault(p, []).append(a)
                walk(d[6], True)
            elif nd[0] == "let":
                name(nd[3], nd[4])
            elif nd[0] == "set":
                name(nd[2], nd[3])
            elif nd[0] == "if":
                walk(nd[3], True)
                walk(nd[4] or [], True)
            elif nd[0] in ("when", "for"):
                if nd[0] == "for":
                    collect(nd[6])
                walk(nd[6], True)
            elif nd[0] == "connect" and (nd[4] is not None or points):
                refs, consts, buses = _expr_sources(nd[2], names)
                now = _expr_sources(nd[2], {n: [e for e in es if (n, id(e)) not in ahead] for n, es in names.items()})[0]
                out.append({"line": nd[1], "module": nd[4] or "", "port": nd[5], "types": nd[3], "refs": refs,
                            "constants": consts, "buses": buses, "conditional": cond, "point": _pshow(nd[6]),
                            "stepped": [r for r in refs if r not in now], "sync": synced, "status": _status_points(refs)})
            elif nd[0] == "route" and nd[2] == "exit":
                refs, consts, buses = _expr_sources(nd[3], names)
                for words, mod, port, point in nd[4]:
                    if mod is not None or points:
                        out.append({"line": nd[1], "module": mod or "", "port": port, "types": words, "refs": refs,
                                    "constants": consts, "buses": buses, "conditional": cond, "point": _pshow(point), "sync": synced,
                                    "status": _status_points(refs)})
    walk(prog, False)
    return out


def _status_points(refs) -> list:
    """The points whose status a connect passes on (10:status!): an operator's verdict, not a module's output."""
    return [r.split(":")[0] for r in refs if re.fullmatch(r"[A-Za-z0-9_-]+:status\.sig", r)]


_PROVENANCE = ("origin", "generated", "hash", "inputs", "module", "signet", "warp")


def provenance(inputs=None, module_file=None) -> dict:
    """What a stamp records about the run that made a Signal: each input's value hash and what it was
    worked out from, the module file's hash, and the Signet version."""
    out = {"signet": VERSION}
    if inputs is not None:
        out["inputs"] = {port: {"value": hashlib.sha256(_canonical({"value": _denan(e.get("value")), "type": e.get("type")}).encode()).hexdigest(),
                                "sources": dict(e.get("sources") or {}), **({"warp": e["warp"]} if "warp" in e else {})}
                         for port, e in inputs.items()}
    if module_file:
        out["module"] = {"file": os.path.basename(module_file), "sha256": _file_hash(module_file)[len("sha256:"):]}
    return out


def stamp(prefix: str, module: str, written, origin: str, inputs=None, module_file=None, warp=None) -> dict:
    """After a run that ended well: stamp the .sig files the module wrote (named <prefix>-<module>.<port>.sig,
    or <module>.<port>.sig with no prefix) and delete its older ones that it didn't rewrite.
    `origin` is put before "<module>.<port>" in each stamp; `inputs` (the run's inputs) and `module_file`
    are recorded for lineage; `warp`, the factor a celerity override stretched its outputs by, for proper.
    {"stamped", "deleted", "errors"}."""
    prov = provenance(inputs, module_file)
    if warp not in (None, 1, 1.0):
        prov["warp"] = warp
    head = f"{prefix}-{module}." if prefix else f"{module}."
    pat = re.compile(r"^" + re.escape(head) + r"([A-Za-z_][A-Za-z0-9_]*)\.sig$")
    out = {"stamped": [], "deleted": [], "errors": []}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mine = [n for n in written if pat.match(n)]
    for n in mine:
        try:
            if os.path.getsize(n) > _SIG_MAX:
                raise ValueError("is over 200 MB")
            with open(n, encoding="utf-8") as f:
                obj = json.load(f)       # Python's json reads a bare NaN
            if not isinstance(obj, dict) or "value" not in obj:
                raise ValueError("isn't a JSON object with a value")
        except (UnicodeDecodeError, json.JSONDecodeError):
            out["errors"].append(f"{n}: is not valid JSON")
            continue
        except (OSError, ValueError) as e:
            out["errors"].append(f"{n}: {e.strerror if isinstance(e, OSError) else e}")
            continue
        obj = {k: _denan(v) for k, v in obj.items() if k not in _PROVENANCE}
        if obj.get("type") is not None and not isinstance(obj["type"], str):
            obj["type"] = str(obj["type"])
        obj["origin"] = f"{origin}{module}.{pat.match(n).group(1)}"
        obj["generated"] = now
        obj.update(prov)
        obj["hash"] = _sig_hash(obj)
        tmp = n + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        os.replace(tmp, n)
        out["stamped"].append(n)
    try:
        names = os.listdir(os.getcwd())
    except OSError:
        names = []
    for n in sorted(names):
        if pat.match(n) and n not in mine:
            try:
                os.remove(n)
                out["deleted"].append(n)
            except OSError as e:
                out["errors"].append(f"{n}: can't delete ({e.strerror})")
    return out


def _sig_index(folder: str) -> dict:
    """{stamp hash: file name} of the stamped Signals in a folder."""
    out = {}
    for n in sorted(os.listdir(folder)):
        if n.endswith(".sig"):
            try:
                out[read_sig(os.path.join(folder, n))["hash"]] = n
            except ValueError:
                pass
    return out


def _edited(path: str) -> bool:
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        return isinstance(obj, dict) and bool(obj.get("hash")) and obj["hash"] != _sig_hash(obj)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False


def _bang(name: str) -> str:
    """A Signal's name as code writes it: name! for name.sig."""
    return name[:-4] + "!" if name.endswith(".sig") else name


def lineage(path: str, folder: str = ".", module_dirs=()) -> list:
    """The chain that made a Signal, as lines of text: each Signal checked against its stamp, the module that
    wrote it checked against the hash it had then, and each input followed back to the Signals, files and
    parameters it came from."""
    index = _sig_index(folder)
    lines, seen = [], set()

    def walk(name, depth, want=None):
        pad = "  " * depth
        full = os.path.join(folder, name)
        if depth > 32:
            lines.append(pad + f"{_bang(name)}: too deep to follow")
            return
        try:
            obj = read_sig(full)
        except ValueError as e:
            if want and want in index:
                name, full = index[want], os.path.join(folder, index[want])
                obj = read_sig(full)
            else:
                lines.append(pad + f"{_bang(name)}: " + ("missing" if not os.path.isfile(full) else
                                                  "edited after it was stamped" if _edited(full) else str(e)))
                return
        if want and obj["hash"] != want:
            if want in index:          # the one that was used is still here under another name
                return walk(index[want], depth, want)
            lines.append(pad + f"{_bang(name)}: replaced by a later run; the one used ({want[:12]}) is gone")
            return
        shown = _show_value(_SV(_bits_from(str(obj.get("type") or ""), obj["value"]), str(obj.get("type") or "")))
        if len(shown) > 60:
            shown = shown[:57] + "..."
        lines.append(pad + f"{_bang(name)} = {shown}  {obj.get('type') or ''}  made by {obj.get('origin', '?')} at {obj.get('generated', '?')}, stamp ok"
                     + (f", celerity warp x{obj['warp']:g}" if isinstance(obj.get("warp"), (int, float)) else ""))
        if obj["hash"] in seen:
            lines.append(pad + "  (shown above)")
            return
        seen.add(obj["hash"])
        mod = obj.get("module")
        if isinstance(mod, dict) and mod.get("file"):
            now = next((h for h in (_file_hash(os.path.join(d, mod["file"])) for d in (folder, *module_dirs)) if h), "")
            state = "unchanged" if now == "sha256:" + str(mod.get("sha256")) else "missing" if not now else "changed since"
            lines.append(pad + f"  module {mod['file']} ({state})")
        if "inputs" not in obj:
            lines.append(pad + "  (stamped without a record of its inputs)")
            return
        if not obj["inputs"]:
            lines.append(pad + "  no inputs")
        for port, entry in obj["inputs"].items():
            srcs = (entry or {}).get("sources") or {}
            if "warp" in (entry or {}):
                k = entry["warp"]
                lines.append(pad + f"  {port}: " + (f"synced, x{k:g}" if isinstance(k, (int, float)) else "through warp() of its own"))
            if not srcs:
                lines.append(pad + f"  {port} <- written in the code")
            for ref, h in srcs.items():
                if "$" in ref:
                    lines.append(pad + f"  {port} <- {ref} = {h}")
                elif h is None:
                    lines.append(pad + f"  {port} <- {_bang(ref)} (a stream still being written: not checked)")
                elif str(h).startswith("sha256:"):
                    now = _file_hash(os.path.join(folder, ref))
                    lines.append(pad + f"  {port} <- file {ref} ({'unchanged' if now == h else 'missing' if not now else 'changed since'})")
                elif not h:
                    lines.append(pad + f"  {port} <- {_bang(ref)} (not stamped)")
                else:
                    lines.append(pad + f"  {port} <-")
                    walk(ref, depth + 2, h)

    walk(path, 0)
    return lines


def _flat_tok(s: str) -> str:
    """A text as one space-free token (backslash, space, tab, newline and return escaped; empty is \\e)."""
    if s == "":
        return "\\e"
    return s.replace("\\", "\\\\").replace(" ", "\\s").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def _flat_item(v, as_float=False) -> str:
    if v is None:
        return "nan"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return _flat_tok(v)
    return repr(float(v)) if as_float or isinstance(v, float) else str(int(v))


def _grid_toks(v: dict, kind: str) -> list:
    """A matrix, tensor or tessar as flat tokens: per axis name, n, coords; the cells (a complex one's as re im); the
    regions (count, then id, n, indices); each axis' units; the lattice and its parity."""
    toks = []
    for a in v["axes"]:
        toks += [_flat_tok(a["name"].lower()), str(len(a["coords"]))] + [_flat_item(c, True) for c in a["coords"]]
    cells = _tess_cells(v)[1]
    toks += [_flat_item(c, True) for c in cells] if kind == "float" else \
        [_flat_item(None if c is None else x, True) for c in cells for x in ((c.real, c.imag) if c is not None else (0, 0))]
    regions = v.get("regions", [])
    toks.append(str(len(regions)))
    for g in regions:
        toks += [_flat_tok(g["id"]), str(len(g["cells"]))] + [str(x) for c in g["cells"] for x in c]
    m = v.get("lattice") or {"type": f"Z{len(v['axes'])}"}
    return toks + [_flat_tok(a.get("units", "")) for a in v["axes"]] + [m["type"], str(m.get("parity", 0))]


def _flat_shape(t: str, v):
    """(shape, tokens) for one input in the plain-text form the C++, Rust, Ada and Fortran helpers read."""
    w = t.split("::")
    if w and w[-1] == "num" and isinstance(v, dict):
        w = w[:-1] + ["complex"]
    if w == ["hypercomplex"]:
        w = (infer_type(v) or "float").split("::")
    if w == ["quaternion"] and _quat_depth(v) == 0:
        return "q", [_flat_item(v[k], True) for k in _QPARTS]
    if w == ["vector", "quaternion"] and _quat_depth(v) == 1:
        return "vq", [_flat_item(e, True) for q in zip(*(v[k] for k in _QPARTS)) for e in q]
    scalars = ("int", "float", "real", "num", "hex", "bool", "text")
    if w[0] == "range" and isinstance(v, dict):         # read as a pair: lo, hi
        return "v", [_flat_item(v["lo"], w[1:] != ["int"]), _flat_item(v["hi"], w[1:] != ["int"])]
    if w[0] == "stream" and isinstance(v, dict) and isinstance(v.get("stream"), list):
        return "st", [_flat_tok(str(p)) for p in v["stream"]]
    if w[0] == "bits" and isinstance(v, int) and type(v) is not bool:
        return "s", [str(v)]
    if len(w) == 1 and w[0] in scalars and not isinstance(v, (list, dict)):
        return "s", [_flat_item(v, w[0] == "float")]
    if w == ["complex"] and isinstance(v, dict) and not isinstance(v["re"], list):
        return "c", [_flat_item(v["re"], True), _flat_item(v["im"], True)]
    if w[0] == "vector" and w[1:] == ["complex"] and isinstance(v, dict) and isinstance(v["re"], list) \
            and not any(isinstance(e, list) for e in v["re"]):
        return "vc", [_flat_item(e, True) for p in zip(v["re"], v["im"]) for e in p]
    if w[0] == "vector" and len(w) == 2 and w[1] in scalars and isinstance(v, list) and not any(isinstance(e, list) for e in v):
        return "v", [_flat_item(e, w[1] == "float") for e in v]
    if w[0] == "series" and len(w) == 3 and w[2] in ("float", "complex", "quaternion") and isinstance(v, dict) and series_parts(v):
        x = _series_x(v)
        vals = v["values"]
        if w[2] == "quaternion":
            return "xq", [w[1], str(len(x))] + [_flat_item(e, True) for e in x] + \
                [_flat_item(e, True) for q in zip(*(vals[k] for k in _QPARTS)) for e in q]
        if w[2] == "float":
            return "xs", [w[1], str(len(x))] + [_flat_item(e, True) for e in x] + [_flat_item(e, True) for e in vals]
        return "xc", [w[1], str(len(x))] + [_flat_item(e, True) for e in x] + \
            [_flat_item(e, True) for p in zip(vals["re"], vals["im"]) for e in p]
    p = series_parts(v) if w[0] == "series" and isinstance(v, dict) else None
    if p and p[1] not in _SCALAR_KINDS:            # a series of vectors (xv, xvc, xvq) or of named arrays (xts, xtc ...)
        x, vals, k = _series_x(v), v["values"], p[1].split("::")
        head = [p[0], str(len(x))]
        if k[0] == "vector":
            rows = _split_samples(vals)
            m = len(rows[0] if isinstance(rows[0], list) else next(iter(rows[0].values()))) if rows else 0
            parts = ("re", "im") if k[1] == "complex" else _QPARTS if k[1] == "quaternion" else None
            flat = [e for r in rows for e in (r if not parts else (r[q][i] for i in range(m) for q in parts))]
            return {"float": "xv", "complex": "xvc", "quaternion": "xvq"}[k[1]], \
                head + [str(m)] + [_flat_item(e, True) for e in x] + [_flat_item(e, True) for e in flat]
        toks = head + [_flat_item(e, True) for e in x]
        for g in vals:
            toks += _grid_toks(g, k[1])
        tag = "" if k[0] == "tessar" else str(_WORD_RANK[k[0]])
        return ("xts" if k[1] == "float" else "xtc") + tag, toks
    t = _tessar_parts(v) if w[0] in _WORD_RANK else None
    kind = t[1] if t and len(t[0]) == _WORD_RANK[w[0]] else ""
    if kind and (w[1:] in ([], ["num"], ["hypercomplex"]) or w[1:] in (["float"], ["real"]) and kind == "float"
                 or w[1:] == ["complex"] and kind == "complex"):
        tag = "" if len(t[0]) == 4 else str(len(t[0]))       # ts, tc: a tessar; ts2, tc3: a matrix, a tensor
        return ("ts" if kind == "float" else "tc") + tag, _grid_toks(v, kind)
    return "json", [_flat_tok(json.dumps(v, ensure_ascii=False, separators=(",", ":")))]


def flat_inputs(inputs: dict) -> str:
    """The run's inputs as plain text, one line per input: name, type, shape, data (tab separated).
    Shapes: s scalar, c complex, q quaternion (w x y z), v vector, vc complex vector, vq quaternion vector,
    xs real series, xc complex series, xq quaternion series (domain, n, x..., values...), xv, xvc, xvq series of
    vectors (domain, n, m, x..., then n vectors of m values), xts, xtc series of tessars (xts2, xtc3 ... of matrices
    and tensors: domain, n, x..., then each as a ts or tc, units and lattice included), st stream (the .sig
    files it is read from), ts real tessar (per axis: name, n, coords...; the cells, axis 0 outermost; then the
    regions: their count, and per region id, n, i j k l...; then each axis' units and the lattice, Z4 or D4, and
    its parity), tc complex tessar (the same, each cell re im), json (anything else: the JSON text).
    Data tokens are separated by spaces; null is nan."""
    lines = []
    for name, obj in inputs.items():
        v = obj.get("value")
        t = str(obj.get("type") or infer_type(v) or "")
        shape, toks = _flat_shape(t, v)
        if t.startswith("bits::"):            # the compiled languages read bits as an int, a range as two values
            t = "int"
        elif t.startswith("range::"):
            t = "vector::int" if t == "range::int" else "vector::float"
        lines.append("\t".join((name, t or "json", shape, " ".join(toks))))
        if t == "bus" and isinstance(v, dict):    # each field too, as <port>.<field>, for signet::Bus
            lines += flat_inputs({f"{name}.{k}": e for k, e in v.items() if isinstance(e, dict)}).splitlines()
    return "\n".join(lines) + "\n" if lines else ""


def _flat_path(path: str) -> str:
    return (path[:-5] if path.endswith(".json") else path) + ".txt"


def write_inputs(path: str, inputs: dict) -> None:
    """The run's .inputs.json, and beside it .inputs.txt for the compiled languages; with no inputs,
    stale ones are removed."""
    flat = _flat_path(path)
    if inputs:
        for p, text in ((path, json.dumps(inputs, ensure_ascii=False, indent=1) + "\n"), (flat, flat_inputs(inputs))):
            with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            os.replace(p + ".tmp", p)
    else:
        for p in (path, flat):
            if os.path.isfile(p):
                os.remove(p)


def module_env(env: dict, prefix: str, module: str, inputs_path: str = "", celerity=None) -> dict:
    """A module's environment: SIGNET_PREFIX, SIGNET_MODULE, SIGNET_SIGNALS_IN (and the STARFIRE_ names
    for older modules), SIGNET_CELERITY when it has one, with the helpers in front of PYTHONPATH and JULIA_LOAD_PATH."""
    env = dict(env)
    if celerity is None:
        env.pop("SIGNET_CELERITY", None)
    else:
        env["SIGNET_CELERITY"] = repr(float(celerity))
    for p in ("SIGNET_", "STARFIRE_"):
        env[p + "PREFIX"], env[p + "MODULE"] = prefix, module
        if inputs_path:
            env[p + "SIGNALS_IN"] = inputs_path
            env[p + "SIGNALS_TXT"] = _flat_path(inputs_path)
        else:
            env.pop(p + "SIGNALS_IN", None)
            env.pop(p + "SIGNALS_TXT", None)
    helpers = helper_dir()
    if helpers:
        env["SIGNET_HELPERS"] = helpers
        for var in ("CPLUS_INCLUDE_PATH", "C_INCLUDE_PATH"):    # #include <signet.hpp> in a build of your own
            env[var] = helpers + (os.pathsep + env[var] if env.get(var) else "")
        for var in ("PYTHONPATH", "JULIA_LOAD_PATH"):
            old = env.get(var)
            # JULIA_LOAD_PATH keeps a trailing separator so Julia's default paths still apply.
            env[var] = helpers + os.pathsep + old if old else helpers + (os.pathsep if var == "JULIA_LOAD_PATH" else "")
    return env


# Module helpers: `from signet import signals` (Python) and `using Signet: signals` (Julia).
_PY_HELPER = r'''# signet:  SIGNALS FOR MODULES; put on PYTHONPATH by Signet or Starfire
import collections, json, math, os, re, time

__all__ = ["signals", "Series", "Matrix", "Tensor", "Tessar", "Bus", "Stream", "Quaternion"]
_PORT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_WORDS = {"int", "float", "num", "bool", "text", "complex", "vector", "series", "bus", "stream", "tuple", "bits", "range",
          "quaternion", "hypercomplex", "tessar", "matrix", "tensor"}
_QPARTS = ("w", "x", "y", "z")
_RANK_WORD = {2: "matrix", 3: "tensor", 4: "tessar"}


class Quaternion(collections.namedtuple("Quaternion", _QPARTS)):
    """w + xi + yj + zk, with Hamilton's product; a real or complex number promotes."""
    __slots__ = ()

    @classmethod
    def of(cls, q):
        if isinstance(q, cls):
            return q
        c = complex(q)
        return cls(c.real, c.imag, 0.0, 0.0)

    def __add__(a, b):
        b = Quaternion.of(b)
        return Quaternion(a.w + b.w, a.x + b.x, a.y + b.y, a.z + b.z)
    __radd__ = __add__

    def __neg__(a):
        return Quaternion(-a.w, -a.x, -a.y, -a.z)

    def __sub__(a, b):
        return a + -Quaternion.of(b)

    def __rsub__(a, b):
        return Quaternion.of(b) + -a

    def __mul__(a, b):
        b = Quaternion.of(b)
        return Quaternion(a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z, a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
                          a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x, a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w)

    def __rmul__(a, b):
        return Quaternion.of(b) * a

    def __abs__(a):
        return math.sqrt(a.w * a.w + a.x * a.x + a.y * a.y + a.z * a.z)

    def conjugate(a):
        return Quaternion(a.w, -a.x, -a.y, -a.z)

    def __truediv__(a, b):             # a times the inverse of b
        b = Quaternion.of(b)
        n = b.w * b.w + b.x * b.x + b.y * b.y + b.z * b.z
        return a * Quaternion(b.w / n, -b.x / n, -b.y / n, -b.z / n)

    def __rtruediv__(a, b):
        return Quaternion.of(b) / a


def _env(key):
    for name in ("SIGNET_" + key, "STARFIRE_" + key):
        if name in os.environ:
            return os.environ[name]
    raise RuntimeError(f"SIGNET_{key} is not set (run from Signet or Starfire)")


def celerity():
    """This run's celerity (SIGNET_CELERITY): steps per unit of domain, or None when nothing sets one."""
    v = os.environ.get("SIGNET_CELERITY")
    return float(v) if v else None


class Series:
    """Values against an axis. Read: x is always the full axis; start/step are None for an explicit one."""

    def __init__(self, values, domain, x=None, start=None, step=None):
        if not isinstance(domain, str) or not _PORT.match(domain) or domain.lower() in _WORDS:
            raise ValueError(f"bad series domain {domain!r}")
        values = _plain(values)
        if (x is None) == (start is None and step is None) and not (x is None and start is None and step is None):
            raise ValueError("give a series x, or start and step, not both")
        if x is None and start is None and step is None:
            if not values or not all(isinstance(v, complex) for v in values):
                raise ValueError("a series needs x, or start and step (or a complex vector z = x + iy)")
            x, values = [v.real for v in values], [v.imag for v in values]
        if x is not None:
            x = [float(e) for e in _plain(x)]
            if len(x) != len(values):
                raise ValueError("series x and values differ in length")
        elif step == 0 or start is None or step is None:
            raise ValueError("a series needs start and a non-zero step")
        if values and any(isinstance(v, (_Grid, list)) for v in values):    # vectors or named arrays: one shape
            one = lambda v: (type(v), tuple(v.names), v.shape) if isinstance(v, _Grid) else (list, len(v)) if isinstance(v, list) else (type(v),)
            if len({one(v) for v in values}) != 1:
                raise ValueError("a series' samples must all be vectors of one length, or named arrays of one shape")
            n = len(values) * (math.prod(values[0].shape) if isinstance(values[0], _Grid) else len(values[0]))
            if n > 4_000_000:
                raise ValueError(f"a series holds at most 4,000,000 numbers, got {n:,}")
        self.domain, self.values, self.start, self.step = domain.lower(), values, start, step
        self.x = x if x is not None else [start + i * step for i in range(len(values))]
        self._explicit = x is not None

    def _json(self):
        d = {"domain": self.domain, "values": _out(self.values)}
        if self._explicit:
            d["x"] = self.x
        else:
            d["start"], d["step"] = self.start, self.step
        return d

    def __repr__(self):
        return f"Series(domain={self.domain!r}, n={len(self.values)})"


def _flat(a, r):
    return a if r == 1 else [x for p in a for x in _flat(p, r - 1)]


class _Grid:
    """A dense array with named axes, the first its domain: a Matrix (2 axes), Tensor (3) or Tessar (4), as
    values[i][j]..., None or NaN an empty cell. axes: (name, coords) or (name, coords, units), or dicts with those keys,
    one per axis. A numpy array keeps its axis order. regions: optional {id: [(i, j, ...), ...]}, the occupied cells each
    region holds (from 0; a cell in one region only). lattice (a tessar's only): optional {"type": "D4", "parity": 0 or 1}:
    only cells whose index sum has that parity may be occupied."""
    RANK = 4

    def __init__(self, values, axes, regions=None, lattice=None):
        R, word = self.RANK, _RANK_WORD[self.RANK]
        if hasattr(values, "tolist"):
            values = values.tolist()
        self.axes = []
        for a in axes:
            a = dict(a) if isinstance(a, dict) else dict(zip(("name", "coords", "units"), a))
            name = a.get("name")
            if not isinstance(name, str) or not _PORT.match(name) or name.lower() in _WORDS:
                raise ValueError(f"bad {word} axis name {name!r}")
            e = {"name": name.lower(), "coords": [float(c) for c in _plain(a["coords"])]}
            if a.get("units"):
                e["units"] = str(a["units"])
            self.axes.append(e)
        if len(self.axes) != R or len({a["name"] for a in self.axes}) != R:
            raise ValueError(f"a {word} has {('two', 'three', 'four')[R - 2]} axes with different names")
        try:      # plain nested lists of finite floats, ints and None go as they are: a radar frame is 262,144 cells
            plain = all(e is None or (type(e) is float and math.isfinite(e)) or type(e) is int for e in _flat(values, R))
        except TypeError:
            plain = False
        self._js = values if plain and isinstance(values, list) else _out(values)
        self.shape = _real(self._js["re"] if isinstance(self._js, dict) else self._js, R)
        want = tuple(len(a["coords"]) for a in self.axes)
        if self.shape != want:
            raise ValueError(f"{word} values must be {R}-D and shaped like its axes, {want}")
        if lattice and R != 4:
            raise ValueError("only a tessar takes a lattice")
        lat = dict(lattice) if lattice else None
        if lat is not None and not (lat.get("type") in ("Z4", "D4") and set(lat) <= {"type", "parity"}
                                    and ("parity" in lat or lat["type"] == "Z4") and lat.get("parity", 0) in (0, 1)):
            raise ValueError(f"bad lattice {lattice!r}: {{'type': 'D4', 'parity': 0 or 1}} or {{'type': 'Z4'}}")
        d4 = lat is not None and lat["type"] == "D4"
        cells = (math.prod(want) + 1) // 2 if d4 else math.prod(want)    # a D4 tessar counts its lattice cells
        if cells > 16_000_000:
            raise ValueError(f"a {word} holds at most 16,000,000 cells{' on its D4 lattice' if d4 else ''}, got {cells:,}")
        if d4:
            occ = self._js["re"] if isinstance(self._js, dict) else self._js
            bad = next(([i, j, k, m] for i, p in enumerate(occ) for j, q in enumerate(p) for k, r in enumerate(q)
                        for m, e in enumerate(r) if e is not None and (i + j + k + m) % 2 != lat["parity"]), None)
            if bad:
                raise ValueError(f"this tessar is D4 (parity {lat['parity']}) but cell {bad} is occupied")
        self.lattice = lat
        self.values, self.domain = values, self.axes[0]["name"]
        self.names = [a["name"] for a in self.axes]
        self.regions = {}
        for tid, cells in (regions or {}).items():
            cells = [tuple(int(x) for x in c) for c in cells]
            if not isinstance(tid, str) or not _PORT.match(tid) or not cells \
                    or any(len(c) != R or not all(0 <= x < n for x, n in zip(c, want)) for c in cells):
                raise ValueError(f"bad region {tid!r}: a name, and cells ({', '.join('ijkl'[:R])}) inside {want}")
            self.regions[tid] = cells

    def coords(self, axis):
        """An axis' coordinates, by name or index."""
        return self.axes[axis if isinstance(axis, int) else self.names.index(axis.lower())]["coords"]

    def _json(self):
        js = {"axes": self.axes, "values": self._js}
        if self.regions:
            js["regions"] = [{"id": k, "cells": [list(c) for c in v]} for k, v in self.regions.items()]
        if self.lattice:
            js["lattice"] = self.lattice
        return js

    def __repr__(self):
        return f"{type(self).__name__}(axes={self.names}, shape={self.shape}, regions={list(self.regions)})"


class Matrix(_Grid):
    """A dense 2-D array with named axes: values[i][j]. See _Grid."""
    RANK = 2


class Tensor(_Grid):
    """A dense 3-D array with named axes: values[i][j][k]. See _Grid."""
    RANK = 3


class Tessar(_Grid):
    """A dense 4-D array with named axes, the first its domain: values[i][j][k][l]. See _Grid."""
    RANK = 4


class Stream:
    """A stream input. sample() is the latest (t, value), or None before the first; samples() is the window
    (the last samples kept); iterating gives each (t, value) as it arrives, and ends when the module writing it
    has ended. A reader slower than the window misses the samples that fell out of it."""

    def __init__(self, paths):
        self.paths = list(paths)

    @staticmethod
    def _read(path):
        # (window rows, samples ever written, ended)
        try:
            with open(path, encoding="utf-8") as f:
                v = json.load(f)["value"]
            x, vals = v.get("x") or [], v.get("values") or []
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return [], 0, False
        return list(zip(x, _samples_in(vals))), v.get("count", len(x)), bool(v.get("ended"))

    def samples(self):
        return sorted((r for p in self.paths for r in self._read(p)[0]), key=lambda r: r[0])

    def sample(self):
        s = self.samples()
        return s[-1] if s else None

    @property
    def ended(self):
        return all(self._read(p)[2] for p in self.paths)

    def __iter__(self):
        seen, done = {p: 0 for p in self.paths}, set()
        while len(done) < len(self.paths):
            new = []
            for p in self.paths:
                rows, count, ended = self._read(p)
                k = min(count - seen[p], len(rows))
                if k > 0:
                    new += rows[-k:]
                seen[p] = max(seen[p], count)
                if ended:
                    done.add(p)
            yield from sorted(new, key=lambda r: r[0])
            if not new and len(done) < len(self.paths):
                time.sleep(0.02)

    def __repr__(self):
        return f"Stream({', '.join(self.paths)})"


def _sample_out(value):
    # One stream sample as (kind, JSON): a number, a vector of numbers, or a Matrix, Tensor or Tessar
    if getattr(value, "ndim", None) == 0:          # a numpy scalar
        value = value.item()
    if isinstance(value, _Grid):
        js = value._json()
        return f"{_RANK_WORD[value.RANK]}::{'complex' if isinstance(value._js, dict) else 'float'}", js
    if isinstance(value, Quaternion):
        return "quaternion", _out(value)
    if isinstance(value, complex):
        return "complex", _out(value)
    if value is None or isinstance(value, (int, float)) and not isinstance(value, bool):
        return "float", _fin(None if value is None else float(value))
    js = _out(value)
    if isinstance(js, list) and all(e is None or _is_num(e) for e in js):
        return "vector::float", [None if e is None else float(e) for e in js]
    if _cdepth(js) == 1 or _qdepth(js) == 1:
        return "vector::" + ("complex" if "re" in js else "quaternion"), js
    raise TypeError(f"a stream sample is a number, a vector of numbers, or a Matrix, Tensor or Tessar, got {type(value).__name__}")


class _StreamOut:
    """An output stream: write(t, value) adds a sample, which readers see at once. Its .sig keeps the last
    `window` samples, rewritten whole at each write: 1,024 unless given, or as many as fit in 4,000,000 numbers
    when each sample is a big vector or a Matrix, Tensor or Tessar."""

    def __init__(self, path, domain, window):
        self.path, self.domain, self.window = path, domain, window
        self.kind, self.count, self._shape = None, 0, None
        self._x, self._v = collections.deque(), collections.deque()

    def write(self, t, value):
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t):
            raise ValueError(f"a stream's t must be a finite number, got {t!r}")
        kind, js = _sample_out(value)
        if kind == "float" and self.kind == "complex":
            kind, js = "complex", {"re": js, "im": 0.0 if js is not None else None}
        shape = [(a["name"], len(a["coords"])) for a in js["axes"]] if isinstance(js, dict) and "axes" in js else \
            len(js) if isinstance(js, list) else len(next(iter(js.values()))) if kind.startswith("vector") else None
        if self.kind is None:
            self.kind, self._shape = kind, shape
            cells = math.prod(n for _, n in shape) if isinstance(shape, list) else shape or 1
            most = max(1, 4_000_000 // cells)
            if self.window is None:
                self.window = min(1024, most)
            elif self.window > most:
                raise ValueError(f"stream {self.path}: {self.window} samples of {cells:,} numbers each is over 4,000,000; "
                                 f"the window can be at most {most}")
        elif kind != self.kind or shape != self._shape:
            raise TypeError(f"stream {self.path}: expected {self.kind} samples of one shape, got {kind}")
        self._x.append(t)
        self._v.append(js)
        while len(self._x) > self.window:
            self._x.popleft()
            self._v.popleft()
        self.count += 1
        if self.kind.split("::")[0] in ("matrix", "tensor", "tessar") or self.kind in ("float", "vector::float"):
            vals = list(self._v)
        else:
            vals = {k: [e[k] for e in self._v] for k in self._v[0]}
        sig = {"value": {"domain": self.domain, "x": list(self._x), "values": vals, "window": self.window,
                         "count": self.count, "ended": False}, "type": f"stream::{self.domain}::{self.kind}"}
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            f.write(json.dumps(sig, allow_nan=False) + "\n")
        for k in range(50):            # on Windows a reader holding the file blocks the rename
            try:
                os.replace(self.path + ".tmp", self.path)
                break
            except PermissionError:
                if os.name != "nt" or k == 49:
                    raise
                time.sleep(0.02)


def _fin(e):
    return None if e is None or not math.isfinite(e) else e


def _tok(s):
    """A text as one space-free token, as in .inputs.txt (empty is \\e)."""
    return "\\e" if s == "" else s.replace("\\", "\\\\").replace(" ", "\\s").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


class Bus(dict):
    """A bundle from multiplex: bus["meter.speed"], or bus.speed by port."""

    def __getattr__(self, port):
        for k, v in self.items():
            if k == port or k.rsplit(".sig", 1)[0].split(".")[-1] == port:
                return v
        raise AttributeError(f"no field {port}")


def _plain(v):
    if getattr(v, "ndim", 0) >= 2:    # a numpy array is kept column by column, as Signet keeps arrays
        v = v.transpose()
    if hasattr(v, "tolist"):          # numpy arrays and scalars
        v = v.tolist()
    if isinstance(v, tuple) and not isinstance(v, Quaternion):
        v = list(v)
    return [_plain(e) for e in v] if isinstance(v, list) else v


def _has_complex(v):
    return isinstance(v, complex) or (isinstance(v, list) and any(_has_complex(e) for e in v))


def _has_quat(v):
    return isinstance(v, Quaternion) or (isinstance(v, list) and any(_has_quat(e) for e in v))


def _qpart(v, k):
    if isinstance(v, list) and not isinstance(v, Quaternion):
        return [_qpart(e, k) for e in v]
    if v is None:
        return None
    r = float(getattr(Quaternion.of(v), k))
    return None if math.isnan(r) else r


def _part(v, f):
    if isinstance(v, list):
        return [_part(e, f) for e in v]
    if v is None:
        return None
    r = f(complex(v))
    return None if math.isnan(r) else r


def _out(v):
    # A Python value as JSON: NaN/None -> null, complex -> {"re", "im"}.
    if isinstance(v, (Series, _Grid)):
        return v._json()
    if not isinstance(v, Quaternion):
        v = _plain(v)
    if _has_quat(v):
        return {k: _qpart(v, k) for k in _QPARTS}
    if _has_complex(v):
        return {"re": _part(v, lambda c: c.real), "im": _part(v, lambda c: c.imag)}
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, list):
        return [_out(e) for e in v]
    if isinstance(v, dict):
        return {str(k): _out(e) for k, e in v.items()}
    return v


def _is_num(v):
    return type(v) in (int, float)


def _real(a, depth):
    if depth == 0:
        return () if a is None or _is_num(a) else None
    if not isinstance(a, list):
        return None
    s = {_real(e, depth - 1) for e in a}
    return None if None in s or len(s) > 1 else (len(a),) + (s.pop() if s else ())


def _cdepth(v):
    if not (isinstance(v, dict) and "re" in v and "im" in v):
        return None
    d, a = 0, v["re"]
    while isinstance(a, list):
        d, a = d + 1, (a[0] if a else None)
    r = _real(v["re"], d)
    return d if r is not None and r == _real(v["im"], d) else None


def _qdepth(v):
    if not (isinstance(v, dict) and set(v) == set(_QPARTS)):
        return None
    d, a = 0, v["w"]
    while isinstance(a, list):
        d, a = d + 1, (a[0] if a else None)
    s = {_real(v[k], d) for k in _QPARTS}
    return d if len(s) == 1 and None not in s else None


def _quats(v):
    # {"w", "x", "y", "z"} (of numbers or lists) as a Quaternion or a list of them; null is NaN.
    if isinstance(v["w"], list):
        return [_quats({k: v[k][i] for k in _QPARTS}) for i in range(len(v["w"]))]
    return Quaternion(*(float("nan") if v[k] is None else float(v[k]) for k in _QPARTS))


def _kind(vals):
    # The type of each sample of a series' or stream's values: float, complex, quaternion, vector::<float|complex|
    # quaternion> (one length) or <matrix|tensor|tessar>::<float|complex> (one shape); None if they are none of these
    if _real(vals, 1) is not None:
        return "float"
    d, q = _cdepth(vals), _qdepth(vals)
    if d in (1, 2) or q in (1, 2):
        return ("vector::" if 2 in (d, q) else "") + ("complex" if d else "quaternion")
    if not isinstance(vals, list) or not vals:
        return None
    if _real(vals, 2) is not None:
        return "vector::float"
    t = _tessar(vals[0])
    shape = lambda g: [(a.get("name"), len(a.get("coords", [])), a.get("units", "")) for a in g["axes"]]
    if t and all(_tessar(g) == t and shape(g) == shape(vals[0]) for g in vals[1:]):
        return f"{_RANK_WORD[t[0]]}::{t[1]}"
    return None


def _series(v):
    if not isinstance(v, dict) or not isinstance(v.get("domain"), str) or "values" not in v:
        return None
    kind = _kind(v["values"])
    return (v["domain"].lower(), kind) if kind else None


def _kind_ok(want, kind):
    # A sample kind against the words a type gives for it: num, vector::complex, tessar (any element), ...
    if not want:
        return True
    have = kind.split("::")
    if len(have) == 1:
        return len(want) == 1 and (want[0] == "hypercomplex" or want[0] == "num" and kind != "quaternion"
                                   or (want[0] if want[0] != "real" else "float") == kind)
    return want[0] == have[0] and (len(want) == 1 or _kind_ok(want[1:], have[1]))


def _grid_in(word, v):
    vals = v["values"]
    return {"matrix": Matrix, "tensor": Tensor, "tessar": Tessar}[word](_cplx(vals["re"], vals["im"]) if isinstance(vals, dict) else _nan(vals),
                                                                         v["axes"], {t["id"]: t["cells"] for t in v.get("regions", [])}, v.get("lattice"))


def _samples_in(vals):
    # A series' or stream's values as Python samples: floats, complexes, Quaternions, lists of them, or Matrix,
    # Tensor and Tessar objects
    kind = _kind(vals) or "float"
    if kind.endswith("quaternion"):
        return _quats(vals)
    if isinstance(vals, dict):
        return _cplx(vals["re"], vals["im"])
    if kind.split("::")[0] in ("matrix", "tensor", "tessar"):
        return [_grid_in(kind.split("::")[0], g) for g in vals]
    return _nan(vals)


def _tessar(v):
    # (rank, kind) of a matrix, tensor or tessar, or None
    if not (isinstance(v, dict) and {"axes", "values"} <= set(v) <= {"axes", "values", "regions", "lattice"}
            and isinstance(v["axes"], list) and len(v["axes"]) in _RANK_WORD):
        return None
    r = len(v["axes"])
    kind = "complex" if _cdepth(v["values"]) == r else "float" if _real(v["values"], r) is not None else None
    return (r, kind) if kind else None


def _infer(v):
    if type(v) is bool:
        return "bool"
    if type(v) is int:
        return "int"
    if v is None or type(v) is float:
        return "float"
    if isinstance(v, str):
        return "text"
    if isinstance(v, dict):
        d, q, s, t = _cdepth(v), _qdepth(v), _series(v), _tessar(v)
        return "vector::" * d + "complex" if d is not None else "vector::" * q + "quaternion" if q is not None \
            else f"series::{s[0]}::{s[1]}" if s else f"{_RANK_WORD[t[0]]}::{t[1]}" if t else ""
    if isinstance(v, list):
        inner = {_infer(e) for e in v}
        if inner and inner <= {"int", "float"}:
            inner = {"float"} if "float" in inner else {"int"}
        return "vector::" + inner.pop() if len(inner) == 1 and "" not in inner else "vector"
    return ""


def _ok(words, v):
    if not words or words[0] == "text":
        return True
    w, rest = words[0], words[1:]
    if w in ("int", "float", "real", "num", "bool", "complex", "quaternion", "hypercomplex") and rest:
        return False
    if w == "quaternion":
        return _qdepth(v) == 0
    if w == "hypercomplex":
        return v is None or _is_num(v) or _cdepth(v) == 0 or _qdepth(v) == 0
    if w == "int":
        return type(v) is int
    if w == "tuple":
        return isinstance(v, list)
    if w == "bits":
        width = int(rest[0]) if rest and rest[0].isdigit() else 64
        return type(v) is int and 0 <= v < 1 << width and len(rest) <= 1
    if w == "range":
        return isinstance(v, dict) and set(v) == {"lo", "hi"} and all(_is_num(v[k]) for k in v) and v["lo"] <= v["hi"]
    if w in ("float", "real"):
        return v is None or _is_num(v)
    if w == "num":
        return v is None or _is_num(v) or _cdepth(v) == 0
    if w == "bool":
        return type(v) is bool
    if w == "complex":
        return _cdepth(v) == 0
    if w == "vector":
        k = 0
        while k < len(words) and words[k] == "vector":
            k += 1
        if words[k:] == ["complex"]:
            return _cdepth(v) == k
        if words[k:] == ["num"] and isinstance(v, dict):
            return _cdepth(v) == k
        if words[k:] == ["quaternion"]:
            return _qdepth(v) == k
        if words[k:] == ["hypercomplex"] and isinstance(v, dict):
            return k in (_cdepth(v), _qdepth(v))
        return isinstance(v, list) and all(_ok(rest, e) for e in v)
    if w == "series":
        s = _series(v)
        kw = _WORDS | {"real"}
        return bool(s) and all(r.lower() == s[0] for r in rest if r.lower() not in kw) and _kind_ok([r for r in rest if r.lower() in kw], s[1])
    if w == "bus":                     # a dict of {"value", "type"} Signals, perhaps none
        return isinstance(v, dict) and all(isinstance(e, dict) and "value" in e for e in v.values())
    if w in ("matrix", "tensor", "tessar"):
        t = _tessar(v)
        return bool(t) and _RANK_WORD[t[0]] == w and all(r in ("num", "hypercomplex") or (r if r != "real" else "float") == t[1] for r in rest)
    return False


def _nan(v):
    return float("nan") if v is None else [_nan(e) for e in v] if isinstance(v, list) else v


def _qall(v):
    v = _plain(v)
    return [_qall(e) for e in v] if isinstance(v, list) else Quaternion.of(v)


def _cplx(re_, im):
    if isinstance(re_, list):
        return [_cplx(a, b) for a, b in zip(re_, im)]
    return complex(float("nan") if re_ is None else re_, float("nan") if im is None else im)


def _in(entry):
    # One .inputs.json entry as a Python value.
    v, t = entry.get("value"), str(entry.get("type") or "")
    words = [w for w in t.split("::") if w]
    if words[:1] == ["bus"] and isinstance(v, dict):
        return Bus({k: _in(e) for k, e in v.items()})
    if words[:1] == ["stream"] and isinstance(v, dict):
        return Stream(v["stream"])
    if words[:1] == ["tuple"] and isinstance(v, list):
        return tuple(v)
    if words[:1] == ["range"] and isinstance(v, dict):
        return (v["lo"], v["hi"])
    if words[:1] == ["series"] and isinstance(v, dict):
        vals = _samples_in(v["values"])
        if "x" in v:
            return Series(vals, v["domain"], x=v["x"])
        s = Series(vals, v["domain"], start=v["start"], step=v["step"])
        return s
    if words[:1] and words[0] in ("matrix", "tensor", "tessar") and isinstance(v, dict):
        return _grid_in(words[0], v)
    if _qdepth(v) is not None:
        return _quats(v)
    if ("complex" in words or "hypercomplex" in words) and isinstance(v, dict):
        return _cplx(v["re"], v["im"])
    if "float" in words or "real" in words or "num" in words or "hypercomplex" in words:
        return _nan(v)
    return v


def _declared_out(port) -> list:
    """The type words the running module's signet: line declares for output port, [] if none or unknown."""
    try:
        with open(__import__("sys").modules["__main__"].__file__, encoding="utf-8") as f:
            m = re.search(r"signet:.*?\bout\s+((?:[A-Za-z_]\w*::)+)" + re.escape(port) + r"\b", f.read())
    except (AttributeError, KeyError, OSError, UnicodeDecodeError):
        return []
    return [w for w in m.group(1).split("::") if w] if m else []


class _Signals:
    """signals.port reads an input; signals.port = value writes an output."""

    def __init__(self):
        object.__setattr__(self, "_inputs", None)

    def __getattr__(self, port):
        if port.startswith("_"):
            raise AttributeError(port)
        if self._inputs is None:
            path, data = os.environ.get("SIGNET_SIGNALS_IN") or os.environ.get("STARFIRE_SIGNALS_IN"), {}
            if path:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            object.__setattr__(self, "_inputs", data)
        if port not in self._inputs:
            raise AttributeError(f"no input {port} (see the point's Signet code)")
        return _in(self._inputs[port])

    def __setattr__(self, port, value):
        self.write(port, value)

    def write(self, port, value, type=None):
        """Write output `port` as <prefix>-<module>.<port>.sig, checked against `type` if given."""
        if not _PORT.match(port) or port in ("write", "series", "stream", "status", "tessar", "matrix", "tensor", "bridge"):
            raise ValueError(f"{port!r} can't be a port name")
        js = _out(value)
        if not type and isinstance(js, dict) and isinstance(js.get("values"), list) and js["values"] \
                and all(isinstance(q, list) and len(q) == 4 for q in js["values"]) and _declared_out(port)[-1:] == ["quaternion"]:
            js = dict(js, values={k: [q[i] for q in js["values"]] for i, k in enumerate(_QPARTS)})   # a series of (w, x, y, z)
        if type:
            words = [w for w in str(type).split("::") if w]
            if words[-1] == "quaternion" and all(w == "vector" for w in words[:-1]) and _qdepth(js) is None \
                    and (_real(js, len(words) - 1) is not None or _cdepth(js) is not None):
                js = _out(_qall(value))                                # a real or complex number as a quaternion
            if words[0] == "range" and isinstance(js, list) and len(js) == 2:
                js = {"lo": js[0], "hi": js[1]}
            depth = len(words) - 1
            if words[-1] == "complex" and all(w == "vector" for w in words[:-1]) \
                    and _cdepth(js) is None and _real(js, depth) is not None:
                js = {"re": js, "im": _part(js, lambda c: 0.0)}   # a real number as complex
            if not _ok(words, js):
                raise TypeError(f"output {port}: expected {type}, got {_infer(js) or 'a value'}")
        else:
            type = _infer(js)
        sig = {"value": js}
        if type:
            sig["type"] = type
        prefix = _env("PREFIX")
        path = f"{prefix}-{_env('MODULE')}.{port}.sig" if prefix else f"{_env('MODULE')}.{port}.sig"
        tmp = path + ".tmp"          # written whole, then renamed: a reader never sees half a file
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(sig, ensure_ascii=False, allow_nan=False) + "\n")
        os.replace(tmp, path)

    def series(self, values, domain, x=None, start=None, step=None):
        """A series to write: signals.out = signals.series(v, domain="time", start=0.0, step=0.1)."""
        return Series(values, domain, x=x, start=start, step=step)

    def matrix(self, values, axes, regions=None):
        """A matrix to write: signals.out = signals.matrix(v, [("distance", r, "m"), ("doppler", d, "m/s")])."""
        return Matrix(values, axes, regions)

    def tensor(self, values, axes, regions=None):
        """A tensor to write, as signals.matrix, with three axes."""
        return Tensor(values, axes, regions)

    def tessar(self, values, axes, regions=None, lattice=None):
        """A tessar to write: signals.out = signals.tessar(v, [("distance", r, "m"), ...], {"T12345": [(i, j, k, l)]});
        lattice={"type": "D4", "parity": 0} for data on the D4 lattice (a checkerboard)."""
        return Tessar(values, axes, regions, lattice)

    def bridge(self, path, t):
        """Rewrite path with tessar t, whole, for a module reading it as both run (signet::bridge in C++).
        Not a Signal: Signet doesn't see it. One line, as in .inputs.txt."""
        if not isinstance(t, Tessar) or isinstance(t._js, dict):
            raise TypeError("bridge takes a real tessar")
        toks = []
        for a in t.axes:
            toks += [a["name"], str(len(a["coords"]))] + [repr(float(c)) for c in a["coords"]]
        toks += ["nan" if e is None else repr(float(e)) for p in t._js for q in p for r in q for e in r]
        toks.append(str(len(t.regions)))
        for k, cells in t.regions.items():
            toks += [k, str(len(cells))] + [str(x) for c in cells for x in c]
        lat = t.lattice or {"type": "Z4"}
        toks += [_tok(a.get("units", "")) for a in t.axes] + [lat["type"], str(lat.get("parity", 0))]
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.write("\t".join(("bridge", "tessar::float", "ts", " ".join(toks))) + "\n")
        os.replace(path + ".tmp", path)

    def stream(self, port, domain="time", window=None):
        """An output stream, <prefix>-<module>.<port>.sig: out = signals.stream("volts"); out.write(t, v).
        A sample is a number (float, complex, Quaternion), a vector of them, or a Matrix, Tensor or Tessar, the same
        kind and shape each time. It keeps the last `window` samples (1,024, or fewer for big samples); Signet
        stamps it when the module ends."""
        if not _PORT.match(port) or port in ("write", "series", "stream", "status", "tessar", "matrix", "tensor", "bridge"):
            raise ValueError(f"{port!r} can't be a port name")
        if not isinstance(domain, str) or not _PORT.match(domain) or domain.lower() in _WORDS:
            raise ValueError(f"bad stream domain {domain!r}")
        if window is not None and (isinstance(window, bool) or not isinstance(window, int) or window < 1):
            raise ValueError(f"a stream's window must be a whole number above 0, got {window!r}")
        prefix = _env("PREFIX")
        return _StreamOut(f"{prefix}-{_env('MODULE')}.{port}.sig" if prefix else f"{_env('MODULE')}.{port}.sig",
                          domain.lower(), window)


signals = _Signals()
'''

_JL_HELPER = r'''# Signet.jl:  SIGNALS FOR MODULES; needs JSON (or JSON3), put on JULIA_LOAD_PATH by Signet or Starfire
module Signet

export signals, series, Series, matrix, tensor, tessar, Grid, Tessar, stream, Stream, StreamIn, sample, samples, ended

const PORT = r"^[A-Za-z_][A-Za-z0-9_]*$"

envvar(k) = haskey(ENV, "SIGNET_" * k) ? ENV["SIGNET_" * k] :
            haskey(ENV, "STARFIRE_" * k) ? ENV["STARFIRE_" * k] : error("SIGNET_$k is not set (run from Signet or Starfire)")
inputs_path() = get(ENV, "SIGNET_SIGNALS_IN", get(ENV, "STARFIRE_SIGNALS_IN", ""))
# This run's celerity (SIGNET_CELERITY), or nothing when nothing sets one. Signet.celerity()
celerity() = (v = get(ENV, "SIGNET_CELERITY", ""); isempty(v) ? nothing : parse(Float64, v))

# Values against an axis. x is always the full axis; start/step are nothing for an explicit one.
struct Series
    domain::String
    x::Vector{Float64}
    values::Vector
    start::Union{Float64,Nothing}
    step::Union{Float64,Nothing}
end

function series(values::AbstractVector; domain::AbstractString, x=nothing, start=nothing, step=nothing)
    occursin(PORT, domain) || error("bad series domain $domain")
    if x === nothing && start === nothing && step === nothing
        eltype(values) <: Complex || error("a series needs x, or start and step (or a complex vector z = x + iy)")
        return Series(lowercase(domain), Float64.(real.(values)), collect(imag.(values)), nothing, nothing)
    end
    if x !== nothing
        (start === nothing && step === nothing) || error("give a series x, or start and step, not both")
        length(x) == length(values) || error("series x and values differ in length")
        return Series(lowercase(domain), Float64.(collect(x)), collect(values), nothing, nothing)
    end
    (start !== nothing && step !== nothing && step != 0) || error("a series needs start and a non-zero step")
    xs = [Float64(start) + (i - 1) * Float64(step) for i in 1:length(values)]
    Series(lowercase(domain), xs, collect(values), Float64(start), Float64(step))
end

# A dense array with named axes, the first its domain: a matrix (N = 2), tensor (3) or tessar (4), values[i, j, ...],
# NaN an empty cell. regions: id => the cells (i, j, ...) it holds, from 1, in order. lattice (a tessar's only): empty (Z4),
# or "type" => "D4", "parity" => 0 or 1 (the index sum, counted from 0, of the occupied cells, mod 2).
struct Grid{N}
    axes::Vector{Dict{String,Any}}
    values::Array{<:Number,N}
    regions::Vector{Pair{String,Vector{NTuple{N,Int}}}}
    lattice::Dict{String,Any}
end
const Tessar = Grid{4}
const GRIDWORD = Dict(2 => "matrix", 3 => "tensor", 4 => "tessar")

# axes: (name, coords) or (name, coords, units), or Dicts with those keys, one per axis; regions: id => [(i, j, ...), ...]
matrix(values::AbstractArray{<:Number,2}, spec; regions=()) = grid(values, spec; regions=regions)
tensor(values::AbstractArray{<:Number,3}, spec; regions=()) = grid(values, spec; regions=regions)
tessar(values::AbstractArray{<:Number,4}, spec; regions=(), lattice=nothing) =
    grid(values, spec; regions=regions, lattice=lattice)

function grid(values::AbstractArray{<:Number,N}, spec; regions=(), lattice=nothing) where {N}
    word = GRIDWORD[N]
    ax = Dict{String,Any}[]
    for a in spec
        d = a isa AbstractDict ? Dict{String,Any}(string(k) => e for (k, e) in a) : Dict{String,Any}(zip(("name", "coords", "units"), a))
        name = string(d["name"])
        occursin(PORT, name) || error("bad $word axis name $name")
        e = Dict{String,Any}("name" => lowercase(name), "coords" => Float64.(collect(d["coords"])))
        isempty(string(get(d, "units", ""))) || (e["units"] = string(d["units"]))
        push!(ax, e)
    end
    (length(ax) == N && length(unique(a["name"] for a in ax)) == N) || error("a $word has $N axes with different names")
    size(values) == Tuple(length(a["coords"]) for a in ax) || error("$word values must be shaped like its axes")
    (lattice === nothing || N == 4) || error("only a tessar takes a lattice")
    lat = lattice === nothing ? Dict{String,Any}() : Dict{String,Any}(string(k) => e for (k, e) in lattice)
    isempty(lat) || (get(lat, "type", "") in ("Z4", "D4") && issubset(keys(lat), ("type", "parity")) &&
                     (lat["type"] == "Z4" || get(lat, "parity", -1) in (0, 1))) || error("bad lattice $lattice")
    d4 = get(lat, "type", "") == "D4"
    cells = d4 ? (length(values) + 1) ÷ 2 : length(values)          # a D4 tessar counts its lattice cells
    cells <= 16_000_000 || error("a $word holds at most 16,000,000 cells$(d4 ? " on its D4 lattice" : ""), got $cells")
    if d4
        for I in CartesianIndices(values)
            c = values[I]
            if !(c isa AbstractFloat && isnan(c)) && !(c isa Complex && isnan(real(c))) && isodd(sum(Tuple(I)) - 4 + lat["parity"])
                error("this tessar is D4 (parity $(lat["parity"])) but cell $(collect(Tuple(I)) .- 1) is occupied")
            end
        end
    end
    get(lat, "type", "") == "Z4" && (lat = Dict{String,Any}())
    tr = Pair{String,Vector{NTuple{N,Int}}}[String(k) => [NTuple{N,Int}(c) for c in cs] for (k, cs) in regions]
    for (k, cs) in tr
        (occursin(PORT, k) && !isempty(cs) && all(c -> checkbounds(Bool, values, c...), cs)) || error("bad region $k")
    end
    Grid{N}(ax, collect(values), tr, lat)
end

# Nested JSON lists, values[i][j]..., N deep, as an N-D array; null -> NaN
function gridarray(n, N)
    dims, a = Int[], n
    for _ in 1:N
        push!(dims, length(a))
        a = isempty(a) ? a : a[1]
    end
    A = Array{Float64,N}(undef, dims...)
    for I in CartesianIndices(A)
        x = n
        for i in Tuple(I)
            x = x[i]
        end
        A[I] = x === nothing ? NaN : Float64(x)
    end
    A
end
tessarray(n) = gridarray(n, 4)
nestat(f, A, I) = length(I) == ndims(A) ? f(A[I...]) : Any[nestat(f, A, (I..., i)) for i in axes(A, length(I) + 1)]
nest(f, A) = nestat(f, A, ())

struct Signals end
const signals = Signals()
const INPUTS = Ref{Any}(nothing)

# JSON.jl, or JSON3 where only it is installed; loaded on first use. SIGNET_JULIA_JSON=JSON3 picks JSON3 (for regress).
const JSONPKG = Base.PkgId(Base.UUID("682c06a0-de6a-54ab-a142-c8b1cf79cde6"), "JSON")
const JSON3PKG = Base.PkgId(Base.UUID("0f8b85d8-7281-11e9-16c2-39a750bddbf1"), "JSON3")
const JSONLIB = Ref{Any}(nothing)
function jsonlib()
    if JSONLIB[] === nothing
        use3 = get(ENV, "SIGNET_JULIA_JSON", "") == "JSON3" || Base.locate_package(JSONPKG) === nothing
        JSONLIB[] = Base.require(use3 ? JSON3PKG : JSONPKG)
    end
    JSONLIB[]
end
# Load first, then call in the latest world: the JSON package is newer than this module.
jsonread(text) = (lib = jsonlib(); Base.invokelatest(t -> native(nameof(lib) === :JSON3 ? lib.read(t) : lib.parse(t)), text))
jsonwrite(v) = (lib = jsonlib(); Base.invokelatest(x -> nameof(lib) === :JSON3 ? lib.write(x) : lib.json(x), v))

# Parsed JSON as plain Julia values; arrays narrowed where they can be.
native(v::AbstractDict) = Dict{String,Any}(String(k) => native(e) for (k, e) in v)
function native(v::AbstractVector)
    a = Any[native(e) for e in v]
    isempty(a) && return a
    all(e -> e isa Bool, a) && return Bool.(a)
    all(e -> e isa Integer && !(e isa Bool), a) && return Int.(a)
    all(e -> (e isa Real && !(e isa Bool)) || e === nothing, a) && return [e === nothing ? NaN : Float64(e) for e in a]
    a
end
native(v) = v

nan(v) = v === nothing ? NaN : v isa AbstractVector ? map(nan, v) : v

# Quaternions come from Quaternions.jl, loaded the first time one is read or written: a module without them needs only JSON.
const QUATERNIONS = Base.PkgId(Base.UUID("94ee1d12-ae83-5a48-8b1c-48b8ff168ae0"), "Quaternions")
const QPARTS = ("w", "x", "y", "z")
quaternion(w, x, y, z) = Base.invokelatest(getfield(Base.require(QUATERNIONS), :Quaternion),
                                           (e === nothing ? NaN : Float64(e) for e in (w, x, y, z))...)
isquat(v) = nameof(typeof(v)) === :Quaternion && hasfield(typeof(v), :v3)
asquat(n) = isquat(n) ? n : quaternion(real(n), imag(n), 0.0, 0.0)
quats(q) = q["w"] isa AbstractVector ? [quats(Dict(k => q[k][i] for k in QPARTS)) for i in eachindex(q["w"])] :
           quaternion(q["w"], q["x"], q["y"], q["z"])
qdepth(v) = v isa AbstractDict && length(v) == 4 && all(k -> haskey(v, k), QPARTS) ? depth_of(v["w"]) : -1
qjson(v) = Dict(k => jsonable(isquat(v) ? getfield(v, f) : [getfield(e, f) for e in v]) for (k, f) in zip(QPARTS, (:s, :v1, :v2, :v3)))
cplx(re, im) = re isa AbstractVector ? [cplx(a, b) for (a, b) in zip(re, im)] :
               complex(re === nothing ? NaN : Float64(re), im === nothing ? NaN : Float64(im))

# A matrix, tensor or tessar from its JSON
function gridin(v)
    vals, N = v["values"], length(v["axes"])
    tr = Pair{String,Vector{NTuple{N,Int}}}[String(t["id"]) => [NTuple{N,Int}(Int.(c) .+ 1) for c in t["cells"]] for t in get(v, "regions", [])]
    grid(vals isa AbstractDict ? complex.(gridarray(vals["re"], N), gridarray(vals["im"], N)) : gridarray(vals, N), v["axes"]; regions=tr,
         lattice=get(v, "lattice", nothing))
end

# A series' or stream's values, one Julia value per sample: numbers, complexes, quaternions, vectors of them, or grids
samplesin(vals) = qdepth(vals) >= 0 ? quats(vals) :
                  vals isa AbstractDict ? cplx(vals["re"], vals["im"]) :
                  !isempty(vals) && all(e -> e isa AbstractDict && haskey(e, "axes"), vals) ? Any[gridin(e) for e in vals] : nan(vals)

# One input as a Julia value, from its plain value and type string.
function invalue(v, t::AbstractString)
    words = filter(!isempty, split(t, "::"))
    if !isempty(words) && words[1] == "bus" && v isa Dict
        return Dict(k => invalue(f["value"], string(get(f, "type", ""))) for (k, f) in v)
    elseif !isempty(words) && words[1] == "series" && v isa Dict
        vals = samplesin(v["values"])
        haskey(v, "x") && return series(vals; domain=v["domain"], x=v["x"])
        return series(vals; domain=v["domain"], start=v["start"], step=v["step"])
    elseif !isempty(words) && words[1] in ("matrix", "tensor", "tessar") && v isa Dict
        return gridin(v)
    elseif !isempty(words) && words[1] == "range" && v isa Dict
        return (v["lo"], v["hi"])
    elseif !isempty(words) && words[1] == "stream" && v isa Dict
        return StreamIn(String.(v["stream"]))
    end
    r = qdepth(v) >= 0 ? quats(v) :
        ("complex" in words || "hypercomplex" in words) && v isa Dict ? cplx(v["re"], v["im"]) :
        ("float" in words || "num" in words || "hypercomplex" in words) ? nan(v) : v
    # a 2-D array arrives column by column: a Matrix
    if length(words) == 3 && words[1] == words[2] == "vector" && r isa AbstractVector && !isempty(r) &&
       all(e -> e isa AbstractVector && length(e) == length(r[1]), r)
        return reduce(hcat, r)
    end
    r
end

# A stream input. sample(s) is the newest (t, v), or nothing before the first; samples(s) the samples kept;
# ended(s) whether its module has ended; for (t, v) in s follows it sample by sample until its module ends.
struct StreamIn
    paths::Vector{String}
end

function readstream(path)
    v = try
        jsonread(read(path, String))["value"]
    catch
        return (Float64[], Any[], 0, false)
    end
    x = Float64.(get(v, "x", Float64[]))
    vs = samplesin(get(v, "values", Any[]))
    (x, vs, Int(get(v, "count", length(x))), get(v, "ended", false) === true)
end

function samples(s::StreamIn)
    rows = Tuple{Float64,Any}[]
    for p in s.paths
        x, v, _, _ = readstream(p)
        length(x) == length(v) && append!(rows, collect(zip(x, v)))
    end
    sort!(rows; by=first)
end
sample(s::StreamIn) = (r = samples(s); isempty(r) ? nothing : r[end])
ended(s::StreamIn) = all(p -> readstream(p)[4], s.paths)

Base.IteratorSize(::Type{StreamIn}) = Base.SizeUnknown()
function Base.iterate(s::StreamIn, state=(zeros(Int, length(s.paths)), Tuple{Float64,Any}[]))
    seen, queue = state
    while isempty(queue)
        done = true
        got = Tuple{Float64,Any}[]
        for (k, p) in enumerate(s.paths)
            x, v, count, en = readstream(p)
            if length(x) != length(v)        # caught between writes: try again
                done = false
                continue
            end
            n = min(count - seen[k], length(x))
            n > 0 && append!(got, collect(zip(x[end-n+1:end], v[end-n+1:end])))
            seen[k] = max(seen[k], count)
            done = done && en
        end
        sort!(got; by=first)
        append!(queue, got)
        if isempty(queue)
            done && return nothing
            sleep(0.02)
        end
    end
    (popfirst!(queue), (seen, queue))
end

function Base.getproperty(::Signals, port::Symbol)
    if INPUTS[] === nothing
        INPUTS[] = isempty(inputs_path()) ? Dict{String,Any}() : jsonread(read(inputs_path(), String))
    end
    haskey(INPUTS[], String(port)) || error("no input $port (see the point's Signet code)")
    e = INPUTS[][String(port)]
    invalue(e["value"], string(get(e, "type", "")))
end

Base.setproperty!(s::Signals, port::Symbol, v) = write(s, String(port), v)

# A Julia value as JSON: NaN -> null, complex -> {"re", "im"}.
# A series' values: complex or quaternion vectors by part, as Signet keeps them; anything else as it is
function seriesjson(vals)
    isempty(vals) && return Any[]
    if all(e -> e isa AbstractVector && !isempty(e) && all(isquat, e), vals)
        return Dict(k => Any[jsonable([getfield(q, f) for q in e]) for e in vals] for (k, f) in zip(QPARTS, (:s, :v1, :v2, :v3)))
    elseif all(e -> e isa AbstractVector{<:Complex}, vals)
        return Dict("re" => Any[jsonable(real.(e)) for e in vals], "im" => Any[jsonable(imag.(e)) for e in vals])
    end
    jsonable(vals)
end

jsonable(v::Series) = begin
    d = Dict{String,Any}("domain" => v.domain, "values" => seriesjson(v.values))
    if v.start === nothing
        d["x"] = v.x
    else
        d["start"], d["step"] = v.start, v.step
    end
    d
end
jsonable(v::Grid) = begin
    d = Dict{String,Any}("axes" => v.axes, "values" => (eltype(v.values) <: Complex ?
        Dict("re" => nest(c -> jsonable(real(c)), v.values), "im" => nest(c -> jsonable(imag(c)), v.values)) : nest(jsonable, v.values)))
    isempty(v.regions) || (d["regions"] = [Dict("id" => k, "cells" => [collect(c) .- 1 for c in cs]) for (k, cs) in v.regions])
    isempty(v.lattice) || (d["lattice"] = v.lattice)
    d
end
jsonable(v::AbstractFloat) = isfinite(v) ? v : nothing
jsonable(v::Complex) = Dict("re" => jsonable(real(v)), "im" => jsonable(imag(v)))
jsonable(v::AbstractVector{<:Complex}) = Dict("re" => jsonable(real.(v)), "im" => jsonable(imag.(v)))
jsonable(v::AbstractMatrix) = Any[jsonable(collect(c)) for c in eachcol(v)]        # column by column, as Signet keeps arrays
jsonable(v::AbstractMatrix{<:Complex}) = Dict("re" => jsonable(real.(v)), "im" => jsonable(imag.(v)))
jsonable(v::AbstractVector) = !isempty(v) && all(isquat, v) ? qjson(v) : Any[jsonable(e) for e in v]
jsonable(v::AbstractDict) = Dict(string(k) => jsonable(e) for (k, e) in v)
jsonable(v) = isquat(v) ? qjson(v) : v

isnum(v) = (v isa Real && !(v isa Bool)) || v === nothing
# The type of each sample of a series' or stream's values
function sampletype(vals)
    if vals isa AbstractDict
        k = haskey(vals, "w") ? "quaternion" : "complex"
        return depth_of(vals[k == "quaternion" ? "w" : "re"]) >= 2 ? "vector::" * k : k
    end
    (isempty(vals) || !(vals[1] isa AbstractVector || vals[1] isa AbstractDict)) && return "float"
    vals[1] isa AbstractVector && return "vector::float"
    get(GRIDWORD, length(vals[1]["axes"]), "tessar") * "::" * (vals[1]["values"] isa AbstractDict ? "complex" : "float")
end
seriestype(v) = sampletype(v["values"])
# A sample type against the words a type gives for it: num, vector::complex, tessar (any element) ...
function kindok(want, kind)
    isempty(want) && return true
    have = split(kind, "::")
    length(have) == 1 && return length(want) == 1 && (want[1] == "hypercomplex" || want[1] == "num" && kind != "quaternion" || want[1] == kind)
    want[1] == have[1] && (length(want) == 1 || kindok(want[2:end], String(have[2])))
end
cdepth(v) = v isa AbstractDict && haskey(v, "re") && haskey(v, "im") ?
            (v["re"] isa AbstractVector ? (isempty(v["re"]) ? 1 : 1 + depth_of(v["re"][1])) : 0) : -1
depth_of(a) = a isa AbstractVector ? (isempty(a) ? 1 : 1 + depth_of(a[1])) : 0

function infer(v)
    v isa Bool && return "bool"
    v isa Integer && return "int"
    (v isa AbstractFloat || v === nothing) && return "float"
    v isa AbstractString && return "text"
    if v isa AbstractDict
        d = cdepth(v)
        d >= 0 && return "vector::"^d * "complex"
        d = qdepth(v)
        d >= 0 && return "vector::"^d * "quaternion"
        haskey(v, "domain") && return "series::$(v["domain"])::" * seriestype(v)
        haskey(v, "axes") && return get(GRIDWORD, length(v["axes"]), "tessar") * "::" * (v["values"] isa AbstractDict ? "complex" : "float")
        return ""
    end
    if v isa AbstractVector
        inner = unique(map(infer, v))
        issubset(inner, ["int", "float"]) && !isempty(inner) && (inner = "float" in inner ? ["float"] : ["int"])
        return length(inner) == 1 && inner[1] != "" ? "vector::" * inner[1] : "vector"
    end
    ""
end

function ok(words, v)
    (isempty(words) || words[1] == "text") && return true
    w, rest = words[1], words[2:end]
    w in ("int", "float", "num", "bool", "complex", "quaternion", "hypercomplex") && !isempty(rest) && return false
    w == "int" && return v isa Integer && !(v isa Bool)
    w in ("float", "num") && return isnum(v)
    w == "bool" && return v isa Bool
    w == "complex" && return cdepth(v) == 0
    w == "quaternion" && return qdepth(v) == 0
    w == "hypercomplex" && return isnum(v) || cdepth(v) == 0 || qdepth(v) == 0
    if w == "vector"
        k = findfirst(!=("vector"), words)
        k !== nothing && words[k:end] == ["complex"] && return cdepth(v) == k - 1
        k !== nothing && words[k:end] == ["quaternion"] && return qdepth(v) == k - 1
        k !== nothing && words[k:end] == ["hypercomplex"] && v isa AbstractDict && return k - 1 in (cdepth(v), qdepth(v))
        return v isa AbstractVector && all(e -> ok(rest, e), v)
    end
    if w == "series"
        v isa AbstractDict && haskey(v, "domain") || return false
        kind = seriestype(v)
        tw = ("int", "float", "num", "bool", "complex", "quaternion", "hypercomplex", "vector", "matrix", "tensor", "tessar")
        return all(r -> lowercase(r) == v["domain"], filter(r -> !(r in tw), rest)) && kindok(filter(r -> r in tw, rest), kind)
    end
    if w in ("matrix", "tensor", "tessar")
        v isa AbstractDict && haskey(v, "axes") && get(GRIDWORD, length(v["axes"]), "") == w || return false
        kind = v["values"] isa AbstractDict ? "complex" : "float"
        return all(r -> r in ("float", "complex") ? r == kind : r in ("num", "hypercomplex"), rest)
    end
    false
end

# Write output `port` as <prefix>-<module>.<port>.sig, checked against `type` if given.
function Base.write(::Signals, port::AbstractString, v, type::AbstractString="")
    (occursin(PORT, port) && !(port in ("write", "series", "stream", "status", "tessar", "matrix", "tensor", "bridge"))) || error("$port can't be a port name")
    js = jsonable(v)
    if !isempty(type)
        words = filter(!isempty, split(type, "::"))
        if words[end] == "complex" && all(==("vector"), words[1:end-1]) && cdepth(js) < 0
            js = jsonable(v isa AbstractArray ? complex.(v) : complex(v))   # a real number as complex
        end
        if words[end] == "quaternion" && all(==("vector"), words[1:end-1]) && qdepth(js) < 0
            js = jsonable(v isa AbstractArray ? asquat.(v) : asquat(v))     # a real or complex number as a quaternion
        end
        ok(words, js) || error("output $port: expected $type, got $(infer(js))")
    else
        type = infer(js)
    end
    emit(port, js, type)
end

function emit(port, js, type)
    sig = Dict{String,Any}("value" => js)
    isempty(type) || (sig["type"] = type)
    prefix = envvar("PREFIX")
    path = isempty(prefix) ? "$(envvar("MODULE")).$port.sig" : "$prefix-$(envvar("MODULE")).$port.sig"
    tmp = path * ".tmp"    # written whole, then renamed: a reader never sees half a file
    open(tmp, "w") do f
        println(f, jsonwrite(sig))
    end
    mv(tmp, path; force=true)
    nothing
end

# An output stream: s = stream("volts"); write(s, t, v). A sample is a number (real, complex, quaternion), a vector
# of them, or a matrix, tensor or tessar, the same kind and shape each time. Its .sig keeps the last `window` samples
# (1024, or as many as fit in 4,000,000 numbers when each sample is big), rewritten whole at each write.
mutable struct Stream
    port::String
    domain::String
    window::Int                 # 0 until the first sample when not given
    count::Int
    kind::String
    shape::Any
    x::Vector{Float64}
    values::Vector{Any}         # each sample's JSON
end

function stream(port::AbstractString; domain::AbstractString="time", window::Union{Integer,Nothing}=nothing)
    (occursin(PORT, port) && !(port in ("write", "series", "stream", "status", "tessar", "matrix", "tensor", "bridge"))) || error("$port can't be a port name")
    occursin(PORT, domain) || error("bad stream domain $domain")
    window === nothing || window > 0 || error("a stream's window must be above 0")
    Stream(port, lowercase(domain), window === nothing ? 0 : Int(window), 0, "", nothing, Float64[], Any[])
end

# (kind, JSON, shape, numbers) of one stream sample
function streamsample(v)
    v isa Grid && return (GRIDWORD[ndims(v.values)] * "::" * (eltype(v.values) <: Complex ? "complex" : "float"), jsonable(v),
                          [(a["name"], length(a["coords"])) for a in v.axes], length(v.values))
    isquat(v) && return ("quaternion", qjson(v), nothing, 1)
    v isa Complex && return ("complex", jsonable(v), nothing, 1)
    (v isa Real && !(v isa Bool)) && return ("float", jsonable(Float64(v)), nothing, 1)
    if v isa AbstractVector && !isempty(v)
        all(isquat, v) && return ("vector::quaternion", qjson(v), length(v), length(v))
        all(e -> e isa Complex, v) && return ("vector::complex", jsonable(ComplexF64.(v)), length(v), length(v))
        all(e -> e isa Real && !(e isa Bool), v) && return ("vector::float", jsonable(Float64.(v)), length(v), length(v))
    end
    error("a stream sample is a number, a vector of numbers, or a matrix, tensor or tessar, got $(typeof(v))")
end

function Base.write(s::Stream, t::Real, v)
    isfinite(t) || error("a stream's t must be a finite number")
    kind, js, shape, n = streamsample(v)
    if kind == "float" && s.kind == "complex"
        kind, js = "complex", jsonable(ComplexF64(v))
    end
    if isempty(s.kind)
        most = max(1, 4_000_000 ÷ n)
        s.window == 0 && (s.window = min(1024, most))
        s.window <= most || error("stream $(s.port): the window can be at most $most samples this big")
        s.kind, s.shape = kind, shape
    elseif kind != s.kind || shape != s.shape
        error("stream $(s.port): expected $(s.kind), got $kind")
    end
    push!(s.x, Float64(t))
    push!(s.values, js)
    if length(s.x) > s.window
        popfirst!(s.x)
        popfirst!(s.values)
    end
    s.count += 1
    parts = s.kind in ("complex", "vector::complex") ? ("re", "im") : s.kind in ("quaternion", "vector::quaternion") ? QPARTS : ()
    vals = isempty(parts) ? s.values : Dict(k => Any[e[k] for e in s.values] for k in parts)
    emit(s.port, Dict{String,Any}("domain" => s.domain, "x" => s.x, "values" => vals, "window" => s.window,
                                  "count" => s.count, "ended" => false), "stream::$(s.domain)::$(s.kind)")
end

end # module
'''
_CPP_HELPER = r'''// signet.hpp:  SIGNALS FOR C++ MODULES (C++23, standard library only)
// AUTHOR:      DANIEL DESAI
// UPDATED:     2026-12-23
// VERSION:     0.8.1
//
// Built into signet.py: Signet and Starfire put this on the include path, so
// a module just says #include <signet.hpp>. Inputs: signet::in<double>("voltage").
// Outputs: signet::out("power", power, "float"). The type is optional.

#pragma once
#if __has_include(<version>)
#include <version>
#endif
#if defined(__cpp_lib_mdspan)                   // view(): where the standard library has std::mdspan
#include <mdspan>
#endif
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <exception>
#include <fstream>
#include <functional>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

namespace signet {

template <class V> struct SeriesOf {
    std::string domain;
    std::vector<double> x;
    std::vector<V> values;
};
using Series = SeriesOf<double>;
using ComplexSeries = SeriesOf<std::complex<double>>;
using Complex = std::complex<double>;
struct Quaternion { double w = 0, x = 0, y = 0, z = 0; };      // w + xi + yj + zk
using QuaternionSeries = SeriesOf<Quaternion>;

// A real matrix (N = 2 axes), tensor (3) or tessar (4): its named axes (the first its domain), its cells with axis 0
// outermost (NaN is empty), and its regions, id -> cells (i, j, ...) from 0. support, peak, region and regions work as
// they do in Signet. A tessar's lattice: Z4 (every cell) or D4 (only cells whose index sum has this parity)
struct Lattice {
    std::string type = "Z4";
    int parity = 0;
};

template <size_t N> struct Grid {
    static_assert(N >= 2 && N <= 4, "a matrix, tensor or tessar has 2, 3 or 4 axes");
    std::vector<std::string> names;
    std::vector<std::vector<double>> coords;
    std::vector<double> cells;                  // NaN if empty; a complex one's real parts
    std::vector<std::pair<std::string, std::vector<std::array<size_t, N>>>> regs;
    std::vector<std::string> units = std::vector<std::string>(N);
    std::vector<double> imag;                   // a complex one's imaginary parts; empty if real
    Lattice lattice;

    static std::string word() { return N == 2 ? "matrix" : N == 3 ? "tensor" : "tessar"; }
    // Read-only, without copying: the cells, axis 0 outermost, and the extents
    const double* data() const { return cells.data(); }
    const double* imag_data() const { return imag.empty() ? nullptr : imag.data(); }
    std::array<size_t, N> extents() const { std::array<size_t, N> e{}; for (size_t k = 0; k < N; k++) e[k] = coords[k].size(); return e; }
    bool is_complex() const { return !imag.empty(); }
    // A cell's place in cells: index(i, j, ...), one index per axis
    template <class... I> size_t index(I... i) const {
        static_assert(sizeof...(I) == N, "one index per axis");
        const size_t x[] = {size_t(i)...};
        size_t n = 0;
        for (size_t k = 0; k < N; k++) n = n * coords[k].size() + x[k];
        return n;
    }
    // One cell as complex: {NaN, NaN} if empty
    template <class... I> std::complex<double> cat(I... i) const {
        size_t n = index(i...);
        return {cells.at(n), imag.empty() ? (std::isnan(cells[n]) ? NAN : 0.0) : imag.at(n)};
    }

    size_t axis(const std::string& a) const {
        for (size_t k = 0; k < names.size(); k++) if (names[k] == a) return k;
        throw std::invalid_argument("this " + word() + " has no axis " + a);
    }
    size_t stride(size_t k) const { size_t s = 1; for (size_t m = k + 1; m < N; m++) s *= coords[m].size(); return s; }
    // One cell: at(i, j, ...); NaN if empty
    template <class... I> double at(I... i) const { return cells.at(index(i...)); }
#if defined(__cpp_lib_mdspan)
    // The cells as an N-D view: view()[i, j, ...]
    auto view() const { return view_(std::make_index_sequence<N>{}); }
    template <size_t... K> auto view_(std::index_sequence<K...>) const { return std::mdspan(cells.data(), coords[K].size()...); }
#endif
    std::vector<std::string> regions() const { std::vector<std::string> r; for (const auto& g : regs) r.push_back(g.first); return r; }
    bool filled(size_t c) const { return !std::isnan(cells[c]) || (!imag.empty() && !std::isnan(imag[c])); }
    // [lo, hi]: how far the occupied cells reach on an axis, to their edges; NaN, NaN if none is occupied
    std::array<double, 2> support(const std::string& a) const {
        const size_t k = axis(a), st = stride(k), n = coords[k].size();
        size_t lo = n, hi = 0;
        for (size_t c = 0; c < cells.size(); c++)
            if (filled(c)) { size_t j = c / st % n; lo = std::min(lo, j); hi = std::max(hi, j); }
        if (lo == n) return {NAN, NAN};
        const auto& x = coords[k];
        auto edge = [&](size_t j, int s) {      // midway to the neighbour; past the ends, as far
            long m = (long)j + s;
            if (m >= 0 && m < (long)n) return (x[j] + x[m]) / 2;
            return n > 1 ? x[j] + (x[j] - x[j - s]) / 2 : x[j] + s / 2.0;
        };
        double a0 = edge(lo, -1), a1 = edge(hi, 1);
        return {std::min(a0, a1), std::max(a0, a1)};
    }
    // The strongest cell's coordinate on an axis; NaN if none is occupied
    double peak(const std::string& a) const {
        const size_t k = axis(a), st = stride(k), n = coords[k].size();
        std::vector<double> best(n, -1);
        for (size_t c = 0; c < cells.size(); c++)
            if (filled(c)) best[c / st % n] = std::max(best[c / st % n], imag.empty() ? std::fabs(cells[c]) : std::hypot(cells[c], imag[c]));
        size_t j = std::max_element(best.begin(), best.end()) - best.begin();
        return best[j] < 0 ? NAN : coords[k][j];
    }
    // Only that region's cells
    Grid region(const std::string& id) const {
        for (const auto& g : regs) {
            if (g.first != id) continue;
            Grid t{names, coords, std::vector<double>(cells.size(), NAN), {g}, units,
                   imag.empty() ? std::vector<double>{} : std::vector<double>(imag.size(), NAN), lattice};
            for (const auto& c : g.second) {
                size_t n = 0;
                for (size_t k = 0; k < N; k++) n = n * coords[k].size() + c[k];
                t.cells[n] = cells[n];
                if (!imag.empty()) t.imag[n] = imag[n];
            }
            return t;
        }
        throw std::invalid_argument("this " + word() + " has no region " + id);
    }
};
using Matrix = Grid<2>;
using Tensor = Grid<3>;
using Tessar = Grid<4>;

// Series of vectors (each the same length) and of named arrays (each the same shape)
using VectorSeries = SeriesOf<std::vector<double>>;
using ComplexVectorSeries = SeriesOf<std::vector<Complex>>;
using QuaternionVectorSeries = SeriesOf<std::vector<Quaternion>>;
using MatrixSeries = SeriesOf<Matrix>;
using TensorSeries = SeriesOf<Tensor>;
using TessarSeries = SeriesOf<Tessar>;

// This run's celerity (SIGNET_CELERITY), or 0 when nothing sets one.
inline double celerity() {
    const char* v = std::getenv("SIGNET_CELERITY");
    return v && *v ? std::strtod(v, nullptr) : 0.0;
}

namespace detail {

inline std::string env(const std::string& key) {
    for (const char* p : {"SIGNET_", "STARFIRE_"})
        if (const char* v = std::getenv((p + key).c_str())) return v;
    throw std::runtime_error("SIGNET_" + key + " is not set (run from Signet or Starfire)");
}

struct Record {
    std::string type, shape;
    std::vector<std::string> tok;
};

inline std::string unescape(const std::string& t) {
    if (t == "\\e") return "";
    std::string s;
    for (size_t i = 0; i < t.size(); i++) {
        if (t[i] != '\\' || i + 1 == t.size()) { s += t[i]; continue; }
        char c = t[++i];
        s += c == 's' ? ' ' : c == 't' ? '\t' : c == 'n' ? '\n' : c == 'r' ? '\r' : c;
    }
    return s;
}

inline const std::map<std::string, Record>& inputs() {
    static const std::map<std::string, Record> m = [] {
        std::map<std::string, Record> out;
        const char* path = std::getenv("SIGNET_SIGNALS_TXT");
        if (!path) path = std::getenv("STARFIRE_SIGNALS_TXT");
        if (!path) return out;                       // a module with no inputs
        std::ifstream f(path);
        if (!f) throw std::runtime_error(std::string("can't read ") + path);
        std::string line;
        while (std::getline(f, line)) {
            std::vector<std::string> field;
            size_t a = 0, b;
            while ((b = line.find('\t', a)) != std::string::npos && field.size() < 3) { field.push_back(line.substr(a, b - a)); a = b + 1; }
            field.push_back(line.substr(a));
            if (field.size() != 4) continue;
            Record r{field[1], field[2], {}};
            std::istringstream words(field[3]);
            for (std::string w; words >> w;) r.tok.push_back(w);
            out[field[0]] = r;
        }
        return out;
    }();
    return m;
}

inline const Record& get(const std::string& name) {
    auto it = inputs().find(name);
    if (it == inputs().end()) throw std::runtime_error("no input " + name + " (see the point's Signet code)");
    return it->second;
}

inline double num(const std::string& t) { return std::strtod(t.c_str(), nullptr); }   // "nan" reads as NaN

[[noreturn]] inline void wrong(const std::string& name, const Record& r, const char* want) {
    throw std::runtime_error("input " + name + " is " + r.type + ", not " + want);
}

inline void need(const std::string& name, const Record& r, const char* shape, const char* want) {
    if (r.shape != shape) wrong(name, r, want);
}

template <class T, class = void> struct Reader;

template <class T> struct Reader<T, std::enable_if_t<std::is_floating_point_v<T>>> {
    static T read(const std::string& n, const Record& r) {
        need(n, r, "s", "a number");
        if (r.type == "bool" || r.type == "text") wrong(n, r, "a number");
        return (T)num(r.tok.at(0));
    }
};
template <class T> struct Reader<T, std::enable_if_t<std::is_integral_v<T> && !std::is_same_v<T, bool>>> {
    static T read(const std::string& n, const Record& r) {
        need(n, r, "s", "an integer");
        if (r.type != "int" && r.type != "hex") wrong(n, r, "an integer");
        return (T)std::strtoll(r.tok.at(0).c_str(), nullptr, 10);
    }
};
template <> struct Reader<bool> {
    static bool read(const std::string& n, const Record& r) {
        need(n, r, "s", "a bool");
        if (r.type != "bool") wrong(n, r, "a bool");
        return r.tok.at(0) == "true";
    }
};
template <> struct Reader<std::string> {
    static std::string read(const std::string& n, const Record& r) {
        need(n, r, "s", "text");
        if (r.type != "text") wrong(n, r, "text");
        return r.tok.empty() ? "" : unescape(r.tok[0]);
    }
};
template <> struct Reader<Complex> {
    static Complex read(const std::string& n, const Record& r) {
        need(n, r, "c", "a complex number");
        return {num(r.tok.at(0)), num(r.tok.at(1))};
    }
};
template <> struct Reader<Quaternion> {           // a real or complex number is read as a quaternion too
    static Quaternion read(const std::string& n, const Record& r) {
        if (r.shape == "s" && r.type != "bool" && r.type != "text") return {num(r.tok.at(0)), 0, 0, 0};
        if (r.shape == "c") return {num(r.tok.at(0)), num(r.tok.at(1)), 0, 0};
        need(n, r, "q", "a quaternion");
        return {num(r.tok.at(0)), num(r.tok.at(1)), num(r.tok.at(2)), num(r.tok.at(3))};
    }
};
template <class T> struct Reader<std::vector<T>, std::enable_if_t<std::is_arithmetic_v<T> && !std::is_same_v<T, bool>>> {
    static std::vector<T> read(const std::string& n, const Record& r) {
        need(n, r, "v", "a vector of numbers");
        if (r.type == "vector::text" || r.type == "vector::bool") wrong(n, r, "a vector of numbers");
        std::vector<T> v;
        for (const auto& t : r.tok) v.push_back(std::is_floating_point_v<T> ? (T)num(t) : (T)std::strtoll(t.c_str(), nullptr, 10));
        return v;
    }
};
template <> struct Reader<std::vector<std::string>> {
    static std::vector<std::string> read(const std::string& n, const Record& r) {
        need(n, r, "v", "a vector of text");
        if (r.type != "vector::text") wrong(n, r, "a vector of text");
        std::vector<std::string> v;
        for (const auto& t : r.tok) v.push_back(unescape(t));
        return v;
    }
};
template <> struct Reader<std::vector<Complex>> {
    static std::vector<Complex> read(const std::string& n, const Record& r) {
        need(n, r, "vc", "a vector of complex numbers");
        std::vector<Complex> v;
        for (size_t i = 0; i + 1 < r.tok.size(); i += 2) v.emplace_back(num(r.tok[i]), num(r.tok[i + 1]));
        return v;
    }
};
template <> struct Reader<std::vector<Quaternion>> {
    static std::vector<Quaternion> read(const std::string& n, const Record& r) {
        need(n, r, "vq", "a vector of quaternions");
        std::vector<Quaternion> v;
        for (size_t i = 0; i + 3 < r.tok.size(); i += 4) v.push_back({num(r.tok[i]), num(r.tok[i + 1]), num(r.tok[i + 2]), num(r.tok[i + 3])});
        return v;
    }
};
template <> struct Reader<QuaternionSeries> {
    static QuaternionSeries read(const std::string& n, const Record& r) {
        need(n, r, "xq", "a quaternion series");
        size_t k = std::strtoul(r.tok.at(1).c_str(), nullptr, 10);
        QuaternionSeries s{r.tok[0], {}, {}};
        for (size_t i = 0; i < k; i++) {
            s.x.push_back(num(r.tok.at(2 + i)));
            size_t j = 2 + k + 4 * i;
            s.values.push_back({num(r.tok.at(j)), num(r.tok.at(j + 1)), num(r.tok.at(j + 2)), num(r.tok.at(j + 3))});
        }
        return s;
    }
};
template <> struct Reader<Series> {
    static Series read(const std::string& n, const Record& r) {
        need(n, r, "xs", "a real series");
        size_t k = std::strtoul(r.tok.at(1).c_str(), nullptr, 10);
        Series s{r.tok[0], {}, {}};
        for (size_t i = 0; i < k; i++) { s.x.push_back(num(r.tok.at(2 + i))); s.values.push_back(num(r.tok.at(2 + k + i))); }
        return s;
    }
};
// One matrix, tensor or tessar from the tokens at i: per axis name, n, coords; the cells; the regions; then, if
// tokens are left (always within a series), each axis' units and the lattice
template <size_t N> Grid<N> grid(const std::vector<std::string>& tok, size_t& i, bool cx) {
    Grid<N> t;
    size_t cells = 1;
    for (size_t k = 0; k < N; k++) {
        t.names.push_back(unescape(tok.at(i++)));
        size_t m = std::strtoul(tok.at(i++).c_str(), nullptr, 10);
        std::vector<double> x;
        for (size_t j = 0; j < m; j++) x.push_back(num(tok.at(i++)));
        t.coords.push_back(x);
        cells *= m;
    }
    for (size_t c = 0; c < cells; c++) {
        t.cells.push_back(num(tok.at(i++)));
        if (cx) t.imag.push_back(num(tok.at(i++)));
    }
    size_t g = std::strtoul(tok.at(i++).c_str(), nullptr, 10);
    for (size_t q = 0; q < g; q++) {
        std::string id = unescape(tok.at(i++));
        size_t m = std::strtoul(tok.at(i++).c_str(), nullptr, 10);
        std::vector<std::array<size_t, N>> cs;
        for (size_t j = 0; j < m; j++) {
            std::array<size_t, N> c{};
            for (size_t k = 0; k < N; k++) c[k] = std::strtoul(tok.at(i++).c_str(), nullptr, 10);
            cs.push_back(c);
        }
        t.regs.emplace_back(id, cs);
    }
    if (i + N + 2 <= tok.size()) {         // each axis' units, then the lattice and its parity
        for (size_t k = 0; k < N; k++) t.units[k] = unescape(tok[i++]);
        t.lattice.type = tok[i++];
        t.lattice.parity = std::atoi(tok[i++].c_str());
    }
    return t;
}
inline std::string tag(size_t n) { return n == 4 ? "" : std::to_string(n); }     // ts, tc: a tessar; ts2, tc3: a matrix, a tensor
// A bus: its fields, read as any input is. bus.in<double>("fea.peak")
struct Bus {
    std::string name;
    std::vector<std::string> fields() const {
        std::vector<std::string> f;
        for (const auto& [k, r] : inputs()) if (k.size() > name.size() + 1 && k.compare(0, name.size() + 1, name + ".") == 0) f.push_back(k.substr(name.size() + 1));
        return f;
    }
    bool has(const std::string& field) const { return inputs().count(name + "." + field) > 0; }
    template <class T> T in(const std::string& field) const {
        if (!has(field)) throw std::runtime_error("bus " + name + " has no field " + field);
        return Reader<T>::read(name + "." + field, get(name + "." + field));
    }
};
template <> struct Reader<Bus> {
    static Bus read(const std::string& n, const Record& r) {
        if (r.type != "bus") wrong(n, r, "a bus");
        return Bus{n};
    }
};

template <size_t N> struct Reader<Grid<N>> {
    static Grid<N> read(const std::string& n, const Record& r) {
        if (r.shape != "ts" + tag(N) && r.shape != "tc" + tag(N)) wrong(n, r, N == 2 ? "a matrix" : N == 3 ? "a tensor" : "a tessar");
        size_t i = 0;
        return grid<N>(r.tok, i, r.shape == "tc" + tag(N));
    }
};
// A series of vectors: xv, xvc, xvq (domain, n, m, x..., then n vectors of m values); of named arrays: xts, xtc
// (+ 2 or 3 for a matrix or tensor: domain, n, x..., then each one as a tessar input is written, units and lattice too)
template <class E> struct Reader<SeriesOf<std::vector<E>>, std::enable_if_t<std::is_same_v<E, double> || std::is_same_v<E, Complex> ||
                                                                             std::is_same_v<E, Quaternion>>> {
    static SeriesOf<std::vector<E>> read(const std::string& n, const Record& r) {
        constexpr size_t w = std::is_same_v<E, double> ? 1 : std::is_same_v<E, Complex> ? 2 : 4;
        need(n, r, w == 1 ? "xv" : w == 2 ? "xvc" : "xvq",
             w == 1 ? "a series of real vectors" : w == 2 ? "a series of complex vectors" : "a series of quaternion vectors");
        size_t k = std::strtoul(r.tok.at(1).c_str(), nullptr, 10), m = std::strtoul(r.tok.at(2).c_str(), nullptr, 10), i = 3 + k;
        SeriesOf<std::vector<E>> s{r.tok[0], {}, {}};
        for (size_t j = 0; j < k; j++) s.x.push_back(num(r.tok.at(3 + j)));
        for (size_t j = 0; j < k; j++) {
            std::vector<E> v;
            for (size_t q = 0; q < m; q++, i += w) {
                if constexpr (w == 1) v.push_back(num(r.tok.at(i)));
                else if constexpr (w == 2) v.emplace_back(num(r.tok.at(i)), num(r.tok.at(i + 1)));
                else v.push_back({num(r.tok.at(i)), num(r.tok.at(i + 1)), num(r.tok.at(i + 2)), num(r.tok.at(i + 3))});
            }
            s.values.push_back(v);
        }
        return s;
    }
};
template <size_t N> struct Reader<SeriesOf<Grid<N>>> {
    static SeriesOf<Grid<N>> read(const std::string& n, const Record& r) {
        if (r.shape != "xts" + tag(N) && r.shape != "xtc" + tag(N))
            wrong(n, r, N == 2 ? "a series of matrices" : N == 3 ? "a series of tensors" : "a series of tessars");
        size_t k = std::strtoul(r.tok.at(1).c_str(), nullptr, 10), i = 2 + k;
        SeriesOf<Grid<N>> s{r.tok[0], {}, {}};
        for (size_t j = 0; j < k; j++) s.x.push_back(num(r.tok.at(2 + j)));
        for (size_t j = 0; j < k; j++) s.values.push_back(grid<N>(r.tok, i, r.shape[2] == 'c'));
        return s;
    }
};
template <> struct Reader<ComplexSeries> {
    static ComplexSeries read(const std::string& n, const Record& r) {
        need(n, r, "xc", "a complex series");
        size_t k = std::strtoul(r.tok.at(1).c_str(), nullptr, 10);
        ComplexSeries s{r.tok[0], {}, {}};
        for (size_t i = 0; i < k; i++) {
            s.x.push_back(num(r.tok.at(2 + i)));
            s.values.emplace_back(num(r.tok.at(2 + k + 2 * i)), num(r.tok.at(3 + k + 2 * i)));
        }
        return s;
    }
};

// A bridge file another module rewrites as both run (signals.bridge in Python): its latest tessar into t;
// false if it isn't there yet
inline bool bridge(const std::string& path, Tessar& t) {
    std::ifstream f(path);
    std::string line;
    if (!f || !std::getline(f, line)) return false;
    std::vector<std::string> field;
    size_t a = 0, b;
    while ((b = line.find('\t', a)) != std::string::npos && field.size() < 3) { field.push_back(line.substr(a, b - a)); a = b + 1; }
    field.push_back(line.substr(a));
    if (field.size() != 4) return false;
    Record r{field[1], field[2], {}};
    std::istringstream words(field[3]);
    for (std::string w; words >> w;) r.tok.push_back(w);
    t = Reader<Tessar>::read(path, r);
    return true;
}

// JSON text for the values written to a .sig; NaN and infinity become null, a float always shows a "."
inline std::string jnum(double d) {
    if (!std::isfinite(d)) return "null";
    char b[40];
    for (int p = 15; p <= 17; p++) {
        std::snprintf(b, sizeof b, "%.*g", p, d);
        if (std::strtod(b, nullptr) == d) break;
    }
    std::string s = b;
    if (s.find_first_of(".eE") == std::string::npos) s += ".0";
    return s;
}
inline std::string jstr(const std::string& t) {
    std::string s = "\"";
    for (unsigned char c : t) {
        if (c == '"' || c == '\\') { s += '\\'; s += (char)c; }
        else if (c == '\n') s += "\\n";
        else if (c == '\r') s += "\\r";
        else if (c == '\t') s += "\\t";
        else if (c < 0x20) { char b[8]; std::snprintf(b, sizeof b, "\\u%04x", c); s += b; }
        else s += (char)c;
    }
    return s + "\"";
}
inline bool floaty(const std::string& type) { return type.size() >= 5 && type.compare(type.size() - 5, 5, "float") == 0; }
inline std::string jint(long long v, const std::string& type) { return floaty(type) ? jnum((double)v) : std::to_string(v); }
inline std::string jlist(const std::vector<std::string>& items) {
    std::string s = "[";
    for (size_t i = 0; i < items.size(); i++) s += (i ? "," : "") + items[i];
    return s + "]";
}
template <class F, class C> std::vector<std::string> map(const C& c, F f) {
    std::vector<std::string> o;
    for (const auto& e : c) o.push_back(f(e));
    return o;
}
inline std::string jcomplex(Complex z) { return "{\"re\":" + jnum(z.real()) + ",\"im\":" + jnum(z.imag()) + "}"; }
inline std::string jcomplexes(const std::vector<Complex>& v) {
    return "{\"re\":" + jlist(map(v, [](Complex z) { return jnum(z.real()); })) + ",\"im\":" +
           jlist(map(v, [](Complex z) { return jnum(z.imag()); })) + "}";
}
inline std::string jquat(Quaternion q) {
    return "{\"w\":" + jnum(q.w) + ",\"x\":" + jnum(q.x) + ",\"y\":" + jnum(q.y) + ",\"z\":" + jnum(q.z) + "}";
}
inline std::string jquats(const std::vector<Quaternion>& v) {
    return "{\"w\":" + jlist(map(v, [](Quaternion q) { return jnum(q.w); })) + ",\"x\":" + jlist(map(v, [](Quaternion q) { return jnum(q.x); })) +
           ",\"y\":" + jlist(map(v, [](Quaternion q) { return jnum(q.y); })) + ",\"z\":" + jlist(map(v, [](Quaternion q) { return jnum(q.z); })) + "}";
}

// <prefix>-<module>.<name>.sig, written whole and then renamed: a reader never sees half a file
inline void emit(const std::string& name, const std::string& value, const std::string& type) {
    std::string prefix;
    try { prefix = env("PREFIX"); } catch (const std::runtime_error&) {}
    std::string path = (prefix.empty() ? "" : prefix + "-") + env("MODULE") + "." + name + ".sig", tmp = path + ".tmp";
    {
        std::ofstream f(tmp);
        f << "{\"value\":" << value << ",\"type\":" << jstr(type) << "}\n";
        if (!f) throw std::runtime_error("can't write " + tmp);
    }
    if (std::rename(tmp.c_str(), path.c_str()) != 0 && (std::remove(path.c_str()), std::rename(tmp.c_str(), path.c_str()) != 0))
        throw std::runtime_error("can't rename " + tmp);    // Windows won't rename over a file
}

// An error nobody catches ends the module with "signet: message" and exit code 2, not an abort
inline const bool terminate_installed = [] {
    std::set_terminate([] {
        try {
            if (auto e = std::current_exception()) std::rethrow_exception(e);
        } catch (const std::exception& e) {
            std::fprintf(stderr, "signet: %s\n", e.what());
            std::exit(2);
        } catch (...) {
        }
        std::abort();
    });
    return true;
}();

}  // namespace detail

inline bool has(const std::string& name) { return detail::inputs().count(name) > 0; }
using detail::bridge;
using detail::Bus;

// An input by name: in<double>("v"), in<long long>("n"), in<bool>, in<std::string>, in<std::complex<double>>,
// in<signet::Quaternion>, in<std::vector<double>> (or int, std::string, complex, Quaternion), in<signet::Series>,
// in<signet::ComplexSeries>, in<signet::QuaternionSeries>, in<signet::Matrix>, in<signet::Tensor>, in<signet::Tessar>,
// in<signet::VectorSeries> (ComplexVectorSeries, QuaternionVectorSeries), in<signet::TessarSeries> (MatrixSeries, TensorSeries),
// in<signet::Bus>
template <class T> T in(const std::string& name) { return detail::Reader<T>::read(name, detail::get(name)); }

// Outputs. The type is optional ("float", "vector::float", ...); a float type turns whole numbers into floats.
template <class T, class = std::enable_if_t<std::is_floating_point_v<T>>>
void out(const std::string& name, T v, const std::string& type = "float") { detail::emit(name, detail::jnum(v), type); }
template <class T, class = std::enable_if_t<std::is_integral_v<T> && !std::is_same_v<T, bool>>, class = void>
void out(const std::string& name, T v, const std::string& type = "int") { detail::emit(name, detail::jint((long long)v, type), type); }
inline void out(const std::string& name, bool v, const std::string& type = "bool") { detail::emit(name, v ? "true" : "false", type); }
inline void out(const std::string& name, const std::string& v, const std::string& type = "text") { detail::emit(name, detail::jstr(v), type); }
inline void out(const std::string& name, const char* v, const std::string& type = "text") { detail::emit(name, detail::jstr(v), type); }
inline void out(const std::string& name, Complex v, const std::string& type = "complex") { detail::emit(name, detail::jcomplex(v), type); }
inline void out(const std::string& name, Quaternion v, const std::string& type = "quaternion") { detail::emit(name, detail::jquat(v), type); }
inline void out(const std::string& name, const std::vector<Quaternion>& v, const std::string& type = "vector::quaternion") {
    detail::emit(name, detail::jquats(v), type);
}
namespace detail {
// A matrix, tensor or tessar as JSON, checked: NaN cells are null; a D4 tessar's occupied cells must have its parity
template <size_t N> std::string jgrid(const Grid<N>& t, const std::string& name) {
    const auto e = t.extents();
    size_t n = 1;
    for (size_t k = 0; k < N; k++) n *= e[k];
    const bool d4 = N == 4 && t.lattice.type == "D4";
    const std::string w = Grid<N>::word();
    if (t.names.size() != N || t.coords.size() != N || t.cells.size() != n || (t.is_complex() && t.imag.size() != n))
        throw std::invalid_argument("output " + name + ": a " + w + "'s cells must be shaped like its axes");
    if ((d4 ? (n + 1) / 2 : n) > 16000000)
        throw std::invalid_argument("output " + name + ": a " + w + " holds at most 16,000,000 cells" + (d4 ? " on its D4 lattice" : ""));
    for (size_t c = 0; d4 && c < n; c++) {
        size_t sum = 0, q = c;
        std::string at;
        for (size_t k = N; k-- > 0; q /= e[k]) { sum += q % e[k]; at = std::to_string(q % e[k]) + (at.empty() ? "" : ", " + at); }
        if (!std::isnan(t.cells[c]) && int(sum % 2) != t.lattice.parity)
            throw std::invalid_argument("output " + name + ": this tessar is D4 (parity " + std::to_string(t.lattice.parity) +
                                        ") but cell [" + at + "] is occupied");
    }
    auto nested = [&](const std::vector<double>& v) {
        std::string s;
        for (size_t c = 0; c < n; c++) {
            size_t q = c, open = 0, close = 0;          // a bracket opens for each axis this cell starts, and closes for each it ends
            for (size_t k = N; k-- > 0; q /= e[k]) { if (q % e[k] != 0) break; open++; }
            q = c;
            for (size_t k = N; k-- > 0; q /= e[k]) { if (q % e[k] != e[k] - 1) break; close++; }
            s += (c ? "," : "") + std::string(open, '[') + detail::jnum(std::isnan(t.cells[c]) ? NAN : v[c]) + std::string(close, ']');
        }
        return n ? s : std::string(N, '[') + std::string(N, ']');
    };
    std::string js = "{\"axes\":[";
    for (size_t k = 0; k < N; k++) {
        js += std::string(k ? "," : "") + "{\"name\":" + detail::jstr(t.names[k]) + ",\"coords\":" + detail::jlist(detail::map(t.coords[k], detail::jnum));
        if (!t.units[k].empty()) js += ",\"units\":" + detail::jstr(t.units[k]);
        js += "}";
    }
    js += "],\"values\":" + (t.is_complex() ? "{\"re\":" + nested(t.cells) + ",\"im\":" + nested(t.imag) + "}" : nested(t.cells));
    if (!t.regs.empty()) {
        js += ",\"regions\":[";
        for (size_t g = 0; g < t.regs.size(); g++) {
            js += std::string(g ? "," : "") + "{\"id\":" + detail::jstr(t.regs[g].first) + ",\"cells\":[";
            for (size_t c = 0; c < t.regs[g].second.size(); c++) {
                js += std::string(c ? "," : "") + "[";
                for (size_t k = 0; k < N; k++) js += std::string(k ? "," : "") + std::to_string(t.regs[g].second[c][k]);
                js += "]";
            }
            js += "]}";
        }
        js += "]";
    }
    if (d4) js += ",\"lattice\":{\"type\":\"D4\",\"parity\":" + std::to_string(t.lattice.parity) + "}";
    return js + "}";
}
template <size_t N> std::string kind(const Grid<N>& t) { return Grid<N>::word() + (t.is_complex() ? "::complex" : "::float"); }
inline std::string kind(double) { return "float"; }
inline std::string kind(Complex) { return "complex"; }
inline std::string kind(Quaternion) { return "quaternion"; }
inline std::string kind(const std::vector<double>&) { return "vector::float"; }
inline std::string kind(const std::vector<Complex>&) { return "vector::complex"; }
inline std::string kind(const std::vector<Quaternion>&) { return "vector::quaternion"; }
inline size_t numbers_in(double) { return 1; }
inline size_t numbers_in(Complex) { return 1; }
inline size_t numbers_in(Quaternion) { return 1; }
template <class E> size_t numbers_in(const std::vector<E>& v) { return std::max<size_t>(1, v.size()); }
template <size_t N> size_t numbers_in(const Grid<N>& t) { return std::max<size_t>(1, t.cells.size()); }
// A series' or stream's values, one sample per element: numbers as a list; complex and quaternion samples, and
// vectors of them, by part ({"re": [...], "im": [...]}); vectors as a list of lists; named arrays as a list of them
template <class C> std::string jvalues(const C& v, const std::string& name) {
    using V = typename C::value_type;
    if constexpr (std::is_same_v<V, double>) return jlist(map(v, jnum));
    else if constexpr (std::is_same_v<V, Complex>) return jcomplexes(std::vector<Complex>(v.begin(), v.end()));
    else if constexpr (std::is_same_v<V, Quaternion>) return jquats(std::vector<Quaternion>(v.begin(), v.end()));
    else if constexpr (std::is_same_v<V, std::vector<double>>) return jlist(map(v, [](const V& e) { return jlist(map(e, jnum)); }));
    else if constexpr (std::is_same_v<V, std::vector<Complex>>) {
        auto part = [&](double (*f)(const Complex&)) { return jlist(map(v, [&](const V& e) { return jlist(map(e, [&](Complex z) { return jnum(f(z)); })); })); };
        return "{\"re\":" + part([](const Complex& z) { return z.real(); }) + ",\"im\":" + part([](const Complex& z) { return z.imag(); }) + "}";
    } else if constexpr (std::is_same_v<V, std::vector<Quaternion>>) {
        auto part = [&](double Quaternion::*m) { return jlist(map(v, [&](const V& e) { return jlist(map(e, [&](const Quaternion& q) { return jnum(q.*m); })); })); };
        return "{\"w\":" + part(&Quaternion::w) + ",\"x\":" + part(&Quaternion::x) + ",\"y\":" + part(&Quaternion::y) + ",\"z\":" + part(&Quaternion::z) + "}";
    } else return jlist(map(v, [&](const V& e) { return jgrid(e, name); }));
}
// Samples must share a shape: one vector length, or one named array's axes
template <class V> bool same_shape(const V&, const V&) { return true; }
template <class E> bool same_shape(const std::vector<E>& a, const std::vector<E>& b) { return a.size() == b.size(); }
template <size_t N> bool same_shape(const Grid<N>& a, const Grid<N>& b) {
    return a.names == b.names && a.coords == b.coords && a.is_complex() == b.is_complex();
}
}  // namespace detail

// A matrix, tensor or tessar: NaN cells are written as null; a D4 tessar's occupied cells must have its parity
template <size_t N> void out(const std::string& name, const Grid<N>& t) { detail::emit(name, detail::jgrid(t, name), detail::kind(t)); }
// A series of vectors or of named arrays: out("frames", s) writes series::<domain>::tessar::float, and so on
template <class V, class = std::enable_if_t<!std::is_arithmetic_v<V> && !std::is_same_v<V, Complex> && !std::is_same_v<V, Quaternion>>>
void out(const std::string& name, const SeriesOf<V>& s, const std::string& type = "") {
    if (s.x.size() != s.values.size()) throw std::invalid_argument("output " + name + ": a series' x and values differ in length");
    size_t total = 0;
    for (const auto& v : s.values) {
        if (!detail::same_shape(v, s.values.front())) throw std::invalid_argument("output " + name + ": a series' samples must share one shape");
        total += detail::numbers_in(v);
    }
    if (total > 4000000) throw std::invalid_argument("output " + name + ": a series holds at most 4,000,000 numbers, got " + std::to_string(total));
    const std::string k = s.values.empty() ? "float" : detail::kind(s.values.front());
    detail::emit(name, "{\"domain\":" + detail::jstr(s.domain) + ",\"x\":" + detail::jlist(detail::map(s.x, detail::jnum)) +
                           ",\"values\":" + detail::jvalues(s.values, name) + "}",
                 type.empty() ? "series::" + s.domain + "::" + k : type);
}
inline void out(const std::string& name, const QuaternionSeries& s, const std::string& type = "") {
    detail::emit(name, "{\"domain\":" + detail::jstr(s.domain) + ",\"x\":" + detail::jlist(detail::map(s.x, detail::jnum)) +
                           ",\"values\":" + detail::jquats(s.values) + "}",
                 type.empty() ? "series::" + s.domain + "::quaternion" : type);
}
template <class T, class = std::enable_if_t<std::is_floating_point_v<T>>>
void out(const std::string& name, const std::vector<T>& v, const std::string& type = "vector::float") {
    detail::emit(name, detail::jlist(detail::map(v, [](T e) { return detail::jnum(e); })), type);
}
template <class T, class = std::enable_if_t<std::is_integral_v<T> && !std::is_same_v<T, bool>>, class = void>
void out(const std::string& name, const std::vector<T>& v, const std::string& type = "vector::int") {
    detail::emit(name, detail::jlist(detail::map(v, [&](T e) { return detail::jint((long long)e, type); })), type);
}
inline void out(const std::string& name, const std::vector<std::string>& v, const std::string& type = "vector::text") {
    detail::emit(name, detail::jlist(detail::map(v, detail::jstr)), type);
}
inline void out(const std::string& name, const std::vector<Complex>& v, const std::string& type = "vector::complex") {
    detail::emit(name, detail::jcomplexes(v), type);
}
inline void out(const std::string& name, const Series& s, const std::string& type = "") {
    detail::emit(name, "{\"domain\":" + detail::jstr(s.domain) + ",\"x\":" + detail::jlist(detail::map(s.x, detail::jnum)) +
                           ",\"values\":" + detail::jlist(detail::map(s.values, detail::jnum)) + "}",
                 type.empty() ? "series::" + s.domain + "::float" : type);
}
inline void out(const std::string& name, const ComplexSeries& s, const std::string& type = "") {
    detail::emit(name, "{\"domain\":" + detail::jstr(s.domain) + ",\"x\":" + detail::jlist(detail::map(s.x, detail::jnum)) +
                           ",\"values\":" + detail::jcomplexes(s.values) + "}",
                 type.empty() ? "series::" + s.domain + "::complex" : type);
}

// An output stream: signet::Stream volts("volts"); volts.write(t, v). Its .sig keeps the last `window` samples,
// rewritten whole at each write: 1024 unless given, or as many as fit in 4,000,000 numbers when each sample is a big
// vector or a named array. signet::ComplexStream takes complex values, QuaternionStream quaternions, VectorStream
// (and ComplexVectorStream, QuaternionVectorStream) vectors of one length, and MatrixStream, TensorStream and
// TessarStream named arrays of one shape.
template <class V> class StreamOf {
  public:
    explicit StreamOf(std::string name, std::string domain = "time", size_t window = 0)
        : name_(std::move(name)), domain_(std::move(domain)), window_(window) {}
    void write(double t, V v) {
        if (!std::isfinite(t)) throw std::invalid_argument("a stream's t must be a finite number");
        if (v_.empty() && count_ == 0) {
            const size_t most = std::max<size_t>(1, 4000000 / detail::numbers_in(v));
            if (window_ == 0) window_ = std::min<size_t>(1024, most);
            else if (window_ > most)
                throw std::invalid_argument("stream " + name_ + ": the window can be at most " + std::to_string(most) + " samples this big");
        } else if (!detail::same_shape(v, v_.front())) {
            throw std::invalid_argument("stream " + name_ + ": every sample must have the first one's shape");
        }
        x_.push_back(t);
        v_.push_back(v);
        if (x_.size() > window_) { x_.pop_front(); v_.pop_front(); }
        count_++;
        detail::emit(name_, "{\"domain\":" + detail::jstr(domain_) + ",\"x\":" + detail::jlist(detail::map(x_, detail::jnum)) +
                                ",\"values\":" + detail::jvalues(v_, name_) + ",\"window\":" + std::to_string(window_) + ",\"count\":" +
                                std::to_string(count_) + ",\"ended\":false}",
                     "stream::" + domain_ + "::" + detail::kind(v_.front()));
    }

  private:
    std::string name_, domain_;
    size_t window_, count_ = 0;
    std::deque<double> x_;
    std::deque<V> v_;
};
using Stream = StreamOf<double>;
using ComplexStream = StreamOf<Complex>;
using QuaternionStream = StreamOf<Quaternion>;
using VectorStream = StreamOf<std::vector<double>>;
using ComplexVectorStream = StreamOf<std::vector<Complex>>;
using QuaternionVectorStream = StreamOf<std::vector<Quaternion>>;
using MatrixStream = StreamOf<Matrix>;
using TensorStream = StreamOf<Tensor>;
using TessarStream = StreamOf<Tessar>;

namespace detail {
// A stream's .sig, read without a JSON library: the window's x and values, count and ended.
inline size_t key(const std::string& s, const char* k, size_t from = 0) {
    std::string q = std::string("\"") + k + "\"";
    for (size_t p = s.find(q, from); p != std::string::npos; p = s.find(q, p + 1)) {
        size_t i = p + q.size();
        while (i < s.size() && s[i] == ' ') i++;
        if (i < s.size() && s[i] == ':') {
            i++;
            while (i < s.size() && s[i] == ' ') i++;
            return i;
        }
    }
    return std::string::npos;
}
inline std::vector<double> numbers(const std::string& s, size_t i) {
    std::vector<double> out;
    if (i == std::string::npos || s[i] != '[') return out;
    size_t end = s.find(']', i);
    if (end == std::string::npos) return out;
    std::string body = s.substr(i + 1, end - i - 1);
    std::stringstream ss(body);
    for (std::string t; std::getline(ss, t, ',');) {
        size_t a = t.find_first_not_of(' ');
        if (a == std::string::npos) continue;
        out.push_back(t.compare(a, 4, "null") == 0 ? NAN : std::strtod(t.c_str() + a, nullptr));
    }
    return out;
}
struct StreamRead {
    std::vector<double> x, v;
    long long count = 0;
    bool ended = false;
};
inline StreamRead read_stream(const std::string& path) {
    StreamRead r;
    std::ifstream f(path);
    if (!f) return r;
    std::stringstream ss;
    ss << f.rdbuf();
    std::string s = ss.str();
    size_t vi = key(s, "values");
    if (vi != std::string::npos && (s[vi] == '{' || s.compare(vi, 2, "[[") == 0 || s.compare(vi, 2, "[{") == 0))
        throw std::runtime_error(path + " holds complex, quaternion, vector or array samples: read it as a signet::ComplexStreamIn, TessarStreamIn ...");
    r.x = numbers(s, key(s, "x"));
    r.v = numbers(s, vi);
    if (r.v.size() != r.x.size()) return StreamRead{};      // caught between writes: try again
    size_t c = key(s, "count");
    r.count = c == std::string::npos ? (long long)r.x.size() : std::strtoll(s.c_str() + c, nullptr, 10);
    size_t e = key(s, "ended");
    r.ended = e != std::string::npos && s[e] == 't';
    return r;
}
}  // namespace detail

namespace detail {
// A small JSON reader (standard library only), for streams whose samples aren't plain numbers
struct Json {
    enum Kind { Null, Bool, Number, String, Array, Object } kind = Null;
    double num = NAN;
    bool b = false;
    std::string str;
    std::vector<Json> arr;
    std::vector<std::pair<std::string, Json>> obj;
    const Json& operator[](const std::string& k) const {
        static const Json none;
        for (const auto& p : obj) if (p.first == k) return p.second;
        return none;
    }
    double number() const { return kind == Number ? num : NAN; }
};
inline Json parse_json(const std::string& s, size_t& i) {
    auto ws = [&] { while (i < s.size() && std::isspace((unsigned char)s[i])) i++; };
    auto bad = [&]() -> Json { throw std::runtime_error("bad JSON"); };
    ws();
    Json j;
    if (i >= s.size()) return bad();
    const char c = s[i];
    if (c == '{' || c == '[') {
        j.kind = c == '{' ? Json::Object : Json::Array;
        i++;
        ws();
        if (i < s.size() && s[i] == (c == '{' ? '}' : ']')) { i++; return j; }
        for (;;) {
            if (c == '{') {
                Json k = parse_json(s, i);
                ws();
                if (k.kind != Json::String || i >= s.size() || s[i] != ':') return bad();
                i++;
                j.obj.emplace_back(k.str, parse_json(s, i));
            } else {
                j.arr.push_back(parse_json(s, i));
            }
            ws();
            if (i < s.size() && s[i] == ',') { i++; continue; }
            if (i < s.size() && s[i] == (c == '{' ? '}' : ']')) { i++; return j; }
            return bad();
        }
    }
    if (c == '"') {
        j.kind = Json::String;
        for (i++; i < s.size() && s[i] != '"'; i++) {
            if (s[i] != '\\') { j.str += s[i]; continue; }
            if (++i >= s.size()) return bad();
            const char e = s[i];
            if (e == 'u' && i + 4 < s.size()) {         // \uXXXX as UTF-8
                unsigned u = std::stoul(s.substr(i + 1, 4), nullptr, 16);
                i += 4;
                if (u < 0x80) j.str += (char)u;
                else if (u < 0x800) { j.str += (char)(0xC0 | u >> 6); j.str += (char)(0x80 | (u & 0x3F)); }
                else { j.str += (char)(0xE0 | u >> 12); j.str += (char)(0x80 | (u >> 6 & 0x3F)); j.str += (char)(0x80 | (u & 0x3F)); }
            } else {
                j.str += e == 'n' ? '\n' : e == 't' ? '\t' : e == 'r' ? '\r' : e == 'b' ? '\b' : e == 'f' ? '\f' : e;
            }
        }
        if (i >= s.size()) return bad();
        i++;
        return j;
    }
    if (s.compare(i, 4, "null") == 0) { i += 4; return j; }
    if (s.compare(i, 4, "true") == 0) { i += 4; j.kind = Json::Bool; j.b = true; return j; }
    if (s.compare(i, 5, "false") == 0) { i += 5; j.kind = Json::Bool; return j; }
    char* e = nullptr;
    j.num = std::strtod(s.c_str() + i, &e);
    if (e == s.c_str() + i) return bad();
    j.kind = Json::Number;
    i = e - s.c_str();
    return j;
}
inline std::vector<double> nums(const Json& a) {
    std::vector<double> v;
    for (const auto& e : a.arr) v.push_back(e.number());
    return v;
}
// A matrix, tensor or tessar from its JSON
template <size_t N> Grid<N> grid_json(const Json& g) {
    Grid<N> t;
    const auto& ax = g["axes"].arr;
    if (ax.size() != N) throw std::runtime_error("a stream sample isn't a " + Grid<N>::word());
    for (size_t k = 0; k < N; k++) {
        t.names.push_back(ax[k]["name"].str);
        t.coords.push_back(nums(ax[k]["coords"]));
        t.units[k] = ax[k]["units"].str;
    }
    const Json& v = g["values"];
    const bool cx = v.kind == Json::Object;
    std::function<void(const Json&, size_t, std::vector<double>&)> flat = [&](const Json& a, size_t d, std::vector<double>& out) {
        if (d == N) { out.push_back(a.number()); return; }
        for (const auto& e : a.arr) flat(e, d + 1, out);
    };
    flat(cx ? v["re"] : v, 0, t.cells);
    if (cx) {
        flat(v["im"], 0, t.imag);
        for (size_t c = 0; c < t.cells.size(); c++) if (std::isnan(t.cells[c])) t.imag[c] = NAN;
    }
    for (const auto& r : g["regions"].arr) {
        std::vector<std::array<size_t, N>> cs;
        for (const auto& c : r["cells"].arr) {
            std::array<size_t, N> a{};
            for (size_t k = 0; k < N && k < c.arr.size(); k++) a[k] = (size_t)c.arr[k].number();
            cs.push_back(a);
        }
        t.regs.emplace_back(r["id"].str, cs);
    }
    if (g["lattice"].kind == Json::Object) {
        t.lattice.type = g["lattice"]["type"].str;
        t.lattice.parity = (int)g["lattice"]["parity"].number();
    }
    return t;
}
// Sample i of a stream's values, as V; how many samples the values hold
template <class V> V sample_json(const Json& vals, size_t i) {
    auto part = [&](const char* k) -> const Json& { return vals[k].arr.at(i); };
    if constexpr (std::is_same_v<V, double>) return vals.arr.at(i).number();
    else if constexpr (std::is_same_v<V, Complex>) return {part("re").number(), part("im").number()};
    else if constexpr (std::is_same_v<V, Quaternion>) return {part("w").number(), part("x").number(), part("y").number(), part("z").number()};
    else if constexpr (std::is_same_v<V, std::vector<double>>) return nums(vals.arr.at(i));
    else if constexpr (std::is_same_v<V, std::vector<Complex>>) {
        auto re = nums(part("re")), im = nums(part("im"));
        V v;
        for (size_t k = 0; k < re.size(); k++) v.emplace_back(re[k], k < im.size() ? im[k] : NAN);
        return v;
    } else if constexpr (std::is_same_v<V, std::vector<Quaternion>>) {
        auto w = nums(part("w")), x = nums(part("x")), y = nums(part("y")), z = nums(part("z"));
        V v;
        for (size_t k = 0; k < w.size(); k++) v.push_back({w[k], x.at(k), y.at(k), z.at(k)});
        return v;
    } else {
        return grid_json<std::tuple_size_v<decltype(std::declval<V>().extents())>>(vals.arr.at(i));
    }
}
inline size_t samples_json(const Json& vals) {
    if (vals.kind == Json::Object) return (vals["re"].kind == Json::Array ? vals["re"] : vals["w"]).arr.size();
    return vals.arr.size();
}
template <class V> std::string kind_word() {
    if constexpr (std::is_same_v<V, double>) return "float";
    else if constexpr (std::is_same_v<V, Complex> || std::is_same_v<V, Quaternion> || std::is_same_v<V, std::vector<double>> ||
                       std::is_same_v<V, std::vector<Complex>> || std::is_same_v<V, std::vector<Quaternion>>) return kind(V{});
    else return V::word();
}
template <class V> struct Rows {
    std::vector<double> x;
    std::vector<V> v;
    long long count = 0;
    bool ended = false;
};
// A stream's window, its samples ever written and whether it has ended; empty if caught between writes
template <class V> Rows<V> read_rows(const std::string& path) {
    Rows<V> r;
    if constexpr (std::is_same_v<V, double>) {
        auto s = read_stream(path);
        r.x = s.x, r.v = s.v, r.count = s.count, r.ended = s.ended;
    } else {
        std::ifstream f(path);
        if (!f) return r;
        std::stringstream ss;
        ss << f.rdbuf();
        Json j;
        try { size_t i = 0; j = parse_json(ss.str(), i); } catch (const std::exception&) { return r; }
        const std::string type = j["type"].str, want = kind_word<V>();
        if (type == "stream") return r;          // no samples yet
        const size_t at = type.find("::", 8);
        const std::string kind = at == std::string::npos ? "" : type.substr(at + 2);
        if (kind.compare(0, want.size(), want) != 0)
            throw std::runtime_error(path + " is " + type + ", not a stream of " + want);
        const Json& val = j["value"];
        r.x = nums(val["x"]);
        if (samples_json(val["values"]) != r.x.size()) return Rows<V>{};
        for (size_t i = 0; i < r.x.size(); i++) r.v.push_back(sample_json<V>(val["values"], i));
        r.count = val["count"].kind == Json::Number ? (long long)val["count"].num : (long long)r.x.size();
        r.ended = val["ended"].kind == Json::Bool && val["ended"].b;
    }
    return r;
}
}  // namespace detail

// A stream input: auto s = signet::in<signet::StreamIn>("volts") for real samples; ComplexStreamIn,
// QuaternionStreamIn, VectorStreamIn, ComplexVectorStreamIn, QuaternionVectorStreamIn, MatrixStreamIn,
// TensorStreamIn and TessarStreamIn for the rest. while (s.next(t, v)) follows it sample by sample until its module
// ends; s.latest(t, v) is the newest sample (false before the first); s.window(x, v) the samples kept; s.ended()
// whether its module has ended.
template <class V> class StreamInOf {
  public:
    explicit StreamInOf(std::vector<std::string> paths) : paths_(std::move(paths)), seen_(paths_.size(), 0) {}
    bool latest(double& t, V& v) const {
        std::vector<double> x;
        std::vector<V> y;
        window(x, y);
        if (x.empty()) return false;
        t = x.back();
        v = y.back();
        return true;
    }
    void window(std::vector<double>& x, std::vector<V>& v) const {
        std::vector<std::pair<double, V>> rows;
        for (const auto& p : paths_) {
            auto r = detail::read_rows<V>(p);
            for (size_t i = 0; i < r.x.size(); i++) rows.emplace_back(r.x[i], r.v[i]);
        }
        std::stable_sort(rows.begin(), rows.end(), [](auto& a, auto& b) { return a.first < b.first; });
        x.clear();
        v.clear();
        for (auto& r : rows) { x.push_back(r.first); v.push_back(r.second); }
    }
    bool ended() const {
        for (const auto& p : paths_) if (!detail::read_rows<V>(p).ended) return false;
        return true;
    }
    bool next(double& t, V& v) {
        while (queue_.empty()) {
            bool done = true;
            std::vector<std::pair<double, V>> got;
            for (size_t k = 0; k < paths_.size(); k++) {
                auto r = detail::read_rows<V>(paths_[k]);
                long long n = std::min<long long>(r.count - seen_[k], (long long)r.x.size());
                for (long long i = (long long)r.x.size() - n; n > 0 && i < (long long)r.x.size(); i++) got.emplace_back(r.x[i], r.v[i]);
                seen_[k] = std::max(seen_[k], r.count);
                done = done && r.ended;
            }
            std::stable_sort(got.begin(), got.end(), [](auto& a, auto& b) { return a.first < b.first; });
            queue_.insert(queue_.end(), got.begin(), got.end());
            if (queue_.empty()) {
                if (done) return false;
                std::this_thread::sleep_for(std::chrono::milliseconds(20));
            }
        }
        t = queue_.front().first;
        v = queue_.front().second;
        queue_.pop_front();
        return true;
    }

  private:
    std::vector<std::string> paths_;
    std::vector<long long> seen_;
    std::deque<std::pair<double, V>> queue_;
};
using StreamIn = StreamInOf<double>;
using ComplexStreamIn = StreamInOf<Complex>;
using QuaternionStreamIn = StreamInOf<Quaternion>;
using VectorStreamIn = StreamInOf<std::vector<double>>;
using ComplexVectorStreamIn = StreamInOf<std::vector<Complex>>;
using QuaternionVectorStreamIn = StreamInOf<std::vector<Quaternion>>;
using MatrixStreamIn = StreamInOf<Matrix>;
using TensorStreamIn = StreamInOf<Tensor>;
using TessarStreamIn = StreamInOf<Tessar>;

namespace detail {
template <class V> struct Reader<StreamInOf<V>> {
    static StreamInOf<V> read(const std::string& n, const Record& r) {
        need(n, r, "st", "a stream");
        std::vector<std::string> paths;
        for (const auto& t : r.tok) paths.push_back(unescape(t));
        return StreamInOf<V>(paths);
    }
};
}  // namespace detail

}  // namespace signet

namespace sf = signet;   // for modules written against the older starfire_signals.hpp
'''
_RS_HELPER = r'''// signet.rs:  SIGNALS FOR RUST MODULES (standard library only)
// AUTHOR:     DANIEL DESAI
// UPDATED:    2026-12-23
// VERSION:    0.8.1
//
// Built into signet.py: Signet and Starfire compile a module against this as the crate `signet`, so a
// module just says `use signet::{get_f64, put};`. Inputs: get_f64("voltage"). Outputs: put("power", &power, "float").
// The type is optional (pass ""). Anything wrong stops the module with a message and exit code 2.

use std::collections::{HashMap, VecDeque};
use std::sync::OnceLock;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Complex {
    pub re: f64,
    pub im: f64,
}

/// w + xi + yj + zk
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Quaternion {
    pub w: f64,
    pub x: f64,
    pub y: f64,
    pub z: f64,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Series<V> {
    pub domain: String,
    pub x: Vec<f64>,
    pub values: Vec<V>,
}

struct Record {
    kind: String,
    shape: String,
    tok: Vec<String>,
}

fn fail(msg: &str) -> ! {
    eprintln!("signet: {msg}");
    std::process::exit(2)
}

fn env(key: &str) -> Option<String> {
    std::env::var(format!("SIGNET_{key}")).or_else(|_| std::env::var(format!("STARFIRE_{key}"))).ok()
}

fn unescape(t: &str) -> String {
    if t == "\\e" {
        return String::new();
    }
    let mut s = String::new();
    let mut it = t.chars();
    while let Some(c) = it.next() {
        if c != '\\' {
            s.push(c);
            continue;
        }
        match it.next() {
            Some('s') => s.push(' '),
            Some('t') => s.push('\t'),
            Some('n') => s.push('\n'),
            Some('r') => s.push('\r'),
            Some(o) => s.push(o),
            None => s.push('\\'),
        }
    }
    s
}

fn inputs() -> &'static HashMap<String, Record> {
    static M: OnceLock<HashMap<String, Record>> = OnceLock::new();
    M.get_or_init(|| {
        let mut m = HashMap::new();
        let Some(path) = env("SIGNALS_TXT") else { return m };
        let text = std::fs::read_to_string(&path).unwrap_or_else(|e| fail(&format!("can't read {path}: {e}")));
        for line in text.lines() {
            let f: Vec<&str> = line.splitn(4, '\t').collect();
            if f.len() == 4 {
                let tok = f[3].split(' ').filter(|t| !t.is_empty()).map(String::from).collect();
                m.insert(f[0].to_string(), Record { kind: f[1].into(), shape: f[2].into(), tok });
            }
        }
        m
    })
}

fn rec(name: &str, shape: &str, want: &str) -> &'static Record {
    let r = inputs().get(name).unwrap_or_else(|| fail(&format!("no input {name} (see the point's Signet code)")));
    if r.shape != shape {
        fail(&format!("input {name} is {}, not {want}", r.kind));
    }
    r
}

fn num(t: &str) -> f64 {
    t.parse().unwrap_or(f64::NAN)
}

fn real(name: &str, r: &Record, want: &str) {
    if r.kind == "bool" || r.kind == "text" || r.kind == "vector::bool" || r.kind == "vector::text" {
        fail(&format!("input {name} is {}, not {want}", r.kind));
    }
}

pub fn has(name: &str) -> bool {
    inputs().contains_key(name)
}

/// A number input; null reads as NaN.
pub fn get_f64(name: &str) -> f64 {
    let r = rec(name, "s", "a number");
    real(name, r, "a number");
    num(&r.tok[0])
}

pub fn get_i64(name: &str) -> i64 {
    let r = rec(name, "s", "an integer");
    if r.kind != "int" && r.kind != "hex" {
        fail(&format!("input {name} is {}, not an integer", r.kind));
    }
    r.tok[0].parse().unwrap_or_else(|_| fail(&format!("input {name} is not a whole number")))
}

pub fn get_bool(name: &str) -> bool {
    let r = rec(name, "s", "a bool");
    if r.kind != "bool" {
        fail(&format!("input {name} is {}, not a bool", r.kind));
    }
    r.tok[0] == "true"
}

pub fn get_text(name: &str) -> String {
    let r = rec(name, "s", "text");
    if r.kind != "text" {
        fail(&format!("input {name} is {}, not text", r.kind));
    }
    r.tok.first().map(|t| unescape(t)).unwrap_or_default()
}

pub fn get_complex(name: &str) -> Complex {
    let r = rec(name, "c", "a complex number");
    Complex { re: num(&r.tok[0]), im: num(&r.tok[1]) }
}

pub fn get_vec_f64(name: &str) -> Vec<f64> {
    let r = rec(name, "v", "a vector of numbers");
    real(name, r, "a vector of numbers");
    r.tok.iter().map(|t| num(t)).collect()
}

pub fn get_vec_i64(name: &str) -> Vec<i64> {
    let r = rec(name, "v", "a vector of integers");
    if r.kind != "vector::int" && r.kind != "vector::hex" {
        fail(&format!("input {name} is {}, not a vector of integers", r.kind));
    }
    r.tok.iter().map(|t| t.parse().unwrap_or_else(|_| fail(&format!("input {name} has a value that is not whole")))).collect()
}

pub fn get_vec_text(name: &str) -> Vec<String> {
    let r = rec(name, "v", "a vector of text");
    if r.kind != "vector::text" {
        fail(&format!("input {name} is {}, not a vector of text", r.kind));
    }
    r.tok.iter().map(|t| unescape(t)).collect()
}

pub fn get_vec_complex(name: &str) -> Vec<Complex> {
    let r = rec(name, "vc", "a vector of complex numbers");
    r.tok.chunks(2).map(|p| Complex { re: num(&p[0]), im: num(&p[1]) }).collect()
}

fn quat(p: &[String]) -> Quaternion {
    Quaternion { w: num(&p[0]), x: num(&p[1]), y: num(&p[2]), z: num(&p[3]) }
}

/// A quaternion; a real or complex number is read as one too.
pub fn get_quaternion(name: &str) -> Quaternion {
    let r = inputs().get(name).unwrap_or_else(|| fail(&format!("no input {name} (see the point's Signet code)")));
    match r.shape.as_str() {
        "s" if r.kind != "bool" && r.kind != "text" => Quaternion { w: num(&r.tok[0]), x: 0.0, y: 0.0, z: 0.0 },
        "c" => Quaternion { w: num(&r.tok[0]), x: num(&r.tok[1]), y: 0.0, z: 0.0 },
        _ => quat(&rec(name, "q", "a quaternion").tok),
    }
}

pub fn get_vec_quaternion(name: &str) -> Vec<Quaternion> {
    rec(name, "vq", "a vector of quaternions").tok.chunks(4).map(quat).collect()
}

pub fn get_quaternion_series(name: &str) -> Series<Quaternion> {
    let r = rec(name, "xq", "a quaternion series");
    let n: usize = r.tok[1].parse().unwrap_or(0);
    Series {
        domain: r.tok[0].clone(),
        x: r.tok[2..2 + n].iter().map(|t| num(t)).collect(),
        values: r.tok[2 + n..2 + 5 * n].chunks(4).map(quat).collect(),
    }
}

pub fn get_series(name: &str) -> Series<f64> {
    let r = rec(name, "xs", "a real series");
    let n: usize = r.tok[1].parse().unwrap_or(0);
    Series {
        domain: r.tok[0].clone(),
        x: r.tok[2..2 + n].iter().map(|t| num(t)).collect(),
        values: r.tok[2 + n..2 + 2 * n].iter().map(|t| num(t)).collect(),
    }
}

// A series of vectors: xv, xvc, xvq (domain, n, m, x..., then n vectors of m values, w numbers each)
fn vec_series<V>(name: &str, shape: &str, want: &str, w: usize, f: fn(&[String]) -> V) -> Series<Vec<V>> {
    let r = rec(name, shape, want);
    let n: usize = r.tok[1].parse().unwrap_or(0);
    let m: usize = r.tok[2].parse().unwrap_or(0);
    let vals = &r.tok[3 + n..3 + n + n * m * w];
    Series {
        domain: r.tok[0].clone(),
        x: r.tok[3..3 + n].iter().map(|t| num(t)).collect(),
        values: (0..n).map(|i| vals[i * m * w..(i + 1) * m * w].chunks(w).map(f).collect()).collect(),
    }
}

pub fn get_vec_series(name: &str) -> Series<Vec<f64>> {
    vec_series(name, "xv", "a series of real vectors", 1, |p| num(&p[0]))
}

pub fn get_vec_complex_series(name: &str) -> Series<Vec<Complex>> {
    vec_series(name, "xvc", "a series of complex vectors", 2, |p| Complex { re: num(&p[0]), im: num(&p[1]) })
}

pub fn get_vec_quaternion_series(name: &str) -> Series<Vec<Quaternion>> {
    vec_series(name, "xvq", "a series of quaternion vectors", 4, quat)
}

pub fn get_complex_series(name: &str) -> Series<Complex> {
    let r = rec(name, "xc", "a complex series");
    let n: usize = r.tok[1].parse().unwrap_or(0);
    Series {
        domain: r.tok[0].clone(),
        x: r.tok[2..2 + n].iter().map(|t| num(t)).collect(),
        values: r.tok[2 + n..2 + 3 * n].chunks(2).map(|p| Complex { re: num(&p[0]), im: num(&p[1]) }).collect(),
    }
}

fn jnum(d: f64) -> String {
    if !d.is_finite() {
        return "null".into();
    }
    let s = format!("{d:?}");
    if s.contains(['.', 'e', 'E']) { s } else { format!("{s}.0") }
}

fn jstr(t: &str) -> String {
    let mut s = String::from("\"");
    for c in t.chars() {
        match c {
            '"' => s.push_str("\\\""),
            '\\' => s.push_str("\\\\"),
            '\n' => s.push_str("\\n"),
            '\r' => s.push_str("\\r"),
            '\t' => s.push_str("\\t"),
            c if (c as u32) < 0x20 => s.push_str(&format!("\\u{:04x}", c as u32)),
            c => s.push(c),
        }
    }
    s.push('"');
    s
}

fn jlist<T>(v: &[T], f: impl Fn(&T) -> String) -> String {
    format!("[{}]", v.iter().map(f).collect::<Vec<_>>().join(","))
}

fn jcomplexes(v: &[Complex]) -> String {
    format!("{{\"re\":{},\"im\":{}}}", jlist(v, |z| jnum(z.re)), jlist(v, |z| jnum(z.im)))
}

fn jquats(v: &[Quaternion]) -> String {
    format!("{{\"w\":{},\"x\":{},\"y\":{},\"z\":{}}}", jlist(v, |q| jnum(q.w)), jlist(v, |q| jnum(q.x)),
            jlist(v, |q| jnum(q.y)), jlist(v, |q| jnum(q.z)))
}

fn floaty(ty: &str) -> bool {
    ty.ends_with("float")
}

/// What `put` can write. The JSON text and the default type of the value.
pub trait Put {
    fn json(&self, ty: &str) -> (String, String);
}

macro_rules! put_float { ($($t:ty),*) => {$(
    impl Put for $t { fn json(&self, _: &str) -> (String, String) { (jnum(*self as f64), "float".into()) } }
    impl Put for Vec<$t> { fn json(&self, _: &str) -> (String, String) { (jlist(self, |e| jnum(*e as f64)), "vector::float".into()) } }
    impl Put for [$t] { fn json(&self, _: &str) -> (String, String) { (jlist(self, |e| jnum(*e as f64)), "vector::float".into()) } }
)*}}
macro_rules! put_int { ($($t:ty),*) => {$(
    impl Put for $t { fn json(&self, ty: &str) -> (String, String) {
        (if floaty(ty) { jnum(*self as f64) } else { self.to_string() }, "int".into()) } }
    impl Put for Vec<$t> { fn json(&self, ty: &str) -> (String, String) {
        (jlist(self, |e| if floaty(ty) { jnum(*e as f64) } else { e.to_string() }), "vector::int".into()) } }
    impl Put for [$t] { fn json(&self, ty: &str) -> (String, String) {
        (jlist(self, |e| if floaty(ty) { jnum(*e as f64) } else { e.to_string() }), "vector::int".into()) } }
)*}}
put_float!(f64, f32);
put_int!(i8, i16, i32, i64, u8, u16, u32, u64, usize, isize);

impl Put for bool {
    fn json(&self, _: &str) -> (String, String) { (self.to_string(), "bool".into()) }
}
impl Put for str {
    fn json(&self, _: &str) -> (String, String) { (jstr(self), "text".into()) }
}
impl Put for String {
    fn json(&self, _: &str) -> (String, String) { (jstr(self), "text".into()) }
}
impl Put for Complex {
    fn json(&self, _: &str) -> (String, String) { (format!("{{\"re\":{},\"im\":{}}}", jnum(self.re), jnum(self.im)), "complex".into()) }
}
impl Put for Vec<Complex> {
    fn json(&self, _: &str) -> (String, String) { (jcomplexes(self), "vector::complex".into()) }
}
impl Put for [Complex] {
    fn json(&self, _: &str) -> (String, String) { (jcomplexes(self), "vector::complex".into()) }
}
impl Put for Quaternion {
    fn json(&self, _: &str) -> (String, String) {
        (format!("{{\"w\":{},\"x\":{},\"y\":{},\"z\":{}}}", jnum(self.w), jnum(self.x), jnum(self.y), jnum(self.z)), "quaternion".into())
    }
}
impl Put for Vec<Quaternion> {
    fn json(&self, _: &str) -> (String, String) { (jquats(self), "vector::quaternion".into()) }
}
impl Put for [Quaternion] {
    fn json(&self, _: &str) -> (String, String) { (jquats(self), "vector::quaternion".into()) }
}
impl Put for Series<Quaternion> {
    fn json(&self, _: &str) -> (String, String) {
        (format!("{{\"domain\":{},\"x\":{},\"values\":{}}}", jstr(&self.domain), jlist(&self.x, |e| jnum(*e)), jquats(&self.values)),
         format!("series::{}::quaternion", self.domain))
    }
}
impl Put for Vec<String> {
    fn json(&self, _: &str) -> (String, String) { (jlist(self, |e| jstr(e)), "vector::text".into()) }
}
impl Put for Series<f64> {
    fn json(&self, _: &str) -> (String, String) {
        (format!("{{\"domain\":{},\"x\":{},\"values\":{}}}", jstr(&self.domain), jlist(&self.x, |e| jnum(*e)), jlist(&self.values, |e| jnum(*e))),
         format!("series::{}::float", self.domain))
    }
}
impl Put for Series<Complex> {
    fn json(&self, _: &str) -> (String, String) {
        (format!("{{\"domain\":{},\"x\":{},\"values\":{}}}", jstr(&self.domain), jlist(&self.x, |e| jnum(*e)), jcomplexes(&self.values)),
         format!("series::{}::complex", self.domain))
    }
}

/// Writes output `name` as <prefix>-<module>.<name>.sig, whole and then renamed so a reader never sees half a
/// file. `ty` is the Signet type ("float", "vector::float", ...), or "" for the value's own.
pub fn put<T: Put + ?Sized>(name: &str, value: &T, ty: &str) {
    let (json, own) = value.json(ty);
    emit(name, &json, &if ty.is_empty() { own } else { ty.to_string() });
}

fn emit(name: &str, json: &str, ty: &str) {
    let module = env("MODULE").unwrap_or_else(|| fail("SIGNET_MODULE is not set (run from Signet or Starfire)"));
    let prefix = env("PREFIX").unwrap_or_default();
    let path = if prefix.is_empty() { format!("{module}.{name}.sig") } else { format!("{prefix}-{module}.{name}.sig") };
    let tmp = format!("{path}.tmp");
    std::fs::write(&tmp, format!("{{\"value\":{json},\"type\":{}}}\n", jstr(&ty))).unwrap_or_else(|e| fail(&format!("can't write {tmp}: {e}")));
    std::fs::rename(&tmp, &path).unwrap_or_else(|e| fail(&format!("can't rename {tmp}: {e}")));
}

/// What a stream holds: f64, Complex or Quaternion.
pub trait StreamValue: Copy {
    const KIND: &'static str;
    const RANK: usize;                  // 0 real, 1 complex, 2 quaternion: a stream reads any rank up to its own
    fn jvalues(v: &[Self]) -> String;
    fn from_parts(p: [f64; 4]) -> Self;
}
impl StreamValue for f64 {
    const KIND: &'static str = "float";
    const RANK: usize = 0;
    fn jvalues(v: &[f64]) -> String { jlist(v, |e| jnum(*e)) }
    fn from_parts(p: [f64; 4]) -> f64 { p[0] }
}
impl StreamValue for Complex {
    const KIND: &'static str = "complex";
    const RANK: usize = 1;
    fn jvalues(v: &[Complex]) -> String { jcomplexes(v) }
    fn from_parts(p: [f64; 4]) -> Complex { Complex { re: p[0], im: p[1] } }
}
impl StreamValue for Quaternion {
    const KIND: &'static str = "quaternion";
    const RANK: usize = 2;
    fn jvalues(v: &[Quaternion]) -> String { jquats(v) }
    fn from_parts(p: [f64; 4]) -> Quaternion { Quaternion { w: p[0], x: p[1], y: p[2], z: p[3] } }
}

/// An output stream: `let mut s = Stream::<f64>::new("volts", "time", 1024); s.write(t, v);`. Its .sig keeps the
/// last `window` samples, rewritten whole at each write.
pub struct Stream<V: StreamValue> {
    name: String,
    domain: String,
    window: usize,
    count: u64,
    x: VecDeque<f64>,
    values: VecDeque<V>,
}

impl<V: StreamValue> Stream<V> {
    pub fn new(name: &str, domain: &str, window: usize) -> Self {
        if window == 0 {
            fail("a stream's window must be above 0");
        }
        Stream { name: name.into(), domain: domain.into(), window, count: 0, x: VecDeque::new(), values: VecDeque::new() }
    }

    pub fn write(&mut self, t: f64, v: V) {
        if !t.is_finite() {
            fail("a stream's t must be a finite number");
        }
        self.x.push_back(t);
        self.values.push_back(v);
        if self.x.len() > self.window {
            self.x.pop_front();
            self.values.pop_front();
        }
        self.count += 1;
        let x: Vec<f64> = self.x.iter().copied().collect();
        let vals: Vec<V> = self.values.iter().copied().collect();
        emit(&self.name,
             &format!("{{\"domain\":{},\"x\":{},\"values\":{},\"window\":{},\"count\":{},\"ended\":false}}",
                      jstr(&self.domain), jlist(&x, |e| jnum(*e)), V::jvalues(&vals), self.window, self.count),
             &format!("stream::{}::{}", self.domain, V::KIND));
    }
}

// A stream's .sig, read without a JSON library: (x, values, count, ended) of the window.
fn key(s: &str, k: &str) -> Option<usize> {
    let q = format!("\"{k}\"");
    let mut from = 0;
    while let Some(p) = s[from..].find(&q) {
        let mut i = from + p + q.len();
        let b = s.as_bytes();
        while i < b.len() && b[i] == b' ' { i += 1; }
        if i < b.len() && b[i] == b':' {
            i += 1;
            while i < b.len() && b[i] == b' ' { i += 1; }
            return Some(i);
        }
        from += p + 1;
    }
    None
}

fn numbers(s: &str, at: Option<usize>) -> Vec<f64> {
    let Some(i) = at else { return Vec::new() };
    if !s[i..].starts_with('[') { return Vec::new(); }
    let end = s[i..].find(']').map(|e| i + e).unwrap_or(s.len());
    s[i + 1..end].split(',').map(str::trim).filter(|t| !t.is_empty()).map(|t| if t == "null" { f64::NAN } else { num(t) }).collect()
}

fn read_stream<V: StreamValue>(path: &str) -> (Vec<f64>, Vec<V>, u64, bool) {
    let Ok(s) = std::fs::read_to_string(path) else { return (Vec::new(), Vec::new(), 0, false) };
    let vi = key(&s, "values");
    if vi.map_or(false, |i| s[i..].starts_with("[[") || s[i..].starts_with("[{")) {
        fail(&format!("{path} holds vector or array samples: read it in C++, Python or Julia"));
    }
    let obj = vi.filter(|&i| s[i..].starts_with('{'));
    let has = obj.map_or(0, |i| if key(&s[i..], "w").is_some() { 2 } else { 1 });
    if has > V::RANK {
        fail(&format!("{path} is a {} stream: read it with get_{}_stream", ["", "complex", "quaternion"][has], ["", "complex", "quaternion"][has]));
    }
    let x = numbers(&s, key(&s, "x"));
    let parts: Vec<Vec<f64>> = match obj {
        Some(i) => (if has == 2 { &["w", "x", "y", "z"][..] } else { &["re", "im"][..] }).iter()
            .map(|k| numbers(&s[i..], key(&s[i..], k))).collect(),
        None => vec![numbers(&s, vi)],
    };
    if parts.iter().any(|p| p.len() != x.len()) { return (Vec::new(), Vec::new(), 0, false); }     // caught between writes
    let v = (0..x.len()).map(|i| {
        let mut q = [0.0; 4];
        for (k, p) in parts.iter().enumerate() { q[k] = p[i]; }
        V::from_parts(q)
    }).collect();
    let count = key(&s, "count").map(|i| s[i..].chars().take_while(|c| c.is_ascii_digit()).collect::<String>().parse().unwrap_or(0))
        .unwrap_or(x.len() as u64);
    let ended = key(&s, "ended").map_or(false, |i| s[i..].starts_with('t'));
    (x, v, count, ended)
}

/// A stream input: `let mut s = get_stream("volts");` (real), `get_complex_stream`, `get_quaternion_stream`.
/// `for (t, v) in &mut s` (or `s.next()`) follows it sample by sample until its module ends; `s.latest()` is the
/// newest sample; `s.window()` the samples kept.
pub struct StreamIn<V: StreamValue = f64> {
    paths: Vec<String>,
    seen: Vec<u64>,
    queue: VecDeque<(f64, V)>,
}

fn stream_in<V: StreamValue>(name: &str) -> StreamIn<V> {
    let r = rec(name, "st", "a stream");
    let paths: Vec<String> = r.tok.iter().map(|t| unescape(t)).collect();
    StreamIn { seen: vec![0; paths.len()], paths, queue: VecDeque::new() }
}
pub fn get_stream(name: &str) -> StreamIn<f64> { stream_in(name) }
pub fn get_complex_stream(name: &str) -> StreamIn<Complex> { stream_in(name) }
pub fn get_quaternion_stream(name: &str) -> StreamIn<Quaternion> { stream_in(name) }

impl<V: StreamValue> StreamIn<V> {
    pub fn window(&self) -> Vec<(f64, V)> {
        let mut rows: Vec<(f64, V)> = Vec::new();
        for p in &self.paths {
            let (x, v, _, _) = read_stream::<V>(p);
            rows.extend(x.into_iter().zip(v));
        }
        rows.sort_by(|a, b| a.0.total_cmp(&b.0));
        rows
    }
    pub fn latest(&self) -> Option<(f64, V)> {
        self.window().last().copied()
    }
    pub fn ended(&self) -> bool {
        self.paths.iter().all(|p| read_stream::<V>(p).3)
    }
}

impl<V: StreamValue> Iterator for StreamIn<V> {
    type Item = (f64, V);
    fn next(&mut self) -> Option<(f64, V)> {
        while self.queue.is_empty() {
            let mut done = true;
            let mut got: Vec<(f64, V)> = Vec::new();
            for (k, p) in self.paths.iter().enumerate() {
                let (x, v, count, ended) = read_stream::<V>(p);
                let n = (count.saturating_sub(self.seen[k]) as usize).min(x.len());
                got.extend(x[x.len() - n..].iter().copied().zip(v[v.len() - n..].iter().copied()));
                self.seen[k] = self.seen[k].max(count);
                done &= ended;
            }
            got.sort_by(|a, b| a.0.total_cmp(&b.0));
            self.queue.extend(got);
            if self.queue.is_empty() {
                if done { return None; }
                std::thread::sleep(std::time::Duration::from_millis(20));
            }
        }
        self.queue.pop_front()
    }
}
'''
_ADS_HELPER = r'''--  signet.ads:  SIGNALS FOR ADA MODULES (Ada 2012, standard library only)
--  AUTHOR:      DANIEL DESAI
--  UPDATED:     2026-12-23
--  VERSION:     0.8.1
--
--  Built into signet.py: Signet and Starfire put this on the compiler's search path, so a module
--  just says "with Signet;". Inputs: Signet.Get_Float ("voltage"). Outputs: Signet.Put ("power", P, "float").
--  The type is optional. A bad input raises Signet.Error. A vector aggregate needs a qualifier:
--  Signet.Put ("v", Signet.Float_Vector'(1.0, 2.0)).

with Ada.Numerics.Long_Complex_Types;
with Ada.Strings.Unbounded;

package Signet is

   Error : exception;

   subtype Complex is Ada.Numerics.Long_Complex_Types.Complex;
   subtype Text is Ada.Strings.Unbounded.Unbounded_String;

   type Float_Vector   is array (Positive range <>) of Long_Float;
   type Integer_Vector is array (Positive range <>) of Long_Long_Integer;
   type Complex_Vector is array (Positive range <>) of Complex;
   type Text_Vector    is array (Positive range <>) of Text;

   type Series (N : Natural) is record
      Domain : Text;
      X      : Float_Vector (1 .. N);
      Values : Float_Vector (1 .. N);
   end record;

   type Complex_Series (N : Natural) is record
      Domain : Text;
      X      : Float_Vector (1 .. N);
      Values : Complex_Vector (1 .. N);
   end record;

   type Quaternion is record                 --  W + Xi + Yj + Zk
      W, X, Y, Z : Long_Float := 0.0;
   end record;
   type Quaternion_Vector is array (Positive range <>) of Quaternion;

   type Quaternion_Series (N : Natural) is record
      Domain : Text;
      X      : Float_Vector (1 .. N);
      Values : Quaternion_Vector (1 .. N);
   end record;

   --  A series of vectors, each M long: Values (I, K) is sample I's element K
   type Float_Matrix      is array (Positive range <>, Positive range <>) of Long_Float;
   type Complex_Matrix    is array (Positive range <>, Positive range <>) of Complex;
   type Quaternion_Matrix is array (Positive range <>, Positive range <>) of Quaternion;

   type Vector_Series (N, M : Natural) is record
      Domain : Text;
      X      : Float_Vector (1 .. N);
      Values : Float_Matrix (1 .. N, 1 .. M);
   end record;

   type Complex_Vector_Series (N, M : Natural) is record
      Domain : Text;
      X      : Float_Vector (1 .. N);
      Values : Complex_Matrix (1 .. N, 1 .. M);
   end record;

   type Quaternion_Vector_Series (N, M : Natural) is record
      Domain : Text;
      X      : Float_Vector (1 .. N);
      Values : Quaternion_Matrix (1 .. N, 1 .. M);
   end record;

   function Has (Name : String) return Boolean;

   --  Inputs; null reads as NaN
   function Get_Float          (Name : String) return Long_Float;
   function Get_Integer        (Name : String) return Long_Long_Integer;
   function Get_Boolean        (Name : String) return Boolean;
   function Get_Text           (Name : String) return String;
   function Get_Complex        (Name : String) return Complex;
   function Get_Floats         (Name : String) return Float_Vector;
   function Get_Integers       (Name : String) return Integer_Vector;
   function Get_Texts          (Name : String) return Text_Vector;
   function Get_Complexes      (Name : String) return Complex_Vector;
   function Get_Series         (Name : String) return Series;
   function Get_Complex_Series (Name : String) return Complex_Series;
   function Get_Quaternion     (Name : String) return Quaternion;      --  a real or complex number promotes
   function Get_Quaternions    (Name : String) return Quaternion_Vector;
   function Get_Quaternion_Series (Name : String) return Quaternion_Series;
   function Get_Vector_Series     (Name : String) return Vector_Series;
   function Get_Complex_Vector_Series    (Name : String) return Complex_Vector_Series;
   function Get_Quaternion_Vector_Series (Name : String) return Quaternion_Vector_Series;

   --  Outputs: <prefix>-<module>.<name>.sig. Kind is the Signet type ("float", "vector::float", ...),
   --  or "" for the value's own; a float Kind turns whole numbers into floats.
   procedure Put (Name : String; Value : Long_Float;         Kind : String := "");
   procedure Put (Name : String; Value : Long_Long_Integer;  Kind : String := "");
   procedure Put (Name : String; Value : Boolean;            Kind : String := "");
   procedure Put (Name : String; Value : String;             Kind : String := "");
   procedure Put (Name : String; Value : Complex;            Kind : String := "");
   procedure Put (Name : String; Value : Float_Vector;       Kind : String := "");
   procedure Put (Name : String; Value : Integer_Vector;     Kind : String := "");
   procedure Put (Name : String; Value : Text_Vector;        Kind : String := "");
   procedure Put (Name : String; Value : Complex_Vector;     Kind : String := "");
   procedure Put (Name : String; Value : Series;             Kind : String := "");
   procedure Put (Name : String; Value : Complex_Series;     Kind : String := "");
   procedure Put (Name : String; Value : Quaternion;         Kind : String := "");
   procedure Put (Name : String; Value : Quaternion_Vector;  Kind : String := "");
   procedure Put (Name : String; Value : Quaternion_Series;  Kind : String := "");

   --  Output streams: S : Signet.Stream := Signet.Open ("volts"); then Signet.Write (S, T, V). Its .sig keeps
   --  the last Window samples, rewritten whole at each write.
   type Stream (Window : Positive) is record
      Name, Domain : Text;
      Count        : Natural := 0;
      X, Values    : Float_Vector (1 .. Window);
   end record;

   type Complex_Stream (Window : Positive) is record
      Name, Domain : Text;
      Count        : Natural := 0;
      X            : Float_Vector (1 .. Window);
      Values       : Complex_Vector (1 .. Window);
   end record;

   type Quaternion_Stream (Window : Positive) is record
      Name, Domain : Text;
      Count        : Natural := 0;
      X            : Float_Vector (1 .. Window);
      Values       : Quaternion_Vector (1 .. Window);
   end record;

   function Open (Name : String; Domain : String := "time"; Window : Positive := 1024) return Stream;
   function Open_Complex (Name : String; Domain : String := "time"; Window : Positive := 1024) return Complex_Stream;
   function Open_Quaternion (Name : String; Domain : String := "time"; Window : Positive := 1024) return Quaternion_Stream;
   procedure Write (S : in out Stream; T : Long_Float; Value : Long_Float);
   procedure Write (S : in out Complex_Stream; T : Long_Float; Value : Complex);
   procedure Write (S : in out Quaternion_Stream; T : Long_Float; Value : Quaternion);

   --  A stream input: S : Signet.Stream_In := Signet.Get_Stream ("volts"); then
   --  while Signet.Next (S, T, V) loop ... end loop follows it sample by sample until its module ends; V is a
   --  Long_Float, Complex or Quaternion, and reads a stream of that kind or a simpler one.
   --  Signet.Latest (S, T, V) is False before the first sample; Signet.Ended (S) once its module has ended.
   type Stream_In is record
      Path : Text;
      Seen : Long_Long_Integer := 0;
   end record;

   function Get_Stream (Name : String) return Stream_In;
   function Next   (S : in out Stream_In; T, Value : out Long_Float) return Boolean;
   function Next   (S : in out Stream_In; T : out Long_Float; Value : out Complex) return Boolean;
   function Next   (S : in out Stream_In; T : out Long_Float; Value : out Quaternion) return Boolean;
   function Latest (S : Stream_In; T, Value : out Long_Float) return Boolean;
   function Latest (S : Stream_In; T : out Long_Float; Value : out Complex) return Boolean;
   function Latest (S : Stream_In; T : out Long_Float; Value : out Quaternion) return Boolean;
   function Ended  (S : Stream_In) return Boolean;

end Signet;
'''
_ADB_HELPER = r'''--  signet.adb:  SIGNALS FOR ADA MODULES (body)
--  AUTHOR:      DANIEL DESAI
--  UPDATED:     2026-12-23
--  VERSION:     0.8.1

with Ada.Containers.Vectors;
with Ada.Environment_Variables;
with Ada.Strings.Fixed;
with Ada.Text_IO;
with Interfaces.C;
with System;

package body Signet is

   use Ada.Strings.Unbounded;
   use type Interfaces.C.int;

   function C_Strtod (S : Interfaces.C.char_array; End_Ptr : System.Address) return Interfaces.C.double
     with Import, Convention => C, External_Name => "strtod";
   function C_Rename (Old_Name, New_Name : Interfaces.C.char_array) return Interfaces.C.int
     with Import, Convention => C, External_Name => "rename";
   function C_Remove (Name : Interfaces.C.char_array) return Interfaces.C.int
     with Import, Convention => C, External_Name => "remove";

   package LF_IO is new Ada.Text_IO.Float_IO (Long_Float);

   type Item is record
      Name, Kind, Shape, Data : Unbounded_String;
   end record;
   package Item_Vectors is new Ada.Containers.Vectors (Positive, Item);

   Items  : Item_Vectors.Vector;
   Loaded : Boolean := False;

   function Env (Key : String) return String is
   begin
      if Ada.Environment_Variables.Exists ("SIGNET_" & Key) then
         return Ada.Environment_Variables.Value ("SIGNET_" & Key);
      elsif Ada.Environment_Variables.Exists ("STARFIRE_" & Key) then
         return Ada.Environment_Variables.Value ("STARFIRE_" & Key);
      end if;
      return "";
   end Env;

   function Num (T : String) return Long_Float is
   begin
      return Long_Float (C_Strtod (Interfaces.C.To_C (T), System.Null_Address));
   end Num;

   function Unescape (T : String) return String is
      R : Unbounded_String;
      I : Positive := T'First;
   begin
      if T = "\e" then
         return "";
      end if;
      while I <= T'Last loop
         if T (I) = '\' and then I < T'Last then
            I := I + 1;
            case T (I) is
               when 's'    => Append (R, ' ');
               when 't'    => Append (R, Character'Val (9));
               when 'n'    => Append (R, Character'Val (10));
               when 'r'    => Append (R, Character'Val (13));
               when others => Append (R, T (I));
            end case;
         else
            Append (R, T (I));
         end if;
         I := I + 1;
      end loop;
      return To_String (R);
   end Unescape;

   --  The space-separated tokens of S
   function Tokens (S : String) return Text_Vector is
      Count : Natural := 0;
      In_Tok : Boolean := False;
   begin
      for C of S loop
         if C = ' ' then
            In_Tok := False;
         elsif not In_Tok then
            In_Tok := True;
            Count := Count + 1;
         end if;
      end loop;
      declare
         Result : Text_Vector (1 .. Count);
         N      : Natural := 0;
         Start  : Natural := 0;
      begin
         for I in S'Range loop
            if S (I) = ' ' then
               if Start /= 0 then
                  N := N + 1;
                  Result (N) := To_Unbounded_String (S (Start .. I - 1));
                  Start := 0;
               end if;
            elsif Start = 0 then
               Start := I;
            end if;
         end loop;
         if Start /= 0 then
            N := N + 1;
            Result (N) := To_Unbounded_String (S (Start .. S'Last));
         end if;
         return Result;
      end;
   end Tokens;

   procedure Load is
      Path : constant String := Env ("SIGNALS_TXT");
      F    : Ada.Text_IO.File_Type;
   begin
      Loaded := True;
      if Path = "" then
         return;
      end if;
      begin
         Ada.Text_IO.Open (F, Ada.Text_IO.In_File, Path);
      exception
         when others => raise Error with "can't read " & Path;
      end;
      while not Ada.Text_IO.End_Of_File (F) loop
         declare
            Line : constant String := Ada.Text_IO.Get_Line (F);
            Tabs : array (1 .. 3) of Natural := (others => 0);
            K    : Natural := 0;
         begin
            for I in Line'Range loop
               if Line (I) = Character'Val (9) and then K < 3 then
                  K := K + 1;
                  Tabs (K) := I;
               end if;
            end loop;
            if K = 3 then
               Items.Append
                 ((Name  => To_Unbounded_String (Line (Line'First .. Tabs (1) - 1)),
                   Kind  => To_Unbounded_String (Line (Tabs (1) + 1 .. Tabs (2) - 1)),
                   Shape => To_Unbounded_String (Line (Tabs (2) + 1 .. Tabs (3) - 1)),
                   Data  => To_Unbounded_String (Line (Tabs (3) + 1 .. Line'Last))));
            end if;
         end;
      end loop;
      Ada.Text_IO.Close (F);
   end Load;

   function Find (Name : String) return Item is
   begin
      if not Loaded then
         Load;
      end if;
      for It of Items loop
         if To_String (It.Name) = Name then
            return It;
         end if;
      end loop;
      raise Error with "no input " & Name & " (see the point's Signet code)";
   end Find;

   function Get (Name, Shape, Want : String) return Item is
      It : constant Item := Find (Name);
   begin
      if To_String (It.Shape) /= Shape then
         raise Error with "input " & Name & " is " & To_String (It.Kind) & ", not " & Want;
      end if;
      return It;
   end Get;

   function Has (Name : String) return Boolean is
   begin
      if not Loaded then
         Load;
      end if;
      for It of Items loop
         if To_String (It.Name) = Name then
            return True;
         end if;
      end loop;
      return False;
   end Has;

   procedure Need_Number (Name : String; It : Item; Want : String) is
      K : constant String := To_String (It.Kind);
   begin
      if K = "bool" or K = "text" or K = "vector::bool" or K = "vector::text" then
         raise Error with "input " & Name & " is " & K & ", not " & Want;
      end if;
   end Need_Number;

   function Get_Float (Name : String) return Long_Float is
      It : constant Item := Get (Name, "s", "a number");
   begin
      Need_Number (Name, It, "a number");
      return Num (To_String (Tokens (To_String (It.Data)) (1)));
   end Get_Float;

   function Get_Integer (Name : String) return Long_Long_Integer is
      It : constant Item := Get (Name, "s", "an integer");
      K  : constant String := To_String (It.Kind);
   begin
      if K /= "int" and K /= "hex" then
         raise Error with "input " & Name & " is " & K & ", not an integer";
      end if;
      return Long_Long_Integer'Value (To_String (Tokens (To_String (It.Data)) (1)));
   end Get_Integer;

   function Get_Boolean (Name : String) return Boolean is
      It : constant Item := Get (Name, "s", "a bool");
   begin
      if To_String (It.Kind) /= "bool" then
         raise Error with "input " & Name & " is " & To_String (It.Kind) & ", not a bool";
      end if;
      return To_String (It.Data) = "true";
   end Get_Boolean;

   function Get_Text (Name : String) return String is
      It : constant Item := Get (Name, "s", "text");
   begin
      if To_String (It.Kind) /= "text" then
         raise Error with "input " & Name & " is " & To_String (It.Kind) & ", not text";
      end if;
      return Unescape (To_String (It.Data));
   end Get_Text;

   function Get_Complex (Name : String) return Complex is
      It : constant Item := Get (Name, "c", "a complex number");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
   begin
      return (Re => Num (To_String (T (1))), Im => Num (To_String (T (2))));
   end Get_Complex;

   function Get_Floats (Name : String) return Float_Vector is
      It : constant Item := Get (Name, "v", "a vector of numbers");
   begin
      Need_Number (Name, It, "a vector of numbers");
      declare
         T : constant Text_Vector := Tokens (To_String (It.Data));
         R : Float_Vector (1 .. T'Length);
      begin
         for I in R'Range loop
            R (I) := Num (To_String (T (T'First + I - 1)));
         end loop;
         return R;
      end;
   end Get_Floats;

   function Get_Integers (Name : String) return Integer_Vector is
      It : constant Item := Get (Name, "v", "a vector of integers");
      K  : constant String := To_String (It.Kind);
   begin
      if K /= "vector::int" and K /= "vector::hex" then
         raise Error with "input " & Name & " is " & K & ", not a vector of integers";
      end if;
      declare
         T : constant Text_Vector := Tokens (To_String (It.Data));
         R : Integer_Vector (1 .. T'Length);
      begin
         for I in R'Range loop
            R (I) := Long_Long_Integer'Value (To_String (T (T'First + I - 1)));
         end loop;
         return R;
      end;
   end Get_Integers;

   function Get_Texts (Name : String) return Text_Vector is
      It : constant Item := Get (Name, "v", "a vector of text");
   begin
      if To_String (It.Kind) /= "vector::text" then
         raise Error with "input " & Name & " is " & To_String (It.Kind) & ", not a vector of text";
      end if;
      declare
         T : constant Text_Vector := Tokens (To_String (It.Data));
         R : Text_Vector (1 .. T'Length);
      begin
         for I in R'Range loop
            R (I) := To_Unbounded_String (Unescape (To_String (T (T'First + I - 1))));
         end loop;
         return R;
      end;
   end Get_Texts;

   function Get_Complexes (Name : String) return Complex_Vector is
      It : constant Item := Get (Name, "vc", "a vector of complex numbers");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      R  : Complex_Vector (1 .. T'Length / 2);
   begin
      for I in R'Range loop
         R (I) := (Re => Num (To_String (T (T'First + 2 * I - 2))), Im => Num (To_String (T (T'First + 2 * I - 1))));
      end loop;
      return R;
   end Get_Complexes;

   function Get_Series (Name : String) return Series is
      It : constant Item := Get (Name, "xs", "a real series");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      N  : constant Natural := Natural'Value (To_String (T (T'First + 1)));
      R  : Series (N);
   begin
      R.Domain := T (T'First);
      for I in 1 .. N loop
         R.X (I)      := Num (To_String (T (T'First + 1 + I)));
         R.Values (I) := Num (To_String (T (T'First + 1 + N + I)));
      end loop;
      return R;
   end Get_Series;

   function Get_Complex_Series (Name : String) return Complex_Series is
      It : constant Item := Get (Name, "xc", "a complex series");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      N  : constant Natural := Natural'Value (To_String (T (T'First + 1)));
      R  : Complex_Series (N);
   begin
      R.Domain := T (T'First);
      for I in 1 .. N loop
         R.X (I) := Num (To_String (T (T'First + 1 + I)));
         R.Values (I) := (Re => Num (To_String (T (T'First + 2 * I + N))), Im => Num (To_String (T (T'First + 2 * I + N + 1))));
      end loop;
      return R;
   end Get_Complex_Series;

   function Quat (T : Text_Vector; I : Positive) return Quaternion is
     ((W => Num (To_String (T (I))), X => Num (To_String (T (I + 1))),
       Y => Num (To_String (T (I + 2))), Z => Num (To_String (T (I + 3)))));

   function Get_Quaternion (Name : String) return Quaternion is
      It : constant Item := Find (Name);
      S  : constant String := To_String (It.Shape);
      T  : constant Text_Vector := Tokens (To_String (It.Data));
   begin
      if S = "s" then
         Need_Number (Name, It, "a quaternion");
         return (W => Num (To_String (T (T'First))), others => 0.0);
      elsif S = "c" then
         return (W => Num (To_String (T (T'First))), X => Num (To_String (T (T'First + 1))), others => 0.0);
      elsif S /= "q" then
         raise Error with "input " & Name & " is " & To_String (It.Kind) & ", not a quaternion";
      end if;
      return Quat (T, T'First);
   end Get_Quaternion;

   function Get_Quaternions (Name : String) return Quaternion_Vector is
      It : constant Item := Get (Name, "vq", "a vector of quaternions");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      R  : Quaternion_Vector (1 .. T'Length / 4);
   begin
      for I in R'Range loop
         R (I) := Quat (T, T'First + 4 * (I - 1));
      end loop;
      return R;
   end Get_Quaternions;

   function Get_Quaternion_Series (Name : String) return Quaternion_Series is
      It : constant Item := Get (Name, "xq", "a quaternion series");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      N  : constant Natural := Natural'Value (To_String (T (T'First + 1)));
      R  : Quaternion_Series (N);
   begin
      R.Domain := T (T'First);
      for I in 1 .. N loop
         R.X (I) := Num (To_String (T (T'First + 1 + I)));
         R.Values (I) := Quat (T, T'First + 2 + N + 4 * (I - 1));
      end loop;
      return R;
   end Get_Quaternion_Series;

   --  A series of vectors: xv, xvc, xvq (domain, n, m, x..., then n vectors of m values)
   function Get_Vector_Series (Name : String) return Vector_Series is
      It : constant Item := Get (Name, "xv", "a series of real vectors");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      N  : constant Natural := Natural'Value (To_String (T (T'First + 1)));
      M  : constant Natural := Natural'Value (To_String (T (T'First + 2)));
      R  : Vector_Series (N, M);
   begin
      R.Domain := T (T'First);
      for I in 1 .. N loop
         R.X (I) := Num (To_String (T (T'First + 2 + I)));
         for K in 1 .. M loop
            R.Values (I, K) := Num (To_String (T (T'First + 2 + N + M * (I - 1) + K)));
         end loop;
      end loop;
      return R;
   end Get_Vector_Series;

   function Get_Complex_Vector_Series (Name : String) return Complex_Vector_Series is
      It : constant Item := Get (Name, "xvc", "a series of complex vectors");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      N  : constant Natural := Natural'Value (To_String (T (T'First + 1)));
      M  : constant Natural := Natural'Value (To_String (T (T'First + 2)));
      R  : Complex_Vector_Series (N, M);
      J  : Positive;
   begin
      R.Domain := T (T'First);
      for I in 1 .. N loop
         R.X (I) := Num (To_String (T (T'First + 2 + I)));
         for K in 1 .. M loop
            J := T'First + 3 + N + 2 * (M * (I - 1) + K - 1);
            R.Values (I, K) := (Num (To_String (T (J))), Num (To_String (T (J + 1))));
         end loop;
      end loop;
      return R;
   end Get_Complex_Vector_Series;

   function Get_Quaternion_Vector_Series (Name : String) return Quaternion_Vector_Series is
      It : constant Item := Get (Name, "xvq", "a series of quaternion vectors");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
      N  : constant Natural := Natural'Value (To_String (T (T'First + 1)));
      M  : constant Natural := Natural'Value (To_String (T (T'First + 2)));
      R  : Quaternion_Vector_Series (N, M);
   begin
      R.Domain := T (T'First);
      for I in 1 .. N loop
         R.X (I) := Num (To_String (T (T'First + 2 + I)));
         for K in 1 .. M loop
            R.Values (I, K) := Quat (T, T'First + 3 + N + 4 * (M * (I - 1) + K - 1));
         end loop;
      end loop;
      return R;
   end Get_Quaternion_Vector_Series;

   --  JSON text. NaN and infinity are null, and a float always shows a "."
   function Trim (S : String) return String is
      A : Natural := S'First;
      B : Natural := S'Last;
   begin
      while A <= B and then S (A) = ' ' loop A := A + 1; end loop;
      while B >= A and then S (B) = ' ' loop B := B - 1; end loop;
      return S (A .. B);
   end Trim;

   function JNum (V : Long_Float) return String is
      Buf  : String (1 .. 64);
      Mag  : constant Long_Float := abs V;
      Plain : constant Boolean := Mag = 0.0 or else (Mag >= 1.0E-4 and then Mag < 1.0E+15);
   begin
      if V /= V or else V > Long_Float'Last or else V < -Long_Float'Last then
         return "null";
      end if;
      for Aft in 1 .. (if Plain then 24 else 16) loop
         if Plain then
            LF_IO.Put (Buf, V, Aft => Aft, Exp => 0);
         else
            begin
               LF_IO.Put (Buf, V, Aft => Aft, Exp => 2);
            exception
               when Ada.Text_IO.Layout_Error => LF_IO.Put (Buf, V, Aft => Aft, Exp => 3);
            end;
         end if;
         if Num (Trim (Buf)) = V or else Aft = (if Plain then 24 else 16) then
            return Trim (Buf);
         end if;
      end loop;
      return Trim (Buf);
   end JNum;

   function JStr (T : String) return String is
      R : Unbounded_String := To_Unbounded_String ("""");
      Hex : constant String := "0123456789abcdef";
   begin
      for C of T loop
         case C is
            when '"'  => Append (R, "\""");
            when '\'  => Append (R, "\\");
            when Character'Val (10) => Append (R, "\n");
            when Character'Val (13) => Append (R, "\r");
            when Character'Val (9)  => Append (R, "\t");
            when others =>
               if Character'Pos (C) < 32 then
                  Append (R, "\u00" & Hex (Character'Pos (C) / 16 + 1) & Hex (Character'Pos (C) mod 16 + 1));
               else
                  Append (R, C);
               end if;
         end case;
      end loop;
      return To_String (R) & """";
   end JStr;

   function Floaty (Kind : String) return Boolean is
   begin
      return Kind'Length >= 5 and then Kind (Kind'Last - 4 .. Kind'Last) = "float";
   end Floaty;

   function JInt (V : Long_Long_Integer; Kind : String) return String is
   begin
      if Floaty (Kind) then
         return JNum (Long_Float (V));
      end if;
      return Trim (Long_Long_Integer'Image (V));
   end JInt;

   function JFloats (V : Float_Vector) return String is
      R : Unbounded_String := To_Unbounded_String ("[");
   begin
      for I in V'Range loop
         Append (R, (if I > V'First then "," else "") & JNum (V (I)));
      end loop;
      return To_String (R) & "]";
   end JFloats;

   function JComplex (V : Complex) return String is
   begin
      return "{""re"":" & JNum (V.Re) & ",""im"":" & JNum (V.Im) & "}";
   end JComplex;

   function JComplexes (V : Complex_Vector) return String is
      Re, Im : Unbounded_String;
   begin
      for I in V'Range loop
         Append (Re, (if I > V'First then "," else "") & JNum (V (I).Re));
         Append (Im, (if I > V'First then "," else "") & JNum (V (I).Im));
      end loop;
      return "{""re"":[" & To_String (Re) & "],""im"":[" & To_String (Im) & "]}";
   end JComplexes;

   function JQuat (V : Quaternion) return String is
     ("{""w"":" & JNum (V.W) & ",""x"":" & JNum (V.X) & ",""y"":" & JNum (V.Y) & ",""z"":" & JNum (V.Z) & "}");

   function JQuats (V : Quaternion_Vector) return String is
      W, X, Y, Z : Unbounded_String;
   begin
      for I in V'Range loop
         declare
            C : constant String := (if I > V'First then "," else "");
         begin
            Append (W, C & JNum (V (I).W));
            Append (X, C & JNum (V (I).X));
            Append (Y, C & JNum (V (I).Y));
            Append (Z, C & JNum (V (I).Z));
         end;
      end loop;
      return "{""w"":[" & To_String (W) & "],""x"":[" & To_String (X) & "],""y"":[" & To_String (Y) & "],""z"":[" & To_String (Z) & "]}";
   end JQuats;

   --  <prefix>-<module>.<name>.sig, written whole and then renamed: a reader never sees half a file
   procedure Emit (Name, Value, Kind : String) is
      Module : constant String := Env ("MODULE");
      Prefix : constant String := Env ("PREFIX");
      Path   : constant String := (if Prefix = "" then "" else Prefix & "-") & Module & "." & Name & ".sig";
      Tmp    : constant String := Path & ".tmp";
      F      : Ada.Text_IO.File_Type;
   begin
      if Module = "" then
         raise Error with "SIGNET_MODULE is not set (run from Signet or Starfire)";
      end if;
      Ada.Text_IO.Create (F, Ada.Text_IO.Out_File, Tmp);
      Ada.Text_IO.Put_Line (F, "{""value"":" & Value & ",""type"":" & JStr (Kind) & "}");
      Ada.Text_IO.Close (F);
      if C_Rename (Interfaces.C.To_C (Tmp), Interfaces.C.To_C (Path)) /= 0 then
         if C_Remove (Interfaces.C.To_C (Path)) /= 0 then    --  Windows won't rename over a file
            null;
         end if;
         if C_Rename (Interfaces.C.To_C (Tmp), Interfaces.C.To_C (Path)) /= 0 then
            raise Error with "can't rename " & Tmp;
         end if;
      end if;
   end Emit;

   function Or_Own (Kind, Own : String) return String is (if Kind = "" then Own else Kind);

   procedure Put (Name : String; Value : Long_Float; Kind : String := "") is
   begin
      Emit (Name, JNum (Value), Or_Own (Kind, "float"));
   end Put;

   procedure Put (Name : String; Value : Long_Long_Integer; Kind : String := "") is
   begin
      Emit (Name, JInt (Value, Kind), Or_Own (Kind, "int"));
   end Put;

   procedure Put (Name : String; Value : Boolean; Kind : String := "") is
   begin
      Emit (Name, (if Value then "true" else "false"), Or_Own (Kind, "bool"));
   end Put;

   procedure Put (Name : String; Value : String; Kind : String := "") is
   begin
      Emit (Name, JStr (Value), Or_Own (Kind, "text"));
   end Put;

   procedure Put (Name : String; Value : Complex; Kind : String := "") is
   begin
      Emit (Name, JComplex (Value), Or_Own (Kind, "complex"));
   end Put;

   procedure Put (Name : String; Value : Float_Vector; Kind : String := "") is
   begin
      Emit (Name, JFloats (Value), Or_Own (Kind, "vector::float"));
   end Put;

   procedure Put (Name : String; Value : Integer_Vector; Kind : String := "") is
      R : Unbounded_String := To_Unbounded_String ("[");
   begin
      for I in Value'Range loop
         Append (R, (if I > Value'First then "," else "") & JInt (Value (I), Kind));
      end loop;
      Emit (Name, To_String (R) & "]", Or_Own (Kind, "vector::int"));
   end Put;

   procedure Put (Name : String; Value : Text_Vector; Kind : String := "") is
      R : Unbounded_String := To_Unbounded_String ("[");
   begin
      for I in Value'Range loop
         Append (R, (if I > Value'First then "," else "") & JStr (To_String (Value (I))));
      end loop;
      Emit (Name, To_String (R) & "]", Or_Own (Kind, "vector::text"));
   end Put;

   procedure Put (Name : String; Value : Complex_Vector; Kind : String := "") is
   begin
      Emit (Name, JComplexes (Value), Or_Own (Kind, "vector::complex"));
   end Put;

   procedure Put (Name : String; Value : Series; Kind : String := "") is
      D : constant String := To_String (Value.Domain);
   begin
      Emit (Name, "{""domain"":" & JStr (D) & ",""x"":" & JFloats (Value.X) & ",""values"":" & JFloats (Value.Values) & "}",
            Or_Own (Kind, "series::" & D & "::float"));
   end Put;

   procedure Put (Name : String; Value : Complex_Series; Kind : String := "") is
      D : constant String := To_String (Value.Domain);
   begin
      Emit (Name, "{""domain"":" & JStr (D) & ",""x"":" & JFloats (Value.X) & ",""values"":" & JComplexes (Value.Values) & "}",
            Or_Own (Kind, "series::" & D & "::complex"));
   end Put;

   procedure Put (Name : String; Value : Quaternion; Kind : String := "") is
   begin
      Emit (Name, JQuat (Value), Or_Own (Kind, "quaternion"));
   end Put;

   procedure Put (Name : String; Value : Quaternion_Vector; Kind : String := "") is
   begin
      Emit (Name, JQuats (Value), Or_Own (Kind, "vector::quaternion"));
   end Put;

   procedure Put (Name : String; Value : Quaternion_Series; Kind : String := "") is
      D : constant String := To_String (Value.Domain);
   begin
      Emit (Name, "{""domain"":" & JStr (D) & ",""x"":" & JFloats (Value.X) & ",""values"":" & JQuats (Value.Values) & "}",
            Or_Own (Kind, "series::" & D & "::quaternion"));
   end Put;

   function Open (Name : String; Domain : String := "time"; Window : Positive := 1024) return Stream is
   begin
      return (Window => Window, Name => To_Unbounded_String (Name), Domain => To_Unbounded_String (Domain),
              Count => 0, X => (others => 0.0), Values => (others => 0.0));
   end Open;

   function Open_Complex (Name : String; Domain : String := "time"; Window : Positive := 1024) return Complex_Stream is
   begin
      return (Window => Window, Name => To_Unbounded_String (Name), Domain => To_Unbounded_String (Domain),
              Count => 0, X => (others => 0.0), Values => (others => (0.0, 0.0)));
   end Open_Complex;

   function Open_Quaternion (Name : String; Domain : String := "time"; Window : Positive := 1024) return Quaternion_Stream is
   begin
      return (Window => Window, Name => To_Unbounded_String (Name), Domain => To_Unbounded_String (Domain),
              Count => 0, X => (others => 0.0), Values => (others => (0.0, 0.0, 0.0, 0.0)));
   end Open_Quaternion;

   function Stream_Json (Domain : String; X, Values : String; Window, Count : Natural) return String is
     ("{""domain"":" & JStr (Domain) & ",""x"":" & X & ",""values"":" & Values & ",""window"":" &
      Ada.Strings.Fixed.Trim (Natural'Image (Window), Ada.Strings.Left) & ",""count"":" &
      Ada.Strings.Fixed.Trim (Natural'Image (Count), Ada.Strings.Left) & ",""ended"":false}");

   procedure Write (S : in out Stream; T : Long_Float; Value : Long_Float) is
      N : Positive;
   begin
      if not T'Valid or else abs T > Long_Float'Last then
         raise Error with "a stream's t must be a finite number";
      end if;
      S.Count := S.Count + 1;
      if S.Count > S.Window then                --  the oldest sample falls out of the window
         S.X (1 .. S.Window - 1) := S.X (2 .. S.Window);
         S.Values (1 .. S.Window - 1) := S.Values (2 .. S.Window);
      end if;
      N := Natural'Min (S.Count, S.Window);
      S.X (N) := T;
      S.Values (N) := Value;
      Emit (To_String (S.Name), Stream_Json (To_String (S.Domain), JFloats (S.X (1 .. N)), JFloats (S.Values (1 .. N)), S.Window, S.Count),
            "stream::" & To_String (S.Domain) & "::float");
   end Write;

   procedure Write (S : in out Complex_Stream; T : Long_Float; Value : Complex) is
      N : Positive;
   begin
      if not T'Valid or else abs T > Long_Float'Last then
         raise Error with "a stream's t must be a finite number";
      end if;
      S.Count := S.Count + 1;
      if S.Count > S.Window then
         S.X (1 .. S.Window - 1) := S.X (2 .. S.Window);
         S.Values (1 .. S.Window - 1) := S.Values (2 .. S.Window);
      end if;
      N := Natural'Min (S.Count, S.Window);
      S.X (N) := T;
      S.Values (N) := Value;
      Emit (To_String (S.Name), Stream_Json (To_String (S.Domain), JFloats (S.X (1 .. N)), JComplexes (S.Values (1 .. N)), S.Window, S.Count),
            "stream::" & To_String (S.Domain) & "::complex");
   end Write;

   procedure Write (S : in out Quaternion_Stream; T : Long_Float; Value : Quaternion) is
      N : Positive;
   begin
      if not T'Valid or else abs T > Long_Float'Last then
         raise Error with "a stream's t must be a finite number";
      end if;
      S.Count := S.Count + 1;
      if S.Count > S.Window then
         S.X (1 .. S.Window - 1) := S.X (2 .. S.Window);
         S.Values (1 .. S.Window - 1) := S.Values (2 .. S.Window);
      end if;
      N := Natural'Min (S.Count, S.Window);
      S.X (N) := T;
      S.Values (N) := Value;
      Emit (To_String (S.Name), Stream_Json (To_String (S.Domain), JFloats (S.X (1 .. N)), JQuats (S.Values (1 .. N)), S.Window, S.Count),
            "stream::" & To_String (S.Domain) & "::quaternion");
   end Write;

   --  A stream's .sig, read without a JSON library
   --  Each sample as a quaternion (a complex one as W + Xi)
   type Stream_Read (N : Natural) is record
      X     : Float_Vector (1 .. N);
      V     : Quaternion_Vector (1 .. N);
      Count : Long_Long_Integer;
      Done  : Boolean;
   end record;

   function Read_File (Path : String) return String is
      F : Ada.Text_IO.File_Type;
      R : Unbounded_String;
   begin
      begin
         Ada.Text_IO.Open (F, Ada.Text_IO.In_File, Path);
      exception
         when others => return "";
      end;
      while not Ada.Text_IO.End_Of_File (F) loop
         Append (R, Ada.Text_IO.Get_Line (F));
      end loop;
      Ada.Text_IO.Close (F);
      return To_String (R);
   end Read_File;

   function Key_At (S, K : String) return Natural is
      Q : constant String := '"' & K & '"';
      P : Natural := Ada.Strings.Fixed.Index (S, Q);
      I : Natural;
   begin
      while P /= 0 loop
         I := P + Q'Length;
         while I <= S'Last and then S (I) = ' ' loop
            I := I + 1;
         end loop;
         if I <= S'Last and then S (I) = ':' then
            I := I + 1;
            while I <= S'Last and then S (I) = ' ' loop
               I := I + 1;
            end loop;
            return I;
         end if;
         P := Ada.Strings.Fixed.Index (S, Q, P + 1);
      end loop;
      return 0;
   end Key_At;

   function Numbers (S : String; I : Natural) return Float_Vector is
      Stop : Natural;
   begin
      if I = 0 or else I > S'Last or else S (I) /= '[' then
         return (1 .. 0 => 0.0);
      end if;
      Stop := Ada.Strings.Fixed.Index (S, "]", I);
      if Stop = 0 then
         return (1 .. 0 => 0.0);
      end if;
      declare
         List : constant String := S (I + 1 .. Stop - 1);
      begin
         if Ada.Strings.Fixed.Trim (List, Ada.Strings.Both)'Length = 0 then
            return (1 .. 0 => 0.0);
         end if;
         declare
            R     : Float_Vector (1 .. Ada.Strings.Fixed.Count (List, ",") + 1);
            Start : Positive := List'First;
            K     : Natural := 0;
         begin
            for J in List'First .. List'Last + 1 loop
               if J > List'Last or else List (J) = ',' then
                  K := K + 1;
                  declare
                     T : constant String := Ada.Strings.Fixed.Trim (List (Start .. J - 1), Ada.Strings.Both);
                  begin
                     R (K) := (if T = "null" then Num ("nan") else Num (T));
                  end;
                  Start := J + 1;
               end if;
            end loop;
            return R;
         end;
      end;
   end Numbers;

   --  Rank: 0 real, 1 complex, 2 quaternion; a stream of a higher rank is refused
   function Read_Stream (Path : String; Rank : Natural) return Stream_Read is
      S   : constant String := Read_File (Path);
      VI  : constant Natural := Key_At (S, "values");
      Has : Natural := 0;
      Empty : constant Stream_Read := (N => 0, X => (others => 0.0), V => (others => (0.0, 0.0, 0.0, 0.0)), Count => 0, Done => False);
   begin
      if VI /= 0 and then VI < S'Last and then S (VI) = '[' and then S (VI + 1) in '[' | '{' then
         raise Error with Path & " holds vector or array samples: read it in C++, Python or Julia";
      end if;
      if VI /= 0 and then S (VI) = '{' then
         Has := (if Key_At (S (VI .. S'Last), "w") /= 0 then 2 else 1);
      end if;
      if Has > Rank then
         raise Error with Path & " is a " & (if Has = 2 then "quaternion" else "complex") & " stream: read it into a "
           & (if Has = 2 then "Quaternion" else "Complex");
      end if;
      declare
         Tail : constant String := (if VI = 0 then "" else S (VI .. S'Last));
         X    : constant Float_Vector := Numbers (S, Key_At (S, "x"));
         P1   : constant Float_Vector := (case Has is when 0 => Numbers (S, VI), when 1 => Numbers (S, Key_At (Tail, "re")),
                                          when others => Numbers (S, Key_At (Tail, "w")));
         P2   : constant Float_Vector := (case Has is when 0 => P1, when 1 => Numbers (S, Key_At (Tail, "im")),
                                          when others => Numbers (S, Key_At (Tail, "x")));
         P3   : constant Float_Vector := (if Has = 2 then Numbers (S, Key_At (Tail, "y")) else P1);
         P4   : constant Float_Vector := (if Has = 2 then Numbers (S, Key_At (Tail, "z")) else P1);
         CI   : constant Natural := Key_At (S, "count");
         EI   : constant Natural := Key_At (S, "ended");
         Cnt  : Long_Long_Integer := X'Length;
         Last : Natural;
         R    : Stream_Read (X'Length);
      begin
         if P1'Length /= X'Length or else P2'Length /= X'Length or else P3'Length /= X'Length or else P4'Length /= X'Length then
            return Empty;                      --  caught between writes: try again
         end if;
         if CI /= 0 then
            Last := CI;
            while Last <= S'Last and then S (Last) in '0' .. '9' loop
               Last := Last + 1;
            end loop;
            Cnt := Long_Long_Integer'Value (S (CI .. Last - 1));
         end if;
         R.X := X;
         for I in 1 .. X'Length loop
            R.V (I) := (W => P1 (P1'First + I - 1),
                        X => (if Has >= 1 then P2 (P2'First + I - 1) else 0.0),
                        Y => (if Has = 2 then P3 (P3'First + I - 1) else 0.0),
                        Z => (if Has = 2 then P4 (P4'First + I - 1) else 0.0));
         end loop;
         R.Count := Cnt;
         R.Done := EI /= 0 and then S (EI) = 't';
         return R;
      end;
   end Read_Stream;

   function Get_Stream (Name : String) return Stream_In is
      It : constant Item := Get (Name, "st", "a stream");
      T  : constant Text_Vector := Tokens (To_String (It.Data));
   begin
      if T'Length /= 1 then
         raise Error with "input " & Name & " merges streams: read it in Python, Julia, C++ or Rust";
      end if;
      return (Path => To_Unbounded_String (Unescape (To_String (T (T'First)))), Seen => 0);
   end Get_Stream;

   function Next_Q (S : in out Stream_In; Rank : Natural; T : out Long_Float; Value : out Quaternion) return Boolean is
   begin
      T := 0.0;
      Value := (0.0, 0.0, 0.0, 0.0);
      loop
         declare
            R : constant Stream_Read := Read_Stream (To_String (S.Path), Rank);
         begin
            if R.Count > S.Seen and then R.N > 0 then
               declare
                  Behind : constant Long_Long_Integer := Long_Long_Integer'Min (R.Count - S.Seen, Long_Long_Integer (R.N));
                  I      : constant Positive := R.N - Natural (Behind) + 1;
               begin
                  T := R.X (I);
                  Value := R.V (I);
                  S.Seen := R.Count - Behind + 1;
                  return True;
               end;
            elsif R.Done then
               return False;
            end if;
         end;
         delay 0.02;
      end loop;
   end Next_Q;

   function Latest_Q (S : Stream_In; Rank : Natural; T : out Long_Float; Value : out Quaternion) return Boolean is
      R : constant Stream_Read := Read_Stream (To_String (S.Path), Rank);
   begin
      T := 0.0;
      Value := (0.0, 0.0, 0.0, 0.0);
      if R.N = 0 then
         return False;
      end if;
      T := R.X (R.N);
      Value := R.V (R.N);
      return True;
   end Latest_Q;

   function Next (S : in out Stream_In; T, Value : out Long_Float) return Boolean is
      Q : Quaternion;
      Got : constant Boolean := Next_Q (S, 0, T, Q);
   begin
      Value := Q.W;
      return Got;
   end Next;

   function Next (S : in out Stream_In; T : out Long_Float; Value : out Complex) return Boolean is
      Q : Quaternion;
      Got : constant Boolean := Next_Q (S, 1, T, Q);
   begin
      Value := (Q.W, Q.X);
      return Got;
   end Next;

   function Next (S : in out Stream_In; T : out Long_Float; Value : out Quaternion) return Boolean is
   begin
      return Next_Q (S, 2, T, Value);
   end Next;

   function Latest (S : Stream_In; T, Value : out Long_Float) return Boolean is
      Q : Quaternion;
      Got : constant Boolean := Latest_Q (S, 0, T, Q);
   begin
      Value := Q.W;
      return Got;
   end Latest;

   function Latest (S : Stream_In; T : out Long_Float; Value : out Complex) return Boolean is
      Q : Quaternion;
      Got : constant Boolean := Latest_Q (S, 1, T, Q);
   begin
      Value := (Q.W, Q.X);
      return Got;
   end Latest;

   function Latest (S : Stream_In; T : out Long_Float; Value : out Quaternion) return Boolean is
   begin
      return Latest_Q (S, 2, T, Value);
   end Latest;

   function Ended (S : Stream_In) return Boolean is
   begin
      return Read_Stream (To_String (S.Path), 2).Done;
   end Ended;

end Signet;
'''
_F90_HELPER = r'''! signet.f90:  SIGNALS FOR FORTRAN MODULES (Fortran 2008, standard library only)
! AUTHOR:      DANIEL DESAI
! UPDATED:     2026-12-23
! VERSION:     0.8.1
!
! Built into signet.py: Signet and Starfire compile a module with this on the search path, so a module
! just says "use signet". Inputs: call signet_get("voltage", v). Outputs: call signet_put("power", p, "float").
! The type is optional. A bad input stops the module with a message and a non-zero exit code.

module signet
  use, intrinsic :: iso_c_binding, only: c_char, c_int, c_null_char
  use, intrinsic :: iso_fortran_env, only: iostat_eor, error_unit
  implicit none
  private
  public :: signet_has, signet_get, signet_put, signet_text, signet_series, signet_cseries, signet_quaternion, signet_qseries
  public :: signet_vseries, signet_cvseries, signet_qvseries
  public :: signet_stream, signet_stream_open, signet_stream_write
  public :: signet_stream_in, signet_get_stream, signet_stream_next, signet_stream_latest, signet_stream_ended

  type :: signet_text
    character(:), allocatable :: s
  end type
  type :: signet_series
    character(:), allocatable :: domain
    real(8), allocatable :: x(:), values(:)
  end type
  type :: signet_cseries
    character(:), allocatable :: domain
    real(8), allocatable :: x(:)
    complex(8), allocatable :: values(:)
  end type
  type :: signet_quaternion          ! w + xi + yj + zk
    real(8) :: w = 0, x = 0, y = 0, z = 0
  end type
  type :: signet_qseries
    character(:), allocatable :: domain
    real(8), allocatable :: x(:)
    type(signet_quaternion), allocatable :: values(:)
  end type
  ! A series of vectors, each the same length: values(:, i) is sample i
  type :: signet_vseries
    character(:), allocatable :: domain
    real(8), allocatable :: x(:), values(:, :)
  end type
  type :: signet_cvseries
    character(:), allocatable :: domain
    real(8), allocatable :: x(:)
    complex(8), allocatable :: values(:, :)
  end type
  type :: signet_qvseries
    character(:), allocatable :: domain
    real(8), allocatable :: x(:)
    type(signet_quaternion), allocatable :: values(:, :)
  end type
  ! An output stream: call signet_stream_open(s, 'volts'), then call signet_stream_write(s, t, v) with a real(8),
  ! complex(8) or type(signet_quaternion) v. Its .sig keeps the last window samples (1024 unless given), rewritten
  ! whole at each write.
  type :: signet_stream
    character(:), allocatable :: name, domain
    integer :: window = 1024, count = 0
    real(8), allocatable :: x(:), values(:)
    complex(8), allocatable :: cvalues(:)
    type(signet_quaternion), allocatable :: qvalues(:)
  end type
  ! A stream input: call signet_get_stream('volts', s), then do while (signet_stream_next(s, t, v)) ... end do
  ! follows it sample by sample until its module ends; v is real(8), complex(8) or type(signet_quaternion), and
  ! reads any stream of that kind or a simpler one. signet_stream_latest(s, t, v) is .false. before the first
  ! sample; signet_stream_ended(s) is .true. once its module has ended.
  type :: signet_stream_in
    character(:), allocatable :: path
    integer(8) :: seen = 0
  end type
  type :: rec
    character(:), allocatable :: name, kind, shape, data
  end type

  type(rec), allocatable, save :: recs(:)
  logical, save :: loaded = .false.

  interface signet_get
    module procedure get_real, get_int4, get_int8, get_logical, get_text, get_complex
    module procedure get_reals, get_ints4, get_ints8, get_texts, get_complexes, get_series, get_cseries
    module procedure get_quaternion, get_quaternions, get_qseries, get_vseries, get_cvseries, get_qvseries
  end interface
  interface signet_put
    module procedure put_real, put_real4, put_int4, put_int8, put_logical, put_text, put_complex
    module procedure put_reals, put_ints4, put_ints8, put_texts, put_complexes, put_series, put_cseries
    module procedure put_quaternion, put_quaternions, put_qseries
  end interface

  interface signet_stream_write
    module procedure stream_write_real, stream_write_complex, stream_write_quaternion
  end interface
  interface signet_stream_next
    module procedure stream_next_real, stream_next_complex, stream_next_quaternion
  end interface
  interface signet_stream_latest
    module procedure stream_latest_real, stream_latest_complex, stream_latest_quaternion
  end interface

  interface
    function c_rename(old, new) bind(C, name="rename")
      import :: c_char, c_int
      character(kind=c_char), intent(in) :: old(*), new(*)
      integer(c_int) :: c_rename
    end function
    function c_remove(name) bind(C, name="remove")
      import :: c_char, c_int
      character(kind=c_char), intent(in) :: name(*)
      integer(c_int) :: c_remove
    end function
    function c_usleep(us) bind(C, name="usleep")
      import :: c_int
      integer(c_int), value :: us
      integer(c_int) :: c_usleep
    end function
  end interface

contains

  subroutine fail(msg)
    character(*), intent(in) :: msg
    write (error_unit, '(A)') 'signet: ' // msg
    stop 2
  end subroutine

  function env(key) result(v)
    character(*), intent(in) :: key
    character(:), allocatable :: v
    integer :: n, st
    v = ''
    call get_environment_variable('SIGNET_' // key, length=n, status=st)
    if (st == 0) then
      v = repeat(" ", n)
      call get_environment_variable('SIGNET_' // key, v)
      return
    end if
    call get_environment_variable('STARFIRE_' // key, length=n, status=st)
    if (st == 0) then
      v = repeat(" ", n)
      call get_environment_variable('STARFIRE_' // key, v)
    end if
  end function

  subroutine read_line(u, line, ios)
    integer, intent(in) :: u
    character(:), allocatable, intent(out) :: line
    integer, intent(out) :: ios
    character(4096) :: chunk
    integer :: n
    line = ''
    do
      n = 0
      read (u, '(A)', advance='no', iostat=ios, size=n) chunk
      line = line // chunk(1:n)
      if (ios == iostat_eor) then
        ios = 0
        return
      end if
      if (ios /= 0) return
    end do
  end subroutine

  function tokens(s) result(t)
    character(*), intent(in) :: s
    type(signet_text), allocatable :: t(:)
    integer :: i, n, start
    logical :: inside
    n = 0
    inside = .false.
    do i = 1, len(s)
      if (s(i:i) == ' ') then
        inside = .false.
      else if (.not. inside) then
        inside = .true.
        n = n + 1
      end if
    end do
    allocate (t(n))
    n = 0
    start = 0
    do i = 1, len(s) + 1
      if (i > len(s)) then
        if (start /= 0) then
          n = n + 1
          t(n)%s = s(start:len(s))
        end if
      else if (s(i:i) == ' ') then
        if (start /= 0) then
          n = n + 1
          t(n)%s = s(start:i - 1)
          start = 0
        end if
      else if (start == 0) then
        start = i
      end if
    end do
  end function

  function unescape(t) result(r)
    character(*), intent(in) :: t
    character(:), allocatable :: r
    integer :: i
    r = ''
    if (t == '\e') return
    i = 1
    do while (i <= len(t))
      if (t(i:i) == '\' .and. i < len(t)) then
        i = i + 1
        select case (t(i:i))
        case ('s'); r = r // ' '
        case ('t'); r = r // achar(9)
        case ('n'); r = r // achar(10)
        case ('r'); r = r // achar(13)
        case default; r = r // t(i:i)
        end select
      else
        r = r // t(i:i)
      end if
      i = i + 1
    end do
  end function

  real(8) function num(t)
    character(*), intent(in) :: t
    integer :: ios
    read (t, *, iostat=ios) num
    if (ios /= 0) num = transfer(-2251799813685248_8, num)   ! NaN
  end function

  integer(8) function whole(t)
    character(*), intent(in) :: t
    integer :: ios
    read (t, *, iostat=ios) whole
    if (ios /= 0) call fail('"' // t // '" is not a whole number')
  end function

  subroutine load()
    character(:), allocatable :: path, line
    integer :: u, ios, t1, t2, t3, n
    type(rec) :: r
    loaded = .true.
    allocate (recs(0))
    path = env('SIGNALS_TXT')
    if (len(path) == 0) return
    open (newunit=u, file=path, status='old', action='read', iostat=ios)
    if (ios /= 0) call fail("can't read " // path)
    do
      call read_line(u, line, ios)
      if (ios /= 0) exit
      t1 = index(line, achar(9))
      if (t1 == 0) cycle
      t2 = t1 + index(line(t1 + 1:), achar(9))
      if (t2 == t1) cycle
      t3 = t2 + index(line(t2 + 1:), achar(9))
      if (t3 == t2) cycle
      r%name = line(1:t1 - 1)
      r%kind = line(t1 + 1:t2 - 1)
      r%shape = line(t2 + 1:t3 - 1)
      r%data = line(t3 + 1:)
      n = size(recs)
      recs = [recs, r]
    end do
    close (u)
  end subroutine

  function find(name, shape, want) result(r)
    character(*), intent(in) :: name, shape, want
    type(rec) :: r
    integer :: i
    if (.not. loaded) call load()
    do i = 1, size(recs)
      if (recs(i)%name == name) then
        if (recs(i)%shape /= shape) call fail('input ' // name // ' is ' // recs(i)%kind // ', not ' // want)
        r = recs(i)
        return
      end if
    end do
    call fail('no input ' // name // " (see the point's Signet code)")
  end function

  logical function signet_has(name)
    character(*), intent(in) :: name
    integer :: i
    if (.not. loaded) call load()
    signet_has = .false.
    do i = 1, size(recs)
      if (recs(i)%name == name) signet_has = .true.
    end do
  end function

  subroutine need_number(name, r, want)
    character(*), intent(in) :: name, want
    type(rec), intent(in) :: r
    if (r%kind == 'bool' .or. r%kind == 'text' .or. r%kind == 'vector::bool' .or. r%kind == 'vector::text') &
      call fail('input ' // name // ' is ' // r%kind // ', not ' // want)
  end subroutine

  subroutine need_whole(name, r, want)
    character(*), intent(in) :: name, want
    type(rec), intent(in) :: r
    if (r%kind /= 'int' .and. r%kind /= 'hex' .and. r%kind /= 'vector::int' .and. r%kind /= 'vector::hex') &
      call fail('input ' // name // ' is ' // r%kind // ', not ' // want)
  end subroutine

  ! ---- inputs ----

  subroutine get_real(name, v)
    character(*), intent(in) :: name
    real(8), intent(out) :: v
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    r = find(name, 's', 'a number')
    call need_number(name, r, 'a number')
    t = tokens(r%data)
    v = num(t(1)%s)
  end subroutine

  subroutine get_int8(name, v)
    character(*), intent(in) :: name
    integer(8), intent(out) :: v
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    r = find(name, 's', 'an integer')
    call need_whole(name, r, 'an integer')
    t = tokens(r%data)
    v = whole(t(1)%s)
  end subroutine

  subroutine get_int4(name, v)
    character(*), intent(in) :: name
    integer(4), intent(out) :: v
    integer(8) :: w
    call get_int8(name, w)
    v = int(w, 4)
  end subroutine

  subroutine get_logical(name, v)
    character(*), intent(in) :: name
    logical, intent(out) :: v
    type(rec) :: r
    r = find(name, 's', 'a bool')
    if (r%kind /= 'bool') call fail('input ' // name // ' is ' // r%kind // ', not a bool')
    v = (r%data == 'true')
  end subroutine

  subroutine get_text(name, v)
    character(*), intent(in) :: name
    character(:), allocatable, intent(out) :: v
    type(rec) :: r
    r = find(name, 's', 'text')
    if (r%kind /= 'text') call fail('input ' // name // ' is ' // r%kind // ', not text')
    v = unescape(r%data)
  end subroutine

  subroutine get_complex(name, v)
    character(*), intent(in) :: name
    complex(8), intent(out) :: v
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    r = find(name, 'c', 'a complex number')
    t = tokens(r%data)
    v = cmplx(num(t(1)%s), num(t(2)%s), 8)
  end subroutine

  subroutine get_reals(name, v)
    character(*), intent(in) :: name
    real(8), allocatable, intent(out) :: v(:)
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i
    r = find(name, 'v', 'a vector of numbers')
    call need_number(name, r, 'a vector of numbers')
    t = tokens(r%data)
    allocate (v(size(t)))
    do i = 1, size(t)
      v(i) = num(t(i)%s)
    end do
  end subroutine

  subroutine get_ints8(name, v)
    character(*), intent(in) :: name
    integer(8), allocatable, intent(out) :: v(:)
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i
    r = find(name, 'v', 'a vector of integers')
    call need_whole(name, r, 'a vector of integers')
    t = tokens(r%data)
    allocate (v(size(t)))
    do i = 1, size(t)
      v(i) = whole(t(i)%s)
    end do
  end subroutine

  subroutine get_ints4(name, v)
    character(*), intent(in) :: name
    integer(4), allocatable, intent(out) :: v(:)
    integer(8), allocatable :: w(:)
    call get_ints8(name, w)
    v = int(w, 4)
  end subroutine

  subroutine get_texts(name, v)
    character(*), intent(in) :: name
    type(signet_text), allocatable, intent(out) :: v(:)
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i
    r = find(name, 'v', 'a vector of text')
    if (r%kind /= 'vector::text') call fail('input ' // name // ' is ' // r%kind // ', not a vector of text')
    t = tokens(r%data)
    allocate (v(size(t)))
    do i = 1, size(t)
      v(i)%s = unescape(t(i)%s)
    end do
  end subroutine

  subroutine get_complexes(name, v)
    character(*), intent(in) :: name
    complex(8), allocatable, intent(out) :: v(:)
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i
    r = find(name, 'vc', 'a vector of complex numbers')
    t = tokens(r%data)
    allocate (v(size(t) / 2))
    do i = 1, size(v)
      v(i) = cmplx(num(t(2 * i - 1)%s), num(t(2 * i)%s), 8)
    end do
  end subroutine

  subroutine get_series(name, s)
    character(*), intent(in) :: name
    type(signet_series), intent(out) :: s
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i, n
    r = find(name, 'xs', 'a real series')
    t = tokens(r%data)
    n = int(whole(t(2)%s))
    s%domain = t(1)%s
    allocate (s%x(n), s%values(n))
    do i = 1, n
      s%x(i) = num(t(2 + i)%s)
      s%values(i) = num(t(2 + n + i)%s)
    end do
  end subroutine

  subroutine get_cseries(name, s)
    character(*), intent(in) :: name
    type(signet_cseries), intent(out) :: s
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i, n
    r = find(name, 'xc', 'a complex series')
    t = tokens(r%data)
    n = int(whole(t(2)%s))
    s%domain = t(1)%s
    allocate (s%x(n), s%values(n))
    do i = 1, n
      s%x(i) = num(t(2 + i)%s)
      s%values(i) = cmplx(num(t(2 + n + 2 * i - 1)%s), num(t(2 + n + 2 * i)%s), 8)
    end do
  end subroutine

  function shape_of(name) result(s)
    character(*), intent(in) :: name
    character(:), allocatable :: s
    integer :: i
    if (.not. loaded) call load()
    s = ''
    do i = 1, size(recs)
      if (recs(i)%name == name) s = recs(i)%shape
    end do
  end function

  subroutine get_quaternion(name, v)       ! a real or complex number promotes
    character(*), intent(in) :: name
    type(signet_quaternion), intent(out) :: v
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    character(:), allocatable :: sh
    sh = shape_of(name)
    if (sh /= 's' .and. sh /= 'c') sh = 'q'
    r = find(name, sh, 'a quaternion')
    if (sh == 's') call need_number(name, r, 'a quaternion')
    t = tokens(r%data)
    v%w = num(t(1)%s)
    if (sh /= 's') v%x = num(t(2)%s)
    if (sh == 'q') then
      v%y = num(t(3)%s)
      v%z = num(t(4)%s)
    end if
  end subroutine

  subroutine get_quaternions(name, v)
    character(*), intent(in) :: name
    type(signet_quaternion), allocatable, intent(out) :: v(:)
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i
    r = find(name, 'vq', 'a vector of quaternions')
    t = tokens(r%data)
    allocate (v(size(t) / 4))
    do i = 1, size(v)
      v(i) = signet_quaternion(num(t(4 * i - 3)%s), num(t(4 * i - 2)%s), num(t(4 * i - 1)%s), num(t(4 * i)%s))
    end do
  end subroutine

  subroutine get_qseries(name, s)
    character(*), intent(in) :: name
    type(signet_qseries), intent(out) :: s
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    integer :: i, j, n
    r = find(name, 'xq', 'a quaternion series')
    t = tokens(r%data)
    n = int(whole(t(2)%s))
    s%domain = t(1)%s
    allocate (s%x(n), s%values(n))
    do i = 1, n
      s%x(i) = num(t(2 + i)%s)
      j = 2 + n + 4 * (i - 1)
      s%values(i) = signet_quaternion(num(t(j + 1)%s), num(t(j + 2)%s), num(t(j + 3)%s), num(t(j + 4)%s))
    end do
  end subroutine

  ! A series of vectors: xv, xvc, xvq (domain, n, m, x..., then n vectors of m values, w numbers each)
  subroutine vseries_head(name, shape, want, w, t, n, m)
    character(*), intent(in) :: name, shape, want
    integer, intent(in) :: w
    type(signet_text), allocatable, intent(out) :: t(:)
    integer, intent(out) :: n, m
    type(rec) :: r
    r = find(name, shape, want)
    t = tokens(r%data)
    n = int(whole(t(2)%s))
    m = int(whole(t(3)%s))
    if (size(t) < 3 + n + n * m * w) call fail('input ' // name // ' is cut short')
  end subroutine

  subroutine get_vseries(name, s)
    character(*), intent(in) :: name
    type(signet_vseries), intent(out) :: s
    type(signet_text), allocatable :: t(:)
    integer :: i, k, n, m
    call vseries_head(name, 'xv', 'a series of real vectors', 1, t, n, m)
    s%domain = t(1)%s
    allocate (s%x(n), s%values(m, n))
    do i = 1, n
      s%x(i) = num(t(3 + i)%s)
      do k = 1, m
        s%values(k, i) = num(t(3 + n + m * (i - 1) + k)%s)
      end do
    end do
  end subroutine

  subroutine get_cvseries(name, s)
    character(*), intent(in) :: name
    type(signet_cvseries), intent(out) :: s
    type(signet_text), allocatable :: t(:)
    integer :: i, k, n, m, j
    call vseries_head(name, 'xvc', 'a series of complex vectors', 2, t, n, m)
    s%domain = t(1)%s
    allocate (s%x(n), s%values(m, n))
    do i = 1, n
      s%x(i) = num(t(3 + i)%s)
      do k = 1, m
        j = 3 + n + 2 * (m * (i - 1) + k - 1)
        s%values(k, i) = cmplx(num(t(j + 1)%s), num(t(j + 2)%s), kind=8)
      end do
    end do
  end subroutine

  subroutine get_qvseries(name, s)
    character(*), intent(in) :: name
    type(signet_qvseries), intent(out) :: s
    type(signet_text), allocatable :: t(:)
    integer :: i, k, n, m, j
    call vseries_head(name, 'xvq', 'a series of quaternion vectors', 4, t, n, m)
    s%domain = t(1)%s
    allocate (s%x(n), s%values(m, n))
    do i = 1, n
      s%x(i) = num(t(3 + i)%s)
      do k = 1, m
        j = 3 + n + 4 * (m * (i - 1) + k - 1)
        s%values(k, i) = signet_quaternion(num(t(j + 1)%s), num(t(j + 2)%s), num(t(j + 3)%s), num(t(j + 4)%s))
      end do
    end do
  end subroutine

  ! ---- outputs: JSON text ----

  function jquats(v) result(s)
    type(signet_quaternion), intent(in) :: v(:)
    character(:), allocatable :: s
    s = '{"w":' // jreals(v%w) // ',"x":' // jreals(v%x) // ',"y":' // jreals(v%y) // ',"z":' // jreals(v%z) // '}'
  end function

  function jnum(x) result(s)
    real(8), intent(in) :: x
    character(:), allocatable :: s
    character(64) :: buf
    character(24) :: fmt
    real(8) :: y
    integer :: p, last
    logical :: plain
    if (x /= x .or. abs(x) > huge(x)) then
      s = 'null'
      return
    end if
    plain = x == 0 .or. (abs(x) >= 1.0d-4 .and. abs(x) < 1.0d15)
    last = merge(24, 16, plain)
    do p = 1, last
      if (plain) then
        write (fmt, '("(F40.",I0,")")') p
      else
        write (fmt, '("(ES40.",I0,"E3)")') p
      end if
      write (buf, fmt) x
      read (buf, *) y
      if (y == x) exit
    end do
    s = trim(adjustl(buf))
  end function

  function jstr(t) result(s)
    character(*), intent(in) :: t
    character(:), allocatable :: s
    character(6) :: u
    integer :: i, c
    s = '"'
    do i = 1, len(t)
      c = iachar(t(i:i))
      select case (c)
      case (34); s = s // '\"'
      case (92); s = s // '\\'
      case (10); s = s // '\n'
      case (13); s = s // '\r'
      case (9); s = s // '\t'
      case default
        if (c < 32) then
          write (u, '("\u00",Z2.2)') c
          s = s // u
        else
          s = s // t(i:i)
        end if
      end select
    end do
    s = s // '"'
  end function

  logical function floaty(vtype)
    character(*), intent(in) :: vtype
    integer :: n
    n = len(vtype)
    floaty = n >= 5
    if (floaty) floaty = vtype(n - 4:n) == 'float'
  end function

  function jint(v, vtype) result(s)
    integer(8), intent(in) :: v
    character(*), intent(in) :: vtype
    character(:), allocatable :: s
    character(24) :: buf
    if (floaty(vtype)) then
      s = jnum(real(v, 8))
    else
      write (buf, '(I0)') v
      s = trim(buf)
    end if
  end function

  function jreals(v) result(s)
    real(8), intent(in) :: v(:)
    character(:), allocatable :: s
    integer :: i
    s = '['
    do i = 1, size(v)
      if (i > 1) s = s // ','
      s = s // jnum(v(i))
    end do
    s = s // ']'
  end function

  function jcomplexes(v) result(s)
    complex(8), intent(in) :: v(:)
    character(:), allocatable :: s
    s = '{"re":' // jreals(real(v, 8)) // ',"im":' // jreals(aimag(v)) // '}'
  end function

  function own(vtype, dflt) result(s)
    character(*), intent(in) :: vtype, dflt
    character(:), allocatable :: s
    if (len(vtype) == 0) then
      s = dflt
    else
      s = vtype
    end if
  end function

  ! <prefix>-<module>.<name>.sig, written whole and then renamed: a reader never sees half a file
  subroutine emit(name, value, vtype)
    character(*), intent(in) :: name, value, vtype
    character(:), allocatable :: module, prefix, path, tmp
    integer :: u, ios
    module = env('MODULE')
    prefix = env('PREFIX')
    if (len(module) == 0) call fail('SIGNET_MODULE is not set (run from Signet or Starfire)')
    path = module // '.' // name // '.sig'
    if (len(prefix) > 0) path = prefix // '-' // path
    tmp = path // '.tmp'
    open (newunit=u, file=tmp, status='replace', action='write', iostat=ios)
    if (ios /= 0) call fail("can't write " // tmp)
    write (u, '(A)') '{"value":' // value // ',"type":' // jstr(vtype) // '}'
    close (u)
    if (c_rename(tmp // c_null_char, path // c_null_char) /= 0) then
      ios = c_remove(path // c_null_char)                ! Windows won't rename over a file
      if (c_rename(tmp // c_null_char, path // c_null_char) /= 0) call fail("can't rename " // tmp)
    end if
  end subroutine

  subroutine put_real(name, v, vtype)
    character(*), intent(in) :: name
    real(8), intent(in) :: v
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'float'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, jnum(v), t)
  end subroutine

  subroutine put_real4(name, v, vtype)
    character(*), intent(in) :: name
    real(4), intent(in) :: v
    character(*), intent(in), optional :: vtype
    if (present(vtype)) then
      call put_real(name, real(v, 8), vtype)
    else
      call put_real(name, real(v, 8))
    end if
  end subroutine

  subroutine put_int8(name, v, vtype)
    character(*), intent(in) :: name
    integer(8), intent(in) :: v
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'int'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, jint(v, t), t)
  end subroutine

  subroutine put_int4(name, v, vtype)
    character(*), intent(in) :: name
    integer(4), intent(in) :: v
    character(*), intent(in), optional :: vtype
    if (present(vtype)) then
      call put_int8(name, int(v, 8), vtype)
    else
      call put_int8(name, int(v, 8))
    end if
  end subroutine

  subroutine put_logical(name, v, vtype)
    character(*), intent(in) :: name
    logical, intent(in) :: v
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'bool'
    if (present(vtype)) t = own(vtype, t)
    if (v) then
      call emit(name, 'true', t)
    else
      call emit(name, 'false', t)
    end if
  end subroutine

  subroutine put_text(name, v, vtype)
    character(*), intent(in) :: name, v
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'text'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, jstr(v), t)
  end subroutine

  subroutine put_complex(name, v, vtype)
    character(*), intent(in) :: name
    complex(8), intent(in) :: v
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'complex'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, '{"re":' // jnum(real(v, 8)) // ',"im":' // jnum(aimag(v)) // '}', t)
  end subroutine

  subroutine put_quaternion(name, v, vtype)
    character(*), intent(in) :: name
    type(signet_quaternion), intent(in) :: v
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'quaternion'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, '{"w":' // jnum(v%w) // ',"x":' // jnum(v%x) // ',"y":' // jnum(v%y) // ',"z":' // jnum(v%z) // '}', t)
  end subroutine

  subroutine put_quaternions(name, v, vtype)
    character(*), intent(in) :: name
    type(signet_quaternion), intent(in) :: v(:)
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'vector::quaternion'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, jquats(v), t)
  end subroutine

  subroutine put_qseries(name, s, vtype)
    character(*), intent(in) :: name
    type(signet_qseries), intent(in) :: s
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'series::' // s%domain // '::quaternion'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, '{"domain":' // jstr(s%domain) // ',"x":' // jreals(s%x) // ',"values":' // jquats(s%values) // '}', t)
  end subroutine

  subroutine put_reals(name, v, vtype)
    character(*), intent(in) :: name
    real(8), intent(in) :: v(:)
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'vector::float'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, jreals(v), t)
  end subroutine

  subroutine put_ints8(name, v, vtype)
    character(*), intent(in) :: name
    integer(8), intent(in) :: v(:)
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t, s
    integer :: i
    t = 'vector::int'
    if (present(vtype)) t = own(vtype, t)
    s = '['
    do i = 1, size(v)
      if (i > 1) s = s // ','
      s = s // jint(v(i), t)
    end do
    call emit(name, s // ']', t)
  end subroutine

  subroutine put_ints4(name, v, vtype)
    character(*), intent(in) :: name
    integer(4), intent(in) :: v(:)
    character(*), intent(in), optional :: vtype
    if (present(vtype)) then
      call put_ints8(name, int(v, 8), vtype)
    else
      call put_ints8(name, int(v, 8))
    end if
  end subroutine

  subroutine put_texts(name, v, vtype)
    character(*), intent(in) :: name
    type(signet_text), intent(in) :: v(:)
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t, s
    integer :: i
    t = 'vector::text'
    if (present(vtype)) t = own(vtype, t)
    s = '['
    do i = 1, size(v)
      if (i > 1) s = s // ','
      s = s // jstr(v(i)%s)
    end do
    call emit(name, s // ']', t)
  end subroutine

  subroutine put_complexes(name, v, vtype)
    character(*), intent(in) :: name
    complex(8), intent(in) :: v(:)
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'vector::complex'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, jcomplexes(v), t)
  end subroutine

  subroutine put_series(name, s, vtype)
    character(*), intent(in) :: name
    type(signet_series), intent(in) :: s
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'series::' // s%domain // '::float'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, '{"domain":' // jstr(s%domain) // ',"x":' // jreals(s%x) // ',"values":' // jreals(s%values) // '}', t)
  end subroutine

  subroutine put_cseries(name, s, vtype)
    character(*), intent(in) :: name
    type(signet_cseries), intent(in) :: s
    character(*), intent(in), optional :: vtype
    character(:), allocatable :: t
    t = 'series::' // s%domain // '::complex'
    if (present(vtype)) t = own(vtype, t)
    call emit(name, '{"domain":' // jstr(s%domain) // ',"x":' // jreals(s%x) // ',"values":' // jcomplexes(s%values) // '}', t)
  end subroutine

  subroutine signet_stream_open(s, name, domain, window)
    type(signet_stream), intent(out) :: s
    character(*), intent(in) :: name
    character(*), intent(in), optional :: domain
    integer, intent(in), optional :: window
    s%name = name
    s%domain = 'time'
    if (present(domain)) s%domain = domain
    if (present(window)) s%window = window
    if (s%window < 1) call fail("a stream's window must be above 0")
    allocate (s%x(s%window), s%values(s%window), s%cvalues(s%window), s%qvalues(s%window))
  end subroutine

  function inum(n) result(s)
    integer, intent(in) :: n
    character(:), allocatable :: s
    character(20) :: b
    write (b, '(I0)') n
    s = trim(b)
  end function

  integer function stream_slot(s, t) result(n)   ! makes room for one more sample; its index
    type(signet_stream), intent(inout) :: s
    real(8), intent(in) :: t
    if (.not. allocated(s%x)) call fail('open a stream with signet_stream_open before writing it')
    if (t /= t .or. abs(t) > huge(t)) call fail("a stream's t must be a finite number")
    s%count = s%count + 1
    if (s%count > s%window) then            ! the oldest sample falls out of the window
      s%x(1:s%window - 1) = s%x(2:s%window)
      s%values(1:s%window - 1) = s%values(2:s%window)
      s%cvalues(1:s%window - 1) = s%cvalues(2:s%window)
      s%qvalues(1:s%window - 1) = s%qvalues(2:s%window)
    end if
    n = min(s%count, s%window)
    s%x(n) = t
  end function

  function stream_json(s, n, values) result(js)
    type(signet_stream), intent(in) :: s
    integer, intent(in) :: n
    character(*), intent(in) :: values
    character(:), allocatable :: js
    js = '{"domain":' // jstr(s%domain) // ',"x":' // jreals(s%x(1:n)) // ',"values":' // values // &
         ',"window":' // inum(s%window) // ',"count":' // inum(s%count) // ',"ended":false}'
  end function

  subroutine stream_write_real(s, t, v)
    type(signet_stream), intent(inout) :: s
    real(8), intent(in) :: t, v
    integer :: n
    n = stream_slot(s, t)
    s%values(n) = v
    call emit(s%name, stream_json(s, n, jreals(s%values(1:n))), 'stream::' // s%domain // '::float')
  end subroutine

  subroutine stream_write_complex(s, t, v)
    type(signet_stream), intent(inout) :: s
    real(8), intent(in) :: t
    complex(8), intent(in) :: v
    integer :: n
    n = stream_slot(s, t)
    s%cvalues(n) = v
    call emit(s%name, stream_json(s, n, jcomplexes(s%cvalues(1:n))), 'stream::' // s%domain // '::complex')
  end subroutine

  subroutine stream_write_quaternion(s, t, v)
    type(signet_stream), intent(inout) :: s
    real(8), intent(in) :: t
    type(signet_quaternion), intent(in) :: v
    integer :: n
    n = stream_slot(s, t)
    s%qvalues(n) = v
    call emit(s%name, stream_json(s, n, jquats(s%qvalues(1:n))), 'stream::' // s%domain // '::quaternion')
  end subroutine

  ! A stream's .sig, read without a JSON library
  integer function key_at(s, k) result(at)
    character(*), intent(in) :: s, k
    integer :: p, from, i
    at = 0
    from = 1
    do
      p = index(s(from:), '"' // k // '"')
      if (p == 0) return
      i = from + p - 1 + len(k) + 2
      do while (i <= len(s))
        if (s(i:i) /= ' ') exit
        i = i + 1
      end do
      if (i <= len(s)) then
        if (s(i:i) == ':') then
          i = i + 1
          do while (i <= len(s))
            if (s(i:i) /= ' ') exit
            i = i + 1
          end do
          at = i
          return
        end if
      end if
      from = from + p
    end do
  end function

  subroutine numbers(s, at, out)
    character(*), intent(in) :: s
    integer, intent(in) :: at
    real(8), allocatable, intent(out) :: out(:)
    integer :: stop, k, start, j, n
    character(:), allocatable :: tok
    allocate (out(0))
    if (at == 0 .or. at > len(s)) return
    if (s(at:at) /= '[') return
    if (index(s(at:), ']') == 0) return
    stop = at + index(s(at:), ']') - 1
    if (len_trim(adjustl(s(at + 1:stop - 1))) == 0) return
    n = 1
    do j = at + 1, stop - 1
      if (s(j:j) == ',') n = n + 1
    end do
    deallocate (out)
    allocate (out(n))
    k = 0
    start = at + 1
    do j = at + 1, stop
      if (j == stop .or. s(j:j) == ',') then
        k = k + 1
        tok = trim(adjustl(s(start:j - 1)))
        if (tok == 'null') then
          out(k) = transfer(-2251799813685248_8, out(k))
        else
          out(k) = num(tok)
        end if
        start = j + 1
      end if
    end do
  end subroutine

  ! rank: 0 real, 1 complex, 2 quaternion; each sample comes back as a quaternion (a complex one as w + xi)
  subroutine read_stream(path, rank, x, v, count, ended)
    character(*), intent(in) :: path
    integer, intent(in) :: rank
    real(8), allocatable, intent(out) :: x(:)
    type(signet_quaternion), allocatable, intent(out) :: v(:)
    integer(8), intent(out) :: count
    logical, intent(out) :: ended
    character(:), allocatable :: s
    character(2), parameter :: parts(6) = ['re', 'im', 'w ', 'x ', 'y ', 'z ']
    real(8), allocatable :: p(:)
    integer :: u, ios, vi, ci, ei, last, has, k, first, np
    s = ''
    open (newunit=u, file=path, status='old', action='read', iostat=ios)
    if (ios == 0) then
      call read_line(u, s, ios)
      close (u)
    end if
    allocate (v(0))
    vi = key_at(s, 'values')
    has = 0
    if (vi > 0) then
      if (s(vi:min(vi + 1, len(s))) == '[[' .or. s(vi:min(vi + 1, len(s))) == '[{') &
        call fail(path // ' holds vector or array samples: read it in C++, Python or Julia')
      if (s(vi:vi) == '{') has = merge(2, 1, key_at(s(vi:), 'w') > 0)
    end if
    if (has == 2 .and. rank < 2) call fail(path // ' is a quaternion stream: read it into a type(signet_quaternion)')
    if (has == 1 .and. rank < 1) call fail(path // ' is a complex stream: read it into a complex(8)')
    call numbers(s, key_at(s, 'x'), x)
    count = size(x)
    ended = .false.
    deallocate (v)
    allocate (v(size(x)))
    first = merge(3, 1, has == 2)
    np = merge(1, merge(2, 4, has == 1), has == 0)
    do k = 1, np
      if (has == 0) then
        call numbers(s, vi, p)
      else
        call numbers(s(vi:), key_at(s(vi:), trim(parts(first + k - 1))), p)
      end if
      if (size(p) /= size(x)) then              ! caught between writes: try again
        deallocate (x, v)
        allocate (x(0), v(0))
        count = 0
        return
      end if
      select case (k)
      case (1)
        v%w = p
      case (2)
        v%x = p
      case (3)
        v%y = p
      case (4)
        v%z = p
      end select
    end do
    ci = key_at(s, 'count')
    if (ci > 0) then
      last = ci
      do while (last <= len(s))
        if (index('0123456789', s(last:last)) == 0) exit
        last = last + 1
      end do
      if (last > ci) read (s(ci:last - 1), *) count
    end if
    ei = key_at(s, 'ended')
    if (ei > 0) ended = s(ei:ei) == 't'
  end subroutine

  subroutine signet_get_stream(name, s)
    character(*), intent(in) :: name
    type(signet_stream_in), intent(out) :: s
    type(rec) :: r
    type(signet_text), allocatable :: t(:)
    r = find(name, 'st', 'a stream')
    t = tokens(r%data)
    if (size(t) /= 1) call fail('input ' // name // ' merges streams: read it in Python, Julia, C++ or Rust')
    s%path = unescape(t(1)%s)
    s%seen = 0
  end subroutine

  logical function stream_next(s, rank, t, q) result(got)
    type(signet_stream_in), intent(inout) :: s
    integer, intent(in) :: rank
    real(8), intent(out) :: t
    type(signet_quaternion), intent(out) :: q
    real(8), allocatable :: x(:)
    type(signet_quaternion), allocatable :: y(:)
    integer(8) :: count, behind
    logical :: ended
    integer :: i, rc
    t = 0
    q = signet_quaternion()
    do
      call read_stream(s%path, rank, x, y, count, ended)
      if (count > s%seen .and. size(x) > 0) then
        behind = min(count - s%seen, int(size(x), 8))
        i = size(x) - int(behind) + 1
        t = x(i)
        q = y(i)
        s%seen = count - behind + 1
        got = .true.
        return
      end if
      if (ended) then
        got = .false.
        return
      end if
      rc = c_usleep(20000)
    end do
  end function

  logical function stream_latest(s, rank, t, q) result(got)
    type(signet_stream_in), intent(in) :: s
    integer, intent(in) :: rank
    real(8), intent(out) :: t
    type(signet_quaternion), intent(out) :: q
    real(8), allocatable :: x(:)
    type(signet_quaternion), allocatable :: y(:)
    integer(8) :: count
    logical :: ended
    t = 0
    q = signet_quaternion()
    call read_stream(s%path, rank, x, y, count, ended)
    got = size(x) > 0
    if (got) then
      t = x(size(x))
      q = y(size(y))
    end if
  end function

  logical function stream_next_real(s, t, v) result(got)
    type(signet_stream_in), intent(inout) :: s
    real(8), intent(out) :: t, v
    type(signet_quaternion) :: q
    got = stream_next(s, 0, t, q)
    v = q%w
  end function
  logical function stream_next_complex(s, t, v) result(got)
    type(signet_stream_in), intent(inout) :: s
    real(8), intent(out) :: t
    complex(8), intent(out) :: v
    type(signet_quaternion) :: q
    got = stream_next(s, 1, t, q)
    v = cmplx(q%w, q%x, kind=8)
  end function
  logical function stream_next_quaternion(s, t, v) result(got)
    type(signet_stream_in), intent(inout) :: s
    real(8), intent(out) :: t
    type(signet_quaternion), intent(out) :: v
    got = stream_next(s, 2, t, v)
  end function
  logical function stream_latest_real(s, t, v) result(got)
    type(signet_stream_in), intent(in) :: s
    real(8), intent(out) :: t, v
    type(signet_quaternion) :: q
    got = stream_latest(s, 0, t, q)
    v = q%w
  end function
  logical function stream_latest_complex(s, t, v) result(got)
    type(signet_stream_in), intent(in) :: s
    real(8), intent(out) :: t
    complex(8), intent(out) :: v
    type(signet_quaternion) :: q
    got = stream_latest(s, 1, t, q)
    v = cmplx(q%w, q%x, kind=8)
  end function
  logical function stream_latest_quaternion(s, t, v) result(got)
    type(signet_stream_in), intent(in) :: s
    real(8), intent(out) :: t
    type(signet_quaternion), intent(out) :: v
    got = stream_latest(s, 2, t, v)
  end function

  logical function signet_stream_ended(s)
    type(signet_stream_in), intent(in) :: s
    real(8), allocatable :: x(:)
    type(signet_quaternion), allocatable :: y(:)
    integer(8) :: count
    call read_stream(s%path, 2, x, y, count, signet_stream_ended)
  end function

end module signet
'''

_SH_HELPER = r'''# signet.sh:  SIGNALS FOR SHELL MODULES; source "$SIGNET_HELPERS/signet.sh"
# Reads inputs from $SIGNET_SIGNALS_TXT and writes outputs as <prefix>-<module>.<port>.sig.

_signet_unescape='function u(s,  o, i, c, d) { o = ""; for (i = 1; i <= length(s); i++) { c = substr(s, i, 1);
  if (c == "\\") { d = substr(s, ++i, 1); o = o (d == "s" ? " " : d == "t" ? "\t" : d == "n" ? "\n" : d == "r" ? "\r" : d == "e" ? "" : d) } else o = o c } return o }'

_signet_row() {          # _signet_row NAME: the input'"'"'s tab-separated line, or an error
  if [ -z "${SIGNET_SIGNALS_TXT:-}" ] || [ ! -f "$SIGNET_SIGNALS_TXT" ]; then
    echo "signet: this run has no inputs" >&2; return 2
  fi
  LC_ALL=C awk -F'\t' -v n="$1" '$1 == n { print; found = 1; exit } END { exit !found }' "$SIGNET_SIGNALS_TXT" \
    || { echo "signet: no input $1" >&2; return 2; }
}

signet_has() {           # signet_has NAME: succeeds if the input exists
  [ -n "${SIGNET_SIGNALS_TXT:-}" ] && [ -f "$SIGNET_SIGNALS_TXT" ] \
    && LC_ALL=C awk -F'\t' -v n="$1" '$1 == n { f = 1 } END { exit !f }' "$SIGNET_SIGNALS_TXT"
}

signet_type() {          # signet_type NAME: its type, such as float or vector::int
  local row; row=$(_signet_row "$1") || return 2
  printf '%s\n' "$row" | LC_ALL=C awk -F'\t' '{ print $2 }'
}

signet_domain() {        # signet_domain NAME: the axis name of a series
  local row; row=$(_signet_row "$1") || return 2
  printf '%s\n' "$row" | LC_ALL=C awk -F'\t' '{ split($4, t, " "); print t[1] }'
}

signet_get() {           # signet_get NAME: one value per line
  local row; row=$(_signet_row "$1") || return 2
  printf '%s\n' "$row" | LC_ALL=C awk -F'\t' "$_signet_unescape"'
    { n = split($4, t, " ")
      if ($3 == "s" || $3 == "v") for (i = 1; i <= n; i++) print u(t[i])
      else if ($3 == "c" || $3 == "vc") for (i = 1; i < n; i += 2) print t[i], t[i + 1]
      else if ($3 == "xs") { k = t[2]; for (i = 1; i <= k; i++) print t[2 + i], t[2 + k + i] }
      else if ($3 == "xc") { k = t[2]; for (i = 1; i <= k; i++) print t[2 + i], t[2 + k + 2 * i - 1], t[2 + k + 2 * i] }
      else print u($4) }'
}

_signet_path() {         # <prefix>-<module>.<port>.sig, or <module>.<port>.sig without a prefix
  [ -n "${SIGNET_MODULE:-}" ] || { echo "signet: SIGNET_MODULE is not set (run from Signet or Starfire)" >&2; return 2; }
  case "$1" in ''|[0-9]*|*[!A-Za-z0-9_]*|write|series|stream|status|tessar|matrix|tensor|bridge) echo "signet: '$1' can't be a port name" >&2; return 2 ;; esac
  if [ -n "${SIGNET_PREFIX:-}" ]; then echo "${SIGNET_PREFIX}-${SIGNET_MODULE}.$1.sig"; else echo "${SIGNET_MODULE}.$1.sig"; fi
}

_signet_json_text() {    # a JSON string from its arguments joined as given
  LC_ALL=C awk 'BEGIN { s = ARGV[1]; o = "\"";
    for (i = 1; i <= length(s); i++) { c = substr(s, i, 1)
      if (c == "\\") o = o "\\\\"; else if (c == "\"") o = o "\\\""; else if (c == "\n") o = o "\\n"
      else if (c == "\t") o = o "\\t"; else if (c == "\r") o = o "\\r"; else o = o c }
    printf "%s\"", o }' "$1"
}

_signet_json_num() {     # _signet_json_num VALUE TYPE: a JSON number, null for nan; int or float
  case "$1" in
    nan|NaN|NAN|null) echo null; return ;;
  esac
  if ! printf '%s' "$1" | LC_ALL=C grep -Eq '^-?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$'; then
    echo "signet: '$1' isn't a number" >&2; return 2
  fi
  LC_ALL=C awk -v v="$1" -v t="$2" 'BEGIN {
    if (t == "int") { if (v !~ /^-?[0-9]+$/) { print "signet: " v " isn'"'"'t a whole number" > "/dev/stderr"; exit 2 } printf "%s", v }
    else { x = v + 0; s = sprintf("%.17g", x); if (sprintf("%.15g", x) + 0 == x) s = sprintf("%.15g", x)
           if (s !~ /[.eE]/) s = s ".0"; printf "%s", s } }'
}

_signet_scalar() {       # _signet_scalar VALUE TYPE: one JSON value of a scalar type
  case "$2" in
    int|float|num|real) _signet_json_num "$1" "$2" ;;
    bool) case "$1" in true|false) printf '%s' "$1" ;; *) echo "signet: '$1' isn't true or false" >&2; return 2 ;; esac ;;
    text) _signet_json_text "$1" ;;
    *) echo "signet: can't write type $2 from the shell" >&2; return 2 ;;
  esac
}

_signet_write() {        # _signet_write NAME JSON TYPE
  local path; path=$(_signet_path "$1") || return 2
  printf '{"value": %s, "type": "%s"}\n' "$2" "$3" > "$path.tmp" && mv "$path.tmp" "$path"
}

signet_put() {           # signet_put NAME VALUE [TYPE]: a bool, int, float or text output
  local name=$1 value=$2 type=${3:-} js
  if [ -z "$type" ]; then
    if [ "$value" = true ] || [ "$value" = false ]; then type=bool
    elif printf '%s' "$value" | LC_ALL=C grep -Eq '^-?[0-9]+$'; then type=int
    elif printf '%s' "$value" | LC_ALL=C grep -Eq '^-?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$'; then type=float
    else type=text; fi
  fi
  js=$(_signet_scalar "$value" "$type") || return 2
  _signet_write "$name" "$js" "$type"
}

signet_put_vector() {    # signet_put_vector NAME TYPE VALUE...: a vector of int, float, bool or text
  local name=$1 type=$2 js="" v item; shift 2
  for v in "$@"; do
    item=$(_signet_scalar "$v" "$type") || return 2
    js="${js:+$js, }$item"
  done
  _signet_write "$name" "[$js]" "vector::$type"
}

signet_put_complex() {   # signet_put_complex NAME RE IM
  local re im; re=$(_signet_json_num "$2" float) && im=$(_signet_json_num "$3" float) || return 2
  _signet_write "$1" "{\"re\": $re, \"im\": $im}" complex
}

signet_put_series() {    # signet_put_series NAME DOMAIN: reads "x value" lines on standard input
  local name=$1 domain=$2 xs="" vs="" x v xi vi
  case "$domain" in ''|[0-9]*|*[!A-Za-z0-9_]*) echo "signet: '$domain' can't be a domain" >&2; return 2 ;; esac
  while read -r x v; do
    [ -n "$x" ] || continue
    xi=$(_signet_json_num "$x" float) && vi=$(_signet_json_num "$v" float) || return 2
    xs="${xs:+$xs, }$xi"; vs="${vs:+$vs, }$vi"
  done
  _signet_write "$name" "{\"domain\": \"$domain\", \"x\": [$xs], \"values\": [$vs]}" "series::$domain::float"
}

signet_stream() {        # signet_stream NAME [DOMAIN] [WINDOW]: reads "t value" lines on standard input and writes
                         # the stream after each, keeping the last WINDOW samples (1024)
  local name=$1 domain=${2:-time} window=${3:-1024} count=0 t v ti vi xs vs
  local -a X=() V=()
  case "$domain" in ''|[0-9]*|*[!A-Za-z0-9_]*) echo "signet: '$domain' can't be a domain" >&2; return 2 ;; esac
  case "$window" in ''|*[!0-9]*|0) echo "signet: a stream's window must be a whole number above 0" >&2; return 2 ;; esac
  _signet_path "$name" >/dev/null || return 2
  while read -r t v; do
    [ -n "$t" ] || continue
    ti=$(_signet_json_num "$t" float) && vi=$(_signet_json_num "$v" float) || return 2
    [ "$ti" != null ] || { echo "signet: a stream's t must be a number" >&2; return 2; }
    X+=("$ti"); V+=("$vi"); count=$((count + 1))
    if [ ${#X[@]} -gt "$window" ]; then X=("${X[@]:1}"); V=("${V[@]:1}"); fi
    xs=$(IFS=,; printf '%s' "${X[*]}"); vs=$(IFS=,; printf '%s' "${V[*]}")
    _signet_write "$name" "{\"domain\": \"$domain\", \"x\": [$xs], \"values\": [$vs], \"window\": $window, \"count\": $count, \"ended\": false}" \
      "stream::$domain::float" || return 2
  done
}

# A stream's .sig, read without a JSON library: "count ended" on the first line, then "t value" for each sample kept
_signet_stream_awk='function key(s, k,   p, r) {
    while ((p = index(s, "\"" k "\"")) > 0) {
      r = substr(s, p + length(k) + 2); sub(/^ */, "", r)
      if (substr(r, 1, 1) == ":") { r = substr(r, 2); sub(/^ */, "", r); return r }
      s = substr(s, p + 1) }
    return "" }
  function list(r, out,   e, body) {
    if (substr(r, 1, 1) != "[") return 0
    e = index(r, "]"); body = substr(r, 2, e - 2)
    return body ~ /^ *$/ ? 0 : split(body, out, ",") }
  { s = s $0 }
  END {
    vr = key(s, "values"); if (substr(vr, 1, 1) == "{") exit 3
    nx = list(key(s, "x"), X); nv = list(vr, V)
    if (nx != nv) { print "0 0"; exit }
    c = key(s, "count"); e = key(s, "ended")
    print (c == "" ? nx : c + 0), (substr(e, 1, 1) == "t" ? 1 : 0)
    for (i = 1; i <= nx; i++) { gsub(/ /, "", X[i]); gsub(/ /, "", V[i]); print X[i], (V[i] == "null" ? "nan" : V[i]) } }'

_signet_stream_path() {  # the .sig a stream input is read from
  local row path; row=$(_signet_row "$1") || return 2
  path=$(printf '%s\n' "$row" | LC_ALL=C awk -F'\t' "$_signet_unescape"'
    $3 == "st" { if (split($4, t, " ") != 1) exit 3; print u(t[1]); exit } { exit 4 }')
  case $? in
    0) printf '%s\n' "$path" ;;
    3) echo "signet: input $1 merges streams: read it in Python, Julia, C++ or Rust" >&2; return 2 ;;
    *) echo "signet: input $1 isn't a stream" >&2; return 2 ;;
  esac
}

_signet_stream_read() {
  [ -f "$1" ] || { echo "0 0"; return 0; }
  LC_ALL=C awk "$_signet_stream_awk" "$1" || { echo "signet: $1 is a complex stream: read it in Python or Julia" >&2; return 2; }
}

signet_stream_latest() { # signet_stream_latest NAME: "t value" of the newest sample, nothing before the first
  local p out; p=$(_signet_stream_path "$1") || return 2
  out=$(_signet_stream_read "$p") || return 2
  printf '%s\n' "$out" | tail -n +2 | tail -n 1
}

signet_stream_ended() {  # signet_stream_ended NAME: succeeds once the module writing it has ended
  local p out; p=$(_signet_stream_path "$1") || return 2
  out=$(_signet_stream_read "$p") || return 2
  [ "$(printf '%s\n' "$out" | head -n 1 | cut -d' ' -f2)" = 1 ]
}

signet_stream_follow() { # signet_stream_follow NAME: prints "t value" for each sample as it arrives, until its module ends
  local p out head count ended rows n seen=0
  p=$(_signet_stream_path "$1") || return 2
  while :; do
    out=$(_signet_stream_read "$p") || return 2
    head=$(printf '%s\n' "$out" | head -n 1)
    count=${head% *}; ended=${head#* }
    rows=$(printf '%s\n' "$out" | tail -n +2)
    if [ "$count" -gt "$seen" ] && [ -n "$rows" ]; then
      n=$((count - seen))
      printf '%s\n' "$rows" | tail -n "$n"
      seen=$count
    elif [ "$ended" = 1 ]; then
      return 0
    else
      sleep 0.02
    fi
  done
}
'''

_C_HELPER = r'''// signet.h:    SIGNALS FOR C MODULES (C11, standard library only)
// AUTHOR:      DANIEL DESAI
// UPDATED:     2026-12-23
// VERSION:     0.8.1
//
// Built into signet.py: Signet and Starfire put this on the include path, so a module
// just says #include <signet.h>. Inputs: signet_get_double("voltage").
// Outputs: signet_put_double("power", power, "float"). The type is optional (pass NULL).
// Anything wrong stops the module with "signet: message" and exit code 2. Values read are
// kept until the module ends: a module runs once, so nothing needs freeing.

#ifndef SIGNET_H
#define SIGNET_H

#include <math.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

int nanosleep(const struct timespec *req, struct timespec *rem);     // POSIX, declared for -std=c11

#ifndef SIGNET_API
#define SIGNET_API static inline       // signet_asm.c defines it empty, so assembly can call these by name
#endif

typedef struct { double re, im; } signet_complex;     // No <complex.h>: its I macro would clash
typedef struct { size_t n; double *v; } signet_doubles;
typedef struct { size_t n; long long *v; } signet_ints;
typedef struct { size_t n; char **v; } signet_texts;
typedef struct { size_t n; signet_complex *v; } signet_complexes;
typedef struct { const char *domain; size_t n; double *x; double *values; } signet_series;
typedef struct { const char *domain; size_t n; double *x; signet_complex *values; } signet_cseries;
typedef struct { double w, x, y, z; } signet_quaternion;
typedef struct { size_t n; signet_quaternion *v; } signet_quaternions;
typedef struct { const char *domain; size_t n; double *x; signet_quaternion *values; } signet_qseries;
// A series of vectors, each m long: sample i's element k is values[i * m + k]
typedef struct { const char *domain; size_t n, m; double *x; double *values; } signet_vseries;
typedef struct { const char *domain; size_t n, m; double *x; signet_complex *values; } signet_cvseries;
typedef struct { const char *domain; size_t n, m; double *x; signet_quaternion *values; } signet_qvseries;

// Errors: one message, then exit code 2
SIGNET_API void signet_fail(const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    fputs("signet: ", stderr);
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
    exit(2);
}

static inline void *signet__alloc(size_t n) {
    void *p = calloc(n ? n : 1, 1);
    if (!p) signet_fail("out of memory");
    return p;
}

static inline char *signet__dup(const char *s, size_t n) {
    char *d = (char *)signet__alloc(n + 1);
    memcpy(d, s, n);
    return d;
}

static inline const char *signet__env(const char *key, bool need) {
    char k[96];
    snprintf(k, sizeof k, "SIGNET_%s", key);
    const char *v = getenv(k);
    if (!v) {
        snprintf(k, sizeof k, "STARFIRE_%s", key);
        v = getenv(k);
    }
    if (!v && need) signet_fail("SIGNET_%s is not set (run from Signet or Starfire)", key);
    return v;
}

// Inputs: one line each, name<TAB>type<TAB>shape<TAB>space-separated words
typedef struct { char *name, *type, *shape; size_t n; char **tok; } signet__rec;
static signet__rec *signet__recs;
static size_t signet__nrecs;
static bool signet__loaded;

static inline void signet__load(void) {
    if (signet__loaded) return;
    signet__loaded = true;
    const char *path = signet__env("SIGNALS_TXT", false);
    if (!path) return;                          // a module with no inputs
    FILE *f = fopen(path, "rb");
    if (!f) signet_fail("can't read %s", path);
    size_t cap = 0, len = 0;
    char *line = NULL;
    for (int c = 0; c != EOF;) {
        len = 0;
        while ((c = fgetc(f)) != EOF && c != '\n') {
            if (len + 1 >= cap) {
                cap = cap ? 2 * cap : 256;
                line = (char *)realloc(line, cap);
                if (!line) signet_fail("out of memory");
            }
            line[len++] = (char)c;
        }
        if (len == 0) continue;
        line[len] = 0;
        char *field[4];
        size_t nf = 0;
        char *a = line;
        while (nf < 3) {
            char *b = strchr(a, '\t');
            if (!b) break;
            field[nf++] = signet__dup(a, (size_t)(b - a));
            a = b + 1;
        }
        if (nf != 3) continue;
        field[3] = a;
        signet__rec r = {field[0], field[1], field[2], 0, NULL};
        for (char *w = strtok(field[3], " "); w; w = strtok(NULL, " ")) {
            r.tok = (char **)realloc(r.tok, (r.n + 1) * sizeof *r.tok);
            if (!r.tok) signet_fail("out of memory");
            r.tok[r.n++] = signet__dup(w, strlen(w));
        }
        signet__recs = (signet__rec *)realloc(signet__recs, (signet__nrecs + 1) * sizeof *signet__recs);
        if (!signet__recs) signet_fail("out of memory");
        signet__recs[signet__nrecs++] = r;
    }
    free(line);
    fclose(f);
}

static inline const signet__rec *signet__find(const char *name) {
    signet__load();
    for (size_t i = 0; i < signet__nrecs; i++)
        if (strcmp(signet__recs[i].name, name) == 0) return &signet__recs[i];
    return NULL;
}

static inline const signet__rec *signet__get(const char *name) {
    const signet__rec *r = signet__find(name);
    if (!r) signet_fail("no input %s (see the point's Signet code)", name);
    return r;
}

static inline void signet__need(const char *name, const signet__rec *r, const char *shape, const char *want) {
    if (strcmp(r->shape, shape) != 0) signet_fail("input %s is %s, not %s", name, r->type, want);
}

static inline const char *signet__tok(const char *name, const signet__rec *r, size_t i) {
    if (i >= r->n) signet_fail("input %s is cut short", name);
    return r->tok[i];
}

static inline double signet__num(const char *t) { return strtod(t, NULL); }   // "nan" reads as NaN

/* This run's celerity (SIGNET_CELERITY), or 0 when nothing sets one. */
SIGNET_API double signet_celerity(void) {
    const char *v = getenv("SIGNET_CELERITY");
    return v && *v ? strtod(v, NULL) : 0.0;
}

static inline char *signet__unescape(const char *t) {
    if (strcmp(t, "\\e") == 0) return signet__dup("", 0);
    size_t n = strlen(t), k = 0;
    char *s = (char *)signet__alloc(n + 1);
    for (size_t i = 0; i < n; i++) {
        if (t[i] != '\\' || i + 1 == n) { s[k++] = t[i]; continue; }
        char c = t[++i];
        s[k++] = c == 's' ? ' ' : c == 't' ? '\t' : c == 'n' ? '\n' : c == 'r' ? '\r' : c;
    }
    return s;
}

SIGNET_API bool signet_has(const char *name) { return signet__find(name) != NULL; }

// Inputs by type
SIGNET_API double signet_get_double(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "s", "a number");
    if (!strcmp(r->type, "bool") || !strcmp(r->type, "text")) signet_fail("input %s is %s, not a number", name, r->type);
    return signet__num(signet__tok(name, r, 0));
}

SIGNET_API long long signet_get_int(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "s", "an integer");
    if (strcmp(r->type, "int") && strcmp(r->type, "hex")) signet_fail("input %s is %s, not an integer", name, r->type);
    return strtoll(signet__tok(name, r, 0), NULL, 10);
}

SIGNET_API bool signet_get_bool(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "s", "a bool");
    if (strcmp(r->type, "bool")) signet_fail("input %s is %s, not a bool", name, r->type);
    return strcmp(signet__tok(name, r, 0), "true") == 0;
}

SIGNET_API const char *signet_get_text(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "s", "text");
    if (strcmp(r->type, "text")) signet_fail("input %s is %s, not text", name, r->type);
    return r->n ? signet__unescape(r->tok[0]) : "";
}

SIGNET_API signet_complex signet_get_complex(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "c", "a complex number");
    signet_complex z = {signet__num(signet__tok(name, r, 0)), signet__num(signet__tok(name, r, 1))};
    return z;
}

static inline signet_quaternion signet__quat(const char *name, const signet__rec *r, size_t i) {
    signet_quaternion q = {signet__num(signet__tok(name, r, i)), signet__num(signet__tok(name, r, i + 1)),
                           signet__num(signet__tok(name, r, i + 2)), signet__num(signet__tok(name, r, i + 3))};
    return q;
}

SIGNET_API signet_quaternion signet_get_quaternion(const char *name) {     // a real or complex number promotes
    const signet__rec *r = signet__get(name);
    signet_quaternion q = {0, 0, 0, 0};
    if (!strcmp(r->shape, "s") && strcmp(r->type, "bool") && strcmp(r->type, "text")) {
        q.w = signet__num(signet__tok(name, r, 0));
        return q;
    }
    if (!strcmp(r->shape, "c")) {
        q.w = signet__num(signet__tok(name, r, 0));
        q.x = signet__num(signet__tok(name, r, 1));
        return q;
    }
    signet__need(name, r, "q", "a quaternion");
    return signet__quat(name, r, 0);
}

SIGNET_API signet_doubles signet_get_doubles(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "v", "a vector of numbers");
    if (!strcmp(r->type, "vector::text") || !strcmp(r->type, "vector::bool"))
        signet_fail("input %s is %s, not a vector of numbers", name, r->type);
    signet_doubles d = {r->n, (double *)signet__alloc(r->n * sizeof(double))};
    for (size_t i = 0; i < r->n; i++) d.v[i] = signet__num(r->tok[i]);
    return d;
}

SIGNET_API signet_ints signet_get_ints(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "v", "a vector of numbers");
    if (!strcmp(r->type, "vector::text") || !strcmp(r->type, "vector::bool"))
        signet_fail("input %s is %s, not a vector of numbers", name, r->type);
    signet_ints d = {r->n, (long long *)signet__alloc(r->n * sizeof(long long))};
    for (size_t i = 0; i < r->n; i++) d.v[i] = strtoll(r->tok[i], NULL, 10);
    return d;
}

SIGNET_API signet_texts signet_get_texts(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "v", "a vector of text");
    if (strcmp(r->type, "vector::text")) signet_fail("input %s is %s, not a vector of text", name, r->type);
    signet_texts d = {r->n, (char **)signet__alloc(r->n * sizeof(char *))};
    for (size_t i = 0; i < r->n; i++) d.v[i] = signet__unescape(r->tok[i]);
    return d;
}

SIGNET_API signet_complexes signet_get_complexes(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "vc", "a vector of complex numbers");
    signet_complexes d = {r->n / 2, (signet_complex *)signet__alloc(r->n / 2 * sizeof(signet_complex))};
    for (size_t i = 0; i < d.n; i++) {
        d.v[i].re = signet__num(r->tok[2 * i]);
        d.v[i].im = signet__num(r->tok[2 * i + 1]);
    }
    return d;
}

SIGNET_API signet_quaternions signet_get_quaternions(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "vq", "a vector of quaternions");
    signet_quaternions d = {r->n / 4, (signet_quaternion *)signet__alloc(r->n / 4 * sizeof(signet_quaternion))};
    for (size_t i = 0; i < d.n; i++) d.v[i] = signet__quat(name, r, 4 * i);
    return d;
}

SIGNET_API signet_series signet_get_series(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "xs", "a real series");
    size_t k = strtoul(signet__tok(name, r, 1), NULL, 10);
    signet__tok(name, r, 1 + 2 * k);
    signet_series s = {signet__unescape(r->tok[0]), k, (double *)signet__alloc(k * sizeof(double)),
                       (double *)signet__alloc(k * sizeof(double))};
    for (size_t i = 0; i < k; i++) {
        s.x[i] = signet__num(r->tok[2 + i]);
        s.values[i] = signet__num(r->tok[2 + k + i]);
    }
    return s;
}

SIGNET_API signet_qseries signet_get_qseries(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "xq", "a quaternion series");
    size_t k = strtoul(signet__tok(name, r, 1), NULL, 10);
    signet__tok(name, r, 1 + 5 * k);
    signet_qseries s = {signet__unescape(r->tok[0]), k, (double *)signet__alloc(k * sizeof(double)),
                        (signet_quaternion *)signet__alloc(k * sizeof(signet_quaternion))};
    for (size_t i = 0; i < k; i++) {
        s.x[i] = signet__num(r->tok[2 + i]);
        s.values[i] = signet__quat(name, r, 2 + k + 4 * i);
    }
    return s;
}

// A series of vectors: xv, xvc, xvq (domain, n, m, x..., then n vectors of m values); w numbers per value
static inline size_t signet__vseries(const char *name, const signet__rec *r, const char *shape, const char *want, size_t w,
                                     size_t *m, double **x) {
    signet__need(name, r, shape, want);
    size_t k = strtoul(signet__tok(name, r, 1), NULL, 10);
    *m = strtoul(signet__tok(name, r, 2), NULL, 10);
    signet__tok(name, r, 2 + k + k * *m * w);
    *x = (double *)signet__alloc((k ? k : 1) * sizeof(double));
    for (size_t i = 0; i < k; i++) (*x)[i] = signet__num(r->tok[3 + i]);
    return k;
}

SIGNET_API signet_vseries signet_get_vseries(const char *name) {
    const signet__rec *r = signet__get(name);
    signet_vseries s = {0};
    s.n = signet__vseries(name, r, "xv", "a series of real vectors", 1, &s.m, &s.x);
    s.domain = signet__unescape(r->tok[0]);
    s.values = (double *)signet__alloc((s.n * s.m + 1) * sizeof(double));
    for (size_t i = 0; i < s.n * s.m; i++) s.values[i] = signet__num(r->tok[3 + s.n + i]);
    return s;
}

SIGNET_API signet_cvseries signet_get_cvseries(const char *name) {
    const signet__rec *r = signet__get(name);
    signet_cvseries s = {0};
    s.n = signet__vseries(name, r, "xvc", "a series of complex vectors", 2, &s.m, &s.x);
    s.domain = signet__unescape(r->tok[0]);
    s.values = (signet_complex *)signet__alloc((s.n * s.m + 1) * sizeof(signet_complex));
    for (size_t i = 0; i < s.n * s.m; i++) {
        s.values[i].re = signet__num(r->tok[3 + s.n + 2 * i]);
        s.values[i].im = signet__num(r->tok[4 + s.n + 2 * i]);
    }
    return s;
}

SIGNET_API signet_qvseries signet_get_qvseries(const char *name) {
    const signet__rec *r = signet__get(name);
    signet_qvseries s = {0};
    s.n = signet__vseries(name, r, "xvq", "a series of quaternion vectors", 4, &s.m, &s.x);
    s.domain = signet__unescape(r->tok[0]);
    s.values = (signet_quaternion *)signet__alloc((s.n * s.m + 1) * sizeof(signet_quaternion));
    for (size_t i = 0; i < s.n * s.m; i++) s.values[i] = signet__quat(name, r, 3 + s.n + 4 * i);
    return s;
}

SIGNET_API signet_cseries signet_get_cseries(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "xc", "a complex series");
    size_t k = strtoul(signet__tok(name, r, 1), NULL, 10);
    signet__tok(name, r, 1 + 3 * k);
    signet_cseries s = {signet__unescape(r->tok[0]), k, (double *)signet__alloc(k * sizeof(double)),
                        (signet_complex *)signet__alloc(k * sizeof(signet_complex))};
    for (size_t i = 0; i < k; i++) {
        s.x[i] = signet__num(r->tok[2 + i]);
        s.values[i].re = signet__num(r->tok[2 + k + 2 * i]);
        s.values[i].im = signet__num(r->tok[3 + k + 2 * i]);
    }
    return s;
}

// JSON text for a .sig, built in a growing buffer
typedef struct { char *s; size_t n, cap; } signet__buf;

static inline void signet__add(signet__buf *b, const char *t, size_t n) {
    if (b->n + n + 1 > b->cap) {
        b->cap = (b->n + n + 1) * 2;
        b->s = (char *)realloc(b->s, b->cap);
        if (!b->s) signet_fail("out of memory");
    }
    memcpy(b->s + b->n, t, n);
    b->n += n;
    b->s[b->n] = 0;
}

static inline void signet__puts(signet__buf *b, const char *t) { signet__add(b, t, strlen(t)); }

static inline void signet__jnum(signet__buf *b, double d) {    // NaN and infinity as null; a float always shows a "."
    if (!isfinite(d)) { signet__puts(b, "null"); return; }
    char t[40];
    for (int p = 15; p <= 17; p++) {
        snprintf(t, sizeof t, "%.*g", p, d);
        if (strtod(t, NULL) == d) break;
    }
    if (!strpbrk(t, ".eE")) strcat(t, ".0");
    signet__puts(b, t);
}

static inline bool signet__floaty(const char *type) {
    size_t n = type ? strlen(type) : 0;
    return n >= 5 && strcmp(type + n - 5, "float") == 0;
}

static inline void signet__jint(signet__buf *b, long long v, const char *type) {
    if (signet__floaty(type)) { signet__jnum(b, (double)v); return; }
    char t[32];
    snprintf(t, sizeof t, "%lld", v);
    signet__puts(b, t);
}

static inline void signet__jstr(signet__buf *b, const char *t) {
    signet__puts(b, "\"");
    for (const unsigned char *c = (const unsigned char *)t; *c; c++) {
        char e[8];
        if (*c == '"' || *c == '\\') { e[0] = '\\'; e[1] = (char)*c; signet__add(b, e, 2); }
        else if (*c == '\n') signet__puts(b, "\\n");
        else if (*c == '\r') signet__puts(b, "\\r");
        else if (*c == '\t') signet__puts(b, "\\t");
        else if (*c < 0x20) { snprintf(e, sizeof e, "\\u%04x", *c); signet__puts(b, e); }
        else signet__add(b, (const char *)c, 1);
    }
    signet__puts(b, "\"");
}

static inline void signet__jnums(signet__buf *b, const double *v, size_t n) {
    signet__puts(b, "[");
    for (size_t i = 0; i < n; i++) {
        if (i) signet__puts(b, ",");
        signet__jnum(b, v[i]);
    }
    signet__puts(b, "]");
}

static inline void signet__jcomplexes(signet__buf *b, const signet_complex *v, size_t n) {
    signet__puts(b, "{\"re\":[");
    for (size_t i = 0; i < n; i++) { if (i) signet__puts(b, ","); signet__jnum(b, v[i].re); }
    signet__puts(b, "],\"im\":[");
    for (size_t i = 0; i < n; i++) { if (i) signet__puts(b, ","); signet__jnum(b, v[i].im); }
    signet__puts(b, "]}");
}

static inline void signet__jquats(signet__buf *b, const signet_quaternion *v, size_t n) {
    for (int k = 0; k < 4; k++) {
        signet__puts(b, k == 0 ? "{\"w\":[" : k == 1 ? "],\"x\":[" : k == 2 ? "],\"y\":[" : "],\"z\":[");
        for (size_t i = 0; i < n; i++) {
            if (i) signet__puts(b, ",");
            signet__jnum(b, k == 0 ? v[i].w : k == 1 ? v[i].x : k == 2 ? v[i].y : v[i].z);
        }
    }
    signet__puts(b, "]}");
}

// <prefix>-<module>.<name>.sig, written whole and then renamed: a reader never sees half a file
static inline void signet__emit(const char *name, signet__buf *value, const char *type) {
    const char *prefix = signet__env("PREFIX", false), *module = signet__env("MODULE", true);
    size_t n = strlen(module) + strlen(name) + (prefix ? strlen(prefix) : 0) + 16;
    char *path = (char *)signet__alloc(n), *tmp = (char *)signet__alloc(n + 4);
    snprintf(path, n, "%s%s%s.%s.sig", prefix && *prefix ? prefix : "", prefix && *prefix ? "-" : "", module, name);
    snprintf(tmp, n + 4, "%s.tmp", path);
    signet__buf t = {0};
    signet__jstr(&t, type ? type : "");
    FILE *f = fopen(tmp, "wb");
    if (!f || fprintf(f, "{\"value\":%s,\"type\":%s}\n", value->s ? value->s : "null", t.s) < 0 || fclose(f) != 0)
        signet_fail("can't write %s", tmp);
    if (rename(tmp, path) != 0 && (remove(path), rename(tmp, path) != 0))      /* Windows won't rename over a file */
        signet_fail("can't rename %s", tmp);
    free(t.s);
    free(value->s);
    free(path);
    free(tmp);
}

#define SIGNET__TYPE(type, dflt) ((type) && *(type) ? (type) : (dflt))

// Outputs. The type is optional ("float", "vector::float", ...); a float type turns whole numbers into floats.
SIGNET_API void signet_put_double(const char *name, double v, const char *type) {
    signet__buf b = {0};
    signet__jnum(&b, v);
    signet__emit(name, &b, SIGNET__TYPE(type, "float"));
}

SIGNET_API void signet_put_int(const char *name, long long v, const char *type) {
    signet__buf b = {0};
    signet__jint(&b, v, type);
    signet__emit(name, &b, SIGNET__TYPE(type, "int"));
}

SIGNET_API void signet_put_bool(const char *name, bool v, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, v ? "true" : "false");
    signet__emit(name, &b, SIGNET__TYPE(type, "bool"));
}

SIGNET_API void signet_put_text(const char *name, const char *v, const char *type) {
    signet__buf b = {0};
    signet__jstr(&b, v);
    signet__emit(name, &b, SIGNET__TYPE(type, "text"));
}

SIGNET_API void signet_put_complex(const char *name, signet_complex v, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "{\"re\":");
    signet__jnum(&b, v.re);
    signet__puts(&b, ",\"im\":");
    signet__jnum(&b, v.im);
    signet__puts(&b, "}");
    signet__emit(name, &b, SIGNET__TYPE(type, "complex"));
}

SIGNET_API void signet_put_quaternion(const char *name, signet_quaternion v, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "{\"w\":");
    signet__jnum(&b, v.w);
    signet__puts(&b, ",\"x\":");
    signet__jnum(&b, v.x);
    signet__puts(&b, ",\"y\":");
    signet__jnum(&b, v.y);
    signet__puts(&b, ",\"z\":");
    signet__jnum(&b, v.z);
    signet__puts(&b, "}");
    signet__emit(name, &b, SIGNET__TYPE(type, "quaternion"));
}

SIGNET_API void signet_put_quaternions(const char *name, const signet_quaternion *v, size_t n, const char *type) {
    signet__buf b = {0};
    signet__jquats(&b, v, n);
    signet__emit(name, &b, SIGNET__TYPE(type, "vector::quaternion"));
}

SIGNET_API void signet_put_qseries(const char *name, signet_qseries s, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "{\"domain\":");
    signet__jstr(&b, s.domain);
    signet__puts(&b, ",\"x\":");
    signet__jnums(&b, s.x, s.n);
    signet__puts(&b, ",\"values\":");
    signet__jquats(&b, s.values, s.n);
    signet__puts(&b, "}");
    char t[160];
    snprintf(t, sizeof t, "series::%s::quaternion", s.domain);
    signet__emit(name, &b, SIGNET__TYPE(type, t));
}

SIGNET_API void signet_put_doubles(const char *name, const double *v, size_t n, const char *type) {
    signet__buf b = {0};
    signet__jnums(&b, v, n);
    signet__emit(name, &b, SIGNET__TYPE(type, "vector::float"));
}

SIGNET_API void signet_put_ints(const char *name, const long long *v, size_t n, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "[");
    for (size_t i = 0; i < n; i++) {
        if (i) signet__puts(&b, ",");
        signet__jint(&b, v[i], type);
    }
    signet__puts(&b, "]");
    signet__emit(name, &b, SIGNET__TYPE(type, "vector::int"));
}

SIGNET_API void signet_put_texts(const char *name, const char *const *v, size_t n, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "[");
    for (size_t i = 0; i < n; i++) {
        if (i) signet__puts(&b, ",");
        signet__jstr(&b, v[i]);
    }
    signet__puts(&b, "]");
    signet__emit(name, &b, SIGNET__TYPE(type, "vector::text"));
}

SIGNET_API void signet_put_complexes(const char *name, const signet_complex *v, size_t n, const char *type) {
    signet__buf b = {0};
    signet__jcomplexes(&b, v, n);
    signet__emit(name, &b, SIGNET__TYPE(type, "vector::complex"));
}

SIGNET_API void signet_put_series(const char *name, signet_series s, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "{\"domain\":");
    signet__jstr(&b, s.domain);
    signet__puts(&b, ",\"x\":");
    signet__jnums(&b, s.x, s.n);
    signet__puts(&b, ",\"values\":");
    signet__jnums(&b, s.values, s.n);
    signet__puts(&b, "}");
    char t[160];
    snprintf(t, sizeof t, "series::%s::float", s.domain);
    signet__emit(name, &b, SIGNET__TYPE(type, t));
}

SIGNET_API void signet_put_cseries(const char *name, signet_cseries s, const char *type) {
    signet__buf b = {0};
    signet__puts(&b, "{\"domain\":");
    signet__jstr(&b, s.domain);
    signet__puts(&b, ",\"x\":");
    signet__jnums(&b, s.x, s.n);
    signet__puts(&b, ",\"values\":");
    signet__jcomplexes(&b, s.values, s.n);
    signet__puts(&b, "}");
    char t[160];
    snprintf(t, sizeof t, "series::%s::complex", s.domain);
    signet__emit(name, &b, SIGNET__TYPE(type, t));
}

// An output stream: signet_stream *s = signet_stream_open("volts", "time", 1024); signet_stream_write(s, t, v).
// Its .sig keeps the last `window` samples (1024 if 0), rewritten whole at each write.
// signet_cstream_open and signet_cstream_write take complex values, signet_qstream_open and signet_qstream_write
// quaternions.
typedef struct {
    char *name, *domain;
    int kind;                   // 0 float, 1 complex, 2 quaternion
    size_t window, len, count;
    double *x;
    signet_quaternion *v;       // a complex value is w + xi
} signet_stream;

static inline signet_stream *signet__stream_open(const char *name, const char *domain, size_t window, int kind) {
    signet_stream *s = (signet_stream *)signet__alloc(sizeof *s);
    s->name = signet__dup(name, strlen(name));
    domain = domain && *domain ? domain : "time";
    s->domain = signet__dup(domain, strlen(domain));
    s->kind = kind;
    s->window = window ? window : 1024;
    s->x = (double *)signet__alloc(s->window * sizeof(double));
    s->v = (signet_quaternion *)signet__alloc(s->window * sizeof(signet_quaternion));
    return s;
}

SIGNET_API signet_stream *signet_stream_open(const char *name, const char *domain, size_t window) {
    return signet__stream_open(name, domain, window, 0);
}

SIGNET_API signet_stream *signet_cstream_open(const char *name, const char *domain, size_t window) {
    return signet__stream_open(name, domain, window, 1);
}

SIGNET_API signet_stream *signet_qstream_open(const char *name, const char *domain, size_t window) {
    return signet__stream_open(name, domain, window, 2);
}

static inline void signet__stream_write(signet_stream *s, double t, signet_quaternion v) {
    if (!isfinite(t)) signet_fail("a stream's t must be a finite number");
    if (s->len == s->window) {
        memmove(s->x, s->x + 1, (s->len - 1) * sizeof(double));
        memmove(s->v, s->v + 1, (s->len - 1) * sizeof(signet_quaternion));
        s->len--;
    }
    s->x[s->len] = t;
    s->v[s->len++] = v;
    s->count++;
    signet__buf b = {0};
    signet__puts(&b, "{\"domain\":");
    signet__jstr(&b, s->domain);
    signet__puts(&b, ",\"x\":");
    signet__jnums(&b, s->x, s->len);
    signet__puts(&b, ",\"values\":");
    if (s->kind == 2) {
        signet__jquats(&b, s->v, s->len);
    } else if (s->kind == 1) {
        signet__puts(&b, "{\"re\":[");
        for (size_t i = 0; i < s->len; i++) { if (i) signet__puts(&b, ","); signet__jnum(&b, s->v[i].w); }
        signet__puts(&b, "],\"im\":[");
        for (size_t i = 0; i < s->len; i++) { if (i) signet__puts(&b, ","); signet__jnum(&b, s->v[i].x); }
        signet__puts(&b, "]}");
    } else {
        signet__puts(&b, "[");
        for (size_t i = 0; i < s->len; i++) { if (i) signet__puts(&b, ","); signet__jnum(&b, s->v[i].w); }
        signet__puts(&b, "]");
    }
    char t2[96];
    snprintf(t2, sizeof t2, ",\"window\":%zu,\"count\":%zu,\"ended\":false}", s->window, s->count);
    signet__puts(&b, t2);
    char type[160];
    snprintf(type, sizeof type, "stream::%s::%s", s->domain, s->kind == 2 ? "quaternion" : s->kind == 1 ? "complex" : "float");
    signet__emit(s->name, &b, type);
}

SIGNET_API void signet_stream_write(signet_stream *s, double t, double v) {
    signet_quaternion q = {v, 0.0, 0.0, 0.0};
    signet__stream_write(s, t, q);
}
SIGNET_API void signet_cstream_write(signet_stream *s, double t, signet_complex v) {
    signet_quaternion q = {v.re, v.im, 0.0, 0.0};
    signet__stream_write(s, t, q);
}
SIGNET_API void signet_qstream_write(signet_stream *s, double t, signet_quaternion v) { signet__stream_write(s, t, v); }

// A stream's .sig, read without a JSON library: the window's x and values, count and ended
typedef struct { size_t n; double *x; signet_quaternion *v; long long count; bool ended; } signet__sread;

static inline const char *signet__key(const char *s, const char *k) {
    char q[32];
    snprintf(q, sizeof q, "\"%s\"", k);
    for (const char *p = strstr(s, q); p; p = strstr(p + 1, q)) {
        const char *i = p + strlen(q);
        while (*i == ' ') i++;
        if (*i == ':') {
            i++;
            while (*i == ' ') i++;
            return i;
        }
    }
    return NULL;
}

static inline size_t signet__numbers(const char *i, double **out) {
    size_t n = 0, cap = 0;
    *out = NULL;
    if (!i || *i != '[') return 0;
    for (i++; *i && *i != ']';) {
        while (*i == ' ' || *i == ',') i++;
        if (*i == ']' || !*i) break;
        if (n == cap) {
            cap = cap ? 2 * cap : 64;
            *out = (double *)realloc(*out, cap * sizeof(double));
            if (!*out) signet_fail("out of memory");
        }
        char *end;
        if (strncmp(i, "null", 4) == 0) { (*out)[n++] = NAN; end = (char *)i + 4; }
        else (*out)[n++] = strtod(i, &end);
        if (end == i) break;
        i = end;
    }
    return n;
}

// kind: 0 real, 1 complex, 2 quaternion; a sample is kept as a quaternion (a complex one as w + xi)
static inline signet__sread signet__read_stream(const char *path, int kind) {
    signet__sread r = {0};
    FILE *f = fopen(path, "rb");
    if (!f) return r;
    signet__buf b = {0};
    char chunk[4096];
    for (size_t k; (k = fread(chunk, 1, sizeof chunk, f)) > 0;) signet__add(&b, chunk, k);
    fclose(f);
    if (!b.s) return r;
    const char *vi = signet__key(b.s, "values");
    if (vi && (!strncmp(vi, "[[", 2) || !strncmp(vi, "[{", 2)))
        signet_fail("%s holds vector or array samples: read it in C++, Python or Julia", path);
    int has = vi && *vi == '{' ? (signet__key(vi, "w") ? 2 : 1) : 0;
    if (has > kind)
        signet_fail("%s is a %s stream: read it with signet_%sstream_next", path, has == 2 ? "quaternion" : "complex", has == 2 ? "q" : "c");
    static const char *parts[2][4] = {{"re", "im", NULL, NULL}, {"w", "x", "y", "z"}};
    double *x, *v[4] = {NULL, NULL, NULL, NULL};
    size_t nx = signet__numbers(signet__key(b.s, "x"), &x), ok = 1;
    for (int k = 0; k < (has ? (has == 2 ? 4 : 2) : 1); k++)
        ok = ok && (has ? signet__numbers(signet__key(vi, parts[has - 1][k]), &v[k]) : signet__numbers(vi, &v[k])) == nx;
    if (!ok) {                                                  // caught between writes: try again
        free(x);
        for (int k = 0; k < 4; k++) free(v[k]);
        free(b.s);
        return r;
    }
    r.n = nx;
    r.x = x;
    r.v = (signet_quaternion *)signet__alloc((nx ? nx : 1) * sizeof(signet_quaternion));
    for (size_t i = 0; i < nx; i++) {
        double q[4] = {0, 0, 0, 0};
        for (int k = 0; k < 4; k++) q[k] = v[k] ? v[k][i] : 0.0;
        if (isnan(q[0]) && has < 2) q[1] = NAN;
        r.v[i] = (signet_quaternion){q[0], q[1], q[2], q[3]};
    }
    for (int k = 0; k < 4; k++) free(v[k]);
    const char *c = signet__key(b.s, "count");
    r.count = c ? strtoll(c, NULL, 10) : (long long)nx;
    const char *e = signet__key(b.s, "ended");
    r.ended = e && *e == 't';
    free(b.s);
    return r;
}

// A stream input: signet_stream_in *s = signet_get_stream("volts").
// while (signet_stream_next(s, &t, &v)) follows it sample by sample until its module ends;
// signet_stream_latest(s, &t, &v) is the newest sample (false before the first);
// signet_stream_ended(s) whether its module has ended. signet_cstream_next and signet_cstream_latest read a
// complex stream (or a real one), signet_qstream_next and signet_qstream_latest a quaternion stream (or a real or
// complex one).
typedef struct {
    size_t npaths;
    char **paths;
    long long *seen;
    size_t qn, qhead;
    double *qt;
    signet_quaternion *qv;
} signet_stream_in;

SIGNET_API signet_stream_in *signet_get_stream(const char *name) {
    const signet__rec *r = signet__get(name);
    signet__need(name, r, "st", "a stream");
    signet_stream_in *s = (signet_stream_in *)signet__alloc(sizeof *s);
    s->npaths = r->n;
    s->paths = (char **)signet__alloc(r->n * sizeof(char *));
    s->seen = (long long *)signet__alloc(r->n * sizeof(long long));
    for (size_t i = 0; i < r->n; i++) s->paths[i] = signet__unescape(r->tok[i]);
    return s;
}

typedef struct { double t; signet_quaternion v; } signet__row;

static inline int signet__by_t(const void *a, const void *b) {
    double x = ((const signet__row *)a)->t, y = ((const signet__row *)b)->t;
    return (x > y) - (x < y);
}

static inline bool signet__stream_latest(const signet_stream_in *s, double *t, signet_quaternion *v, int kind) {
    bool any = false;
    for (size_t k = 0; k < s->npaths; k++) {
        signet__sread r = signet__read_stream(s->paths[k], kind);
        for (size_t i = 0; i < r.n; i++)
            if (!any || r.x[i] >= *t) { *t = r.x[i]; *v = r.v[i]; any = true; }
        free(r.x);
        free(r.v);
    }
    return any;
}

SIGNET_API bool signet_stream_ended(const signet_stream_in *s) {
    for (size_t k = 0; k < s->npaths; k++) {
        signet__sread r = signet__read_stream(s->paths[k], 2);
        free(r.x);
        free(r.v);
        if (!r.ended) return false;
    }
    return true;
}

static inline bool signet__stream_next(signet_stream_in *s, double *t, signet_quaternion *v, int kind) {
    while (s->qhead == s->qn) {
        bool done = true;
        size_t n = 0;
        signet__row *rows = NULL;
        for (size_t k = 0; k < s->npaths; k++) {
            signet__sread r = signet__read_stream(s->paths[k], kind);
            long long fresh = r.count - s->seen[k];
            if (fresh > (long long)r.n) fresh = (long long)r.n;
            if (fresh > 0) {
                rows = (signet__row *)realloc(rows, (n + (size_t)fresh) * sizeof(signet__row));
                if (!rows) signet_fail("out of memory");
                for (size_t i = r.n - (size_t)fresh; i < r.n; i++) rows[n++] = (signet__row){r.x[i], r.v[i]};
            }
            if (r.count > s->seen[k]) s->seen[k] = r.count;
            done = done && r.ended;
            free(r.x);
            free(r.v);
        }
        if (n) {
            qsort(rows, n, sizeof(signet__row), signet__by_t);
            free(s->qt);
            free(s->qv);
            s->qt = (double *)signet__alloc(n * sizeof(double));
            s->qv = (signet_quaternion *)signet__alloc(n * sizeof(signet_quaternion));
            for (size_t i = 0; i < n; i++) { s->qt[i] = rows[i].t; s->qv[i] = rows[i].v; }
            s->qn = n;
            s->qhead = 0;
        }
        free(rows);
        if (!n) {
            if (done) return false;
            struct timespec ts = {0, 20000000};
            nanosleep(&ts, NULL);
        }
    }
    *t = s->qt[s->qhead];
    *v = s->qv[s->qhead++];
    return true;
}

SIGNET_API bool signet_stream_latest(const signet_stream_in *s, double *t, double *v) {
    signet_quaternion q;
    bool got = signet__stream_latest(s, t, &q, 0);
    if (got) *v = q.w;
    return got;
}
SIGNET_API bool signet_cstream_latest(const signet_stream_in *s, double *t, signet_complex *v) {
    signet_quaternion q;
    bool got = signet__stream_latest(s, t, &q, 1);
    if (got) *v = (signet_complex){q.w, q.x};
    return got;
}
SIGNET_API bool signet_qstream_latest(const signet_stream_in *s, double *t, signet_quaternion *v) { return signet__stream_latest(s, t, v, 2); }
SIGNET_API bool signet_stream_next(signet_stream_in *s, double *t, double *v) {
    signet_quaternion q;
    bool got = signet__stream_next(s, t, &q, 0);
    if (got) *v = q.w;
    return got;
}
SIGNET_API bool signet_cstream_next(signet_stream_in *s, double *t, signet_complex *v) {
    signet_quaternion q;
    bool got = signet__stream_next(s, t, &q, 1);
    if (got) *v = (signet_complex){q.w, q.x};
    return got;
}
SIGNET_API bool signet_qstream_next(signet_stream_in *s, double *t, signet_quaternion *v) { return signet__stream_next(s, t, v, 2); }

#endif
'''

# Assembly modules: GNU as syntax, run through the C preprocessor by the C compiler, linked with the C helper built
# once as an object (signet_asm.c), so assembly calls signet_get_double, signet_put_double, ... by their C names.
_ASM_HELPER = r'''// signet_asm.h:  SIGNALS FOR ASSEMBLY MODULES (GNU as, through the C preprocessor)
// AUTHOR:         DANIEL DESAI
// UPDATED:        2026-12-05
// VERSION:        0.7.0
//
// A module ends in .s and says #include "signet_asm.h"; its port line starts with //. It calls the C helper's
// functions (signet.h) by name: signet_get_double, signet_put_double, ... A vector comes back through a pointer:
// signet_get_doubles_ptr(name, &n). #if defined(__x86_64__) / __aarch64__ keeps code for more than one processor.

#ifndef SIGNET_ASM_H
#define SIGNET_ASM_H
#if defined(__APPLE__)
#define SIGNET_SYM(name) _##name        // Mach-O names start with _
#else
#define SIGNET_SYM(name) name
#endif
#endif
'''

_ASM_SHIM = r'''// signet_asm.c:  THE C HELPER AS AN OBJECT, FOR ASSEMBLY MODULES
// AUTHOR:         DANIEL DESAI
// UPDATED:        2026-12-05
// VERSION:        0.7.0
//
// signet.h with every signet_ function defined once, plus vectors through pointers (a struct coming back is
// returned differently on each processor).

#define SIGNET_API
#include "signet.h"

const double *signet_get_doubles_ptr(const char *name, size_t *n) { signet_doubles d = signet_get_doubles(name); *n = d.n; return d.v; }
const long long *signet_get_ints_ptr(const char *name, size_t *n) { signet_ints d = signet_get_ints(name); *n = d.n; return d.v; }
const signet_complex *signet_get_complexes_ptr(const char *name, size_t *n) {
    signet_complexes d = signet_get_complexes(name);
    *n = d.n;
    return d.v;
}
const double *signet_get_series_ptr(const char *name, size_t *n, const double **x) {      // the values; x gets the axis
    signet_series s = signet_get_series(name);
    *n = s.n;
    *x = s.x;
    return s.values;
}
'''

_A68_HELPER = r'''# signet.a68:  SIGNALS FOR ALGOL 68 MODULES (Algol 68 Genie, a68g 3) #
# AUTHOR:      DANIEL DESAI #
# UPDATED:     2026-11-17 #
# VERSION:     0.7.0 #
#
  Built into signet.py: Signet runs a .a68 module with this placed before it, so a module
  calls the procedures directly. Inputs: signet get real ("voltage").
  Outputs: signet put real ("power", p, "float"). The type is optional (pass "").
  Anything wrong stops the module with "signet: message" and exit code 2. Numbers are read
  and written exactly, through LONG LONG INT, so a value survives the trip unchanged.
#

PR precision=800 PR

MODE SIGNETREC = STRUCT (STRING name, type, shape, FLEX [1:0] STRING tok);
MODE SIGNETSERIES = STRUCT (STRING domain, FLEX [1:0] REAL x, values);
MODE SIGNETCSERIES = STRUCT (STRING domain, FLEX [1:0] REAL x, FLEX [1:0] COMPL values);
MODE SIGNETQUAT = STRUCT (REAL w, x, y, z);    # w + xi + yj + zk #
MODE SIGNETQSERIES = STRUCT (STRING domain, FLEX [1:0] REAL x, FLEX [1:0] SIGNETQUAT values);

FLEX [1:0] SIGNETREC signet recs;
BOOL signet loaded := FALSE;

PROC signet fail = (STRING msg) VOID:
   BEGIN
      put (stand error, ("signet: ", msg, newline));
      VOID (system ("kill -TERM $PPID"))         # Signet reads this as exit code 2 #
   END;

PROC signet env = (STRING key) STRING:
   (STRING v = getenv ("SIGNET_" + key); v /= "" | v | getenv ("STARFIRE_" + key));

# Text: split on one character #
PROC signet split = (STRING s, CHAR sep) FLEX [] STRING:
   BEGIN
      FLEX [1:0] STRING out;
      INT start := LWB s;
      PROC add = (STRING w) VOID:
         BEGIN
            [UPB out + 1] STRING more;
            more[: UPB out] := out;
            more[UPB more] := w;
            out := more
         END;
      FOR i FROM LWB s TO UPB s DO
         IF s[i] = sep THEN add (s[start : i - 1]); start := i + 1 FI
      OD;
      add (s[start : UPB s]);
      out
   END;

PROC signet unescape = (STRING t) STRING:
   IF t = "\e" THEN ""
   ELSE
      STRING s := "";
      INT i := LWB t;
      WHILE i <= UPB t DO
         IF t[i] = "\" AND i < UPB t THEN
            CHAR c = t[i + 1];
            s +:= (c = "s" | " " |: c = "t" | REPR 9 |: c = "n" | REPR 10 |: c = "r" | REPR 13 | c);
            i +:= 2
         ELSE
            s +:= t[i];
            i +:= 1
         FI
      OD;
      s
   FI;

# Inputs: one line each, name TAB type TAB shape TAB space-separated words #
PROC signet load = VOID:
   IF NOT signet loaded THEN
      signet loaded := TRUE;
      STRING path = signet env ("SIGNALS_TXT");
      IF path /= "" THEN
         FILE f;
         IF open (f, path, stand in channel) /= 0 THEN signet fail ("can't read " + path) FI;
         on logical file end (f, (REF FILE g) BOOL: GOTO end of signals);
         DO
            STRING line;
            get (f, (line, newline));
            [] STRING field = signet split (line, REPR 9);
            IF UPB field >= 4 THEN
               STRING rest := field[4];
               FOR k FROM 5 TO UPB field DO rest +:= REPR 9 + field[k] OD;
               FLEX [1:0] STRING words;
               IF rest /= "" THEN
                  FOR k FROM 1 TO UPB signet split (rest, " ") DO
                     STRING w = signet split (rest, " ")[k];
                     IF w /= "" THEN
                        [UPB words + 1] STRING m;
                        m[: UPB words] := words;
                        m[UPB m] := w;
                        words := m
                     FI
                  OD
               FI;
               [UPB signet recs + 1] SIGNETREC m;
               m[: UPB signet recs] := signet recs;
               m[UPB m] := (field[1], field[2], field[3], words);
               signet recs := m
            FI
         OD;
      end of signals:
         close (f)
      FI
   FI;

PROC signet find = (STRING name) INT:
   BEGIN
      signet load;
      INT at := 0;
      FOR i TO UPB signet recs WHILE at = 0 DO
         IF name OF signet recs[i] = name THEN at := i FI
      OD;
      at
   END;

PROC signet has = (STRING name) BOOL: signet find (name) /= 0;

PROC signet get = (STRING name, shape, want) SIGNETREC:
   BEGIN
      INT i = signet find (name);
      IF i = 0 THEN signet fail ("no input " + name + " (see the point's Signet code)") FI;
      SIGNETREC r = signet recs[i];
      IF shape OF r /= shape THEN signet fail ("input " + name + " is " + type OF r + ", not " + want) FI;
      r
   END;

PROC signet tok = (SIGNETREC r, INT i) STRING:
   (i > UPB tok OF r | signet fail ("input " + name OF r + " is cut short"); "0" | (tok OF r)[i]);

# Exact numbers: a REAL is m * 2^e, held as LONG LONG INT for decimal work #
PROC signet bits = (LONG LONG INT n) INT:
   BEGIN
      INT b := 0;
      LONG LONG INT p := LENG LENG 1;
      WHILE p <= n DO p *:= LENG LENG 2; b +:= 1 OD;
      b
   END;

PROC signet pow = (INT base, k) LONG LONG INT:
   BEGIN
      LONG LONG INT p := LENG LENG 1;
      TO k DO p *:= LENG LENG base OD;
      p
   END;

PROC signet scale = (REAL x, INT e) REAL:         # x * 2^e, exact while normal #
   BEGIN
      REAL y := x;
      IF e > 0 THEN TO e DO y *:= 2.0 OD ELSE TO -e DO y /:= 2.0 OD FI;
      y
   END;

PROC signet short = (LONG LONG INT n) INT: SHORTEN SHORTEN n;

PROC signet read real = (STRING t0, STRING name) REAL:
   BEGIN
      STRING t := t0;
      IF t = "nan" OR t = "inf" OR t = "-inf" THEN
         signet fail ("input " + name + " is " + t + ", which ALGOL 68 can't hold")
      FI;
      BOOL neg := FALSE;
      INT i := LWB t, k := 0;
      IF t[i] = "-" THEN neg := TRUE; i +:= 1 ELIF t[i] = "+" THEN i +:= 1 FI;
      LONG LONG INT d := LENG LENG 0;
      BOOL frac := FALSE;
      WHILE (i <= UPB t | t[i] /= "e" AND t[i] /= "E" | FALSE) DO
         IF t[i] = "." THEN frac := TRUE
         ELSE
            d := d * LENG LENG 10 + LENG LENG (ABS t[i] - ABS "0");
            IF frac THEN k -:= 1 FI
         FI;
         i +:= 1
      OD;
      IF i <= UPB t THEN
         INT ex := 0;
         BOOL eneg := FALSE;
         i +:= 1;
         IF t[i] = "-" THEN eneg := TRUE; i +:= 1 ELIF t[i] = "+" THEN i +:= 1 FI;
         WHILE i <= UPB t DO ex := ex * 10 + (ABS t[i] - ABS "0"); i +:= 1 OD;
         k +:= (eneg | -ex | ex)
      FI;
      IF d = LENG LENG 0 THEN 0.0
      ELSE
         LONG LONG INT q;
         INT sh := 0;
         BOOL sticky := FALSE;
         IF k >= 0 THEN q := d * signet pow (10, k)
         ELSE
            LONG LONG INT p = signet pow (10, -k);
            sh := 55 + signet bits (p) - signet bits (d);
            IF sh < 0 THEN sh := 0 FI;
            LONG LONG INT n = d * signet pow (2, sh);
            q := n OVER p;
            sticky := n MOD p /= LENG LENG 0
         FI;
         INT b = signet bits (q);
         INT drop := 0;
         IF b > 53 THEN
            drop := b - 53;
            LONG LONG INT unit = signet pow (2, drop);
            LONG LONG INT r = q MOD unit, half = unit OVER LENG LENG 2;
            q := q OVER unit;
            IF r > half OR (r = half AND (sticky OR q MOD LENG LENG 2 = LENG LENG 1)) THEN q +:= LENG LENG 1 FI
         FI;
         REAL x = signet scale (signet short (q), drop - sh);
         (neg | -x | x)
      FI
   END;

PROC signet read int = (STRING t) INT:
   BEGIN
      INT v := 0, i := LWB t;
      BOOL neg = t[i] = "-";
      IF neg OR t[i] = "+" THEN i +:= 1 FI;
      WHILE i <= UPB t DO v := v * 10 + (ABS t[i] - ABS "0"); i +:= 1 OD;
      (neg | -v | v)
   END;

# A REAL as JSON: the fewest digits that read back as the same REAL #
PROC signet json real = (REAL x0) STRING:
   IF x0 = 0.0 THEN "0.0"
   ELSE
      BOOL neg = x0 < 0.0;
      REAL m := ABS x0;
      INT e := 0;
      WHILE m >= 2.0 DO m /:= 2.0; e +:= 1 OD;
      WHILE m < 1.0 DO m *:= 2.0; e -:= 1 OD;
      INT mi = ENTIER (m * 4503599627370496.0), ee = e - 52;
      LONG LONG INT n = (ee >= 0 | LENG LENG mi * signet pow (2, ee) | LENG LENG mi * signet pow (5, -ee));
      LONG LONG INT bound = (ee >= 0 | signet pow (2, ee) | signet pow (5, -ee));
      BOOL edge = mi = 4503599627370496;          # a power of 2: the gap below is half the gap above #
      STRING ds = whole (n, 0);
      INT nd = UPB ds, s = (ee >= 0 | 0 | -ee);
      STRING rs := ds;
      INT dexp := nd - 1 - s;
      BOOL done := FALSE;
      FOR p FROM 15 TO 17 WHILE NOT done DO      # fewer digits show as trailing zeros at 15 #
         IF p >= nd THEN rs := ds; done := TRUE
         ELSE
            LONG LONG INT unit = signet pow (10, nd - p);
            LONG LONG INT r := (n + unit OVER LENG LENG 2) OVER unit;
            LONG LONG INT c = r * unit, diff = ABS (c - n);
            IF (c < n AND edge | LENG LENG 4 | LENG LENG 2) * diff < bound OR p = 17 THEN
               rs := whole (r, 0);
               IF UPB rs > p THEN rs := rs[: p]; dexp +:= 1 FI;
               done := TRUE
            FI
         FI
      OD;
      WHILE UPB rs > 1 AND rs[UPB rs] = "0" DO rs := rs[: UPB rs - 1] OD;
      STRING out;
      IF dexp >= 16 OR dexp < -4 THEN
         out := rs[1] + "." + (UPB rs > 1 | rs[2:] | "0") + "e" + whole (dexp, 0)
      ELIF dexp >= 0 THEN
         STRING whole part := rs[: (UPB rs < dexp + 1 | UPB rs | dexp + 1)];
         TO dexp + 1 - UPB whole part DO whole part +:= "0" OD;
         out := whole part + "." + (UPB rs > dexp + 1 | rs[dexp + 2:] | "0")
      ELSE
         out := "0.";
         TO -dexp - 1 DO out +:= "0" OD;
         out +:= rs
      FI;
      (neg | "-" + out | out)
   FI;

PROC signet json int = (INT v, STRING type) STRING:
   BEGIN
      STRING w = whole (v, 0);
      INT n = UPB type;
      (n >= 5 ANDTH type[n - 4:] = "float" | w + ".0" | w)
   END;

PROC signet json text = (STRING t) STRING:
   BEGIN
      STRING s := """";
      STRING hex = "0123456789abcdef";
      FOR i FROM LWB t TO UPB t DO
         CHAR c = t[i];
         INT a = ABS c;
         s +:= (c = """" | "\""" |: c = "\" | "\\" |: a = 10 | "\n" |: a = 13 | "\r" |: a = 9 | "\t"
               |: a < 32 | "\u00" + hex[a OVER 16 + 1] + hex[a MOD 16 + 1] | c)
      OD;
      s + """"
   END;

PROC signet json reals = ([] REAL v) STRING:
   BEGIN
      STRING s := "[";
      FOR i FROM LWB v TO UPB v DO s +:= (i > LWB v | "," | "") + signet json real (v[i]) OD;
      s + "]"
   END;

PROC signet json compls = ([] COMPL v) STRING:
   BEGIN
      [LWB v : UPB v] REAL re, im;
      FOR i FROM LWB v TO UPB v DO re[i] := RE v[i]; im[i] := IM v[i] OD;
      "{""re"":" + signet json reals (re) + ",""im"":" + signet json reals (im) + "}"
   END;

PROC signet json quat = (SIGNETQUAT q) STRING:
   "{""w"":" + signet json real (w OF q) + ",""x"":" + signet json real (x OF q) + ",""y"":" + signet json real (y OF q)
   + ",""z"":" + signet json real (z OF q) + "}";

PROC signet json quats = ([] SIGNETQUAT v) STRING:
   BEGIN
      [LWB v : UPB v] REAL qw, qx, qy, qz;
      FOR i FROM LWB v TO UPB v DO qw[i] := w OF v[i]; qx[i] := x OF v[i]; qy[i] := y OF v[i]; qz[i] := z OF v[i] OD;
      "{""w"":" + signet json reals (qw) + ",""x"":" + signet json reals (qx) + ",""y"":" + signet json reals (qy)
      + ",""z"":" + signet json reals (qz) + "}"
   END;

# A word for the shell: in single quotes, each ' written as '\'' #
PROC signet shell quote = (STRING s) STRING:
   BEGIN
      STRING r := "'";
      FOR i TO UPB s DO IF s[i] = "'" THEN r +:= "'\''" ELSE r +:= s[i] FI OD;
      r + "'"
   END;

# <prefix>-<module>.<name>.sig, written whole and then renamed: a reader never sees half a file #
PROC signet emit = (STRING name, value, type) VOID:
   BEGIN
      STRING prefix = signet env ("PREFIX"), module = signet env ("MODULE");
      IF module = "" THEN signet fail ("SIGNET_MODULE is not set (run from Signet or Starfire)") FI;
      STRING path = (prefix = "" | "" | prefix + "-") + module + "." + name + ".sig", tmp = path + ".tmp";
      VOID (system ("rm -f " + signet shell quote (tmp)));
      FILE f;
      IF establish (f, tmp, stand out channel) /= 0 THEN signet fail ("can't write " + tmp) FI;
      put (f, ("{""value"":" + value + ",""type"":" + signet json text (type) + "}", newline));
      close (f);
      IF system ("mv -f " + signet shell quote (tmp) + " " + signet shell quote (path)) /= 0 THEN signet fail ("can't rename " + tmp) FI
   END;

PROC signet type = (STRING type, dflt) STRING: (type = "" | dflt | type);

# Inputs by type #
PROC signet get real = (STRING name) REAL:
   BEGIN
      SIGNETREC r = signet get (name, "s", "a number");
      IF type OF r = "bool" OR type OF r = "text" THEN signet fail ("input " + name + " is " + type OF r + ", not a number") FI;
      signet read real (signet tok (r, 1), name)
   END;

PROC signet get int = (STRING name) INT:
   BEGIN
      SIGNETREC r = signet get (name, "s", "an integer");
      IF type OF r /= "int" AND type OF r /= "hex" THEN signet fail ("input " + name + " is " + type OF r + ", not an integer") FI;
      signet read int (signet tok (r, 1))
   END;

PROC signet get bool = (STRING name) BOOL:
   BEGIN
      SIGNETREC r = signet get (name, "s", "a bool");
      IF type OF r /= "bool" THEN signet fail ("input " + name + " is " + type OF r + ", not a bool") FI;
      signet tok (r, 1) = "true"
   END;

PROC signet get text = (STRING name) STRING:
   BEGIN
      SIGNETREC r = signet get (name, "s", "text");
      IF type OF r /= "text" THEN signet fail ("input " + name + " is " + type OF r + ", not text") FI;
      (UPB tok OF r = 0 | "" | signet unescape ((tok OF r)[1]))
   END;

PROC signet get compl = (STRING name) COMPL:
   BEGIN
      SIGNETREC r = signet get (name, "c", "a complex number");
      signet read real (signet tok (r, 1), name) I signet read real (signet tok (r, 2), name)
   END;

PROC signet get reals = (STRING name) [] REAL:
   BEGIN
      SIGNETREC r = signet get (name, "v", "a vector of numbers");
      IF type OF r = "vector::text" OR type OF r = "vector::bool" THEN
         signet fail ("input " + name + " is " + type OF r + ", not a vector of numbers")
      FI;
      [UPB tok OF r] REAL v;
      FOR i TO UPB v DO v[i] := signet read real ((tok OF r)[i], name) OD;
      v
   END;

PROC signet get ints = (STRING name) [] INT:
   BEGIN
      SIGNETREC r = signet get (name, "v", "a vector of numbers");
      IF type OF r = "vector::text" OR type OF r = "vector::bool" THEN
         signet fail ("input " + name + " is " + type OF r + ", not a vector of numbers")
      FI;
      [UPB tok OF r] INT v;
      FOR i TO UPB v DO v[i] := signet read int ((tok OF r)[i]) OD;
      v
   END;

PROC signet get texts = (STRING name) [] STRING:
   BEGIN
      SIGNETREC r = signet get (name, "v", "a vector of text");
      IF type OF r /= "vector::text" THEN signet fail ("input " + name + " is " + type OF r + ", not a vector of text") FI;
      [UPB tok OF r] STRING v;
      FOR i TO UPB v DO v[i] := signet unescape ((tok OF r)[i]) OD;
      v
   END;

PROC signet get compls = (STRING name) [] COMPL:
   BEGIN
      SIGNETREC r = signet get (name, "vc", "a vector of complex numbers");
      [UPB tok OF r OVER 2] COMPL v;
      FOR i TO UPB v DO
         v[i] := signet read real ((tok OF r)[2 * i - 1], name) I signet read real ((tok OF r)[2 * i], name)
      OD;
      v
   END;

PROC signet get series = (STRING name) SIGNETSERIES:
   BEGIN
      SIGNETREC r = signet get (name, "xs", "a real series");
      INT k = signet read int (signet tok (r, 2));
      VOID (signet tok (r, 2 + 2 * k));
      [k] REAL x, v;
      FOR i TO k DO
         x[i] := signet read real ((tok OF r)[2 + i], name);
         v[i] := signet read real ((tok OF r)[2 + k + i], name)
      OD;
      (signet unescape ((tok OF r)[1]), x, v)
   END;

PROC signet get cseries = (STRING name) SIGNETCSERIES:
   BEGIN
      SIGNETREC r = signet get (name, "xc", "a complex series");
      INT k = signet read int (signet tok (r, 2));
      VOID (signet tok (r, 2 + 3 * k));
      [k] REAL x;
      [k] COMPL v;
      FOR i TO k DO
         x[i] := signet read real ((tok OF r)[2 + i], name);
         v[i] := signet read real ((tok OF r)[1 + k + 2 * i], name) I signet read real ((tok OF r)[2 + k + 2 * i], name)
      OD;
      (signet unescape ((tok OF r)[1]), x, v)
   END;

PROC signet quat = (SIGNETREC r, INT i, STRING name) SIGNETQUAT:
   (signet read real ((tok OF r)[i], name), signet read real ((tok OF r)[i + 1], name),
    signet read real ((tok OF r)[i + 2], name), signet read real ((tok OF r)[i + 3], name));

# a real or complex number promotes #
PROC signet get quaternion = (STRING name) SIGNETQUAT:
   BEGIN
      INT i = signet find (name);
      IF i = 0 THEN signet fail ("no input " + name + " (see the point's Signet code)") FI;
      IF shape OF signet recs[i] = "s" THEN
         SIGNETQUAT (signet get real (name), 0.0, 0.0, 0.0)
      ELIF shape OF signet recs[i] = "c" THEN
         COMPL z = signet get compl (name);
         SIGNETQUAT (RE z, IM z, 0.0, 0.0)
      ELSE
         SIGNETREC r = signet get (name, "q", "a quaternion");
         VOID (signet tok (r, 4));
         signet quat (r, 1, name)
      FI
   END;

PROC signet get quaternions = (STRING name) [] SIGNETQUAT:
   BEGIN
      SIGNETREC r = signet get (name, "vq", "a vector of quaternions");
      [UPB tok OF r OVER 4] SIGNETQUAT v;
      FOR i TO UPB v DO v[i] := signet quat (r, 4 * i - 3, name) OD;
      v
   END;

PROC signet get qseries = (STRING name) SIGNETQSERIES:
   BEGIN
      SIGNETREC r = signet get (name, "xq", "a quaternion series");
      INT k = signet read int (signet tok (r, 2));
      VOID (signet tok (r, 2 + 5 * k));
      [k] REAL x;
      [k] SIGNETQUAT v;
      FOR i TO k DO
         x[i] := signet read real ((tok OF r)[2 + i], name);
         v[i] := signet quat (r, 3 + k + 4 * (i - 1), name)
      OD;
      (signet unescape ((tok OF r)[1]), x, v)
   END;

# Outputs. The type is optional ("" for the default); a float type turns whole numbers into floats. #
PROC signet put real = (STRING name, REAL v, STRING type) VOID:
   signet emit (name, signet json real (v), signet type (type, "float"));

PROC signet put int = (STRING name, INT v, STRING type) VOID:
   signet emit (name, signet json int (v, type), signet type (type, "int"));

PROC signet put bool = (STRING name, BOOL v, STRING type) VOID:
   signet emit (name, (v | "true" | "false"), signet type (type, "bool"));

PROC signet put text = (STRING name, STRING v, STRING type) VOID:
   signet emit (name, signet json text (v), signet type (type, "text"));

PROC signet put compl = (STRING name, COMPL v, STRING type) VOID:
   signet emit (name, "{""re"":" + signet json real (RE v) + ",""im"":" + signet json real (IM v) + "}",
                signet type (type, "complex"));

PROC signet put reals = (STRING name, [] REAL v, STRING type) VOID:
   signet emit (name, signet json reals (v), signet type (type, "vector::float"));

PROC signet put ints = (STRING name, [] INT v, STRING type) VOID:
   BEGIN
      STRING s := "[";
      FOR i FROM LWB v TO UPB v DO s +:= (i > LWB v | "," | "") + signet json int (v[i], type) OD;
      signet emit (name, s + "]", signet type (type, "vector::int"))
   END;

PROC signet put texts = (STRING name, [] STRING v, STRING type) VOID:
   BEGIN
      STRING s := "[";
      FOR i FROM LWB v TO UPB v DO s +:= (i > LWB v | "," | "") + signet json text (v[i]) OD;
      signet emit (name, s + "]", signet type (type, "vector::text"))
   END;

PROC signet put compls = (STRING name, [] COMPL v, STRING type) VOID:
   signet emit (name, signet json compls (v), signet type (type, "vector::complex"));

PROC signet put series = (STRING name, SIGNETSERIES s, STRING type) VOID:
   signet emit (name, "{""domain"":" + signet json text (domain OF s) + ",""x"":" + signet json reals (x OF s)
                + ",""values"":" + signet json reals (values OF s) + "}",
                signet type (type, "series::" + domain OF s + "::float"));

PROC signet put cseries = (STRING name, SIGNETCSERIES s, STRING type) VOID:
   signet emit (name, "{""domain"":" + signet json text (domain OF s) + ",""x"":" + signet json reals (x OF s)
                + ",""values"":" + signet json compls (values OF s) + "}",
                signet type (type, "series::" + domain OF s + "::complex"));

PROC signet put quaternion = (STRING name, SIGNETQUAT v, STRING type) VOID:
   signet emit (name, signet json quat (v), signet type (type, "quaternion"));

PROC signet put quaternions = (STRING name, [] SIGNETQUAT v, STRING type) VOID:
   signet emit (name, signet json quats (v), signet type (type, "vector::quaternion"));

PROC signet put qseries = (STRING name, SIGNETQSERIES s, STRING type) VOID:
   signet emit (name, "{""domain"":" + signet json text (domain OF s) + ",""x"":" + signet json reals (x OF s)
                + ",""values"":" + signet json quats (values OF s) + "}",
                signet type (type, "series::" + domain OF s + "::quaternion"));
'''

_HS_HELPER = r'''--  Signet.hs:   SIGNALS FOR HASKELL MODULES (GHC, base only)
--  AUTHOR:      DANIEL DESAI
--  UPDATED:     2026-11-17
--  VERSION:     0.7.0
--
--  Built into signet.py: Signet builds a .hs module with this on GHC's search path, so a module just says
--  "import Signet". Inputs: v <- getFloat "voltage". Outputs: put "power" p "float"; the type is optional
--  (pass ""). A whole number needs its type: put "n" (3 :: Int) "". Anything wrong stops the module with
--  "signet: message" and exit code 2.

{-# LANGUAGE FlexibleInstances #-}
module Signet
  ( Complex (..), Quaternion (..), Series (..), qconj, qnorm
  , has, getFloat, getInt, getBool, getText, getComplex, getQuaternion
  , getFloats, getInts, getTexts, getComplexes, getQuaternions
  , getSeries, getComplexSeries, getQuaternionSeries
  , Put, put
  ) where

import Control.Monad (unless)
import Data.Complex (Complex (..), imagPart, realPart)
import Data.List (intercalate, isSuffixOf)
import Foreign.C.String (CString, withCString)
import Foreign.C.Types (CInt (..))
import System.Environment (lookupEnv)
import System.Exit (ExitCode (..), exitWith)
import System.IO

-- | w + xi + yj + zk, with Hamilton's product
data Quaternion = Quaternion { qw, qx, qy, qz :: Double } deriving (Eq, Show)

instance Num Quaternion where
  Quaternion a b c d + Quaternion e f g h = Quaternion (a + e) (b + f) (c + g) (d + h)
  Quaternion a b c d * Quaternion e f g h =
    Quaternion (a * e - b * f - c * g - d * h) (a * f + b * e + c * h - d * g) (a * g - b * h + c * e + d * f) (a * h + b * g - c * f + d * e)
  negate (Quaternion a b c d) = Quaternion (-a) (-b) (-c) (-d)
  abs q = Quaternion (qnorm q) 0 0 0
  signum q@(Quaternion a b c d) = let n = qnorm q in if n == 0 then q else Quaternion (a / n) (b / n) (c / n) (d / n)
  fromInteger n = Quaternion (fromInteger n) 0 0 0

instance Fractional Quaternion where
  recip q@(Quaternion a b c d) = let n = qnorm q ^ (2 :: Int) in Quaternion (a / n) (-b / n) (-c / n) (-d / n)
  fromRational r = Quaternion (fromRational r) 0 0 0

qconj :: Quaternion -> Quaternion
qconj (Quaternion a b c d) = Quaternion a (-b) (-c) (-d)

qnorm :: Quaternion -> Double
qnorm (Quaternion a b c d) = sqrt (a * a + b * b + c * c + d * d)

-- | Values against an axis
data Series a = Series { seriesDomain :: String, seriesX :: [Double], seriesValues :: [a] } deriving (Eq, Show)

-- Inputs, read from the plain-text form Signet writes: name, type, shape, data (tab separated)
data Rec = Rec { rType, rShape :: String, rTok :: [String] }

envVar :: String -> IO (Maybe String)
envVar k = lookupEnv ("SIGNET_" ++ k) >>= maybe (lookupEnv ("STARFIRE_" ++ k)) (return . Just)

signetFail :: String -> IO a
signetFail msg = hPutStrLn stderr ("signet: " ++ msg) >> exitWith (ExitFailure 2)

inputs :: IO [(String, Rec)]
inputs = do
  p <- envVar "SIGNALS_TXT"
  case p of
    Nothing -> return []                  -- a module with no inputs
    Just path -> do
      h <- openFile path ReadMode
      hSetEncoding h utf8
      txt <- hGetContents h
      let rs = [(n, Rec t s (words d)) | (n : t : s : d : _) <- map (tabs 3) (lines txt)]
      length rs `seq` hClose h >> return rs
  where
    tabs :: Int -> String -> [String]
    tabs 0 s = [s]
    tabs k s = case break (== '\t') s of
      (a, _ : rest) -> a : tabs (k - 1) rest
      (a, []) -> [a]

has :: String -> IO Bool
has name = maybe False (const True) . lookup name <$> inputs

record :: String -> IO Rec
record name = inputs >>= maybe (signetFail ("no input " ++ name ++ " (see the point's Signet code)")) return . lookup name

shaped :: String -> String -> String -> IO Rec
shaped name shape want = do
  r <- record name
  unless (rShape r == shape) $ signetFail ("input " ++ name ++ " is " ++ rType r ++ ", not " ++ want)
  return r

tok :: String -> Rec -> Int -> IO String
tok name r i = if i < length (rTok r) then return (rTok r !! i) else signetFail ("input " ++ name ++ " is cut short")

num :: String -> Double                   -- "nan" reads as NaN
num t = case reads t of
  [(d, "")] -> d
  _ -> case t of
    "inf" -> 1 / 0
    "-inf" -> -1 / 0
    _ -> 0 / 0

unescape :: String -> String
unescape "\\e" = ""
unescape ('\\' : c : rest) = (case c of 's' -> ' '; 't' -> '\t'; 'n' -> '\n'; 'r' -> '\r'; _ -> c) : unescape rest
unescape (c : rest) = c : unescape rest
unescape [] = []

numeric :: String -> Rec -> String -> IO ()
numeric name r want = unless (rType r `notElem` ["bool", "text", "vector::bool", "vector::text"]) $
  signetFail ("input " ++ name ++ " is " ++ rType r ++ ", not " ++ want)

getFloat :: String -> IO Double
getFloat name = do
  r <- shaped name "s" "a number"
  numeric name r "a number"
  num <$> tok name r 0

getInt :: String -> IO Int
getInt name = do
  r <- shaped name "s" "an integer"
  unless (rType r `elem` ["int", "hex"]) $ signetFail ("input " ++ name ++ " is " ++ rType r ++ ", not an integer")
  read <$> tok name r 0

getBool :: String -> IO Bool
getBool name = do
  r <- shaped name "s" "a bool"
  unless (rType r == "bool") $ signetFail ("input " ++ name ++ " is " ++ rType r ++ ", not a bool")
  (== "true") <$> tok name r 0

getText :: String -> IO String
getText name = do
  r <- shaped name "s" "text"
  unless (rType r == "text") $ signetFail ("input " ++ name ++ " is " ++ rType r ++ ", not text")
  return (case rTok r of (t : _) -> unescape t; [] -> "")

getComplex :: String -> IO (Complex Double)
getComplex name = do
  r <- shaped name "c" "a complex number"
  (:+) <$> (num <$> tok name r 0) <*> (num <$> tok name r 1)

-- | A quaternion; a real or complex number is read as one too
getQuaternion :: String -> IO Quaternion
getQuaternion name = do
  r <- record name
  case rShape r of
    "s" -> numeric name r "a quaternion" >> (\w -> Quaternion w 0 0 0) . num <$> tok name r 0
    "c" -> (\w x -> Quaternion w x 0 0) <$> (num <$> tok name r 0) <*> (num <$> tok name r 1)
    _ -> shaped name "q" "a quaternion" >>= \q -> tok name q 3 >> return (head (quats (rTok q)))

quats :: [String] -> [Quaternion]
quats (a : b : c : d : rest) = Quaternion (num a) (num b) (num c) (num d) : quats rest
quats _ = []

getFloats :: String -> IO [Double]
getFloats name = do
  r <- shaped name "v" "a vector of numbers"
  numeric name r "a vector of numbers"
  return (map num (rTok r))

getInts :: String -> IO [Int]
getInts name = do
  r <- shaped name "v" "a vector of numbers"
  numeric name r "a vector of numbers"
  return (map read (rTok r))

getTexts :: String -> IO [String]
getTexts name = do
  r <- shaped name "v" "a vector of text"
  unless (rType r == "vector::text") $ signetFail ("input " ++ name ++ " is " ++ rType r ++ ", not a vector of text")
  return (map unescape (rTok r))

getComplexes :: String -> IO [Complex Double]
getComplexes name = pairs . rTok <$> shaped name "vc" "a vector of complex numbers"

pairs :: [String] -> [Complex Double]
pairs (a : b : rest) = (num a :+ num b) : pairs rest
pairs _ = []

getQuaternions :: String -> IO [Quaternion]
getQuaternions name = quats . rTok <$> shaped name "vq" "a vector of quaternions"

series :: String -> String -> String -> Int -> ([String] -> [a]) -> IO (Series a)
series name shape want per f = do
  r <- shaped name shape want
  k <- read <$> tok name r 1
  _ <- tok name r (1 + k + per * k)
  let rest = drop 2 (rTok r)
  return (Series (unescape (head (rTok r))) (map num (take k rest)) (f (take (per * k) (drop k rest))))

getSeries :: String -> IO (Series Double)
getSeries name = series name "xs" "a real series" 1 (map num)

getComplexSeries :: String -> IO (Series (Complex Double))
getComplexSeries name = series name "xc" "a complex series" 2 pairs

getQuaternionSeries :: String -> IO (Series Quaternion)
getQuaternionSeries name = series name "xq" "a quaternion series" 4 quats

-- JSON text for a .sig. NaN and infinity are null, and a float always shows a "."
jnum :: Double -> String
jnum d | isNaN d || isInfinite d = "null"
       | otherwise = show d

jstr :: String -> String
jstr t = "\"" ++ concatMap esc t ++ "\""
  where
    esc '"' = "\\\""
    esc '\\' = "\\\\"
    esc '\n' = "\\n"
    esc '\r' = "\\r"
    esc '\t' = "\\t"
    esc c | c < ' ' = "\\u" ++ replicate (4 - length (hex (fromEnum c))) '0' ++ hex (fromEnum c)
          | otherwise = [c]
    hex n = let (q, r) = n `divMod` 16 in (if q > 0 then hex q else "") ++ ["0123456789abcdef" !! r]

jlist :: [String] -> String
jlist xs = "[" ++ intercalate "," xs ++ "]"

jparts :: [(String, [String])] -> String
jparts kv = "{" ++ intercalate "," [jstr k ++ ":" ++ jlist v | (k, v) <- kv] ++ "}"

jquats :: [Quaternion] -> String
jquats qs = jparts [(k, map (jnum . f) qs) | (k, f) <- [("w", qw), ("x", qx), ("y", qy), ("z", qz)]]

jcomplexes :: [Complex Double] -> String
jcomplexes zs = jparts [("re", map (jnum . realPart) zs), ("im", map (jnum . imagPart) zs)]

jseries :: Series a -> String -> String
jseries s vals = "{\"domain\":" ++ jstr (seriesDomain s) ++ ",\"x\":" ++ jlist (map jnum (seriesX s)) ++ ",\"values\":" ++ vals ++ "}"

-- | What put can write: its JSON text and its own type, given the type asked for
class Put a where
  json :: a -> String -> (String, String)

jint :: Integral n => String -> n -> String
jint ty n = if "float" `isSuffixOf` ty then jnum (fromIntegral n) else show (toInteger n)

instance Put Double where json v _ = (jnum v, "float")
instance Put Int where json v ty = (jint ty v, "int")
instance Put Integer where json v ty = (jint ty v, "int")
instance Put Bool where json v _ = (if v then "true" else "false", "bool")
instance Put [Char] where json v _ = (jstr v, "text")
instance Put (Complex Double) where json z _ = ("{\"re\":" ++ jnum (realPart z) ++ ",\"im\":" ++ jnum (imagPart z) ++ "}", "complex")
instance Put Quaternion where
  json (Quaternion a b c d) _ = ("{\"w\":" ++ jnum a ++ ",\"x\":" ++ jnum b ++ ",\"y\":" ++ jnum c ++ ",\"z\":" ++ jnum d ++ "}", "quaternion")
instance Put [Double] where json v _ = (jlist (map jnum v), "vector::float")
instance Put [Int] where json v ty = (jlist (map (jint ty) v), "vector::int")
instance Put [[Char]] where json v _ = (jlist (map jstr v), "vector::text")
instance Put [Complex Double] where json v _ = (jcomplexes v, "vector::complex")
instance Put [Quaternion] where json v _ = (jquats v, "vector::quaternion")
instance Put (Series Double) where json s _ = (jseries s (jlist (map jnum (seriesValues s))), "series::" ++ seriesDomain s ++ "::float")
instance Put (Series (Complex Double)) where json s _ = (jseries s (jcomplexes (seriesValues s)), "series::" ++ seriesDomain s ++ "::complex")
instance Put (Series Quaternion) where json s _ = (jseries s (jquats (seriesValues s)), "series::" ++ seriesDomain s ++ "::quaternion")

foreign import ccall unsafe "stdio.h rename" c_rename :: CString -> CString -> IO CInt
foreign import ccall unsafe "stdio.h remove" c_remove :: CString -> IO CInt

-- | Writes output name as <prefix>-<module>.<name>.sig, whole and then renamed so a reader never sees half a file.
-- The type is the Signet type ("float", "vector::float", ...), or "" for the value's own.
put :: Put a => String -> a -> String -> IO ()
put name v ty = do
  let (text, own) = json v ty
  m <- envVar "MODULE" >>= maybe (signetFail "SIGNET_MODULE is not set (run from Signet or Starfire)") return
  prefix <- maybe "" id <$> envVar "PREFIX"
  let path = (if null prefix then "" else prefix ++ "-") ++ m ++ "." ++ name ++ ".sig"
      tmp = path ++ ".tmp"
  withFile tmp WriteMode $ \h -> do
    hSetEncoding h utf8
    hPutStrLn h ("{\"value\":" ++ text ++ ",\"type\":" ++ jstr (if null ty then own else ty) ++ "}")
  ok <- withCString tmp $ \a -> withCString path $ \b -> do
    r <- c_rename a b
    if r == 0 then return True else c_remove b >> (== 0) <$> c_rename a b    -- Windows won't rename over a file
  unless ok $ signetFail ("can't rename " ++ tmp)
'''

_HELPER_FILES = lambda: {os.path.join("signet", "__init__.py"): _PY_HELPER, "Signet.jl": _JL_HELPER, "signet.hpp": _CPP_HELPER,
                         "signet.rs": _RS_HELPER, "signet.ads": _ADS_HELPER, "signet.adb": _ADB_HELPER, "signet.f90": _F90_HELPER,
                         "signet.sh": _SH_HELPER, "signet.h": _C_HELPER, "signet.a68": _A68_HELPER, "Signet.hs": _HS_HELPER,
                         "signet_asm.h": _ASM_HELPER, "signet_asm.c": _ASM_SHIM,
                         os.path.join("julia", "Signet", "Project.toml"): _JL_PROJECT,
                         os.path.join("julia", "Signet", "src", "Signet.jl"): _JL_HELPER}
_HELPER_DIR = None
# Signet.jl as a package, for PackageCompiler (Skeira). Under julia/, as Signet/ would clash with signet/ where case is ignored.
_JL_PROJECT = """name = "Signet"
uuid = "26e56b8c-bbc2-4e3a-98da-d492c4b93a7d"
version = "0.1.8"

[deps]
JSON = "682c06a0-de6a-54ab-a142-c8b1cf79cde6"
"""


def _cache_base() -> str:
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "signet")


def helper_dir() -> str:
    """The folder holding the helpers for every language, unpacked once per helper version under the
    user's cache; "" if it can't be written."""
    global _HELPER_DIR
    if _HELPER_DIR is not None:
        return _HELPER_DIR
    files = _HELPER_FILES()
    tag = hashlib.sha256("".join(files.values()).encode()).hexdigest()[:12]
    d = os.path.join(_cache_base(), f"helpers-{tag}")
    try:
        if not os.path.isfile(os.path.join(d, "signet.f90")):
            os.makedirs(os.path.dirname(d), exist_ok=True)
            tmp = f"{d}.{os.getpid()}.tmp"
            for rel, text in files.items():
                os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
                with open(os.path.join(tmp, rel), "w", encoding="utf-8") as f:
                    f.write(text)
            try:
                os.rename(tmp, d)
            except OSError:
                shutil.rmtree(tmp, ignore_errors=True)   # another run unpacked it first
        _HELPER_DIR = d if os.path.isfile(os.path.join(d, "signet.f90")) else ""
    except OSError:
        _HELPER_DIR = ""
    return _HELPER_DIR


def export_helpers(dest: str) -> list:
    """Write every helper into `dest` (to read them, or to build a module without Signet); returns the paths."""
    out = []
    for rel, text in _HELPER_FILES().items():
        p = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        out.append(p)
    return out


# Modules written in compiled languages: Signet builds <module>.cpp, .rs, .adb, .f90 or .hs itself, with the
# helper above on the compiler's search path, and keeps the binary in the cache until the source changes.
SOURCE_TYPES = {".c": "c", ".cpp": "cpp", ".cc": "cpp", ".rs": "rust", ".adb": "ada",
                ".f90": "fortran", ".f95": "fortran", ".f03": "fortran", ".f08": "fortran", ".hs": "haskell", ".s": "asm", ".hl": "hliuth"}
SIGNET_TYPES = (".signet", ".sg")      # a module written in Signet
_COMPILERS = {"hliuth": ("hlc",), "c": ("gcc", "cc", "clang"), "cpp": ("g++", "c++", "clang++"), "rust": ("rustc",), "ada": ("gnatmake",), "fortran": ("gfortran",),
              "haskell": ("ghc",), "asm": ("gcc", "cc", "clang")}
_BUILD_TIMEOUT = 600          # seconds for one compile
_EXE = ".exe" if os.name == "nt" else ""
_NEIGHBOURS = (".h", ".hpp", ".hh", ".ads", ".adb", ".rs", ".inc") + tuple(SOURCE_TYPES)
_TOOL_IDS = {}


def graph(conns: list) -> str:
    """The connect()s (from connections()) as a Graphviz graph, as the book's sys2dot.py draws them."""
    def q(t):
        return str(t).replace("\\", "\\\\").replace('"', '\\"')
    out = ["digraph signet {\n  rankdir=LR; node [shape=box];"]
    for c in conns:
        dst, port = q(c["module"]), q(c["port"])
        for ref in c["refs"]:
            src, sport = (q(x) for x in ref.split(".")[:2])
            dash = ", style=dashed" if ref in c.get("stepped", ()) else ""
            out.append(f'  "{src}" -> "{dst}" [label="{sport} \u2192 {port}"{dash}];')
        for k in c["constants"]:
            node = f"{dst}.{port}={q(k)}"     # one node per use
            out += [f'  "{node}" [label="{q(k)}", shape=plaintext];', f'  "{node}" -> "{dst}" [label="{port}"];']
    return "\n".join(out + ["}"])


def _tool_id(cc: str) -> str:
    """A compiler's own version text, so a new compiler rebuilds what the old one built."""
    if cc not in _TOOL_IDS:
        try:
            p = subprocess.run([cc, "-vV" if os.path.basename(cc) == "rustc" else "--version"], capture_output=True,
                               text=True, timeout=30)
            _TOOL_IDS[cc] = cc + " " + p.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            _TOOL_IDS[cc] = cc
    return _TOOL_IDS[cc]


def _build(cmd: list, cwd: str, what: str) -> None:
    try:
        p = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace", timeout=_BUILD_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{what} timed out after {_BUILD_TIMEOUT} s")
    except OSError as e:
        raise RuntimeError(f"{what} failed: {e}")
    if p.returncode != 0:
        raise RuntimeError(f"{what} failed:\n" + "\n".join(p.stdout.strip().splitlines()[-25:]))


def _support_lib(lang: str, cc: str, helpers: str) -> str:
    """The helper compiled once for Rust (an rlib), Fortran (a module and object) or assembly (signet.h as an object);
    returns its folder."""
    tag = hashlib.sha256((os.path.basename(helpers) + _tool_id(cc)).encode()).hexdigest()[:12]
    d = os.path.join(_cache_base(), f"lib-{lang}-{tag}")
    done = os.path.join(d, "libsignet.rlib" if lang == "rust" else "signet.o")
    if os.path.isfile(done):
        return d
    os.makedirs(_cache_base(), exist_ok=True)
    tmp = tempfile.mkdtemp(dir=_cache_base(), prefix="build-")
    try:
        if lang == "rust":
            _build([cc, "--edition", "2021", "-O", "--crate-type", "rlib", "--crate-name", "signet",
                    os.path.join(helpers, "signet.rs"), "-o", os.path.join(tmp, "libsignet.rlib")], tmp, "building the Rust helper")
        elif lang == "asm":
            _build([cc, "-O2", "-std=c11", "-c", "-I", helpers, os.path.join(helpers, "signet_asm.c"), "-o", os.path.join(tmp, "signet.o")],
                   tmp, "building the C helper for assembly")
        else:
            _build([cc, "-O2", "-c", "-J", tmp, os.path.join(helpers, "signet.f90"), "-o", os.path.join(tmp, "signet.o")],
                   tmp, "building the Fortran helper")
        try:
            os.rename(tmp, d)
        except OSError:
            pass                  # another run built it first
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return d


_PORTABLE = {"c": ["-static-libgcc"], "asm": ["-static-libgcc"], "cpp": ["-static-libstdc++", "-static-libgcc"],
             "fortran": ["-static-libgfortran", "-static-libquadmath", "-static-libgcc"], "ada": ["-bargs", "-static", "-largs", "-static-libgcc"]}


def build_module(path: str, log=None, portable=False) -> list:
    """argv that runs a module given as a source file (see SOURCE_TYPES), building it first if needed.
    Raises LookupError if the compiler isn't installed and RuntimeError with the compiler's messages if the
    build fails. `log(text)` is told when a build starts. portable links the language's runtime in (for Skeira;
    not on macOS), so the program runs where that compiler isn't installed."""
    name = os.path.basename(path)
    stem, ext = os.path.splitext(name)
    lang = SOURCE_TYPES.get(ext.lower())
    if lang is None:
        raise LookupError(f"{name} is not a source file Signet builds ({', '.join(SOURCE_TYPES)})")
    cc = next((w for w in map(shutil.which, _COMPILERS[lang]) if w), None)
    if not cc:
        raise LookupError(f"{_COMPILERS[lang][0]} not found on PATH (needed to build {name})")
    helpers = helper_dir()
    if not helpers:
        raise RuntimeError(f"can't unpack the Signet helpers: {_cache_base()} is not writable")
    path = os.path.abspath(path)
    srcdir = os.path.dirname(path)
    h = hashlib.sha256()
    extra = _PORTABLE.get(lang, []) if portable and sys.platform != "darwin" else []
    for part in (lang, os.path.basename(helpers), _tool_id(cc), " ".join(extra)):
        h.update(part.encode() + b"\0")
    with open(path, "rb") as f:
        h.update(f.read())
    for n in sorted(os.listdir(srcdir)):          # files built from the same folder count too
        if n != name and n.lower().endswith(_NEIGHBOURS) and os.path.isfile(os.path.join(srcdir, n)):
            st = os.stat(os.path.join(srcdir, n))
            h.update(f"{n} {st.st_size} {st.st_mtime_ns}".encode())
    base = _cache_base()
    tag = stem + (".portable" if extra else "")       # its own name, so the two builds don't clear each other
    out = os.path.join(base, "bin", f"{tag}-{h.hexdigest()[:16]}{_EXE}")
    if os.access(out, os.X_OK):
        return [out]
    os.makedirs(os.path.join(base, "bin"), exist_ok=True)
    if log:
        log(f"building {name}")
    lib = _support_lib(lang, cc, helpers) if lang in ("rust", "fortran", "asm") else ""
    tmp = tempfile.mkdtemp(dir=base, prefix="build-")
    try:
        exe = os.path.join(tmp, "module" + _EXE)
        if lang == "c":
            cmd = [cc, "-O2", "-std=c11", "-I", helpers, "-I", srcdir, path, "-o", exe, "-lm"]
        elif lang == "cpp":
            cmd = [cc, "-O2", "-std=c++23", "-I", helpers, "-I", srcdir, path, "-o", exe]
        elif lang == "asm":                # .s through the preprocessor; -x none: the helper object is an object
            cmd = [cc, "-x", "assembler-with-cpp", "-I", helpers, "-I", srcdir, path, "-x", "none",
                   os.path.join(lib, "signet.o"), "-o", exe, "-lm"]
        elif lang == "rust":
            crate = re.sub(r"\W", "_", stem)
            cmd = [cc, "--edition", "2021", "-O", "--crate-name", crate if not crate[:1].isdigit() else "m_" + crate,
                   "--extern", "signet=" + os.path.join(lib, "libsignet.rlib"), path, "-o", exe]
        elif lang == "ada":
            cmd = [cc, "-q", "-O2", "-gnat2012", "-I" + helpers, "-I" + srcdir, path, "-o", exe]
        elif lang == "hliuth":
            cmd = [cc, "-O2", path, "-o", exe]
        elif lang == "haskell":
            cmd = [cc, "-O1", "-v0", "-i" + helpers, "-i" + srcdir, "-outputdir", tmp, path, "-o", exe]
        else:
            cmd = [cc, "-O2", "-ffree-line-length-none", "-I", lib, "-J", tmp, path, os.path.join(lib, "signet.o"), "-o", exe]
        try:
            _build(cmd + extra, tmp, f"building {name}")
        except RuntimeError as e:          # a compiler older than C++23's name for it: GCC 10, Apple clang 15
            if lang != "cpp" or "c++23" not in str(e):
                raise
            _build([c if c != "-std=c++23" else "-std=c++2b" for c in cmd] + extra, tmp, f"building {name}")
        os.replace(exe, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for n in os.listdir(os.path.dirname(out)):    # the older builds of this module
        if re.fullmatch(re.escape(tag) + r"-[0-9a-f]{16}" + re.escape(_EXE), n) and n != os.path.basename(out):
            try:
                os.remove(os.path.join(os.path.dirname(out), n))
            except OSError:
                pass
    return [out]


# The standalone runner: python3 signet.py runner.signet
_INTERPRETERS = {".py": "python3", ".sh": "bash", ".jl": "julia", ".a68": "a68g"}


def _interpreter(interp: str):
    """The interpreter's path, or None. On Windows, Python is this Python (from source) or python/py on PATH,
    not the Microsoft Store's python3 stub. A venv (pipx) or a binary looks on PATH: the venv lacks the user's packages."""
    if interp != "python3" or os.name != "nt":
        return shutil.which(interp)
    own = "__compiled__" not in globals() and sys.prefix == sys.base_prefix
    if own:
        return sys.executable
    found = next((p for p in map(shutil.which, ("python", "py", "python3")) if p and "WindowsApps" not in p), None)
    return found or (sys.executable if "__compiled__" not in globals() else None)


_LANGS = (("Python", ".py"), ("Julia", ".jl"), ("C", "c"), ("C++", "cpp"), ("Rust", "rust"), ("Ada", "ada"),
          ("Fortran", "fortran"), ("Haskell", "haskell"), ("ALGOL 68", ".a68"), ("Assembly", "asm"), ("Hliuth", "hliuth"))


def _arch() -> str:
    """This machine's processor, as an assembly module is written for it: x86-64 or aarch64."""
    m = platform.machine().lower()
    return {"amd64": "x86-64", "x86_64": "x86-64", "arm64": "aarch64"}.get(m, m)


def toolchains() -> list:
    """(language, tool path or "", version or "") for each module language Signet runs or builds."""
    out = []
    for lang, key in _LANGS:
        path = _interpreter(_INTERPRETERS[key]) if key in _INTERPRETERS else next(
            (w for w in map(shutil.which, _COMPILERS[key]) if w), None)
        ver = ""
        if path:
            try:
                p = subprocess.run([path, "--version"], capture_output=True, text=True, errors="replace",
                                   stdin=subprocess.DEVNULL, timeout=60)
                m = re.search(r"\d+(?:\.\d+)+", p.stdout + p.stderr)
                ver = m.group() if m else ""
            except (OSError, subprocess.SubprocessError):
                pass
        out.append((f"{lang} ({_arch()})" if key == "asm" else lang, path or "", ver))
    return out


def a68_source(path: str) -> str:
    """The file a68g runs for an ALGOL 68 module: the helper on one line, then the module on that same line,
    so a68g's line numbers are the module's own. Kept under the cache, one per module version."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    helper = " ".join(_A68_HELPER.split("\n"))
    tag = hashlib.sha256((helper + text).encode()).hexdigest()[:16]
    out = os.path.join(_cache_base(), "a68", f"{os.path.splitext(os.path.basename(path))[0]}-{tag}.a68")
    if not os.path.isfile(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = f"{out}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(helper + " " + text)
        os.replace(tmp, out)
    return out


# Ports: what a module declares it reads and writes, and the wiring checked against it
_PORT_LINE = re.compile(r"^[ \t]*(?:#|//|--|!)[ \t]*signet:[ \t]*(.*)$", re.M | re.I)
_PORT_BLOCK = re.compile(r"^[ \t]*comment[ \t]*$(.*?)^[ \t]*end[ \t]+comment[ \t]*$", re.M | re.S | re.I)
_PORT_BARE = re.compile(r"^[ \t]*signet:[ \t]*(.*)$", re.M | re.I)
_PORT_HLIUTH = re.compile(r"^[ \t]*>>[ \t]*signet:[ \t]*(.*?)[ \t]*(?:(?<=\s)//.*)?$", re.M)     # in> float::volts, float::watts out>
_PORT_ITEM = re.compile(r"(in|out)\s+((?:[A-Za-z0-9_]+::)*)([A-Za-z_][A-Za-z0-9_]*)(?:\s*=\s*(\S.*?))?$", re.I)


def read_ports(text: str):
    """A module's declared ports from its `signet: in float::volts, out float::watts` comment lines
    (after #, //, -- or !): {"in": {name: words}, "out": {name: words}, "default": {name: input entry}}, or None if
    it declares none. An input given a value, `in float::c = 0.0`, is optional: unconnected, it gets that value.
    `celerity 100` (Hz, or per unit of a series' domain) and `window 4096` (most samples in a vector, series or
    stream) add "celerity" and "window" keys. Raises ValueError for a bad declaration."""
    lines = _PORT_LINE.findall(text)
    lines += [re.sub(r"(^|,)(\s*)in>", r"\1\2in ", re.sub(r"([\w:]+)\s+out>", r"out \1", ln)) for ln in _PORT_HLIUTH.findall(text)]
    for block in _PORT_BLOCK.findall(text):        # in a comment block, signet: lines need no comment mark,
        decl = None                                 # and one ending in a comma goes on to the next line
        for ln in block.splitlines():
            m = _PORT_BARE.match(ln)
            if decl is not None and decl.rstrip().endswith(","):
                decl += " " + ln.strip()
            elif m:
                if decl is not None:
                    lines.append(decl)
                decl = m.group(1)
            elif decl is not None:
                lines.append(decl)
                decl = None
        if decl is not None:
            lines.append(decl)
    if not lines:
        return None
    ports = {"in": {}, "out": {}, "default": {}}
    for line in lines:
        line = re.sub(r"\s*#\s*$", "", line)       # ALGOL 68: # signet: in float::volts #
        for item in (s.strip() for s in line.split(",")):
            t = re.fullmatch(r"(celerity|window)\s+(\S+)", item, re.I)
            if t:
                key = t.group(1).lower()
                if key in ports:
                    raise ValueError(f"{key} is declared twice")
                try:
                    v = float(t.group(2)) if key == "celerity" else int(t.group(2))
                except ValueError:
                    v = 0
                if not (v > 0 and math.isfinite(v)):
                    raise ValueError(f"{key} takes {'a number' if key == 'celerity' else 'a whole number'} above 0, got {t.group(2)!r}")
                ports[key] = v
                continue
            m = _PORT_ITEM.match(item)
            if not m:
                raise ValueError(f"bad port declaration {item!r}: expected in <name> or out <name>, with an optional type")
            way, words, name = m.group(1).lower(), [w for w in m.group(2).split("::") if w], m.group(3)
            if name in ports["in"] or name in ports["out"]:
                raise ValueError(f"port {name} is declared twice")
            if name in _RESERVED_PORTS:
                raise ValueError(f"{name} can't be a port name")
            if "real" in words:
                raise ValueError(f"port {name}: real is float: write float::")
            ports[way][name] = words
            if m.group(4) is not None:
                if way == "out":
                    raise ValueError(f"output {name} can't have a default: only an input can")
                sv = _param_value(m.group(4), f"default of {name}")
                try:
                    sv = _typed(words, sv, 0) if words else sv
                except SignalError as e:
                    raise ValueError(f"default of {name}: {str(e).split(': ', 1)[-1]}")
                if words == ["float"] and type(sv.value) is int:
                    sv = _SV(float(sv.value), "float", sv.source)
                typ = "::".join(words) if words and sv.value == [] else sv.type or infer_type(sv.value)      # [] takes its port's type
                ports["default"][name] = {"value": sv.value, "type": typ, "source": sv.source}
    return ports


SYSTEM_FORMAT = "0.0.1"
SYSTEM_FILES = (".sgx", ".sfx", ".skx")     # one format, named for who wrote it: Signet, Starfire, Skeira


def _module_files(module: str, folder: str) -> list:
    """The files in folder that a module name runs, as FolderHost looks for them."""
    return [n for n in sorted(os.listdir(folder)) if n != "signet.py" and os.path.isfile(os.path.join(folder, n))
            and n in (module + e for e in (*_INTERPRETERS, *SOURCE_TYPES, *SIGNET_TYPES))]


def write_system(code: str, wiring: str = "", folder: str = ".", sources: bool = False) -> dict:
    """A System file's content, without running anything: the wiring code, each module it connects to or runs
    (its file, SHA-256 and declared ports; file null if none is here), its connect()s and its timing. Signet writes it
    as .sgx, Starfire as .sfx and Skeira as .skx; all three are this format. sources=True adds "sources",
    {module: its file's text} for each module file that is text. Raises ValueError like parse_signals."""
    prog = parse_signals(code)
    conns = connections(code, points=True)
    names = {c["module"] for c in conns if c["module"]} | \
        {nd[2] for nd in _walk(prog) if nd[0] == "run" and isinstance(nd[2], str) and not nd[2].isdigit()}
    mods, ports = {}, {}
    for m in sorted(names):
        hits = _module_files(m, folder)
        if len(hits) != 1:
            mods[m] = {"file": None}
            continue
        path = os.path.join(folder, hits[0])
        ports[m] = FolderHost._file_ports(path)
        mods[m] = {"file": hits[0], "sha256": _file_hash(path)[len("sha256:"):], "ports": _denan(ports[m])}
    out = {"format": SYSTEM_FORMAT, "writer": f"signet {VERSION}", "api": API, "ast": AST,
           "wiring": {"file": wiring, "code": code}, "modules": mods, "connections": conns,
           "timing": timing(prog, lambda m: ports.get(m))}
    if sources:
        out["sources"] = {}
        for m, e in mods.items():
            try:
                with open(os.path.join(folder, e["file"]), encoding="utf-8", newline="") as f:
                    out["sources"][m] = f.read()
            except (TypeError, OSError, UnicodeDecodeError):
                pass                       # no file here, or a binary
    return out


def read_system(path: str, folder: str = ".") -> dict:
    """A System file (.sgx, .sfx or .skx), checked: its format, and each module file in folder against the SHA-256
    it was written with. Raises ValueError saying what doesn't match."""
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(f"{path} can't be read as a System file")
    if not isinstance(obj, dict) or not isinstance(obj.get("wiring"), dict) or not isinstance(obj["wiring"].get("code"), str):
        raise ValueError(f"{path} isn't a System file: it has no wiring code")
    if obj.get("format") != SYSTEM_FORMAT:
        raise ValueError(f"{path} is System file format {obj.get('format')!r}; this Signet reads {SYSTEM_FORMAT}")
    for m, e in (obj.get("modules") or {}).items():
        f = isinstance(e, dict) and e.get("file")
        if not f:
            continue
        where = os.path.join(folder, f)
        held = (obj.get("sources") or {}).get(m)
        if not os.path.isfile(where) and isinstance(held, str) \
                and hashlib.sha256(held.encode("utf-8")).hexdigest() == e.get("sha256"):
            continue                       # its source travels in the file
        if not os.path.isfile(where):
            raise ValueError(f"{path}: module {m} needs {f}, which isn't here")
        if _file_hash(where)[len("sha256:"):] != e.get("sha256"):
            raise ValueError(f"{path}: {f} has changed since this System file was written")
    return obj


def timing(code, ports=lambda m: None) -> dict:
    """The System's celerity and each module's: {"system": hz or None, "modules": {module: hz or None},
    "warp": {module: factor}}. A module's is set by celerity(module, n) in the wiring, else its own signet: line,
    else the System's; "warp" holds each module that celerity(module, n) moves, with what its series axes are multiplied by."""
    nodes = list(_walk(parse_signals(code) if isinstance(code, str) else code))
    system, set_here, mods = None, {}, []
    for nd in nodes:
        if nd[0] == "celerity":
            if nd[2] is None:
                system = float(nd[3])
            else:
                set_here[nd[2]] = float(nd[3])
        found = [nd[4]] if nd[0] == "connect" else [it[1] for it in nd[4]] if nd[0] == "route" and nd[2] == "exit" \
            else [nd[2]] if nd[0] == "run" and isinstance(nd[2], str) and not nd[2].isdigit() else []
        mods += [m for m in found if m and m not in mods]
    out, warp = {}, {}
    for m in mods:
        own = (ports(m) or {}).get("celerity")
        base = system if own is None else float(own)
        out[m] = set_here.get(m, base)
        if m in set_here and base is not None and base != set_here[m]:
            warp[m] = base / set_here[m]
    return {"system": system, "modules": out, "warp": warp}


def celerity_warnings(code, ports=lambda m: None) -> list:
    """The warnings a run would give for series crossing celerities without sync, without running: "line N: warning: ..."
    strings. A Signal counts as a series when its source's out port or its destination's in port is declared one."""
    nodes = list(_walk(parse_signals(code) if isinstance(code, str) else code))
    system, here, decl = None, {}, {}
    for nd in nodes:
        if nd[0] == "celerity":
            if nd[2] is None:
                system = float(nd[3])
            else:
                here[nd[2]] = float(nd[3])
    def p(m):
        if m not in decl:
            try:
                decl[m] = ports(m) or {}
            except ValueError:
                decl[m] = {}
        return decl[m]
    def cel(m):
        own = p(m).get("celerity")
        return here.get(m, system if own is None else float(own))
    out, prev = [], None
    for nd in nodes:
        src, dsts = (nd[2], [(nd[4], nd[5])]) if nd[0] == "connect" else \
                    (nd[3], [(it[1], it[2]) for it in nd[4]]) if nd[0] == "route" and nd[2] == "exit" else (None, [])
        synced, prev = prev is not None and prev[0] == "sync", nd
        if synced or not src or src[0] != "ref" or not re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*\.sig", src[1]):
            continue
        mod, port = src[1].split(".")[:2]
        for dst, dport in dsts:
            if not dst:
                continue
            cs, cd = cel(mod), cel(dst)
            series = p(mod).get("out", {}).get(port, [""])[:1] == ["series"] or p(dst).get("in", {}).get(dport, [""])[:1] == ["series"]
            if cs is not None and cd is not None and cs != cd and series:
                out.append(f"line {nd[1]}: warning: {_bang(src[1])} goes from {mod} ({cs:g}) to {dst} ({cd:g}) without sync")
                break
    return out


_KIND_HINT = {"range": ": a range is written {lo, hi}", "vector": ": a vector is written [a, b, ...]"}
_FITS = {"vector": {"vector"}, "hex": {"hex"}, "int": {"int", "hex"}, "float": {"float", "real", "int", "hex"},
         "real": {"float", "real", "int", "hex"}, "num": {"float", "real", "int", "hex", "num", "complex"},
         "bool": {"bool"}, "complex": {"complex"}, "bus": {"bus"}, "stream": {"stream"}, "tuple": {"tuple"}, "series": {"series"},
         "bits": {"bits"}, "range": {"range"}, "quaternion": {"quaternion"},
         "hypercomplex": {"float", "real", "int", "hex", "num", "complex", "quaternion", "hypercomplex"}}


def _fits(src, dst) -> bool:
    """Whether a value declared as `src` can go where `dst` is declared; unknown pairs pass."""
    if not src or not dst or dst == ["text"]:
        return True
    if src[0] == dst[0] == "vector":
        return _fits(src[1:], dst[1:])
    if dst[0] in _WORD_RANK:                     # matrix, tensor, tessar: one of its kind, or a vector (its rank checked at run time)
        return src[0] in (dst[0], "vector")
    if dst[0] in _FITS and len(src) == 1 and (src[0] in _TYPE_WORDS or src[0] == "vector"):
        return src[0] in _FITS[dst[0]]
    if dst[0] in _TYPE_WORDS or src[0] in _TYPE_WORDS:
        return src[0] == dst[0] or dst[0] not in _FITS
    return src[0].lower() == dst[0].lower()          # file types


def _literal_words(e):
    if e[0] == "num":
        return ["int"] if type(e[1]) is int else ["float"]
    if e[0] == "bits":
        return ["bits", str(len(e[1]))]
    if e[0] in ("range", "torange"):
        return ["range"]
    if e[0] == "vec":
        return ["vector"]
    return {"imag": ["complex"], "quat": ["quaternion"], "str": ["text"], "bool": ["bool"]}.get(e[0])


def check_wiring(code, ports=lambda m: None, is_file=lambda t: False) -> list:
    """Direction and port errors in Signet code, as "line N: ..." strings. `ports(module)` gives None for
    no such module, else {"in": {...}, "out": {...}} or {} when the module declares nothing;
    `is_file(name)` says a name is a plain file."""
    root = parse_signals(code) if isinstance(code, str) else code
    nodes = list(_walk(root))
    targets = {}
    for nd in nodes:
        if nd[0] == "connect" and nd[4]:
            targets.setdefault((nd[4], nd[5]), nd[1])
        elif nd[0] == "route" and nd[2] == "exit":
            for _, mod, port, _ in nd[4]:
                if mod:
                    targets.setdefault((mod, port), nd[1])
    known = {m for m, _ in targets} | {nd[2] for nd in nodes if nd[0] == "run" and isinstance(nd[2], str) and not nd[2].isdigit()}
    cache, errors, here = {}, [], [0]
    for nd in nodes:
        if nd[0] == "celerity" and nd[2] is not None and nd[2] not in known:
            errors.append(f"line {nd[1]}: celerity({nd[2]}, ...): {nd[2]} isn't connected or run here")
    def decl(m):
        if m not in cache:
            try:
                cache[m] = ports(m)
            except ValueError as e:
                cache[m] = {}
                errors.append(f"line {here[0]}: {e}")
        return cache[m]
    def outs(m):
        d = decl(m) or {}
        return f" ({m} writes {', '.join(sorted(d['out']))})" if d.get("out") else ""
    def source(e, line):
        """The declared type of a source, or None; reports a source that is really an input."""
        if e[0] != "ref" or ":" in e[1]:
            return _literal_words(e)
        text = e[1]
        parts = text[:-4].split(".") if text.endswith(".sig") else text.split(".")
        if not text.endswith(".sig"):
            if len(parts) == 2 and (parts[0] in known or decl(parts[0]) is not None) and not is_file(text):
                m, p = parts
                d = decl(m) or {}
                if p in d.get("out", {}):
                    errors.append(f"line {line}: {text} isn't a Signal; write {text}! for {m}'s output")
                elif (m, p) in targets or p in d.get("in", {}):
                    errors.append(f"line {line}: {text} is an input of {m}, not a Signal: read {m}'s output as {m}.<output>!{outs(m)}")
                else:
                    errors.append(f"line {line}: {text} isn't a Signal: write {text}! for {m}'s output {p}")
            return None
        if len(parts) != 2:
            return None
        m, p = parts
        d = decl(m)
        if not d:
            return None
        if p in d["in"]:
            errors.append(f"line {line}: {m}.{p} is an input of {m}, so {text} is never written{outs(m)}")
        elif p not in d["out"]:
            errors.append(f"line {line}: {m} has no output {p}{outs(m)}")
        else:
            return d["out"][p]
        return None
    def target(words, mod, port, line, src_words):
        d = decl(mod) if mod else None
        if not d:
            return
        if port in d["out"]:
            errors.append(f"line {line}: {mod}.{port} is an output of {mod}, not an input")
        elif port not in d["in"]:
            ins = ", ".join(sorted(d["in"])) or "none"
            errors.append(f"line {line}: {mod} has no input {port} (its inputs: {ins})")
        else:
            want = d["in"][port]
            got = words or src_words
            if want and got and not _fits(got, want):
                errors.append(f"line {line}: {mod}.{port} takes {'::'.join(want)}, got {'::'.join(got)}" + _KIND_HINT.get(want[0], ""))
    def reads(e, line):
        if isinstance(e, tuple):
            if e and e[0] == "ref":
                source(e, line)
            else:
                for sub in e[1:]:
                    reads(sub, line)
        elif isinstance(e, list):
            for sub in e:
                reads(sub, line)
    for nd in nodes:
        line = here[0] = nd[1]
        if nd[0] == "connect":
            src = nd[2]
            w = source(src, line) if src[0] in ("ref", "num", "imag", "quat", "str", "bool", "range", "torange", "vec") else reads(src, line)
            target(nd[3], nd[4], nd[5], line, w)
        elif nd[0] == "route":
            w = source(nd[3], line) if nd[3][0] == "ref" else reads(nd[3], line)
            for item in nd[4]:
                if nd[2] == "exit":
                    target(item[0], item[1], item[2], line, w)
                else:
                    reads(item, line)
        elif nd[0] == "run" and isinstance(nd[2], str):
            decl(nd[2])                # reports a bad declaration
        elif nd[0] in ("if", "when", "for", "function", "subprocess"):
            for sub in nd[2:6]:
                if not isinstance(sub, list):
                    reads(sub, line)
        else:
            for sub in nd[2:]:
                reads(sub, line)
    return sorted(set(errors), key=lambda s: int(s.split()[1].rstrip(":")))


def with_defaults(ports, inputs: dict) -> dict:
    """The inputs for a run, with the default of each optional input left unconnected."""
    out = dict(inputs or {})
    for port, entry in (ports or {}).get("default", {}).items():
        out.setdefault(port, dict(entry))
    return out


def _input_fits(want, got, value) -> bool:
    """A connected value against its port's type: its declared type nests in the port's, or the value itself fits."""
    if _fits(got, want) and not {want[0], got[0]} & {"series", "stream", "range"}:   # _fits takes these by kind alone
        return True
    file = isinstance(value, str) and got[0] not in _TYPE_WORDS
    return type_ok(want, _SV(value, "::".join(got), file=file))


def _samples(v):
    """How many samples a vector or series value holds, else None."""
    if isinstance(v, dict) and "values" in v:
        v = v["values"]
    if isinstance(v, dict):                       # complex or quaternion values, by part
        v = v.get("re", v.get("w"))
    return len(v) if isinstance(v, list) else None


def contract_errors(module: str, ports, inputs=None, written=None) -> list:
    """Run-time checks against a module's declared ports: before a run (inputs), after it (written .sig names)."""
    if not ports:
        return []
    errs = []
    if inputs is not None:
        missing = sorted(set(ports["in"]) - set(inputs) - set(ports.get("default", {})))
        extra = sorted(set(inputs) - set(ports["in"]))
        for port, v in sorted(inputs.items()):       # by declared type, else by value: a num that is real fits float
            want, got = ports["in"].get(port) or [], str(v.get("type") or "").split("::")
            if want and got[0] and not _input_fits(want, got, v.get("value")):
                src = re.sub(r"\.sig$", "!", v.get("source") or "")
                src = f" (from {src})" if src.startswith(("line ", "$")) or src.endswith("!") else ""
                errs.append(f"{module}.{port} takes {'::'.join(want)}, got {'::'.join(got)}{src}"
                            + (_KIND_HINT.get(want[0], "") if want[0] != got[0] else ""))
            n = _samples(v.get("value"))
            if n is not None and n > ports.get("window", n):
                errs.append(f"{module}.{port} holds at most {ports['window']} samples, got {n}")
        if missing:
            errs.append(f"nothing is connected to {', '.join(f'{module}.{p}' for p in missing)}, which {module} needs")
        if extra:
            errs.append(f"{module} has no input{'s' * (len(extra) > 1)} {', '.join(extra)}")
    if written is not None:
        pat = re.compile(r"^" + re.escape(module) + r"\.([A-Za-z_][A-Za-z0-9_]*)\.sig$")
        got = {pat.match(n).group(1) for n in written if pat.match(n)}
        extra = sorted(got - set(ports["out"]))
        missing = sorted(set(ports["out"]) - got)
        if extra:
            errs.append(f"{module} wrote {', '.join(extra)}, which it doesn't declare")
        if missing:
            errs.append(f"{module} didn't write {', '.join(missing)}")
    return errs


# logo(): the aeroshock grid, the reentry model's heated shock layer at peak heating (the book's cover)
_AEROSHOCK = (
    "eNp10HdclEcawPGZ993CImXpZemKVJEiimJEORJLogRPOMCCGiMxUUOMxKA5UNRILDESNUeMsRBjj8E7jRjUqEgH6cWCwLK0Zdu7++67+7Y5Te"
    "Kd8XK/f5+Z7zyfiepLirosj4+Yo+DDOgbKQxcPfR3cPLw9cKoyf3zh6KFxj1Q3/Vw1tM9r2te9M3U/eG4hxnnk6y+45xpedVtHal2SjOecg6hs"
    "J4pKdLxumuqQZY60l9HT7ErpROlc5n3bBqbIZjZba32Vxa3duVlW2dyOMVVctaUjb2+Zxi+RFPHfWzTxBrEQxYujUKFoCeoRbkPhwhMoV1CG7u"
    "PNyAvvR+swApVBBllChNIAQqcRg4w8gRL4fvQl14z62DIUwZ5A+cw21EgvQT50FFpvFqKbpibeylTEp1Np/HdGR15NVnFTyGzuE4M7d0t/leWI"
    "2Ww00cBk6uYyB7SldIlGRleos8wNquumylGKKlEGUXtGkowpw+tI6VCu4eeBfP0ixRbikTxTt7DvNe2VHleN6MkjVfzjwtH3Hk5V5nY1D/+9Y/"
    "HQ6raOgektcxRY02X5zYaovkt1Bvm9SZcVZyJTB7PCB4eiw1aOCENrlIogX1VHwDvqbv/jGnpstTbYb0C3zockyr0ofZin2nBe1kXGuF8zdrru"
    "pXa5pJhmOzuZXZyqzZTDBlphL2V67YqZEWkIy9ueYT1tZVyCzQ5ug3U/973VdL5nzD7ec0wHv8xShk5KUtGgxQEUZnEXbRLr0C8iGbAUxYFFwg"
    "xwTLAZDOMHwCS8GORiJaAKXgf28BZYDG6BU+g6UPMlIIYvBvncAVDHbgYubAZYwcSBC7QMGM06NNN8F31mOoCaqVTkRsnQMmMHf5Lcx8sN03kf"
    "Qz+Xrt/BfU7IuDLdGVauDWExbTHjrJEy3uoNtExVbZaMOpmHR1JMpcN7qZyha8bAwS6ySqE2JPdT+uY+kpjeO6D78km1tv3xcY3o0Ttqvwe+qq"
    "DOGqWsfeUI0zI4VNuUOvjF/cuK1HqDPLaWUqyb3Dg4cdK24f4IW+WRiXmjSyd0qMJDPDROQW9qbQM26rz89xDxYw/qc3wPGO5555NjvTKNBz1m"
    "US4yqemCW5spyXW/Wewyk653GqCLHfOZXQ4ObI79EXaTnRuXL/2cO2xLc/+yWcp3WZfyQmtrNMUqHa0fcwKdsZQjhcQb+EtSQKZFATgnvgI0om"
    "4wSYTDHOFYeFMwAwoEyXAengn3Y9mwFeZCN7gdLgPb4UmUCwf5bBjKZ8IPuGR4lZ0BWWYsjGdwuIvuBnXmK8DOXABSTCmgiPIGD41yJDOeQKlk"
    "Oio0WKNqfSnPEEv5AILm3tB9zr2rdeNyNUfYz9QO7C5VPpMzOkAvVc6ko0b2m81DbaZLg1LTooFZ1HB/pnGtPJ983HvAENtzUL+rew9x89FGXd"
    "+DN7W6Tg+Nsr1D1diaN1rcbKt8u3HbsEdD42DT0z/+stpjKCrGY6Qiul35t6g0lSH8mvpkGKtZFRqiiw2eRwQGpumDxy8xxI9LItf7xRp/8HGn"
    "MG8V9Y7nVVOvLNu81j2YtnBro6+4fMR84GzDznA6yro6+nHQ4RhH2TnwZmkeL5TKeZltHJpqcwgts1agz6zCQOmYDUBtWQLGWyrBCokv/NZiIX"
    "wkzoMe4tNwiagWHhUqYbdAjHkLvLDleAR2HIvDeuAczAfOx5aD+dhxNAfr4eMwHz4CW855YcdZMdbLKKEfUwvfok/D78x5sN+0EI4z+cKVlBIc"
    "M5aAB+QGYE+GgdkGBdqkP4ROEnGoUifnFdo8ntE48GLNMU6i9uPQ6FF2SGnD3hn5iNk/3Ea/PhRMmwayzQcVV03e/SrqH33uFN8Ta1z4JIksfL"
    "zEcPNhmr69ax7R2RGiu9fGar5puaZe1pSmsrrfrjxb5zEyrcZjqL4ye8Rv2o3RjClr1GWTGjUxkVJdw8QYIm/CAv3skGRDQNAC0isg1hjs70G9"
    "PlZPbfO9Zarx3moO8IqhD3sM0K6y3cx5N3820fUai7vM4iqd7nBfO8byWxwu8mvsndFbdjlojbQVfWwbDL6wyQGXrMtBm5UEAqu5MHzMp3CV5Q"
    "34tUQHWyx8MWuL+dhccTa2U1SE3RaWYrygDZsmUGEf4QC/jNngKuiKB0JP/C3giR9Frngnb4M78ABfwKmw3WwbVsGUYhhThMXR2dgW83zsJ5Mv"
    "pqd0cAJ1A642fgq/IefCRsPTtw3lIESfA5KIYJCla0UF2hz0lcYZHVVf5L9SxfI7R+9wq5WzuKkj11huyJ8tGdzNJA8M0EP9MfS78q3mrt5bps"
    "k9eiqv24O68ijW2P5gAdnXmWzoal+gL22NIbY1S3WRjY2aqvo16oTaG6MnqrJHuu+FqqNecdS2xCTq+OgNxOKonfrH4bsNfw/bTsaEZhmtgpMo"
    "KiDQZPYnTdJxP5mn+2XRn/h4M41e5cxkzxXsJRnJTnPfyrW7Cvh8lzw+zpngLZ2WIYXDXVRn7wdu220Gt6X1oNZWBrttVkGz9Vnobj0M463GY+"
    "vHZGDfWh7EmiQVmEhCYq9Y+ODZ4jn4RdFaXCHci3sJz+Ipgtv4PrwVL8fkOA1VeDgk8LcBgR9BKryRl+MivhWfzt3GP2TP4ueYvXgfvRaX0XPw"
    "v5p98D0mErtLVWC08SA20ZiBrSTHY4WGYXhTfxYOEKugmJBBP109iNZuBnEaPxCnvosmqZYh2SjBG0fy+NvDAj53aCsXPEiyFYoVbFJ/OVPT58"
    "2E92bRO578ZC5/TJq0DwNN4gdJlKQzy2ho205Wtew2bG/aqR97fwNxqi5Rh9U4aidUhqrr79wYvTC5SnUwul79yaQ6zdtRldr5kWW66IgLhGf4"
    "Yb1w4haDakI62RYabbwRIqFOBXdR+4KKTdmBmealAQH0q+N76Qn+hxjncQks76dmB3wLuQafCP6qdy3/rVcG+tRTjdZ7bAIpMgbMcN8Mx7vpoY"
    "1rJmZ0bseeOMXhlY7F+CUHKPjKPl2QZ3dRkCllBYm2CcIpNgVCb+sKodiKF2osI0UdkgzRLYsC0WnxedEXomrRx8Je0XKBQTQHh+JwTCJ2hVZi"
    "ACTiIR6KGzmD6BrbKzrOVIsK6POiLHOBKM2UIZpFRYqCjLzQjqwQmvUFwl4iQVitYwUl2ouCIk26YJsaCtaoivGk0Th8qrId8x3JxCyH9ZAY3A"
    "wfDDDgjmITONevRoXyDLS5r5Zf2RvBz+sp5CKfqFn37gQWe3yIGXnYS7c8CKB/7so0F3cWm/Z0dFEftkuoxW3Rxr+0ppMhLVsMDs2H9UzjBUJ+"
    "v0xX21Cp/Wd9neZIXb16R22Vam3NjdFF1eBp8LewZ+FPEwgEQqFQ9Czx/+/X+dNzT08/u/Tr7d8l8LwX5ef0M/s5/2f9Nha8yP6P+xx+cetf7f"
    "/wf9Lvc/zlbf8Av0i/sDf+4gt/7L9j7CX1D+zL9u/4C+EvSy8E/1SdMTM+YfbcNxIXJqcuzli5+r33N+bk7dxTWHTs1Pkfr5SW/XK3oqqmrqGx"
    "qbmlpfVpLS3NTY0NdTVVFXd/KSu98uP5U8eKCvfszMvZ+P57q1dmLE5NXpj4xtzZCfEzZ/wbxl6awQ==")
_LOGO_INK, _LOGO_PAPER = (0xFF, 0xB3, 0x00), (0x0B, 0x0C, 0x10)


def _logo_marks():
    """The aeroshock grid as [(kind, points, alpha, width, dash)]: kind "fill" or "line", points in metres, widths in
    pixels of a 560-pixel-high drawing, dash "" or "dot" or "dash"."""
    raw = zlib.decompress(base64.b64decode("".join(_AEROSHOCK)))
    n = (6 * 90 + 101) * 2
    xy = [v / 10000 for v in struct.unpack(f"<{n}h", raw[:2 * n])]
    pts = [(xy[k], xy[k + 1]) for k in range(0, n, 2)]
    grid, base = [pts[r * 90:(r + 1) * 90] for r in range(6)], pts[540:]
    bins, ray = raw[2 * n:2 * n + 445], [a * 4 / 1000 for a in raw[2 * n + 445:]]
    out = []
    for r in range(5):                       # cells, shaded by heating in 8 steps
        for c in range(89):
            out.append(("fill", [grid[r][c], grid[r + 1][c], grid[r + 1][c + 1], grid[r][c + 1]],
                        0.034 + 0.0674 * bins[r * 89 + c], 0, ""))
    for c in range(90):                      # rays from the shield to the shock
        out.append(("line", [grid[r][c] for r in range(6)], ray[c], 0.8, ""))
    for r in range(1, 5):                    # shells through the layer
        out.append(("line", grid[r], 0.533 - 0.0667 * (r - 1), 0.8, ""))
    out.append(("line", base, 0.45, 1.2, "dot"))     # the baseline shock
    out.append(("line", grid[5], 1.0, 1.4, "dash"))  # the design shock
    out.append(("line", grid[0], 1.0, 3.0, ""))      # the shield
    return out


def _logo_frame(size):
    """(scale, x0, y0): metres to pixels, y up, for a square drawing of size pixels."""
    marks = _logo_marks()
    xs = [p[0] for m in marks for p in m[1]]
    ys = [p[1] for m in marks for p in m[1]]
    span = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.2
    return size / span, (min(xs) + max(xs)) / 2 - span / 2, (min(ys) + max(ys)) / 2 + span / 2


def _dashes(pts, on, off):
    """A polyline cut into dashes of length on with gaps off (in its own units)."""
    out, cur, left, drawing = [], [pts[0]], on, True
    for a, b in zip(pts, pts[1:]):
        seg = math.dist(a, b)
        pos = 0.0
        while seg - pos > left:
            pos += left
            p = (a[0] + (b[0] - a[0]) * pos / seg, a[1] + (b[1] - a[1]) * pos / seg)
            if drawing:
                out.append(cur + [p])
            cur, drawing = [p], not drawing
            left = on if drawing else off
        left -= seg - pos
        cur.append(b)
    if drawing and len(cur) > 1:
        out.append(cur)
    return out


def logo_svg(size: int = 512) -> str:
    """The aeroshock grid as an SVG image, size pixels square."""
    k, x0, y0 = _logo_frame(size)
    s = size / 560 * 0.9                     # stroke widths were set for a 560-pixel-high drawing
    tx = lambda p: f"{(p[0] - x0) * k:.2f},{(y0 - p[1]) * k:.2f}"
    ink = "#%02X%02X%02X" % _LOGO_INK
    body = []
    for kind, pts, a, w, dash in _logo_marks():
        if kind == "fill":
            body.append(f'<polygon points="{" ".join(map(tx, pts))}" fill="{ink}" fill-opacity="{a:.3f}"/>')
        else:
            d = {"dot": f' stroke-dasharray="{w * s:.2f} {2.5 * w * s:.2f}" stroke-linecap="round"',
                 "dash": f' stroke-dasharray="{6 * s:.2f} {3 * s:.2f}"'}.get(dash, "")
            body.append(f'<polyline points="{" ".join(map(tx, pts))}" fill="none" stroke="{ink}" stroke-opacity="{a:.3f}" '
                        f'stroke-width="{w * s:.2f}" stroke-linejoin="round"{d}/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">\n'
            f'<rect width="{size}" height="{size}" fill="#%02X%02X%02X"/>\n' % _LOGO_PAPER + "\n".join(body) + "\n</svg>\n")


def logo_png(size: int = 512) -> bytes:
    """The aeroshock grid as a PNG image, size pixels square: drawn at twice the size, then averaged down."""
    S = 2
    W = size * S
    k, x0, y0 = _logo_frame(W)
    s = W / 560 * 0.9
    canvas = [list(map(float, _LOGO_PAPER)) * W for _ in range(W)]

    def fill(poly, a):
        poly = [((p[0] - x0) * k, (y0 - p[1]) * k) for p in poly]
        ys = [p[1] for p in poly]
        for y in range(max(0, int(min(ys))), min(W - 1, int(max(ys))) + 1):
            yc, xs = y + 0.5, []
            for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
                if (ay <= yc < by) or (by <= yc < ay):
                    xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
            xs.sort()
            row = canvas[y]
            for xa, xb in zip(xs[::2], xs[1::2]):
                for x in range(max(0, int(xa + 0.5)), min(W, int(xb + 0.5))):
                    for ch in range(3):
                        row[3 * x + ch] += (_LOGO_INK[ch] - row[3 * x + ch]) * a

    def stroke(pts, a, w):
        r = w * s / 2 / k                    # half the width, in metres
        for p, q in zip(pts, pts[1:]):
            L = math.dist(p, q) or 1.0
            nx, ny = -(q[1] - p[1]) / L * r, (q[0] - p[0]) / L * r
            fill([(p[0] + nx, p[1] + ny), (q[0] + nx, q[1] + ny), (q[0] - nx, q[1] - ny), (p[0] - nx, p[1] - ny)], a)

    for kind, pts, a, w, dash in _logo_marks():
        if kind == "fill":
            fill(pts, a)
        else:
            u = s / k
            for part in (_dashes(pts, w * u, 2.5 * w * u) if dash == "dot" else _dashes(pts, 6 * u, 3 * u) if dash == "dash" else [pts]):
                stroke(part, a, w)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        r0, r1 = canvas[S * y], canvas[S * y + 1]
        for x in range(size):
            for ch in range(3):
                i, j = 3 * S * x + ch, 3 * S * x + 3 + ch
                rows.append(min(255, int((r0[i] + r0[j] + r1[i] + r1[j]) / 4 + 0.5)))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def logo(path: str = "logo.svg", size: int = 512) -> str:
    """Write the aeroshock grid to path, .svg or .png, size pixels square (16 to 4096). Returns the path."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".svg", ".png"):
        raise ValueError(f"logo writes a .svg or .png, not {path!r}")
    if not (isinstance(size, int) and 16 <= size <= 4096):
        raise ValueError(f"logo's size is a whole number of pixels from 16 to 4096, got {size!r}")
    data = logo_svg(size).encode() if ext == ".svg" else logo_png(size)
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)
    return path


_PLOT_JS = r'''// plot.js: SIGNET PLOT PAGES (one renderer for Starfire's PL- tabs and the Signet CLI's .html)
// AUTHOR: DANIEL DESAI
// UPDATED: 2026-12-09
// VERSION: 26.b.0.1.9.9
// plotFigure(page, values, theme) -> {title, header, panels: {L, R}}: plain JSON, no DOM.
// drawPage(el, page, values, theme) draws it with Plotly. values: {path: {value, type}} for Signals read from files.
(function (root) {
"use strict";
const FONT = "Intel One Mono, DejaVu Sans Mono, monospace";
const THEMES = {
  Dark:   {paper: "#080908", ink: "#00A3E0", text: "#b8ffd0", many: ["#00A3E0", "#FFB300", "#39ff14", "#FD3DB5", "#B388FF"]},
  "B/W":  {paper: "#ffffff", ink: "#000000"},
  Retro:  {paper: "#0B0A0C", ink: "#FFB300"},
  NVIS:   {paper: "#0B0A0C", ink: "#39FF14"},
  Tetra:  {paper: "#060B16", ink: "#FFB000", text: "#D6E4F0", many: ["#FFB000", "#20A1D8", "#02B7AA", "#FF00FF"]},  // amber leads, magenta last
  Garnet: {paper: "#0B0C10", ink: "#D92B52"},
};
const VOXELS = 20000;                    // most cells a cuboid draws
const SHRINK = 0.96;                     // a voxel's size in its cell, as SABRE's plot.py
const UNITS = {mrad: "MRAD", moa: "MOA"};  // always capitals

function rgba(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${a})`;
}
function theme(name) {
  const t = Object.assign({name}, THEMES[name] || THEMES.Dark);
  t.text = t.text || t.ink;
  t.ink_a = a => rgba(t.ink, a);
  t.trace = k => t.many ? t.many[k % t.many.length] : rgba(t.ink, [1, 0.65, 0.45, 0.3][k % 4]);
  t.scale = [[0, rgba(t.ink, 0.08)], [1, t.ink]];
  const mix = (a, b, f) => "#" + [16, 8, 0].map(sh => Math.round(((parseInt(a.slice(1), 16) >> sh) & 255) * (1 - f)
    + ((parseInt(b.slice(1), 16) >> sh) & 255) * f).toString(16).padStart(2, "0")).join("");
  t.dim = mix(t.ink, t.paper, 0.75);         // the cuboid's low end: in NVIS close to plot.py's #0E3F06
  return t;
}
// Axis titles from Signals' names: words capitalised, MRAD and MOA in capitals, units after a comma.
function label(name, units) {
  let s = String(name || "").replace(/!$/, "").replace(/^.*:/, "").split(".").pop().replace(/_/g, " ");
  s = s.replace(/\b\w/g, c => c.toUpperCase()).replace(/\b(mrad|moa)\b/gi, w => w.toUpperCase());
  return units ? `${s}, ${UNITS[String(units).toLowerCase()] || units}` : s;
}
const words = t => String(t || "").split("::").filter(Boolean);
const isText = v => typeof v === "string";
const isNum = v => typeof v === "number" || typeof v === "boolean";

// A series' domain coordinates and values (re/im or w/x/y/z kept as they are).
function seriesXY(v) {
  const vals = v.values, n = Array.isArray(vals) ? vals.length : (vals.re || vals.w || []).length;
  const x = v.x || Array.from({length: n}, (_, i) => v.start + i * v.step);
  return {x, vals};
}
// A grid's occupied cells, [[i, j, k, value]], the 4th axis of a tessar collapsed to its weighted mean coordinate.
function cells(v, rank) {
  const out = [], re = v.values.re || v.values, im = v.values.im, ax = v.axes;
  const mag = (r, q) => r === null ? null : q === undefined ? r : Math.hypot(r, q === null ? 0 : q);   // a complex cell's magnitude
  const vals = im ? re.map((a, i) => a.map((b, j) => b.map((c, k) => rank === 3 ? mag(c, im[i][j][k]) : c.map((e, l) => mag(e, im[i][j][k][l]))))) : re;
  for (let i = 0; i < vals.length; i++) for (let j = 0; j < vals[i].length; j++) for (let k = 0; k < vals[i][j].length; k++) {
    const c = vals[i][j][k];
    if (rank === 3) { if (c !== null) out.push([i, j, k, c]); continue; }
    let w = 0, m = 0, n = 0;
    c.forEach((e, l) => { if (e !== null) { n++; w += Math.max(e, 0); m += Math.max(e, 0) * ax[3].coords[l]; } });
    const cc = ax[3].coords;
    if (n) out.push([i, j, k, w ? m / w : cc.reduce((a, b) => a + b, 0) / cc.length, w]);
  }
  return out;
}
// Cell edges midway between coordinates, as SABRE's plot.py
function edges(c) {
  if (c.length === 1) return [c[0] - 0.5, c[0] + 0.5];
  const mid = c.slice(1).map((x, k) => (c[k] + x) / 2);
  return [2 * c[0] - mid[0], ...mid, 2 * c[c.length - 1] - mid[mid.length - 1]];
}
// The cuboid, as SABRE's plot.py draws it: one cube per occupied cell at its coordinates, shrunk to 0.96 of the cell,
// with its edges, coloured by value (a tessar's 4th axis as its weighted mean); region IDs at their strongest cells;
// axis lengths by cell count.
function cuboid(v, rank, t, name) {
  let cs = cells(v, rank);
  const all = cs.length, capped = all > VOXELS;
  if (capped) cs = cs.sort((a, b) => (b[4] || b[3]) - (a[4] || a[3])).slice(0, VOXELS);
  const ax = v.axes, E = [0, 1, 2].map(m => edges(ax[m].coords));
  const x = [], y = [], z = [], I = [], J = [], K = [], c = [], L = [[], [], []];
  const F = [[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6], [0, 4, 5], [0, 5, 1], [1, 5, 6], [1, 6, 2], [2, 6, 7], [2, 7, 3], [3, 7, 4], [3, 4, 0]];
  const EDGE = [0, 1, 2, 3, 0, 4, 5, 6, 7, 4, null, 1, 5, null, 2, 6, null, 3, 7];
  const S = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]];
  cs.forEach(q => {
    const lo = [0, 1, 2].map(m => E[m][q[m]]), hi = [0, 1, 2].map(m => E[m][q[m] + 1]);
    const corner = S.map(sg => [0, 1, 2].map(m => (lo[m] + hi[m]) / 2 + sg[m] * (hi[m] - lo[m]) / 2 * SHRINK));
    const b = x.length;
    corner.forEach(p => { x.push(p[0]); y.push(p[1]); z.push(p[2]); c.push(q[3]); });
    F.forEach(([p, r, u]) => { I.push(b + p); J.push(b + r); K.push(b + u); });
    EDGE.forEach(e => [0, 1, 2].forEach(m => L[m].push(e === null ? null : corner[e][m])));
    [0, 1, 2].forEach(m => L[m].push(null));
  });
  const cb = rank === 4 ? label(ax[3].name, ax[3].units) : label(name);
  const traces = [
    {type: "mesh3d", x, y, z, i: I, j: J, k: K, intensity: c, colorscale: [[0, t.dim], [1, t.ink]], flatshading: true, opacity: 0.55,
     name: label(name), colorbar: {title: {text: cb, side: "top"}, len: 0.7, thickness: 14, outlinewidth: 0, tickfont: {color: t.text}},
     hovertemplate: `${label(ax[0].name)} %{x:.4g}<br>${label(ax[1].name)} %{y:.4g}<br>${label(ax[2].name)} %{z:.4g}<br>${cb} %{intensity:.4g}<extra></extra>`},
    {type: "scatter3d", mode: "lines", x: L[0], y: L[1], z: L[2], line: {color: t.ink, width: 2}, hoverinfo: "skip", showlegend: false}];
  (v.regions || []).forEach(r => {                 // a region's ID at its strongest cell
    let best = null;
    r.cells.forEach(cl => { const f = cs.find(q => q[0] === cl[0] && q[1] === cl[1] && q[2] === cl[2]); if (f && (!best || (f[4] || f[3]) > (best[4] || best[3]))) best = f; });
    if (best) traces.push({type: "scatter3d", mode: "text", x: [ax[0].coords[best[0]]], y: [ax[1].coords[best[1]]], z: [ax[2].coords[best[2]]],
      text: [r.id], textposition: "top right", textfont: {family: FONT, color: t.text, size: 13}, showlegend: false, hoverinfo: "skip"});
  });
  const n = [0, 1, 2].map(m => ax[m].coords.length), top = Math.max(...n), ratio = n.map(k => Math.max(k / top, 0.22));
  const axis = m => ({title: {text: label(ax[m].name, ax[m].units)}, range: [E[m][0], E[m][E[m].length - 1]], nticks: 5});
  const scene = {aspectmode: "manual", aspectratio: {x: ratio[0], y: ratio[1], z: ratio[2]},
    camera: {eye: {x: 1.7, y: 1.5, z: 0.9}, projection: {type: "orthographic"}}, xaxis: axis(0), yaxis: axis(1), zaxis: axis(2)};
  return {traces, scene, note: capped ? `${VOXELS.toLocaleString()} strongest cells of ${all.toLocaleString()}` : ""};
}
// The mesh, as aeroplot.py draws the shock layer: stations along the body by rows across the layer (complex nodes),
// cells shaded by the value per station in 8 steps, fading across the layer; the body (the first row) on top.
function meshTraces(v, shade, t) {
  let g = v.re.map((re, i) => re.map((x, j) => [x, v.im[i][j]]));          // stored as {re: [[...]], im: [[...]]}
  const q = shade || [];
  if (q.length && g.length !== q.length) g = g[0].map((_, j) => g.map(r => r[j]));   // stations first
  const ni = g.length, nj = g[0].length, lo = Math.min(...q), hi = Math.max(...q), BINS = 8;
  const heat = g.map((_, i) => q.length ? (q[i] - lo) / ((hi - lo) || 1) : 0.5);
  const cellsB = Array.from({length: BINS}, () => ({x: [], y: []})), out = [];
  for (let i = 0; i + 1 < ni; i++) {
    const h = (heat[i] + heat[i + 1]) / 2;
    for (let j = 0; j + 1 < nj; j++) {
      const k = Math.min(BINS - 1, Math.floor((0.5 * h * (1 - j / nj) + 0.04) / 0.54 * BINS));
      [[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1], [i, j]].forEach(([a, b]) => { cellsB[k].x.push(g[a][b][0]); cellsB[k].y.push(g[a][b][1]); });
      cellsB[k].x.push(null); cellsB[k].y.push(null);
    }
  }
  cellsB.forEach((b, k) => b.x.length && out.push({type: "scatter", mode: "none", fill: "toself", x: b.x, y: b.y,
    fillcolor: t.ink_a((k + 0.5) / BINS * 0.54), hoverinfo: "skip", showlegend: false}));
  g.forEach((r, i) => out.push({type: "scatter", mode: "lines", x: r.map(p => p[0]), y: r.map(p => p[1]), hoverinfo: "skip",
    showlegend: false, line: {color: t.ink_a(0.25 + 0.6 * heat[i]), width: 0.8}}));
  for (let j = 1; j < nj; j++) out.push({type: "scatter", mode: "lines", x: g.map(r => r[j][0]), y: g.map(r => r[j][1]), hoverinfo: "skip",
    showlegend: false, line: {color: t.ink_a(0.6 - 0.4 * j / nj), width: 0.8}});
  out.push({type: "scatter", mode: "lines", x: g.map(r => r[0][0]), y: g.map(r => r[0][1]), hoverinfo: "skip", showlegend: false,
    line: {color: t.ink, width: 3}});
  return out;
}
const is3D = p => p.traces.some(q => /3d/.test(q.type));

// One plot() line into the page: header lines, or traces in a panel.
function addLine(fig, spec, values, t) {
  const opt = spec, vs = spec.values.map(s => s.path ? Object.assign({label: s.label}, values[s.path] || {missing: true}) : s);
  if (vs.some(s => s.missing)) return fig.waiting.push(vs.filter(s => s.missing).map(s => s.label).join(", "));
  const a = vs[0], b = vs[1], w = words(a.type), style = (opt.style || "auto");
  const name = opt.label || (b ? `${b.label} against ${a.label}` : a.label);
  if (isText(a.value) && !opt.panel) return fig.header.push(a.value);
  const num = isNum(a.value) && !b ? `${opt.label || label(a.label)}: ${typeof a.value === "number" ? +a.value.toPrecision(6) : a.value}` : null;
  if (num && !opt.panel) return fig.header.push(num);
  const want = opt.panel || (fig.panels.L.traces.length && is3D(fig.panels.L) ? "R" : "L"), P = fig.panels[want];
  if (num) return P.notes.push(num);
  if (isText(a.value)) return P.notes.push(a.value);
  const k = P.traces.filter(q => q.showlegend !== false).length, col = t.trace(k);
  const line = (x, y, nm, extra) => Object.assign({type: "scatter", mode: style === "scatter" ? "markers" : "lines", x, y, name: nm,
    line: {color: col, width: 2}, marker: {color: col, size: 6}}, extra || {});
  const xt = (s, u) => P.x = P.x || label(s, u || opt.units), yt = (s, u) => P.y = P.y || label(s, u || opt.units);
  if (w[0] === "tessar" || w[0] === "tensor") {
    const c = cuboid(a.value, w[0] === "tessar" ? 4 : 3, t, a.label);
    P.traces.push(...c.traces); P.scene = c.scene; if (c.note) P.notes.push(c.note);
  } else if (w[0] === "matrix") {
    const m = a.value, z = (m.values.re || m.values).map(r => r.map(e => e === null ? NaN : e));
    if (style === "3D") { P.traces.push({type: "surface", z, x: m.axes[1].coords, y: m.axes[0].coords, colorscale: t.scale, name, showscale: false});
      P.scene = {camera: {projection: {type: "orthographic"}}, xaxis: {title: {text: label(m.axes[1].name)}}, yaxis: {title: {text: label(m.axes[0].name)}}, zaxis: {title: {text: label(a.label)}}};
    } else { P.traces.push({type: "heatmap", z, x: m.axes[1].coords, y: m.axes[0].coords, colorscale: t.scale, name,
      colorbar: {outlinewidth: 0, tickfont: {color: t.text}}}); xt(m.axes[1].name, m.axes[1].units); yt(m.axes[0].name, m.axes[0].units); }
  } else if (w[0] === "series") {
    const {x, vals} = seriesXY(a.value);
    xt(a.value.domain);
    if (vals.w) {                            // attitude: the body axes at the latest sample, and w, x, y, z
      const n = vals.w.length - 1, [q0, q1, q2, q3] = ["w", "x", "y", "z"].map(c => vals[c][n]);
      const M = [1 - 2 * (q2 * q2 + q3 * q3), 2 * (q1 * q2 - q0 * q3), 2 * (q1 * q3 + q0 * q2),
                 2 * (q1 * q2 + q0 * q3), 1 - 2 * (q1 * q1 + q3 * q3), 2 * (q2 * q3 - q0 * q1),
                 2 * (q1 * q3 - q0 * q2), 2 * (q2 * q3 + q0 * q1), 1 - 2 * (q1 * q1 + q2 * q2)];   // rows of the rotation
      const L = fig.panels.L, R = fig.panels.R;
      ["X", "Y", "Z"].forEach((ax, c) => L.traces.push({type: "scatter3d", mode: "lines+text", x: [0, M[c]], y: [0, M[3 + c]], z: [0, M[6 + c]],
        text: ["", ax], name: ax, line: {color: t.trace(c), width: 6}, textfont: {family: FONT, color: t.text}, showlegend: false}));
      L.scene = {aspectmode: "cube", camera: {projection: {type: "orthographic"}}};
      ["w", "x", "y", "z"].forEach((c, k2) => R.traces.push(line(x, vals[c], c, {line: {color: t.trace(k2), width: 2}})));
      R.x = R.x || label(a.value.domain);
    } else if (vals.re && style === "xy") { P.traces.push(line(vals.re, vals.im, name)); P.x = label("Re " + a.label, opt.units); P.y = label("Im " + a.label, opt.units); }
    else if (vals.re) { P.traces.push(line(x, vals.re, `Re ${name}`), line(x, vals.im, `Im ${name}`, {line: {color: t.trace(k + 1), width: 2}})); yt(a.label); }
    else if (b && b.value && b.value.values && style === "3D") {
      const c3 = vs.map(s => seriesXY(s.value).vals);
      P.traces.push({type: "scatter3d", mode: "lines", x: c3[0], y: c3[1], z: c3[2] || c3[1].map(() => 0), name, line: {color: col, width: 4}});
      P.scene = {aspectmode: "data", camera: {projection: {type: "orthographic"}}};
    } else if (b && b.value && b.value.values) { P.traces.push(line(seriesXY(a.value).vals, seriesXY(b.value).vals, name)); P.x = label(a.label, opt.units); yt(b.label); }
    else { P.traces.push(line(x, vals, name)); yt(a.label); }
  } else if (w[0] === "vector" && w[1] === "vector" && w[2] === "complex") {
    const shade = b && Array.isArray(b.value) ? b.value : null;
    P.traces.push(...meshTraces(a.value, shade, t)); P.equal = true;
    P.x = P.x || (opt.units ? `Re, ${opt.units}` : "Re"); P.y = P.y || (opt.units ? `Im, ${opt.units}` : "Im");
  } else if (w[0] === "vector" && w[1] === "complex") {
    P.traces.push(line(a.value.re, a.value.im, name)); P.equal = true; P.x = P.x || (opt.units ? `Re, ${opt.units}` : "Re"); P.y = P.y || (opt.units ? `Im, ${opt.units}` : "Im");
  } else if (w[0] === "vector" && (w[1] === "vector" || style === "3D") && Array.isArray(a.value[0]) && a.value[0].length === 3) {
    P.traces.push({type: "scatter3d", mode: style === "scatter" ? "markers" : "lines", x: a.value.map(p => p[0]), y: a.value.map(p => p[1]),
      z: a.value.map(p => p[2]), name, line: {color: col, width: 4}, marker: {color: col, size: 3}});
    P.scene = {aspectmode: "data", camera: {projection: {type: "orthographic"}}};
  } else if (Array.isArray(a.value)) {
    if (b && Array.isArray(b.value)) { P.traces.push(line(a.value, b.value, name)); xt(a.label); yt(b.label); }
    else { P.traces.push(line(a.value.map((_, i) => i), a.value, name)); xt("index"); yt(a.label); }
  } else {
    fig.header.push(`${label(a.label)}: ${JSON.stringify(a.value)}`);
  }
}

function plotFigure(page, values, themeName) {
  const t = theme(themeName || (page.lines.find(l => l.theme) || {}).theme || "Dark");
  const blank = () => ({traces: [], notes: []});
  const fig = {title: page.title, theme: t.name, header: [], waiting: [], panels: {L: blank(), R: blank()}};
  page.lines.forEach(spec => addLine(fig, spec, values || {}, t));
  const both = fig.panels.L.traces.length && fig.panels.R.traces.length;
  for (const side of ["L", "R"]) {
    const P = fig.panels[side];
    if (!P.traces.length) { delete fig.panels[side]; continue; }
    const axis = (txt, extra) => Object.assign({title: {text: txt || ""}, color: t.text, gridcolor: t.ink_a(0.12), zerolinecolor: t.ink_a(0.3),
      linecolor: t.ink_a(0.5), showline: true, mirror: true, ticks: "outside"}, extra || {});
    const layout = {paper_bgcolor: t.paper, plot_bgcolor: t.paper, font: {family: FONT, color: t.text, size: 12},
      margin: {l: 60, r: 30, t: 20, b: 50}, showlegend: P.traces.filter(q => q.showlegend !== false).length > 1,
      legend: {x: 0.99, xanchor: "right", y: P.notes.length ? 0.74 : 0.99, yanchor: "top", bgcolor: "rgba(0,0,0,0)"},
      xaxis: axis(P.x, P.equal ? {constrain: "domain"} : {}), yaxis: axis(P.y, P.equal ? {scaleanchor: "x", scaleratio: 1, constrain: "domain"} : {}),
      annotations: [P.notes.join("\n")].filter(Boolean).map(n => ({text: n.replace(/\n/g, "<br>"), xref: "paper", yref: "paper", x: 0.98, y: 0.98,
        xanchor: "right", yanchor: "top", align: "right", showarrow: false, font: {family: FONT, color: t.text}}))};
    if (P.scene) {
      const s3 = a => Object.assign(axis(""), {backgroundcolor: t.paper, showbackground: true}, a || {});
      layout.scene = Object.assign({}, P.scene, {xaxis: s3(P.scene.xaxis), yaxis: s3(P.scene.yaxis), zaxis: s3(P.scene.zaxis), bgcolor: t.paper});
    }
    fig.panels[side] = {data: P.traces, layout, wide: !both};
  }
  fig.paper = t.paper; fig.ink = t.text;
  return fig;
}

function drawPage(el, page, values, themeName) {
  const fig = plotFigure(page, values, themeName);
  el.style.background = fig.paper; el.style.color = fig.ink; el.style.fontFamily = FONT;
  el.innerHTML = `<div class="pl-head" style="padding:8px 12px"><div style="font-size:16px;font-weight:700;letter-spacing:.08em">${esc(fig.title)}</div>`
    + fig.header.map((h, k) => `<pre style="margin:4px 0 0;white-space:pre-wrap;font:inherit;font-size:${k ? "12px;opacity:.7" : "15px"}">${esc(h)}</pre>`).join("")
    + (fig.waiting.length ? `<div style="opacity:.6">Waiting for ${esc(fig.waiting.join(", "))}</div>` : "") + `</div>`
    + `<div class="pl-panels" style="display:flex;gap:8px;height:calc(100% - 90px);min-height:560px"></div>`;
  const row = el.querySelector(".pl-panels");
  const sides = ["L", "R"].filter(side => fig.panels[side]).map(side => {   // laid out first, so each plots at its own width
    const d = document.createElement("div");
    d.style.flex = "1"; d.style.minWidth = "0";
    row.appendChild(d);
    return [side, d];
  });
  sides.forEach(([side, d]) => Plotly.react(d, fig.panels[side].data, fig.panels[side].layout, {displaylogo: false, responsive: true,
    toImageButtonOptions: {format: "png", scale: 3, filename: `${fig.title}-${side}`}}));
  return fig;
}
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]);

const api = {plotFigure, drawPage, THEMES: Object.keys(THEMES).filter(n => n !== "Garnet")};
if (typeof module === "object" && module.exports) module.exports = api; else Object.assign(root, api);
})(typeof self !== "undefined" ? self : this);
'''      # static/plot.js in Starfire is this: one renderer for the CLI's .html and Starfire's PL- tabs


def plot_js() -> str:
    """The plot renderer, plot.js: plotFigure(page, values, theme) and drawPage(el, page, values, theme)."""
    return _PLOT_JS


def plot_html(page: dict, theme: str = "") -> str:
    """A plot page as one self-contained .html (plotly.js, plot.js and the values inlined), or "" when Python's
    plotly isn't there to give plotly.js."""
    try:      # looked up at run time, so a build of Signet doesn't take Plotly (and all it needs) along
        get_plotlyjs = importlib.import_module("plotly.offline").get_plotlyjs
    except ImportError:
        return ""
    values = {}
    for ln in page.get("lines", []):
        for v in ln.get("values", []):
            if v.get("path"):
                try:
                    obj = read_sig(v["path"])
                    values[v["path"]] = {"value": obj["value"], "type": obj.get("type") or v.get("type")}
                except (OSError, ValueError):
                    pass
    data = json.dumps({"page": page, "values": values, "theme": theme or None}).replace("</", "<\\/")
    title = re.sub(r"[<>&\"]", "", str(page.get("title", "plot")))
    return (f"<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>{title}</title>"
            "<style>html,body{height:100%;margin:0}#page{min-height:100%}</style></head>\n<body><div id=\"page\"></div>\n"
            f"<script>{get_plotlyjs()}</script>\n<script>{_PLOT_JS}</script>\n"
            f"<script>const D = {data}; drawPage(document.getElementById(\"page\"), D.page, D.values, D.theme);</script>\n</body></html>\n")


class FolderHost:
    """A plain folder as Signet's world: every stamped .sig in it is live, any other file by name;
    parameters from --param; run(module) starts <module>.py/.jl/.sh or an executable <module> here.
    modules, {stem: {"argv": [...], "ports": {...}, "file": path}}, runs a listed module from its argv instead,
    checked against those ports and stamped with that file (a module in Signet: "file" alone). For Skeira."""

    def __init__(self, params=None, timeout=3600, modules=None):
        self.params = {k.lower(): v for k, v in (params or {}).items()}
        self.timeout = timeout
        self.modules = dict(modules or {})
        self.states = {}
        self.going = {}          # module -> a run started in the background because it writes a stream
        self.errors = {}
        self.warp = {}           # module -> factor for the domain axes of the series it writes (celerity(module, n))
        self.celerity = {}       # module -> its celerity, for SIGNET_CELERITY; set by the Sequence before each run

    def point_param(self, point, name):
        raise LookupError(f"{point}:${name}: points need Starfire; outside it, use $name")

    def autorun(self):
        return True             # a folder has no RUN buttons

    plot_names = {}             # line -> page title, from plot_pages(); set by main

    def plot(self, spec):
        """plot(): <title>.plot.json in the folder, and <title>.html when Python's plotly imports."""
        title = spec.get("title") or self.plot_names.get(spec["line"]) or "plot"
        pages = self.__dict__.setdefault("pages", {})
        page = pages.setdefault(title, {"format": "signet-plot", "version": 1, "title": title, "lines": []})
        page["lines"] = [p for p in page["lines"] if p["line"] != spec["line"]] + [spec]
        stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", title)
        with open(stem + ".plot.json", "w", encoding="utf-8") as f:
            json.dump(page, f, indent=1)
        html = plot_html(page)
        if html:
            with open(stem + ".html", "w", encoding="utf-8") as f:
                f.write(html)
        if title not in self.__dict__.setdefault("told", set()):
            self.told.add(title)
            print(f"signet: plot {title}: " + (f"{stem}.html" if html else f"{stem}.plot.json (pip install plotly to draw it as {stem}.html)"),
                  file=sys.stderr)

    def state(self, module):
        if module in self.going:
            self._poll(module)
        return self.states.get(module, "none")

    def break_runs(self):
        for module, r in list(self.going.items()):
            r["proc"].kill()
            r["proc"].wait()
            for path in r["streams"]:
                end_stream(path)
            del self.going[module]
            self.states[module] = "broken"

    def wait_all(self) -> list:
        """Waits for runs still going (modules writing streams); the errors of any that failed."""
        errors = []
        for module in list(self.going):
            while module in self.going:
                self._poll(module)
                time.sleep(0.05)
            if self.states[module] == "failed":
                errors.append(self.errors.get(module, f"{module} failed"))
        return errors

    def resolve(self, text):
        if ":" in text:
            if text.endswith(":status.sig"):
                raise LookupError(f"{_bang(text)} is a test point's status: run this in Starfire")
            raise LookupError(f"{_bang(text)}: points need Starfire; outside it, name the signal alone")
        if not text.endswith(".sig"):
            if os.path.isfile(text):
                return source_value(text, text, text)
            raise LookupError(f"nothing in this folder matches {_bang(text)}")
        want = text[:-4].split(".")
        found = sorted(n for n in os.listdir(".") if re.match(r"^[A-Za-z0-9_-]+\.[A-Za-z_][A-Za-z0-9_]*\.sig$", n)
                       and n[:-4].split(".")[-len(want):] == want)
        stamped = []
        for n in found:
            try:
                stream_sig(n) or read_sig(n)        # a stream still being written has no stamp yet
                stamped.append(n)
            except ValueError:
                pass
        if not stamped:
            raise LookupError(f"{_bang(text)} has no valid stamp" if found else f"nothing in this folder matches {_bang(text)}")
        if len(stamped) > 1:
            raise LookupError(f"{_bang(text)} matches {len(stamped)} signals: {', '.join(stamped)}")
        return source_value(stamped[0], stamped[0], text)

    def param(self, name):
        if name.lower() not in self.params:
            raise LookupError(f"no parameter {name}: give --param {name}=value")
        return self.params[name.lower()]

    def echo(self, text):
        print(text, flush=True)

    def ask(self, prompt, type_name):
        """listen(): asks on the terminal; answers can also be piped in."""
        try:
            return input(f"{prompt} " + (f"[{type_name}] " if type_name else ""))
        except EOFError:
            raise LookupError(f"input has no answer for: {prompt}")

    def run(self, module, inputs):
        """Runs the module to its end (a sequence in a folder waits for each run), except a module that declares
        a stream output: that one runs in the background, so others can read the stream while it is written."""
        if module in self.going:
            raise RuntimeError(f"{module} is still running")
        self.states[module] = "running"
        try:
            self._run(module, inputs)
        except BaseException:
            self.states[module] = "failed"
            raise
        if module not in self.going:       # one writing a stream is complete only when its process ends
            self.states[module] = "complete"

    def _run_signet(self, module, name, inputs, ports=None):
        """A module written in Signet: its inputs are variables, output(name, value) writes the Signals."""
        before = {n: os.stat(n).st_mtime_ns for n in os.listdir(".") if n.endswith(".sig") and os.path.isfile(n)}
        try:
            with open(name, encoding="utf-8") as f:
                code = f.read()
            run_module_code(code, inputs or {}, f"{module}.", self.echo)
        except Break as b:
            raise RuntimeError(f"{module} stopped at its break on line {b.line}")
        except ValueError as e:
            raise RuntimeError(f"{name}: {e}")
        written = [n for n, t in {n: os.stat(n).st_mtime_ns for n in os.listdir(".") if n.endswith(".sig") and os.path.isfile(n)}.items()
                   if before.get(n) != t]
        self._contract(module, ports, written=written)
        self._warped(module, written)
        res = stamp("", module, written, os.path.basename(os.getcwd()) + ":", inputs or {}, name, self.warp.get(module))
        for e in res["errors"]:
            print(f"{module}: {e}", file=sys.stderr)

    def _hits(self, module):
        return [n for n in sorted(os.listdir("."))
                if n != "signet.py" and os.path.isfile(n) and (n in (module + e for e in (*_INTERPRETERS, *SOURCE_TYPES, *SIGNET_TYPES))
                                                               or (n == module + _EXE and os.access(n, os.X_OK)))]

    @staticmethod
    def _file_ports(name):
        """The ports a module file declares, {} if none (or it isn't text). Raises ValueError for a bad declaration."""
        try:
            if os.path.getsize(name) > 1_000_000:
                return {}
            with open(name, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            return {}
        try:
            return read_ports(text) or {}
        except ValueError as e:
            raise ValueError(f"{name}: {e}")

    def module_ports(self, module):
        """None if there is no module of this name here, else its declared ports ({} if it declares none)."""
        if module in self.modules:
            return self.modules[module].get("ports") or {}
        hits = self._hits(module)
        return None if not hits else self._file_ports(hits[0]) if len(hits) == 1 else {}

    def _warped(self, module, written):
        """Warp the series a module wrote by its celerity override, before they are stamped."""
        k = self.warp.get(module)
        for n in written if k else ():
            if not re.fullmatch(re.escape(module) + r"\.[A-Za-z_]\w*\.sig", n):
                continue
            try:
                with open(n, encoding="utf-8") as f:
                    obj = json.load(f)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue                  # stamp() reports it
            if isinstance(obj, dict) and (_series_parts(obj.get("value")) or _tessar_parts(obj.get("value"))):
                obj["value"] = _scale_axis(obj["value"], k)
                with open(n, "w", encoding="utf-8") as f:
                    f.write(json.dumps(obj, ensure_ascii=False) + "\n")

    def _contract(self, module, ports, inputs=None, written=None):
        errs = contract_errors(module, ports, inputs, written)
        if errs:
            raise RuntimeError("; ".join(errs))

    def _run(self, module, inputs):
        entry = self.modules.get(module)
        if entry is None:
            hits = self._hits(module)
            if len(hits) != 1:
                raise LookupError(f"no module {module} here" if not hits else f"{module} matches {', '.join(hits)}; keep one")
            name = hits[0]
            try:
                ports = self._file_ports(name)
            except ValueError as e:
                raise RuntimeError(str(e))
        else:
            name, ports = entry.get("file") or module, entry.get("ports") or {}
        inputs = with_defaults(ports, inputs)
        self._contract(module, ports, inputs=inputs)
        if name.endswith(SIGNET_TYPES) and not (entry or {}).get("argv"):
            return self._run_signet(module, name, inputs, ports)
        argv = [os.path.join(".", name)]
        interp = _INTERPRETERS.get(os.path.splitext(name)[1])
        if entry is not None:
            argv, interp = list(entry.get("argv") or []), None
            if not argv:
                raise LookupError(f"{module}: its entry has no argv and isn't a Signet file")
        elif os.path.splitext(name)[1].lower() in SOURCE_TYPES:
            argv = build_module(name, lambda t: print("signet: " + t, file=sys.stderr, flush=True))
        elif interp:
            found = _interpreter(interp)
            if not found:
                raise LookupError(f"{interp} not found on PATH (needed to run {name})")
            argv = [found, "--quiet", a68_source(name)] if interp == "a68g" else [found] + argv
        inputs_path = f"{module}.inputs.json"
        write_inputs(inputs_path, inputs)
        before = self._files()
        env = module_env(os.environ, "", module, os.path.abspath(inputs_path) if inputs else "", self.celerity.get(module))
        streams = [f"{module}.{p}.sig" for p, w in (ports or {}).get("out", {}).items() if w[:1] == ["stream"]]
        if streams:
            for path in streams:            # there from the start, so a reader can connect at once
                with open(path, "w", encoding="utf-8") as f:
                    f.write(json.dumps({"value": {"x": [], "values": [], "window": STREAM_WINDOW, "count": 0, "ended": False},
                                        "type": "stream"}) + "\n")
            proc = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL)
            def ender():               # readers following the stream learn of its end at once
                proc.wait()
                for path in streams:
                    end_stream(path)
            threading.Thread(target=ender, daemon=True).start()
            self.going[module] = {"proc": proc, "ports": ports, "before": before, "streams": streams,
                                  "until": time.monotonic() + self.timeout, "inputs": inputs or {}, "file": name}
            return
        try:
            code = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, timeout=self.timeout).returncode
            if interp == "a68g" and code == -signal.SIGTERM:
                code = 2                # the ALGOL 68 helper's way to stop with an error
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"{module} timed out after {self.timeout} s")
        self._ended(module, code, ports, before, (), inputs or {}, name)

    @staticmethod
    def _files():
        return {n: os.stat(n).st_mtime_ns for n in os.listdir(".") if n.endswith(".sig") and os.path.isfile(n)}

    def _poll(self, module):
        r = self.going[module]
        code = r["proc"].poll()
        if code is None and time.monotonic() > r["until"]:
            r["proc"].kill()
            code = r["proc"].wait()
            self.errors[module] = f"{module} timed out after {self.timeout} s"
        if code is None:
            return
        del self.going[module]
        try:
            self._ended(module, code, r["ports"], r["before"], r["streams"], r["inputs"], r["file"])
            self.states[module] = "complete"
        except (RuntimeError, LookupError) as e:
            self.errors.setdefault(module, str(e))
            print(self.errors[module], file=sys.stderr)
            self.states[module] = "failed"

    def _ended(self, module, code, ports, before, streams=(), inputs=None, file=None):
        """After a module's process ends: mark its streams ended, then check and stamp what it wrote."""
        changed = [n for n, t in self._files().items() if before.get(n) != t]
        for path in sorted(set(streams) | {n for n in changed if n.startswith(module + ".")}):
            end_stream(path)
        if code != 0:
            raise RuntimeError(f"{module} failed (exit {code})")
        written = [n for n, t in self._files().items() if before.get(n) != t]
        self._contract(module, ports, written=written)
        self._warped(module, written)
        res = stamp("", module, written, os.path.basename(os.getcwd()) + ":", inputs, file, self.warp.get(module))
        for e in res["errors"]:
            print(f"{module}: {e}", file=sys.stderr)


_OPEN_BLOCK = re.compile(r"line \d+: \w+ without (end \w+|next)$")


class _ReplSequence(Sequence):
    """A Sequence kept for a whole REPL session: connections made in one entry may be run by a later one."""

    def _end(self, state, kind, reason="", line=None):
        pending, self._exec.pending = self._exec.pending, {}
        super()._end(state, kind, reason, line)
        self._exec.pending = pending


def _repl_help() -> str:
    return ("Type Signet code; a bare expression prints its value.\n"
            "A block (if, when, for, function) runs once it is closed; a blank line shows what is wrong with it.\n"
            "  :vars    variables and functions\n"
            "  :clear   forget every variable, function and connection\n"
            "  :help    this text\n"
            "  :quit    leave (or Ctrl-D)")




def _banner(amber: str) -> str:
    """The REPL's banner: the logotype where the terminal is wide enough, else one line."""
    host = f"{platform.system()} {platform.machine()}, Python {platform.python_version()}"
    info = (_DOCS, "Type :help for help, Ctrl-D to leave.", "", f"Version {VERSION} ({UPDATED})", host, "")
    off = "\033[0m" if amber else ""
    if shutil.get_terminal_size().columns > len(_LOGO[0]) + 5 + max(map(len, info)):
        return "\n" + "\n".join(f"{amber}{a}{off}     {b}".rstrip() for a, b in zip(_LOGO, info)) + "\n"
    return f"Signet {VERSION} ({UPDATED}) on {host}\nType :help for help, Ctrl-D to leave."


def repl(params, stdin=None, quiet=False) -> int:
    """Signet a line at a time. With stdin not a terminal there is no banner or prompt, and the exit
    status is 1 if any entry failed."""
    stdin = stdin or sys.stdin
    tty = stdin.isatty() and sys.stdout.isatty()
    color = tty and os.environ.get("TERM") != "dumb" and "NO_COLOR" not in os.environ and (os.name != "nt" or "WT_SESSION" in os.environ)
    amber = ""                                    # #FFB000, or the nearest the terminal has
    if color:
        amber = ("\033[38;2;255;176;0m" if os.environ.get("COLORTERM") in ("truecolor", "24bit")
                 else "\033[38;5;214m" if "256" in os.environ.get("TERM", "") else "\033[33m")
    if tty:
        try:
            import readline     # line editing and history for input()
            if getattr(readline, "backend", "") == "editline" or "libedit" in (readline.__doc__ or ""):
                color = False   # libedit prints \001...\002 parts ahead of the text: the prompt would lose its color
        except ImportError:
            pass
        if not quiet:
            print(_banner(amber))
    prompt = f"\001\033[1m{amber}\002signet>\001\033[0m\002 " if color else "signet> "
    more = "   ...> "
    failed = False

    def fresh():
        host = FolderHost(params)
        return host, _ReplSequence("", None, host, now=time.monotonic()), {"names": {}, "funcs": {}}
    host, seq, known = fresh()
    done, buf = 0, []                 # lines entered so far; the entry being read
    while True:
        try:
            if tty:
                text = input(more if buf else prompt)
            else:
                text = stdin.readline()
                if not text:
                    raise EOFError
                text = text.rstrip("\n")
        except EOFError:
            if tty:
                print()
            if buf:
                try:
                    parse_signals("\n" * done + "\n".join(buf), known=dict(known))
                except ValueError as e:
                    print(e, file=sys.stderr)
                failed = True
            break
        except KeyboardInterrupt:
            print()
            buf = []
            continue
        cmd = text.strip()
        if not buf and cmd.startswith(":"):
            if cmd in (":quit", ":q", ":exit"):
                break
            elif cmd == ":help":
                print(_repl_help())
            elif cmd == ":clear":
                host, seq, known = fresh()
                done = 0
            elif cmd == ":vars":
                ctx = seq._exec.ctx
                for k, (v, w) in ctx["root"].items():
                    shown = "(live)" if isinstance(v, _Live) else f"{v.type} = {_show_value(v)}"
                    print(f"{k}: {shown}")
                for k, fn in ctx.get("funcs", {}).items():
                    print(f"{k}({', '.join(' '.join([*w, n]) for w, n in fn['params'])}): {fn['kind']}")
            else:
                print(f"unknown command {cmd}; try :help", file=sys.stderr)
            continue
        if not cmd and not buf:
            continue
        force = not cmd                                   # a blank line ends an open block, as an error
        if not force:
            buf.append(text)
        code = "\n" * done + "\n".join(buf)
        trial = {"names": dict(known["names"]), "funcs": dict(known["funcs"])}
        try:
            prog = parse_signals(code, known=trial)
        except ValueError as e:
            errs = str(e).splitlines()
            if not force and any(_OPEN_BLOCK.match(m) for m in errs):
                continue                                  # a block still open: read on
            prog = None
            if len(buf) == 1:
                try:                                      # a bare expression prints its value
                    prog = parse_signals("\n" * done + f"echo({text.strip()})", known=trial)
                    prog[-1] = prog[-1][:3] + (None,)
                except ValueError as e2:
                    if errs == [f"line {done + 1}: can't read this line"]:
                        e = e2                            # say why the expression is wrong
            if prog is None:
                print(e, file=sys.stderr)
                failed, done, buf = True, done + len(buf), []
                continue
        try:
            wiring = check_wiring(prog, host.module_ports, os.path.isfile)
            if wiring:
                raise ValueError("\n".join(wiring))
        except ValueError as e:
            print(e, file=sys.stderr)
            failed, done, buf = True, done + len(buf), []
            continue
        done, buf = done + len(buf), []
        seq.prog, seq._gen, seq._watch = prog, seq._exec.block(prog), {}
        seq.status = Status("waiting", "", "", None, [])
        try:
            while True:
                st = seq.step(time.monotonic())
                if st.state != "waiting":
                    break
                time.sleep(0.2)
            if st.state != "broken" and host.wait_all():
                failed = True
        except KeyboardInterrupt:
            st = seq.break_(time.monotonic(), "broken from the keyboard")
        ctx = seq._exec.ctx
        if st.state == "broken":
            print(st.reason, file=sys.stderr)
            failed = True
            ctx["vars"] = ctx["root"]                    # keep only what the entry got as far as making
            trial["names"] = {k: v for k, v in trial["names"].items() if k in known["names"] or k in ctx["root"]}
            trial["funcs"] = {k: v for k, v in trial["funcs"].items() if k in ctx.get("funcs", {})}
        known = trial
    return 1 if failed and not tty else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="signet", description="Run a .signet (or .sg) file in the current folder.")
    ap.add_argument("file", nargs="?", help="the .signet or .sg file")
    ap.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help="a parameter for $NAME")
    ap.add_argument("--check", action="store_true", help="only read the file and report bad lines")
    ap.add_argument("--lineage", metavar="SIG", help="show the chain that made a Signal (name.sig or name!) in this folder, and stop")
    ap.add_argument("--export-helpers", metavar="DIR", help="write the module helpers (Python, Julia, shell, C, C++, Rust, Ada, Fortran, ALGOL 68, Haskell) into DIR and stop")
    ap.add_argument("--connections", action="store_true", help="print the file's connect()s as JSON, without running it, and stop")
    ap.add_argument("--graph", action="store_true", help="print the system as a Graphviz graph, without running it, and stop")
    ap.add_argument("--sgx", action="store_true", help="write the System file FILE.sgx (the wiring, its modules' fingerprints and ports, connections, timing), without running it, and stop")
    ap.add_argument("--sources", action="store_true", help="with --sgx, put each module's source in the System file too")
    ap.add_argument("-q", "--quiet", action="store_true", help="start the REPL without its banner")
    ap.add_argument("--toolchains", action="store_true", help="list the module languages this machine can run or build, and stop")
    ap.add_argument("--version", action="version", version=f"signet {VERSION} ({UPDATED})")
    a = ap.parse_args(argv)
    if os.name == "nt":                # a pipe would otherwise be the ANSI code page
        for f in (sys.stdout, sys.stderr):
            f.reconfigure(encoding="utf-8")
    if a.toolchains:
        for lang, path, ver in toolchains():
            print(f"{lang:<17} {ver or ('?' if path else '-'):<10} {path or 'not found'}")
        return 0
    if a.export_helpers:
        for p in export_helpers(a.export_helpers):
            print(p)
        return 0
    if a.lineage:
        if a.lineage.endswith("!"):              # name! is name.sig, as in code
            a.lineage = a.lineage[:-1] + ".sig"
        if not os.path.isfile(a.lineage):
            print(f"no Signal {_bang(a.lineage)} here", file=sys.stderr)
            return 1
        lines = lineage(os.path.basename(a.lineage), os.path.dirname(a.lineage) or ".")
        print("\n".join(lines))
        return 0 if lines and ", stamp ok" in lines[0] else 1
    params = {}
    for p in a.param:
        name, eq, value = p.partition("=")
        if not eq or not _PARAM_NAME.match(name.strip()):
            print(f"bad --param {p!r}: expected NAME=VALUE", file=sys.stderr)
            return 1
        params[name.strip()] = value
    if not a.file:
        if a.check or a.connections or a.graph or a.sgx:
            ap.error("give a .signet or .sg file")
        return repl(params, quiet=a.quiet)
    try:
        if a.file.lower().endswith(SYSTEM_FILES):        # a System file runs (or checks, graphs) the wiring it holds
            code = read_system(a.file)["wiring"]["code"]
        else:
            with open(a.file, encoding="utf-8") as f:
                code = f.read()
    except OSError as e:
        print(f"can't read {a.file}: {e.strerror}", file=sys.stderr)
        return 1
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    if a.sgx:
        out = os.path.splitext(a.file)[0] + ".sgx"
        try:
            js = json.dumps(write_system(code, os.path.basename(a.file), sources=a.sources), ensure_ascii=False, indent=1)
            with open(out, "w", encoding="utf-8") as f:
                f.write(js + "\n")
        except (ValueError, OSError) as e:
            print(e, file=sys.stderr)
            return 1
        print(out)
        return 0
    if a.connections or a.graph:     # For tools such as visualizer.py, which can't import a binary; or Graphviz
        try:
            c = connections(code, points=True)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        print(graph(c) if a.graph else json.dumps(c))
        return 0
    try:
        host = FolderHost(params)
        ports = read_ports(code) or {}             # a module's own inputs are known names when it is checked
        tree = parse_signals(code, tuple(ports.get("in", {})) if a.check else ())
        wiring = check_wiring(tree, host.module_ports, os.path.isfile)
        if wiring:
            raise ValueError("\n".join(wiring))
        if a.check:
            for w in celerity_warnings(tree, host.module_ports):
                print("signet: " + w, file=sys.stderr)
            print(f"{a.file}: ok")
            return 0
        stem = os.path.splitext(os.path.basename(a.file))[0]
        host.plot_names = {ln["line"]: pg["title"] for pg in plot_pages(plots(code), stem) for ln in pg["lines"]}
        seq = Sequence(code, None, host, now=time.monotonic())
        while True:
            st = seq.step(time.monotonic())
            if st.state != "waiting":
                break
            time.sleep(0.2)      # a wait on a condition, delay(), or a module writing a stream gets here
        if st.state != "broken" and host.wait_all():
            return 1             # wait_all has said why
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    if st.state == "broken":
        print(st.reason, file=sys.stderr)
        return 2 if st.kind == "break" else 1
    return 0


_HELPER_MODULE = None


def __getattr__(name):
    # A module in the same folder as signet.py imports this file rather than the helper package,
    # so `from signet import signals` (and Series, Matrix, Tensor, Tessar, Bus, Quaternion, celerity) is answered with the same helper.
    global _HELPER_MODULE
    if name in ("signals", "Series", "Matrix", "Tensor", "Tessar", "Bus", "Stream", "Quaternion", "celerity"):
        if _HELPER_MODULE is None:
            import types
            _HELPER_MODULE = types.ModuleType("signet_helper")
            exec(compile(_PY_HELPER, "signet_helper", "exec"), _HELPER_MODULE.__dict__)
        return getattr(_HELPER_MODULE, name)
    raise AttributeError(f"module 'signet' has no attribute {name!r}")


parse = parse_signals
sig_hash = _sig_hash
series_parts = _series_parts
is_num = _is_num
Value = _SV
STEM = _STEM


if __name__ == "__main__":
    sys.exit(main())
