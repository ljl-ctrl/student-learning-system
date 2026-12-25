"""Render report mathematics as static, browser-native MathML."""

import html
import logging
import re
from xml.etree import ElementTree

from latex2mathml.converter import convert
from pylatexenc.latexwalker import LatexWalker, LatexWalkerError

logger = logging.getLogger(__name__)

_NAMESPACE = "{http://www.w3.org/1998/Math/MathML}"
_ELEMENTS = set("math mrow mi mn mo mtext mspace mfrac msqrt mroot msub msup msubsup "
                "munder mover munderover mtable mtr mtd mstyle mphantom menclose mpadded "
                "mmultiscripts mprescripts none mfenced".split())
_ATTRIBUTES = set("display mathvariant mathsize mathcolor mathbackground stretchy fence form "
                  "separator lspace rspace minsize maxsize symmetric largeop movablelimits "
                  "accent accentunder linethickness bevelled width height depth rowalign columnalign "
                  "rowspacing columnspacing rowspan columnspan displaystyle scriptlevel notation "
                  "open close separators align columnlines rowlines frame".split())
_DELIMITED = re.compile(r"(?<!\\)\$\$(.*?)\$\$|(?<!\\)\$([^$\n]+)\$|\\\((.*?)\\\)|\\\[(.*?)\\\]", re.DOTALL)
_TOKEN = re.compile(r"\\[A-Za-z]+|[A-Za-z0-9Α-ω)](?=[_^])|"
                    r"(?<![A-Za-z0-9_])[a-z][1-9][0-9]?(?![A-Za-z0-9_])|"
                    r"(?<![A-Za-z0-9_])[A-F]{1,4}[1-9][0-9]?(?![A-Za-z0-9_])")
_SCRIPT = re.compile(r"(?:[+-]?\d+(?:\.\d+)?|[A-Za-zΑ-ω](?![A-Za-z0-9_]))")


def _safe_mathml(element):
    if not element.tag.startswith(_NAMESPACE):
        raise ValueError("Unexpected math element namespace")
    tag = element.tag.removeprefix(_NAMESPACE)
    if tag not in _ELEMENTS:
        raise ValueError("Unexpected math element")
    attrs = ''.join(f' {key}="{html.escape(value, quote=True)}"'
                    for key, value in element.attrib.items() if key in _ATTRIBUTES)
    if tag == "math":
        attrs += ' xmlns="http://www.w3.org/1998/Math/MathML"'
    content = html.escape(element.text or "", quote=True)
    for child in element:
        content += _safe_mathml(child) + html.escape(child.tail or "", quote=True)
    return f"<{tag}{attrs}>{content}</{tag}>"


def _math(formula):
    # The converter supports nested roots, fractions, limits and scripts. Restrict
    # its result to mathematical elements/attributes before embedding user text.
    try:
        return _safe_mathml(ElementTree.fromstring(convert(formula, display="inline")))
    except (ValueError, ElementTree.ParseError, IndexError, KeyError, TypeError, RecursionError):
        return html.escape(formula, quote=True)
    except Exception:
        # Unsupported or incomplete TeX should remain readable and never prevent
        # an otherwise valid student report from rendering.
        return html.escape(formula, quote=True)


def _script_fragment(text, start):
    """Read one base and its attached scripts without consuming adjacent prose."""
    end = start + 1
    parts = [text[start]]
    while end < len(text) and text[end] in "_^":
        operator = text[end]
        shift = end + 1
        if shift < len(text) and text[shift] == "{":
            depth = 1
            stop = shift + 1
            while stop < len(text) and depth:
                depth += (text[stop] == "{") - (text[stop] == "}")
                stop += 1
            if depth:
                break
            parts.append(operator + text[shift:stop])
            end = stop
        elif match := _SCRIPT.match(text, shift):
            parts.append(operator + "{" + match[0] + "}")
            end = match.end()
        else:
            break
    return "".join(parts), end


def _plain(text):
    parts = []
    position = 0
    while match := _TOKEN.search(text, position):
        start, end = match.span()
        parts.append(html.escape(text[position:start], quote=True))
        token = match[0]
        formula = token
        if token.startswith("\\"):
            try:
                _, _, length = LatexWalker(text).get_latex_nodes(pos=start, read_max_nodes=1)
                end = max(end, start + length)
                formula = text[start:end]
            except (LatexWalkerError, ValueError, IndexError) as exc:
                logger.debug("Skipping malformed LaTeX token at pos %s: %s", start, exc)
        elif len(token) == 1:
            formula, end = _script_fragment(text, start)
            if end == start + 1:
                parts.append(html.escape(token, quote=True))
                position = end
                continue
        else:
            # Common classroom shorthand such as k1, k2 and AF2 denotes indexed
            # variables/vertices; keep the preceding geometry label intact.
            base, digits = re.fullmatch(r"([A-Za-z]+)(\d+)", token).groups()
            formula = base + "_{" + digits + "}"
        parts.append(_math(formula))
        position = end
    parts.append(html.escape(text[position:], quote=True))
    return "".join(parts)


def format_rich_text(value):
    """Escape prose and render delimited TeX as well as bare mathematical notation."""
    value = "" if value is None else str(value)
    parts = []
    position = 0
    for match in _DELIMITED.finditer(value):
        parts.append(_plain(value[position:match.start()]))
        formula = next(item for item in match.groups() if item is not None)
        parts.append(_math(formula))
        position = match.end()
    parts.append(_plain(value[position:]))
    return "".join(parts)
