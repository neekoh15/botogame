"""Minimal DOM, enough for the game's server-rendered fragments. Shared by the HTML readers."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

_VOID_TAGS = frozenset({"br", "img", "input", "hr", "meta", "link", "area", "base", "col", "wbr"})


@dataclass
class Node:
    tag: str
    attrs: dict[str, str | None] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)
    text: str = ""

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def walk(self) -> Iterator["Node"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def find_all(self, tag: str, css_class: str | None = None) -> list["Node"]:
        return [
            n for n in self.walk() if n.tag == tag and (css_class is None or css_class in n.classes)
        ]

    def find_by_id(self, node_id: str) -> "Node | None":
        return next((n for n in self.walk() if n.attrs.get("id") == node_id), None)

    def all_text(self) -> str:
        return "".join(n.text for n in self.walk()).strip()

    def int_attr(self, name: str) -> int | None:
        try:
            return int(self.attrs.get(name) or "")
        except ValueError:
            return None


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, dict(attrs))
        self._stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._stack) - 1, 0, -1):
            if self._stack[i].tag == tag:
                del self._stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].text += data


def parse_html(html: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    return builder.root
