"""Pre-sale AI archive evidence only. No evaluation, re-ranking or target scraping."""
from contextlib import closing
from datetime import datetime, date
import json
import sqlite3
from zoneinfo import ZoneInfo

SYDNEY = ZoneInfo('Australia/Sydney')
FITS = {'Strong', 'Good', 'Fair', 'Weak', 'Avoid'}


def timestamp(raw):
    try:
        d = datetime.fromisoformat(raw)
        return d.astimezone(SYDNEY) if d.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def raw_reports(folder):
    for f in sorted(folder.glob('20*.json')):
        try:
            d = json.loads(f.read_text())
            if isinstance(d, dict) and d.get('id') == f.stem:
                yield d
        except (OSError, ValueError):
            continue


def pre_sale_rows(report, sale, review_at, ids):
    """Require dated report and uniquely identified sold campaign, then check each evidence lane."""
    if set(map(str, ids or ())) != {str(sale['listing_id'])}:
        return
    capture = timestamp(report.get('search_run'))
    reviewed = timestamp(review_at)
    made = timestamp(report.get('made_at'))
    try:
        cutoff = date.fromisoformat(sale['sold_date'])
    except (ValueError, TypeError):
        return
    if not all((capture, reviewed, made)) or not capture <= reviewed <= made or made.date() >= cutoff:
        return
    for lane in ('picks', 'near', 'every'):
        for row in report.get(lane) or ():
            if row.get('key') != sale['dwelling_key']:
                continue
            if row.get('listing_id') and str(row['listing_id']) != str(sale['listing_id']):
                continue
            at = made
            fit = row.get('fit')
            if lane == 'every':
                # Old reports can have fact sheets appended after publication. A
                # carried-forward read predating this review cannot prove campaign.
                appended = timestamp(report.get('every_at'))
                at = timestamp(row.get('at'))
                if not at or not appended or not reviewed <= at <= appended or not made <= appended or appended.date() >= cutoff:
                    continue
                fit = row.get('short_fit') or (fit if not row.get('final_from') else None)
            if fit in FITS:
                yield dict(date=at.date().isoformat(), at=at.isoformat(), fit=fit,
                           report_id=report['id'], lane=lane, target=None, rank=None)


def receipt(A, report, key, sold_date):
    try:
        with closing(sqlite3.connect(A.FEEDBACK.resolve().as_uri()+'?mode=ro', uri=True)) as c:
            row = c.execute('select search_run,review_id,published_at,shortlist,report_version from ai_published_v1 where report_id=?',
                            (report['id'],)).fetchone()
        if not row or tuple(row[:2]) != (report.get('search_run'),report.get('review')) or row[4]!=report.get('version'):
            return None
        recorded=timestamp(row[2]);made=timestamp(report.get('made_at'))
        if not recorded or not made or not made<=recorded or recorded.date()>=date.fromisoformat(sold_date):
            return None
        n=json.loads(row[3]).get(key)
        return n if type(n) is int and n>0 else None
    except (AttributeError, OSError, sqlite3.Error, TypeError, ValueError):
        return None


def build(A, sales):
    """Return { (dwelling_key, listing_id, sold_date): archived AI evidence }."""
    import ai_review as RV
    entries=[r.get('_sold',r) for r in sales]
    entries=[x for x in entries if x and all(x.get(k) for k in ('dwelling_key','listing_id','sold_date'))]
    out={}
    with closing(sqlite3.connect(A.DB.resolve().as_uri()+'?mode=ro', uri=True)) as c:
        for report in raw_reports(RV.RUNS):
            rid=report.get('review')
            keys={x.get('key') for lane in ('picks','near','every') for x in report.get(lane) or []}
            for sale in entries:
                k=sale['dwelling_key']
                if not rid or k not in keys:
                    continue
                rows=c.execute('''select r.reviewed_at,d.assessment from monitor_home_decisions d
                    join monitor_reviews r on r.review_id=d.review_id where d.review_id=? and d.dwelling_key=?''',
                    (rid,k)).fetchall()
                if len(rows)!=1:
                    continue
                try:
                    ids=json.loads(rows[0][1]).get('ids')
                except (AttributeError,TypeError,ValueError):
                    continue
                key=(k,str(sale['listing_id']),sale['sold_date'])
                for x in pre_sale_rows(report,sale,rows[0][0],ids):
                    historic=out.get(key)
                    # A full shortlist review takes precedence over its same-report fact sheet.
                    if historic and ((historic['report_id']==x['report_id'] and historic['lane']=='picks')
                                    or historic['at']>x['at']):
                        continue
                    if x['lane']=='picks':
                        x['rank']=receipt(A,report,k,sale['sold_date'])
                    out[key]=x
    return out

