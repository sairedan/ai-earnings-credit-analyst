import json, sys, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from earnings_agent import analyst, note
T = sorted(pd.read_csv('data/events.csv').ticker.unique())
def one(t):
    try:
        r = analyst.analyse(t, use_llm=False)
        f = {x['metric']: x for x in r.xbrl_figures}
        cm = r.credit
        return dict(ticker=t, company=r.company, sector=r.sic_description, release=f"{r.filed:%Y-%m-%d}",
            revenue=f.get('revenue',{}).get('value'), revenue_yoy=f.get('revenue',{}).get('yoy'),
            eps=f.get('eps_diluted',{}).get('value'), eps_prev=f.get('eps_diluted',{}).get('prior_year'),
            leverage=cm.leverage if cm else None, coverage=cm.coverage if cm else None,
            alerts=len(cm.alerts) if cm else 0, tone=r.lexicon.tone, guidance=r.guidance_rule,
            html=note.render(r))
    except Exception as e:
        print(t, 'ERR', e, file=sys.stderr); return None
with ThreadPoolExecutor(4) as ex: rows=[r for r in ex.map(one, T) if r]
json.dump(rows, open('/home/user/explorer/free.json','w'))
print(len(rows))
