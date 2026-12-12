#!/usr/bin/env python3
"""将原生交互练习片段与可选的离线浏览器增强版合成一个 HTML。仅使用自己编写的可信内容。"""
import argparse
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
from learning_store import Problem, write_file


class Check(HTMLParser):
    """Check the authoring contract. Actual CSS and interactions still need browser tests."""
    def __init__(self, preview):
        super().__init__()
        self.preview = preview
        self.action = False
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.preview and tag in ("script form button link meta head html body base iframe frame object embed "
                                    "portal foreignobject").split():
            raise Problem(f"预览片段请移除 <{tag}>，改用原生控件和内嵌样式")
        if self.preview and any(k.startswith("on") for k in attrs):
            raise Problem("预览片段不能依赖事件脚本")
        for key in ("href", "xlink:href", "src", "poster", "srcset"):
            if key in attrs and not (attrs[key] or "").strip().startswith(("data:", "#")):
                raise Problem("请将资源内嵌，并移除外部链接")
        if "id" in attrs:
            ident = attrs["id"]
            if ident in self.ids or ident in ("lff-preview", "lff-full"):
                raise Problem(f"重复或保留的 id {ident}")
            self.ids.add(ident)
        if "hidden" not in attrs and "disabled" not in attrs:
            if tag == "summary" or (tag == "input" and attrs.get("type") in ("checkbox", "radio")):
                self.action = True

    def validate(self, source):
        self.feed(source)
        self.close()
        if re.search(r"""@import\b|url\(\s*['"]?(?!['"\s]|data:|#)""", source, re.I):
            raise Problem("样式资源需要内嵌")
        if self.preview and not self.action:
            raise Problem("预览需要可操作的复选框、单选框或折叠项")


def render(fragment, title, full=None):
    native = Check(True)
    native.validate(fragment)
    preview = f'<div id="lff-preview">{fragment}</div>'
    if full is None:
        return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                f'<title>{escape(title)}</title><body>{preview}</body></html>')
    browser = Check(False)
    browser.validate(full)
    if native.ids & browser.ids:
        raise Problem("预览片段与浏览器版的元素 id 需要分开命名")
    # Keep the full app hidden until its synchronous initialization succeeds.
    layout = re.fullmatch(r'(.*?)(<main\b[^>]*>.*?</main>)\s*(<script>)(.*?)(</script>\s*(?:</body>\s*)?</html>\s*)',
                          full, re.I | re.S)
    if not layout or len(re.findall(r"<script\b", full, re.I)) != 1 or len(re.findall(r"<main\b", full, re.I)) != 1:
        raise Problem("浏览器版需要一个 <main>，紧接一个同步内嵌 <script> 后结束页面")
    head, main, start, logic, end = layout.groups()
    return (head + '<style>#lff-full[hidden],#lff-preview[hidden]{display:none!important}</style>'
            + '<div id="lff-full" hidden>' + main + '</div>' + preview + start + logic
            + '\n;document.getElementById("lff-full").hidden=false;\n'
              'document.getElementById("lff-preview").hidden=true;\n' + end)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", type=Path, required=True, help="原生交互 HTML 片段")
    parser.add_argument("--interactive", type=Path, help="可选的完整离线浏览器页面")
    parser.add_argument("--title", default="动手练习", help="纯预览版标题，增强版沿用原页标题")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    if output.suffix.lower() not in (".htm", ".html") or output in (
            args.preview.resolve(), args.interactive.resolve() if args.interactive else None):
        raise Problem("请指定与输入文件不同的 HTML 输出路径")
    result = render(args.preview.read_text(encoding="utf-8"), args.title,
                    args.interactive.read_text(encoding="utf-8") if args.interactive else None)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_file(output, result, mode=0o644)
    print(output)


if __name__ == "__main__":
    try:
        run()
    except (OSError, UnicodeError, Problem) as exc:
        sys.exit("练习页错误：" + str(exc))
