from datetime import date

from snapinsight.leads import delivery, export
from snapinsight.leads.companies_house import CompaniesHouseClient
from snapinsight.leads.postcodes import postcode_area
from snapinsight.leads.sic import primary_sector, sector_for_code


def test_sic_sections():
    assert sector_for_code("62012") == "Tech, media & communications"
    assert sector_for_code("41202") == "Construction"
    assert sector_for_code("99999") == "Dormant company"
    assert sector_for_code("") == "Not stated"
    assert primary_sector(["69201", "62012"]) == "Professional & scientific services"


def test_postcode_area():
    assert postcode_area("rg1 2ab") == "RG"
    assert postcode_area("B15 2TT") == "B"
    assert postcode_area("SW1A 1AA") == "SW"
    assert postcode_area("EC1A 1BB") == "EC"
    assert postcode_area("not a postcode") == ""
    assert postcode_area(None) == ""


def _item(number, created="2026-11-25", sic=("62012",), postcode="RG1 2AB"):
    return {"company_number": number, "company_name": f"CO {number} LTD", "company_type": "ltd",
            "date_of_creation": created, "sic_codes": list(sic),
            "registered_office_address": {"address_line_1": "1 St", "locality": "Reading", "postal_code": postcode}}


def test_clean_dedupes_and_sorts_newest_first():
    leads = export.clean([_item("1", "2026-11-24"), _item("2", "2026-11-26"), _item("1", "2026-11-24")])
    assert [l.company_number for l in leads] == ["2", "1"]
    assert leads[0].area_name == "Reading"
    assert leads[0].company_type == "Private limited company"


def test_summary_excludes_dormant_from_sector_counts():
    leads = export.clean([_item("1"), _item("2", sic=("99999",)), _item("3", sic=("41202",), postcode="M1 1AA")])
    s = export.summarise(leads)
    assert s["total"] == 3 and s["trading"] == 2
    assert dict(s["top_sectors"]) == {"Tech, media & communications": 1, "Construction": 1}
    assert ("RG (Reading)", 1) in s["top_areas"]


def test_week_range_is_seven_days_ending_yesterday():
    start, end = export.week_range(date(2026, 11, 30))
    assert (start, end) == (date(2026, 11, 23), date(2026, 11, 29))
    assert export.week_label(end) == "2026-W48"


def test_csv_written(tmp_path):
    path = export.write_csv(export.clean([_item("1")]), tmp_path / "x.csv")
    text = path.read_text(encoding="utf-8-sig")
    assert text.splitlines()[0].startswith("company_number,company_name")
    assert "RG1 2AB" in text


class _Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body or {}, ""

    def json(self):
        return self._body


class _Session:
    def __init__(self, responses):
        self.responses, self.calls, self.auth = list(responses), [], None

    def get(self, url, params=None, **kw):
        self.calls.append(params)
        return self.responses.pop(0)


def test_client_paginates_and_retries(monkeypatch):
    import snapinsight.leads.companies_house as ch
    monkeypatch.setattr(ch, "PAGE_SIZE", 2)
    session = _Session([
        _Resp(429),
        _Resp(200, {"items": [_item("1"), _item("2")]}),
        _Resp(200, {"items": [_item("3")]}),
    ])
    client = CompaniesHouseClient("key", session=session, sleep=lambda s: None)
    got = list(client.incorporated_between(date(2026, 11, 23), date(2026, 11, 23)))
    assert [g["company_number"] for g in got] == ["1", "2", "3"]
    assert session.auth == ("key", "")
    assert session.calls[-1]["start_index"] == 2
    assert session.calls[-1]["incorporated_from"] == session.calls[-1]["incorporated_to"] == "2026-11-23"


def test_client_asks_one_day_at_a_time():
    session = _Session([_Resp(200, {"items": [_item(str(i))]}) for i in range(3)])
    client = CompaniesHouseClient("key", session=session, sleep=lambda s: None)
    got = list(client.incorporated_between(date(2026, 11, 27), date(2026, 11, 29)))
    assert len(got) == 3
    assert [c["incorporated_from"] for c in session.calls] == ["2026-11-27", "2026-11-28", "2026-11-29"]


def _sub(id_, status, price="price_A", email="a@x.com", name="Ann"):
    return {"id": id_, "status": status, "items": {"data": [{"price": {"id": price}}]},
            "customer": {"email": email, "name": name}}


def test_subscriber_entitlement():
    assert delivery.is_entitled(_sub("s1", "active"), set())
    assert delivery.is_entitled(_sub("s1", "trialing"), {"price_A"})
    assert not delivery.is_entitled(_sub("s1", "canceled"), set())
    assert not delivery.is_entitled(_sub("s1", "incomplete_expired"), set())
    assert not delivery.is_entitled(_sub("s1", "active", price="price_B"), {"price_A"})


def test_fetch_subscribers_follows_pages():
    class S:
        def __init__(self):
            self.calls = []

        def get(self, url, params=None, auth=None, timeout=None):
            self.calls.append(dict(params))
            if len(self.calls) == 1:
                body = {"data": [_sub("s1", "active", email="A@x.com")], "has_more": True}
            else:
                body = {"data": [_sub("s2", "canceled", email="b@x.com"),
                                 _sub("s3", "trialing", email="c@x.com")], "has_more": False}
            r = _Resp(200, body)
            r.raise_for_status = lambda: None
            return r

    session = S()
    subs = delivery.fetch_subscribers("sk_test", {"price_A"}, session=session)
    assert [s.email for s in subs] == ["a@x.com", "c@x.com"]
    assert session.calls[1]["starting_after"] == "s1"


def test_email_and_send():
    leads = export.clean([_item("1"), _item("2", sic=("41202",))])
    msg = delivery.compose_email(delivery.Subscriber("a@x.com", "Ann Lee"), mail_from="SnapInsight <hi@x>",
                                 week="2026-W48", link="https://link", summary=export.summarise(leads),
                                 link_days=7, site_url="https://snapinsight.co.uk")
    assert "Hi Ann," in msg.get_content() and "https://link" in msg.get_content()

    sent_to = []

    class FakeSMTP:
        def __init__(self, *a, **kw): pass
        def starttls(self, context=None): pass
        def login(self, u, p): pass
        def send_message(self, m): sent_to.append(m["To"])
        def __enter__(self): return self
        def __exit__(self, *a): pass

    n = delivery.send_all([msg], host="h", port=587, user="u", password="p", smtp_factory=FakeSMTP)
    assert n == 1 and sent_to == ["a@x.com"]


def test_shared_postcodes_flagged_and_left_out_of_areas():
    agent = [_item(str(i), postcode="WC2H 9JQ") for i in range(12)]
    local = [_item("a", postcode="RG1 2AB"), _item("b", postcode="M1 1AA")]
    leads = export.clean(agent + local)
    flagged = [l for l in leads if l.likely_virtual_office]
    assert len(flagged) == 12 and flagged[0].shared_postcode_count == 12
    s = export.summarise(leads)
    assert s["virtual_office"] == 12 and s["local_trading"] == 2
    assert dict(s["top_areas"]) == {"RG (Reading)": 1, "M (Manchester)": 1}
    assert "likely_virtual_office" in export.CSV_COLUMNS


def test_inner_london_grouped():
    leads = export.clean([_item("1", postcode="E1 6AN"), _item("2", postcode="SW1A 1AA"), _item("3", postcode="BR1 1AA")])
    areas = dict(export.summarise(leads)["top_areas"])
    assert areas[export.LONDON_LABEL] == 2 and areas["BR (Bromley)"] == 1
