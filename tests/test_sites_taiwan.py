"""台灣六個網站：用站方真實頁面（tests/fixtures/<site>/）驗證 parser 與整段 scrape 流程。"""
import asyncio
from datetime import date

import pytest

from SeminarScraper.sites import bmes, dcb, taiwanbio, tche, tmhima, trpma
from SeminarScraper.sites.base import SourceError
from tests.helpers import StaticFetcher, fixture

D = date
BLANK = "<html><body><p>維護中</p></body></html>"


def run(coro):
    return asyncio.run(coro)


# =============================== BMES ===============================
BMES_URL = "https://www.bmes.org.tw/seminar.php"
BMES_SHOW = "https://www.bmes.org.tw/seminar_show.php?id="


def test_bmes_parse_list():
    items = bmes.parse_list(fixture("bmes", "list"), BMES_URL)
    assert len(items) == 23
    first = items[0]
    assert first.title == "2026臨床工程研討會-手術室儀器安全管理" and first.link == BMES_SHOW + "494"
    assert first.start == D(2026, 12, 23) and first.end is None and "國泰綜合醫院" in first.location
    multi = next(i for i in items if i.link.endswith("id=483"))
    assert (multi.start, multi.end) == (D(2026, 11, 20), D(2026, 11, 22)) and multi.title.endswith("...")


def test_bmes_parse_detail_gcbme():
    d = bmes.parse_detail(fixture("bmes", "detail_491"), "x")
    assert d.title == "2026 GCBME 臨床工程論壇（學分核定）"
    assert d.organizer == "臺北醫學大學、中華民國生物醫學工程學會"
    assert d.start == D(2026, 11, 21) and d.end is None and d.location == "臺北醫學大學雙和校區"
    assert "學分" in d.description


def test_bmes_parse_detail_reads_roc_registration_deadline():
    d = bmes.parse_detail(fixture("bmes", "detail_494"), "x")
    assert d.reg_end == D(2026, 12, 18)                      # 「115年12月18日」民國年
    assert "報名方式" in d.description and not d.description.startswith("4.")   # 編號已去除


def test_bmes_scrape_filters_old_events_and_keeps_list_info_on_detail_failure():
    f = StaticFetcher({
        BMES_URL: fixture("bmes", "list"),
        BMES_SHOW + "494": fixture("bmes", "detail_494"),
        BMES_SHOW + "491": fixture("bmes", "detail_491"),
    })
    out = run(bmes.scrape(f, BMES_URL))
    assert len(out) == 10                                    # 只有 2026-11-12（今天-30天）以後的活動
    assert out[0].title == "2026臨床工程研討會-手術室儀器安全管理" and out[0].reg_end == D(2026, 12, 18)
    assert out[0].organizer == "中華民國生物醫學工程學會、國泰綜合醫院"
    gcbme = next(s for s in out if s.link.endswith("id=491"))
    assert gcbme.title == "2026 GCBME 臨床工程論壇（學分核定）"        # 用詳情頁的完整標題
    no_detail = next(s for s in out if s.link.endswith("id=490"))
    assert no_detail.start is not None and no_detail.organizer == ""   # 詳情頁失敗：保留列表資訊
    assert len(f.requested) == 11                            # 1 份列表 + 10 份詳情，且不會再翻下一頁


def test_bmes_layout_change_raises():
    with pytest.raises(SourceError):
        bmes.parse_list(BLANK, BMES_URL)
    with pytest.raises(SourceError):
        bmes.parse_detail(BLANK, BMES_URL)


# =============================== DCB ===============================
DCB_URL = "https://www.dcb.org.tw/post_categories/2"


def test_dcb_parse_list_dates_are_posting_dates():
    items = dcb.parse_list(fixture("dcb", "list"), DCB_URL)
    assert len(items) == 10
    assert items[0].link == "https://www.dcb.org.tw/posts/1217" and items[0].posted == D(2026, 11, 10)


def test_dcb_parse_detail_labels_with_fullwidth_bar():
    d = dcb.parse_detail(fixture("dcb", "detail_1194"), "x")            # 「日期｜2026 年 8 月 4 日（星期二）」
    assert d.start == D(2026, 8, 4) and d.location == "生技中心 E249 會議室"
    assert d.title.startswith("【DCB造山講座】")


def test_dcb_parse_detail_plain_colon_and_organizer():
    d = dcb.parse_detail(fixture("dcb", "detail_forum"), "x")           # 「日期：2026年5月8日（五）」
    assert d.start == D(2026, 5, 8) and d.organizer == "中央研究院生醫轉譯研究中心"
    assert d.location.startswith("國家生技研究園區 C212")
    assert not d.description.startswith("報名連結")                      # 按鈕文字不算描述


