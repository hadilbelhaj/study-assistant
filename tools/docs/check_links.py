"""Check rendered links, fragments, assets and local Markdown links offline."""

import argparse
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown import markdown

ROOT = Path(__file__).resolve().parents[2]


class Links(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.refs = []
        self.anchors = set()
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and key in {"href", "src"}:
                self.refs.append(value)
            elif value and (key == "id" or (tag == "a" and key == "name")):
                self.anchors.add(value)


def read(path):
    text = path.read_text(encoding="utf8")
    if path.suffix == ".md":
        # GitHub keeps both spaces around removed punctuation as two dashes.
        options = {}
        if path.is_relative_to(ROOT / "evaluation"):
            options["toc"] = {
                "slugify": lambda value, sep: re.sub(r"[^\w -]", "", value.lower()).replace(
                    " ", sep
                )
            }
        text = markdown(
            text, extensions=["fenced_code", "tables", "toc"], extension_configs=options
        )
    return Links(text)


def check(base, files):
    errors = []
    documents = {path: read(path) for path in files}
    count = 0
    for page, data in documents.items():
        for ref in data.refs:
            url = urlsplit(ref)
            if url.scheme or url.netloc:
                continue
            count += 1
            dest = unquote(url.path)
            origin = base if dest.startswith("/") else page.parent
            target = (origin / dest.lstrip("/")).resolve() if dest else page
            if target.is_dir():
                target = target / ("README.md" if page.suffix == ".md" else "index.html")
            if not target.is_relative_to(base) or not target.is_file():
                errors.append(f"{page.relative_to(base)}: missing {ref}")
            elif url.fragment and target in documents:
                if unquote(url.fragment) not in documents[target].anchors:
                    errors.append(f"{page.relative_to(base)}: missing anchor {ref}")
    print(f"Checked {count} internal references in {len(documents)} pages under {base.name}.")
    return errors


def check_workflow(site):
    """Check the shared inline SVG as well as its standalone GitHub source."""
    svg = (ROOT / "public/workflow.svg").read_text(encoding="utf8").strip()
    errors = []
    for route in ("index.html", "explanation/architecture/index.html"):
        page = site / route
        if not page.is_file() or svg not in page.read_text(encoding="utf8"):
            errors.append(f"{route}: missing or stale inline workflow")
    if "](public/workflow.svg)" not in (ROOT / "README.md").read_text(encoding="utf8"):
        errors.append("README.md: missing workflow link")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    args = parser.parse_args()
    site = args.site.resolve()
    if not (site / "index.html").is_file():
        parser.error("Build the site first.")
    sources = [ROOT / "README.md", ROOT / "documentation/index.html"]
    sources.extend((ROOT / "docs").rglob("*.md"))
    sources.extend(
        path
        for path in (ROOT / "evaluation").rglob("*.md")
        if not set(path.parts).intersection({"runs", "results", "local"})
    )
    errors = check(ROOT, sources)
    errors.extend(check(site, site.rglob("*.html")))
    errors.extend(check_workflow(site))
    content = ROOT / "src/content/docs"
    pages = [*content.rglob("*.md"), *content.rglob("*.mdx")]
    for page in pages:
        route = page.relative_to(content).with_suffix("")
        output = site / (route.parent if route.name == "index" else route) / "index.html"
        if not output.is_file():
            errors.append(f"Missing generated route for {page.name}")
    for page in [ROOT / "README.md", ROOT / "docs/STYLE.md", *pages]:
        if not re.search(r"Last verified · \d{4}-\d{2}-\d{2}\s*$", page.read_text(encoding="utf8")):
            errors.append(f"{page.name}: missing verification date")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
