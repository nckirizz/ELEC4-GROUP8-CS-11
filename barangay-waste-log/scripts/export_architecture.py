"""Save the Architecture page as one standalone file:  python -m scripts.export_architecture
Writes docs/architecture.html (styles inlined, no menu), so it opens without the server."""
import re
from pathlib import Path

from app import create_app

ROOT = Path(__file__).resolve().parent.parent


def main():
    client = create_app(db_path=":memory:", seed=False).test_client()
    html = client.get("/architecture").get_data(as_text=True)
    css = (ROOT / "static" / "app.css").read_text(encoding="utf-8")
    html = html.replace('<link rel="stylesheet" href="/static/app.css">', f"<style>\n{css}\n</style>")
    html = re.sub(r'<header class="site-nav">.*?</header>\s*<script>.*?</script>', "", html, flags=re.S)
    (ROOT / "docs" / "architecture.html").write_text(html, encoding="utf-8")
    print("wrote docs/architecture.html")


if __name__ == "__main__":
    main()