def test_dcb_scrape_uses_event_date_not_posting_date():
    items = dcb.parse_list(fixture("dcb", "list"), DCB_URL)
    f = StaticFetcher({DCB_URL: fixture("dcb", "list"),
                       "https://www.dcb.org.tw/posts/1194": fixture("dcb", "detail_1194")}, today=D(2026, 8, 1))
    out = run(dcb.scrape(f, DCB_URL))
    assert len(out) == len(items)
    spotlight = next(s for s in out if s.link.endswith("/1194"))
    assert spotlight.start == D(2026, 8, 4)
    others = [s for s in out if not s.link.endswith("/1194")]
    assert all(s.start is None for s in others)              # 詳情頁讀不到時寧可留空，不拿發佈日充數


def test_dcb_layout_change_raises():
    with pytest.raises(SourceError):
        dcb.parse_list(BLANK, DCB_URL)


# =============================== Taiwan BIO ===============================
TB_URL = "https://taiwanbio.org.tw/zhtw/news/list"


def test_taiwanbio_event_filter_and_title_dates():
    items = {i.title: i for i in taiwanbio.parse_list(fixture("taiwanbio", "list"), TB_URL)}
    assert len(items) == 10
    events = [t for t in items if taiwanbio.looks_like_event(t)]
    assert len(events) == 6
    assert not any("當選公告" in t or "生協動態" in t or "選舉公告" in t for t in events)
    forum = next(i for t, i in items.items() if "12/17 東京" in t)
    assert taiwanbio.title_dates(forum.title, forum.posted) == (D(2026, 12, 17), None)     # 月日 + 發佈日推年
    full = next(i for t, i in items.items() if "2026.12.15(二)" in t)
    assert taiwanbio.title_dates(full.title, full.posted) == (D(2026, 12, 15), None)


def test_taiwanbio_parse_detail_variants():
    a = taiwanbio.parse_detail(fixture("taiwanbio", "detail_616"), "x")       # 「活動時間：2026/11/25 (三) 14:00 - 16:30」
    assert a.start == D(2026, 11, 25) and a.location.startswith("台北生技園區會議室3")
    b = taiwanbio.parse_detail(fixture("taiwanbio", "detail_forum"), "x")     # <br> 分行、前面有「•」
    assert b.start == D(2026, 8, 13) and b.location.startswith("台大醫院國際會議中心")
    c = taiwanbio.parse_detail(fixture("taiwanbio", "detail_trade"), "x")     # 「時間：2026/09/03 (四) 14：30-16：00」
    assert c.start == D(2026, 9, 3) and c.organizer == "社團法人台灣生物產業發展協會"


def test_taiwanbio_scrape():
    items = {i.title: i for i in taiwanbio.parse_list(fixture("taiwanbio", "list"), TB_URL)}
    link_616 = next(i.link for t, i in items.items() if "11/25 製藥工業" in t)
    f = StaticFetcher({TB_URL: fixture("taiwanbio", "list"), link_616: fixture("taiwanbio", "detail_616")})
    out = run(taiwanbio.scrape(f, TB_URL))
    assert len(out) == 6
    full = next(s for s in out if s.link == link_616)
    assert full.start == D(2026, 11, 25) and full.location.startswith("台北生技園區")
    no_detail = next(s for s in out if "10/15" in s.title)
    assert no_detail.start == D(2026, 10, 15)                # 詳情頁失敗：用標題的月日 + 發佈日推算


def test_taiwanbio_layout_change_raises():
    with pytest.raises(SourceError):
        taiwanbio.parse_list(BLANK, TB_URL)


# =============================== TCHE ===============================
TCHE_URL = "https://www.tche.org.tw/newUI/D1/D10001.aspx"
TCHE_DETAIL = "https://www.tche.org.tw/newUI/D1/D100011.aspx?actid=8DF43C0ED1FAE21"


def test_tche_parse_list_uses_header_names():
    (item,) = tche.parse_list(fixture("tche", "list"), TCHE_URL)
    assert item.title == "醫療品質改善實務分享研討會" and item.link == TCHE_DETAIL
    assert item.start == D(2026, 12, 23) and item.end is None
    assert item.organizer.startswith("社團法人台灣醫務管理學會") and "阮綜合醫院" in item.location


def test_tche_parse_detail_registration_deadline_and_description():
    d = tche.parse_detail(fixture("tche", "detail"), TCHE_DETAIL)
    assert d.start == D(2026, 12, 23) and d.reg_end == D(2026, 12, 16)       # 「網路報名截止日期」
    assert d.description.startswith("醫療品質與病人安全")


def test_tche_scrape():
    f = StaticFetcher({TCHE_URL: fixture("tche", "list"), TCHE_DETAIL: fixture("tche", "detail")})
    (s,) = run(tche.scrape(f, TCHE_URL))
    assert (s.start, s.reg_end, s.link) == (D(2026, 12, 23), D(2026, 12, 16), TCHE_DETAIL)
    assert s.organizer.startswith("社團法人台灣醫務管理學會")


def test_tche_layout_change_raises():
    with pytest.raises(SourceError):
        tche.parse_list(BLANK, TCHE_URL)
    with pytest.raises(SourceError):
        tche.parse_detail(BLANK, TCHE_URL)


