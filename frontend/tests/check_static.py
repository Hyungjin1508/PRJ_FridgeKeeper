"""표준 라이브러리만 사용하는 정적 검사. 파일 생성·HTTP 요청·서비스 실행 없음."""
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "login.html", "register.html")
JS = ("api.js", "auth.js", "app.js")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.stack = []
        self.refs = []
        self.labels = []
        self.descriptions = []
        self.lang = None
        self.viewport = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "html":
            self.lang = values.get("lang")
        if tag == "meta" and values.get("name") == "viewport":
            self.viewport = True
        if "id" in values:
            assert values["id"] not in self.ids, "중복 ID"
            self.ids.add(values["id"])
        assert not any(name.startswith("on") for name in values), "인라인 이벤트"
        assert "style" not in values, "인라인 CSS"
        if tag == "script":
            assert values.get("src"), "인라인 스크립트"
            assert "defer" in values, "동기 스크립트"
        if tag == "style":
            raise AssertionError("인라인 style 요소")
        if tag == "label" and "for" in values:
            self.labels.append(values["for"])
        for attr in ("aria-describedby", "aria-labelledby"):
            self.descriptions.extend(values.get(attr, "").split())
        for attr in ("src", "href"):
            if values.get(attr):
                self.refs.append(values[attr])
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        assert tag not in VOID, "void 닫기 태그"
        assert self.stack and self.stack.pop() == tag, "태그 중첩 오류: " + tag


def main():
    for name in PAGES:
        page = Page()
        page.feed((ROOT / name).read_text())
        assert not page.stack, "닫히지 않은 태그"
        assert page.lang == "ko" and page.viewport, "한글/viewport 누락"
        assert set(page.labels + page.descriptions) <= page.ids, "레이블/ARIA 참조 없음"
        for reference in page.refs:
            parts = urlsplit(reference)
            assert not parts.scheme and not parts.netloc, "외부 의존성"
            target = ROOT / (parts.path.lstrip("/") or "index.html")
            assert target.is_file(), "로컬 파일 없음: " + str(target)
            if target.suffix == ".svg" and parts.fragment:
                svg = ET.parse(target)
                assert parts.fragment in {node.get("id") for node in svg.iter()}, "SVG 심볼 없음"
        print("HTML 구조·로컬 참조 통과:", name)
    for name in JS:
        source = (ROOT / name).read_text()
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "document.cookie", "localStorage", "sessionStorage", "127.0.0.1", "8015", "8016", "task-add.php", "tasks-list.php"):
            assert forbidden not in source, "금지 패턴: " + name
        assert not re.search(r"\beval\s*\(", source)
        print("안전한 출력·상대 경로 검사 통과:", name)
    css = (ROOT / "styles.css").read_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert css.count("{") == css.count("}") and css.count("(") == css.count(")"), "CSS 괄호"
    assert "@media" in css and "prefers-reduced-motion" in css
    assert "@import" not in css and "https://" not in css, "외부 CSS 의존성"
    for path in (ROOT / "assets").glob("*.svg"):
        ET.parse(path)
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "FROM nginx:alpine" in dockerfile and "EXPOSE 80" in dockerfile
    assert not re.search(r"COPY\s+\.\s", dockerfile), "전체 폴더 복사"
    copied = []
    for line in dockerfile.splitlines():
        if line.startswith("COPY "):
            copied.extend(line.split()[1:-1])
    assert all((ROOT / name).is_file() for name in copied)
    assert not any("backup" in name or "tests/" in name or name.startswith(".env") for name in copied)
    config = (ROOT / "nginx.conf").read_text()
    assert "location / { return 404; }" in config and "Content-Security-Policy" in config
    print("CSS/SVG 구조·Docker 복사 범위·Nginx 공개 경로 정적 검사 통과")


if __name__ == "__main__":
    main()
