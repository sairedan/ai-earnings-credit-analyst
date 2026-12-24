from earnings_agent.sec import _instance_facts

XML = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2025"
 xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
<context id="a"><entity><identifier scheme="s">0000000007</identifier></entity><period><startDate>2026-07-01</startDate><endDate>2026-09-30</endDate></period></context>
<context id="b"><entity><identifier scheme="s">0000000007</identifier><segment><x/></segment></entity><period><startDate>2026-07-01</startDate><endDate>2026-09-30</endDate></period></context>
<context id="c"><entity><identifier scheme="s">0000000007</identifier></entity><period><instant>2026-09-30</instant></period></context>
<unit id="usd"><measure>iso4217:USD</measure></unit>
<unit id="ps"><divide><unitNumerator><measure>iso4217:USD</measure></unitNumerator><unitDenominator><measure>shares</measure></unitDenominator></divide></unit>
<us-gaap:Revenues contextRef="a" unitRef="usd">900</us-gaap:Revenues>
<us-gaap:Revenues contextRef="b" unitRef="usd">300</us-gaap:Revenues>
<us-gaap:EarningsPerShareDiluted contextRef="a" unitRef="ps">1.99</us-gaap:EarningsPerShareDiluted>
<us-gaap:LongTermDebt contextRef="c" unitRef="usd">5000</us-gaap:LongTermDebt>
</xbrl>"""


def test_company_totals_only():
    assert _instance_facts(XML, 7) == [
        ("Revenues", "USD", "2026-07-01", "2026-09-30", 900.0),
        ("EarningsPerShareDiluted", "USD/shares", "2026-07-01", "2026-09-30", 1.99),
        ("LongTermDebt", "USD", None, "2026-09-30", 5000.0)]