# =============================== TMHIMA ===============================
TM_URL = "https://www.tmhima.org.tw/publicUI/D/D102.aspx"


def test_tmhima_parse_list_reads_every_row_and_registration_dates():
    page = tmhima.parse_list(fixture("tmhima", "list"))
    assert len(page.entries) == 12                          # row1 與 alt 兩種列都要抓
    titles = [e.title for e in page.entries]
    assert "115年度高階疾病分類師共識營" in titles               # 這筆在 class="alt" 的列
    first = page.entries[0]
    assert (first.reg_start, first.reg_end) == (D(2026, 11, 26), D(2026, 12, 25))
    assert first.target.endswith("$link_actname")
    assert "ctl00$ContentPlaceHolder1$HiddenSQL_1" in page.fields and page.fields["__VIEWSTATE"]


def test_tmhima_parse_detail():
    d = tmhima.parse_detail(fixture("tmhima", "detail_bi"), TM_URL)
    assert d.title == "115年度BI於疾病分類的應用研討會(基礎實體教學)"
    assert d.start == D(2026, 9, 18) and d.location == "台大醫院西址第七講堂旁電腦教室"
    assert (d.reg_start, d.reg_end) == (D(2026, 8, 6), D(2026, 9, 4))
    assert d.link == "https://www.tmhima.org.tw/publicUI/D/D10203.aspx?actid=8DEF3D5588F2F7E053"
    assert d.description.startswith("課程說明") and "會員注意事項" not in d.description
    forum = tmhima.parse_detail(fixture("tmhima", "detail_forum"), TM_URL)
    assert forum.start == D(2026, 11, 9) and forum.description == ""        # 只有注意事項，沒有活動介紹


def test_tmhima_scrape_posts_hidden_fields_and_keeps_rows_when_detail_fails():
    page = tmhima.parse_list(fixture("tmhima", "list"))
    f = StaticFetcher(
        {TM_URL: fixture("tmhima", "list")},
        posts={(TM_URL, page.entries[0].target): fixture("tmhima", "detail_bi")},
    )
    out = run(tmhima.scrape(f, TM_URL))
    assert len(out) == 12
    assert out[0].start == D(2026, 9, 18) and out[0].link.endswith("actid=8DEF3D5588F2F7E053")
    assert out[1].start is None and out[1].reg_end == D(2026, 12, 6) and out[1].link == TM_URL   # 保留列表上的報名日期
    sent = f.post_data[0]
    assert sent["__EVENTTARGET"] == page.entries[0].target and sent["__VIEWSTATE"]
    assert "ctl00$ContentPlaceHolder1$HiddenSQL_1" in sent


def test_tmhima_all_details_failing_raises():
    f = StaticFetcher({TM_URL: fixture("tmhima", "list")})
    with pytest.raises(SourceError):
        run(tmhima.scrape(f, TM_URL))


def test_tmhima_layout_change_raises():
    with pytest.raises(SourceError):
        tmhima.parse_list(BLANK)
    with pytest.raises(SourceError):
        tmhima.parse_detail(BLANK, TM_URL)


# =============================== TRPMA ===============================
TR_URL = "https://trpma.org.tw/cmn/events"
TR_EVENT = "https://trpma.org.tw/cmn/events/event_"


def test_trpma_parse_list_handles_icon_column_and_zero_width_dates():
    items = trpma.parse_list(fixture("trpma", "list"), TR_URL)
    assert len(items) == 10
    first = items[0]
    assert first.start == D(2026, 12, 4) and first.link == TR_EVENT + "455"       # 日期中間有零寬空白
    assert first.organizer.endswith("(TRPMA)") and "TRPMA會所演講廳" in first.location


def test_trpma_parse_detail():
    d = trpma.parse_detail(fixture("trpma", "detail_454"), "x")
    assert d.start == D(2026, 11, 30) and "食品藥物管理署" in d.organizer
    assert d.description.startswith("有樂試已成功獲得1200位民眾支持")
    forum = trpma.parse_detail(fixture("trpma", "detail_453"), "x")
    assert forum.start == D(2026, 10, 13) and forum.location.startswith("集思仁杭國際會議廳")


def test_trpma_scrape_only_fetches_recent_events():
    f = StaticFetcher({TR_URL: fixture("trpma", "list"),
                       TR_EVENT + "454": fixture("trpma", "detail_454")})
    out = run(trpma.scrape(f, TR_URL))
    assert [s.start for s in out] == [D(2026, 12, 4), D(2026, 11, 30)]
    assert out[1].description.startswith("有樂試") and out[0].description == ""    # 455 詳情頁失敗仍保留
    assert len(f.requested) == 3                              # 列表 + 2 份詳情；其餘活動已早於 cutoff


def test_trpma_layout_change_raises():
    with pytest.raises(SourceError):
        trpma.parse_list(BLANK, TR_URL)
    with pytest.raises(SourceError, match="欄位"):
        trpma.parse_list("<table class='table-striped'><tr><th>X</th></tr></table>", TR_URL)
