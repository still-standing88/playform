"""Import and export podcast subscriptions using the OPML outline format."""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET


def import_opml(path: str) -> list[dict[str, str]]:
    """Read feed URL and display title from OPML RSS outlines."""
    root = ET.parse(path).getroot()
    subscriptions = []
    seen = set()
    for outline in root.iter():
        if outline.tag.rsplit("}", 1)[-1].lower() != "outline":
            continue
        url = (outline.get("xmlUrl") or outline.get("xmlurl") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        title = (outline.get("title") or outline.get("text") or "").strip()
        subscriptions.append({"url": url, "title": title})
    return subscriptions


def export_opml(path: str, subscriptions) -> None:
    """Write subscriptions as a standards compatible OPML 2.0 document."""
    root = ET.Element("opml", version="2.0")
    head = ET.SubElement(root, "head")
    ET.SubElement(head, "title").text = "PlayForm Podcasts"
    body = ET.SubElement(root, "body")
    for subscription in subscriptions:
        url = subscription["url"]
        title = subscription.get("title") or url
        ET.SubElement(body, "outline", {
            "type": "rss", "text": title, "title": title, "xmlUrl": url
        })
    tree = ET.ElementTree(root)
    if hasattr(ET, "indent"):
        ET.indent(tree, space="  ")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tree.write(path, encoding="utf-8", xml_declaration=True)
