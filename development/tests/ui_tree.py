"""Print the widget/layout tree of a Qt Designer .ui file: python3 ui_tree.py file.ui"""
import sys
import xml.etree.ElementTree as ET


def prop(node, name):
    p = node.find(f"./property[@name='{name}']")
    if p is None or not len(p):
        return None
    child = p[0]
    if child.tag in ("string", "bool", "number", "enum"):
        return (child.text or "").strip()
    return None


def walk(node, depth, place=""):
    if node.tag in ("widget", "layout"):
        bits = [node.get("class", ""), node.get("name", ""), place]
        for key in ("text", "title", "prefix", "suffix", "visible", "checked", "orientation"):
            value = prop(node, key)
            if value:
                bits.append(f"{key}={value[:40]!r}")
        for attribute in ("columnstretch", "rowstretch", "stretch"):
            if node.get(attribute):
                bits.append(f"{attribute}={node.get(attribute)}")
        tab = node.find("./attribute[@name='title']/string")
        if tab is not None:
            bits.append(f"tab={tab.text!r}")
        if node.get("class") in ("QMenu", "QMenuBar", "QAction"):
            if node.get("class") == "QMenu":
                print("  " * depth + " ".join(b for b in bits if b))
            return
        print("  " * depth + " ".join(b for b in bits if b))
        depth += 1
        place = ""
    for child in node:
        if child.tag == "item":
            at = " ".join(f"{k[:3]}{v}" for k, v in child.attrib.items() if k != "alignment")
            for inner in child:
                walk(inner, depth, f"[{at}]" if at else "")
        elif child.tag in ("widget", "layout"):
            walk(child, depth, place)


root = ET.parse(sys.argv[1]).getroot()
walk(root.find("widget"), 0)
