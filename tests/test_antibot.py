import pytest

from core.antibot import looks_blocked


@pytest.mark.parametrize("html", [
    "<html><head><title>Just a moment...</title></head><body>…</body></html>",
    "<html><head><title>Attention Required! | Cloudflare</title></head></html>",
    "<html><head><title>Access Denied</title></head></html>",
    "<html><body>Checking your browser before accessing example.com</body></html>",
    "<html><body><div id='px-captcha'></div></body></html>",
])
def test_blocked_pages(html):
    assert looks_blocked(html)


def test_normal_pages_are_not_blocked():
    assert not looks_blocked("<html><head><title>活動列表</title></head><body>研討會</body></html>")
    assert not looks_blocked("")
    assert not looks_blocked(None)
    # 大型正常頁面即使內文提到關鍵字也不算被擋
    big = "<html><head><title>Blog</title></head><body>" + "x" * 70_000 + "checking your browser</body></html>"
    assert not looks_blocked(big)
