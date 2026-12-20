HOME = Path.home()
ROOT = HOME / 'stocks'
DB = ROOT / 'database'
REPORTS = ROOT / 'reports'
OPTS = HOME / '.config/stocks-options-architecture-alert'
GUARD = HOME / '.config/stock-portfolio-guard'
CACHE = {}
LOCK = threading.Lock()
MODULES = [('WIN19', 'com.user.win-paper-shadow', 'WIN19 shadow signals'), ('Stock scoring', 'com.user.stocks-core-signals', 'Scoring and L1-L4 evidence'), ('Stock paper exits', 'com.user.win19-common-stock-exits', 'Stock exit tracking'), ('US options discovery', 'com.ajaazalert.options-architecture-paper', 'Individual stock options universe'), ('Options ETF V1', 'com.ajaazalert.optionspaper-telegram', 'Frozen V1 paper arm'), ('Options ETF V2 Wide', 'com.user.options-paper-v2-wide', 'Wide paper arm'), ('Options ETF V2 Strict', 'com.user.options-paper-v2-strict', 'Strict width paper arm'), ('US stock options lifecycle', 'com.user.options-market-wide-lifecycle', 'Prospective paper entries/exits'), ('WIN19 parity audit', 'com.user.win19-parity-daily', 'Daily parity checks'), ('WIN20 retired', 'com.user.win20-paper-shadow', 'Retired; never restart'), ('0DTE paused', None, 'Research only; not scheduled'), ('Zerodha excluded', None, 'OTP-dependent monitoring excluded; never prompted')]
REPORT_LINKS = {'options': (OPTS / 'options-overview/overview.html', 'Options master overview', 'Latest four-arm paper research'), 'sell': (GUARD / 'latest.html', 'Guarded sell review', 'Latest completed Option 15'), 'us-options': (OPTS / 'market-wide/coverage.html', 'US options coverage', 'Individual-stock universe'), 'win19': (REPORTS / 'signal_report_actionable_screener.html', 'WIN19 actionable', 'Recent signal stack'), 'scores': (REPORTS / 'signal_stack_report_screener.html', 'Stock scores', 'L1–L4 signal stack'), 'portfolio': (ROOT / 'portfolio_report.html', 'Historical portfolio report', 'Old CLI broker scope; use Portfolio Lens for current verified values.'), 'sell-legacy': (REPORTS / 'sell_strategy_report.html', 'Legacy sell report', 'Historical demo, NOT live'), 'alerts': (REPORTS / 'alert_performance_report.html', 'Historical alerts', 'Retrospective outcomes'), 'performance': (REPORTS / 'performance_analysis.html', 'Performance research', 'Historical research'), 'analytics': (REPORTS / 'report_analytics.html', 'Historical report analytics', 'Prior CLI cohorts and dates; not comparable to today’s five-broker view.'), 'fundamental': (REPORTS / 'fundamental_report.html', 'Fundamental analysis', 'Historical'), 'sector': (REPORTS / 'sector_heatmap.html', 'Sector heatmap', 'Historical'), 'india': (REPORTS / 'india_portfolio_dashboard.html', 'Historical India report', 'Combined legacy Angel One and Zerodha; not current broker evidence.')}
RUN_KEY = re.compile('[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\\Z')

def now():
    return datetime.now(timezone.utc).isoformat()

def num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (ValueError, TypeError):
        return None

def load(p):
    try:
        p = Path(p)
        if p.stat().st_size > 6000000:
            return {}
        return json.loads(p.read_text())
    except (OSError, ValueError, UnicodeError):
        return {}

def dbread(path, sql, params=()):
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p.name)
    with closing(sqlite3.connect(p.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as c:
        c.execute('PRAGMA query_only=ON')
        c.execute('PRAGMA busy_timeout=1000')
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, params)]

def qget(q, k, default=''):
    return str(q.get(k, [default])[0])[:120].strip()

def limit(q, n=150, hi=400):
    try:
        return max(1, min(hi, int(qget(q, 'limit', str(n)))))
    except (ValueError, TypeError):
        return n

def age(when, hours=36):
    try:
        dt = datetime.fromisoformat(when.replace('Z', '+00:00')).astimezone(timezone.utc)
        n = (datetime.now(timezone.utc) - dt).total_seconds() / 3600
        return {'hours': round(n, 1), 'fresh': 0 <= n <= hours}
    except (ValueError, TypeError, AttributeError):
        return {'hours': None, 'fresh': False}

def guard():
    a = load(GUARD / 'latest.json')
    s = load(GUARD / 'latest_status.json')
    t = a.get('generated_at')
    rows = a.get('rows') or []
    bc = a.get('broker_counts') or {}
    sc = a.get('status_counts') or {}
    st = a.get('snapshot_times') or {}
    valid = s.get('status') == 'complete' and a.get('sample') is False and bool(t) and (s.get('generated_at') == t) and isinstance(rows, list) and bool(rows) and (s.get('analysed') == a.get('analysed') == a.get('total_positions') == len(rows)) and (s.get('status_counts') == sc) and (set(bc) == {'Moomoo-AU', 'Moomoo-SG', 'IBKR', 'Webull'}) and (dict(Counter((r.get('broker') for r in rows))) == bc) and (dict(Counter((r.get('status') for r in rows))) == sc) and all((isinstance(st.get(k), str) for k in ('ibkr', 'local')))
    return dict(status='COMPLETE' if valid else 'INCOMPLETE', generated_at=t, freshness=age(t), total_positions=a.get('total_positions'), analysed=a.get('analysed') if valid else None, broker_counts=bc if valid else {}, status_counts=sc if valid else {}, snapshot_times=st if valid else {}, rows=rows if valid else [], note='Original guarded engine evidence covers four brokers. Portfolio Lens covers Angel One as well; no executable stops or orders.')

def options_master():
    d = load(OPTS / 'options-overview/overview.json')
    if not isinstance(d, dict):
        d = {}
    return dict(generated_at=d.get('generated_at'), mode=d.get('mode'), evidence_status='available' if d.get('generated_at') and isinstance(d.get('arms'), list) else 'unavailable', arms=[{k: v for k, v in a.items() if k != 'positions'} for a in d.get('arms', [])], comparisons=[{k: v for k, v in c.items() if k != 'matched_risk_normalized_returns_pct'} for c in d.get('comparisons', [])], prospective_matched={k: v for k, v in d.get('prospective_matched', {}).items() if k != 'prospective_decisions'}, discovery={k: v for k, v in d.get('discovery', {}).items() if k != 'evaluated_symbols'}, lifecycle={k: v for k, v in d.get('lifecycle', {}).items() if k != 'receipts'}, actual_profit='NOT_MEASURED')

def signals(q):
    term = qget(q, 'q').upper()
    rec = dbread(DB / 'fires_ledger.db', "SELECT pro_symbol,fire_time,resolution,run_id,scored_at,payload_json\n       FROM scoring_results WHERE (?='' OR upper(pro_symbol) LIKE ?)\n       ORDER BY scored_at DESC LIMIT ?", (term, '%' + term + '%', limit(q, 150)))
    out = []
    for x in rec:
        if term and term not in (x['pro_symbol'] or '').upper():
            continue
        p = json.loads(x['payload_json'] or '{}')
        v = p.get('result') or {}
        breakdown = v.get('score_breakdown') or {}
        layers = v.get('scores') or {}
        out.append(dict(symbol=x['pro_symbol'], fire_at=x['fire_time'], scored_at=x['scored_at'], timeframe=x['resolution'], run_id=x['run_id'], quality=num(v.get('quality_score')), score=num(v.get('decision_score', v.get('score', breakdown.get('decision', v.get('composite_score'))))), **{k: num((layers.get(k) or {}).get('total', v.get(k)) if isinstance(layers.get(k) or {}, dict) else v.get(k)) for k in ('l1', 'l2', 'l3', 'l4')}, actionable=bool(v.get('actionable')), reasons=v.get('actionability_reasons') or [], confidence=v.get('data_confidence'), price=num((v.get('meta') or {}).get('trigger_price'))))
        if len(out) >= limit(q, 150):
            break
    return {'items': out, 'source': 'fires_ledger.scoring_results'}

def fires(q):
    t = qget(q, 'q').upper()
    return {'items': dbread(DB / 'fires_ledger.db', "SELECT id,pro_symbol,fire_time,resolution,source,scored_at,first_seen_at\n FROM downloaded_fires WHERE (?='' OR upper(pro_symbol) LIKE ?) ORDER BY id DESC LIMIT ?", (t, '%' + t + '%', limit(q, 150))), 'source': 'fires_ledger.downloaded_fires'}

def alerts(q):
    t = qget(q, 'q').upper()
    return {'items': dbread(DB / 'alert_tracker.db', "SELECT id,tv_symbol,signal,source,fire_time,\n resolution,entry_price,composite_score,actionable,tradable,market_regime\n FROM alerts WHERE (?='' OR upper(tv_symbol) LIKE ?) ORDER BY id DESC LIMIT ?", (t, '%' + t + '%', limit(q, 150))), 'source': 'alert_tracker.alerts'}

def stockpaper(q):
    t = qget(q, 'q').upper()
    cohort = 'scanner' if qget(q, 'cohort') == 'scanner' else 'win19'
    db = DB / 'alert_tracker.db' if cohort == 'scanner' else HOME / '.config/win-shadow/win19-common-stock-exits.sqlite'
    return {'cohort': cohort, 'summary': paper_summary(db), 'items': dbread(db, "SELECT alert_uuid,symbol,decision_at,status,\n entry_at,entry_price,exit_at,exit_price,exit_reason,net_return_pct,gross_return_pct,issue,updated_at\n FROM paper_alert_trades WHERE (?='' OR upper(symbol) LIKE ?) ORDER BY decision_at DESC LIMIT ?", (t, '%' + t + '%', limit(q, 200))), 'note': 'Paper return only; not brokerage fills.'}

def holdings(q):
    a = guard()
    t = qget(q, 'q').upper()
    b = qget(q, 'broker').lower()
    s = qget(q, 'status').upper()
    a['rows'] = [r for r in a['rows'] if (not t or t in str(r.get('symbol', '')).upper()) and (not b or b == str(r.get('broker', '')).lower()) and (not s or s == str(r.get('status', '')).upper())][:limit(q, 250)]
    return a

def sell_legacy(q):
    t = qget(q, 'q').upper()
    return {'items': dbread(DB / 'sell_history.db', "SELECT id,run_ts,symbol,broker,action,\n action_reason,entry_price,current_price,gain_pct,conviction_score FROM sell_events\n WHERE (?='' OR upper(symbol) LIKE ?) ORDER BY id DESC LIMIT ?", (t, '%' + t + '%', limit(q))), 'warning': 'Historical or demo sell engine output; NOT current recommendations.'}

def optiontrades(q):
    d = load(OPTS / 'options-overview/overview.json')
    n = qget(q, 'arm').lower()
    t = qget(q, 'q').upper()
    z = []
    for a in d.get('arms', []):
        if n and n != str(a.get('name', '')).lower():
            continue
        for tr in a.get('positions', []):
            if t and t not in str(tr.get('symbol', '')).upper():
                continue
            z.append({'arm': a.get('name'), **tr})
    return {'items': z[:limit(q, 200)], 'evidence_status': 'available' if isinstance(d.get('arms'), list) and d.get('generated_at') else 'unavailable', 'note': 'Separate, costed paper arms, not actual broker results.'}

def discovery(q):
    t = qget(q, 'q').upper()
    s = qget(q, 'status').upper()
    rr = dbread(OPTS / 'market-wide/coverage.db', "SELECT symbol,attempted_at,session,status,result_json\n FROM checks WHERE (?='' OR upper(symbol) LIKE ?) AND (?='' OR status=?)\n ORDER BY attempted_at DESC LIMIT ?", (t, '%' + t + '%', s, s, limit(q, 180)))
    z = []
    for r in rr:
        p = json.loads(r.pop('result_json', '{}'))
        z.append(dict(r, completed_at=p.get('completed_at'), codes=p.get('source_codes', []), rejects=p.get('quote_rejections', {}), fresh_quotes=p.get('fresh_reference_quotes'), contracts=p.get('reference_contracts')))
    d = load(OPTS / 'market-wide/latest.json')
    return {'items': z, 'at': d.get('at'), 'ready': d.get('ready_count'), 'attempted': d.get('attempted_today'), 'status_counts': d.get('deep_status_counts', {}), 'coverage_status': 'available' if d.get('at') and isinstance(d.get('deep_status_counts'), dict) else 'unavailable', 'note': 'Quote/data failure is not evidence of a no-signal market.'}

def notifications(q):
    t = qget(q, 'q').upper()
    return {'items': dbread(DB / 'win_paper_notify.sqlite', "SELECT symbol,market,interval_minutes,\n bar_close_utc,source,status,created_utc,telegram_message_id FROM win_paper_notifications\n WHERE (?='' OR upper(symbol) LIKE ?) ORDER BY created_utc DESC LIMIT ?", (t, '%' + t + '%', limit(q, 150))), 'note': 'Notification receipts, not orders.'}

def systems(q):
    try:
        jobs = dbread(DB / 'report_analytics.db', 'SELECT report_name,generated_at,success,notes\n     FROM report_runs ORDER BY id DESC LIMIT 40')
    except (OSError, sqlite3.Error):
        jobs = []
    f = os.statvfs(ROOT)
    return dict(at=now(), services=services(), recent_jobs=jobs, disk_free_gib=round(f.f_bavail * f.f_frsize / 1024 ** 3, 1), zerodha='EXCLUDED: no OTP, authentication, or broker data requests', connectivity='localhost only', broker_orders=0)

def reports(q):
    seen = set()
    items = []
    for k, (p, label, desc) in {**REPORT_LINKS, **archive_links(ROOT)}.items():
        if p in seen or p.is_symlink() or (not p.is_file()) or (p.stat().st_size > 9000000):
            continue
        seen.add(p)
        items.append(dict(id=k, label=label, description=desc, url='/report/' + k, updated_at=datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()))
    return {'items': sorted(items, key=lambda r: r['updated_at'], reverse=True)}

def overview(q):
    g = guard()
    o = options_master()
    raw = load(REPORTS / 'signal_report_actionable_screener.json')
    try:
        recent = dbread(DB / 'fires_ledger.db', 'SELECT pro_symbol,scored_at,fire_time,resolution\n   FROM scoring_results ORDER BY scored_at DESC LIMIT 6')
        counts = dbread(DB / 'alert_tracker.db', 'SELECT status,count(*) n\n   FROM paper_alert_trades GROUP BY status')
    except (OSError, sqlite3.Error):
        recent = []
        counts = []
    s = systems({})
    return dict(at=now(), mode='REPORT_ONLY', stock=dict(last_scoring=recent[0]['scored_at'] if recent else None, recent=recent, actionable=raw.get('n_actionable'), total=raw.get('n_total'), source=raw.get('source'), report_at=raw.get('generated_at'), threshold=raw.get('threshold'), run_id=raw.get('run_id'), status=raw.get('status'), top=[{k: r.get(k) for k in ('symbol', 'decision_score', 'resolution', 'fire_time')} for r in (raw.get('actionable_signals') or [])[:5]], paper_counts={v['status']: v['n'] for v in counts}, win19_paper=paper_summary(HOME / '.config/win-shadow/win19-common-stock-exits.sqlite')), sell={k: g.get(k) for k in ('status', 'generated_at', 'freshness', 'total_positions', 'analysed', 'broker_counts', 'status_counts', 'snapshot_times')}, options=dict(generated_at=o.get('generated_at'), arms=o.get('arms', []), discovery=o.get('discovery', {}), prospective_matched=o.get('prospective_matched', {}), evidence_status=o.get('evidence_status')), services=s['services'], disk_free_gib=s['disk_free_gib'], zerodha='EXCLUDED', zerodte='PAUSED')
API = {'/api/overview': overview, '/api/signals': signals, '/api/fires': fires, '/api/alerts': alerts, '/api/paper': stockpaper, '/api/paper-performance': lambda q: paper_performance(ROOT, HOME), '/api/ibkr-protection': lambda q: ibkr_protection_snapshot(HOME), '/api/benchmark': lambda q: benchmark(ROOT), '/api/execution': lambda q: execution(ROOT), '/api/sell-legacy': sell_legacy, '/api/options': lambda q: options_master(), '/api/options/trades': optiontrades, '/api/options/discovery': discovery, '/api/notifications': notifications, '/api/systems': systems, '/api/reports': reports}

def _esc(value):
    return html.escape(str('—' if value is None else value), quote=True)

def _public_state(run):
    return {k: run.get(k) for k in ('id', 'option', 'state', 'requested_at', 'started_at', 'finished_at', 'summary', 'source_at')}

def portfolio_view(angel_state, *, detail=False, with_history=False):
    evidence = angel_snapshot(HOME, angel_state)
    guard_receipt = guard()
    clock = datetime.now(timezone.utc)
    pv = canonical_portfolio(HOME, angel_state, detail=True, angel_evidence=evidence, performance=True, performance_prior_day=guard_cost_day(guard_receipt, clock))
    latest, earlier = pv.pop('_performance_cohorts', (None, None))
    view = with_risk(pv, guard_receipt, angel_risk(evidence, ROOT), angel_close_move(HOME, angel_state, evidence))
    aligned = [attach_costs(x, guard_receipt, clock) if x else None for x in (latest, earlier)]
    perf, positions = calculate_performance(attach_costs(view, guard_receipt, clock), *aligned, now=clock)
    if with_history:
        perf['history'] = performance_history(ROOT, now=clock)
    return {**view, 'positions': positions if detail else [], 'performance': perf}

def menu_report(option, angel_state):

    def jobs():
        try:
            return dbread(DB / 'report_analytics.db', '\n      SELECT report_name,run_date,generated_at,success FROM report_runs ORDER BY id DESC LIMIT 100')
        except (OSError, sqlite3.Error):
            return []
    return build_menu_report(option, HOME, lambda *, detail: portfolio_view(angel_state, detail=detail, with_history=option == '1'), jobs)

def document(run, data):
    """Portable, inert and rounded display. Saved evidence is not modified."""
    data = display_report(data)
    h = _esc

    def table(d):
        metrics = ''.join(('<li><b>' + h(x.get('label')) + ':</b> ' + h(x.get('value')) + '</li>' for x in d.get('metrics') or []))
        cols = ''.join(('<th scope="col">' + h(k) + '</th>' for k in d.get('columns', [])))

        def cell(i, x):
            headings = d.get('columns') or []
            if i < len(headings) and headings[i] == 'Latest change (AUD)' and isinstance(x, str) and (' · ' in x):
                amount, basis = x.split(' · ', 1)
                return '<td><b>' + h(amount) + '</b><small class="move-basis">' + h(basis) + '</small></td>'
            return '<td>' + h(x) + '</td>'
        rows = ''.join(('<tr>' + ''.join((cell(i, x) for i, x in enumerate(r))) + '</tr>' for r in d.get('rows', [])))
        notes = ''.join(('<li>' + h(x) + '</li>' for x in d.get('notes', [])))
        return '<ul>' + metrics + '</ul><div class="scroll"><table><thead><tr>' + cols + '</tr></thead><tbody>' + rows + '</tbody></table></div><ul>' + notes + '</ul>'
    other = ''.join(('<section><h2>' + h(d.get('title')) + '</h2><p>' + h(d.get('summary')) + '</p><small>Source: ' + h(d.get('source_kind')) + ' · as of ' + h(d.get('source_at')) + ' · ' + h(d.get('status')) + '</small>' + table(d) + '</section>' for d in data.get('appendices', [])))
    style = 'body{max-width:1320px;margin:2rem auto;padding:0 1rem;color:#18382e;background:#fafbf2;font:15px/1.5 system-ui}h1{font:40px Georgia}h2{font:26px Georgia}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:white}th,td{border:1px solid #cdd9cb;text-align:left;padding:.5rem}th{background:#e5eedf}small{color:#526557}.move-basis{display:block}'
    return ('<!doctype html><html lang="en-AU"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + h(data.get('title')) + '</title><style>' + style + '</style><main><small>STOCK ENGINE · SAVED REPORT #' + h(run['option']) + '</small><h1>' + h(data.get('title')) + '</h1><p>' + h(data.get('summary')) + '</p><p>Status: ' + h(run['state']) + '<br>Report created: ' + h(run.get('finished_at')) + '<br>Engine evidence as of: ' + h(data.get('source_at')) + '<br>Source: ' + h(data.get('source_kind')) + '</p><small>Monetary amounts and levels are rounded for readability. The JSON download retains exact values. Reference levels are not orders.</small>' + table(data) + other + '</main></html>').encode('utf-8')

class Handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        if args and any((str(x).startswith(('4', '5')) and len(str(x)) == 3 for x in args)):
            print(self.log_date_time_string(), 'HTTP warning', flush=True)

    def valid_host(self):
        hs = self.headers.get_all('Host') or []
        if len(hs) != 1 or self.client_address[0] not in ('127.0.0.1', '::1'):
            return False
        port = self.server.server_port
        return hs[0] in {h + ':' + str(port) for h in ('localhost', '127.0.0.1', '[::1]')}

    def common(self, status, ctype, length, report=False):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(length))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'" if report else "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; font-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")

    def send_payload(self, buf, ctype, report=False, status=200, download=None):
        self.common(status, ctype, len(buf), report)
        if download:
            self.send_header('Content-Disposition', 'attachment; filename="' + download + '"')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(buf)

    def js(self, data, status=200):
        self.send_payload(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode(), 'application/json; charset=utf-8', status=status)

    def fail(self, status, message):
        self.js({'error': message}, status)

    def do_HEAD(self):
        if not self.valid_host():
            self.fail(403, 'Private loopback only')
            return
        if self.path in ('/', '/health'):
            self.common(200, 'text/plain', 0)
            self.end_headers()
        else:
            self.fail(404, 'Not found')

    def do_GET(self):
        if not self.valid_host():
            self.fail(403, 'Private loopback only')
            return
        if len(self.path) > 2048:
            self.fail(414, 'URL too long')
            return
        url = urlsplit(self.path)
        path = url.path
        if url.scheme or url.netloc:
            self.fail(400, 'Invalid local URL')
            return
        try:
            q = parse_qs(url.query, max_num_fields=8)
        except ValueError:
            self.fail(400, 'Too many query values')
            return
        static = {'/': 'index.html', '/index.html': 'index.html', '/app.js': 'app.js', '/style.css': 'style.css', '/ledger.js': 'ledger.js', '/ledger.css': 'ledger.css', '/desk-v4.css': 'desk-v4.css', '/au-proof.js': 'au-proof.js', '/au-proof.css': 'au-proof.css', '/protection-desk.js': 'protection-desk.js', '/protection-desk.css': 'protection-desk.css', '/desk-v4.js': 'desk-v4.js', '/flow-v4.css': 'flow-v4.css', '/flow-v4.js': 'flow-v4.js', '/lens-v4.css': 'lens-v4.css', '/lens-v4.js': 'lens-v4.js', '/theme.js': 'theme.js', '/rescue.js': 'rescue.js', '/rescue.css': 'rescue.css'}
        try:
            if path in static:
                p = HERE / static[path]
                self.send_payload(p.read_bytes(), {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css'}[p.suffix] + '; charset=utf-8')
                return
            if path == '/health':
                self.js({'status': 'ok', 'mode': 'report-only'})
                return
            if path == '/api/session' or re.match('^/api/(?:angelone/refresh|order|quote|broker|refresh|trade|actions?)(?:/|$)', path):
                self.fail(405, 'Read-only preview; request not available')
                return
            if path == '/api/moomoo-trail':
                if url.query:
                    self.fail(400, 'This trailing preview has a fixed scope.')
                    return
                if self.headers.get('Sec-Fetch-Site') not in (None, 'none', 'same-origin') or self.headers.get('Origin') not in (None, 'http://' + self.headers['Host']):
                    self.fail(403, 'Same-origin access required')
                    return
                preview = self.server.trail_preview.snapshot()
                self.js({**preview, 'calendar_proof': evidence_context(preview), 'broker_orders': self.server.au_orders.load(), 'fixed_stop_shadow': self.server.fixed_shadow.snapshot(), 'lrcx_live_executor': worker('lrcx'), 'nvda_live_executor': worker('nvda'), 'smci_live_executor': worker('smci'), 'generic_accountwide': generic_au()})
                return
            if path == '/api/portfolio/history':
                if url.query:
                    self.fail(400, 'Balance history takes no query')
                    return
                self.js(balance_timeline(HOME, self.server.angel_directory))
                return
            if path == '/api/angelone':
                self.js(angel_snapshot(HOME, self.server.angel_directory))
                return
            if path in ('/api/portfolio', '/api/holdings', '/api/sell', '/portfolio/export'):
                with_detail = path != '/api/portfolio' or qget(q, 'detail') == '1'
                v = portfolio_view(self.server.angel_directory, detail=with_detail, with_history=path == '/portfolio/export')
                if path == '/portfolio/export':
                    name = 'portfolio-evidence-' + datetime.now(timezone.utc).strftime('%Y%m%d') + '.json'
                    self.send_payload(json.dumps(v, ensure_ascii=False, allow_nan=False).encode(), 'application/json; charset=utf-8', download=name)
                    return
                if path in ('/api/holdings', '/api/sell'):
                    self.js({**holdings(q), 'portfolio': v})
                    return
                self.js(v)
                return
            if path == '/api/menu':
                self.js(catalogue(ROOT / 'main.py'))
                return
            if path.startswith(('/api/menu/reports/', '/menu/reports/')):
                match = re.fullmatch('(/api/menu/reports/|/menu/reports/)([0-9]{1,2}[a-z]?)(/json)?', path)
                if not match or (match[1] == '/menu/reports/') != bool(match[3]) or match[2] not in REPORT_SPECS:
                    self.fail(404, 'Read-only menu report not found.')
                    return
                option = match[2]
                if not any((x['key'] == option and x['access_kind'] == 'derived' for x in catalogue(ROOT / 'main.py')['items'])):
                    self.fail(409, 'The source menu changed; this report has not been reverified.')
                    return
                data = menu_report(option, self.server.angel_directory)
                if match[3]:
                    self.send_payload(json.dumps(data, ensure_ascii=False, allow_nan=False).encode(), 'application/json; charset=utf-8', download='stock-menu-' + option + '-evidence.json')
                    return
                self.js(data)
                return
            if path == '/api/runs':
                try:
                    offset = max(0, min(1000000, int(qget(q, 'offset', '0'))))
                except (TypeError, ValueError):
                    self.fail(400, 'Invalid page')
                    return
                rows = self.server.jobs.list(limit=25, offset=offset)
                self.js({'items': [_public_state(x) for x in rows], 'offset': offset, 'total': self.server.jobs.count()})
                return
            if path.startswith(('/api/runs/', '/saved/')):
                match = re.fullmatch('/(api/runs|saved)/([0-9a-f-]{36})(?:/(result|json))?', path)
                if not match or not RUN_KEY.fullmatch(match[2]):
                    self.fail(404, 'Report not found')
                    return
                base, rid, part = match.groups()
                j = self.server.jobs.get(rid)
                if not j:
                    self.fail(404, 'Report not found')
                    return
                if base == 'api/runs' and (not part):
                    self.js({'run': _public_state(j)})
                    return
                if base == 'api/runs' and part != 'result' or (base == 'saved' and part == 'result'):
                    self.fail(404, 'Unknown report format')
                    return
                data = self.server.jobs.report(rid)
                if data is None:
                    self.fail(409, 'No verified artifact is available for this run.')
                    return
                if base == 'api/runs':
                    self.js(display_report(data) if qget(q, 'view') == 'screen' else data)
                    return
                if part == 'json':
                    self.send_payload(json.dumps({'run': _public_state(j), 'report': data}, ensure_ascii=False, allow_nan=False).encode(), 'application/json; charset=utf-8', report=True, download='stock-' + j['option'] + '-' + rid + '.json')
                    return
                if j['option'] == '1':
                    saved = self.server.jobs.report_html(rid)
                    if saved is None:
                        self.fail(409, 'The original saved HTML could not be verified.')
                        return
                    self.send_payload(saved, 'text/html; charset=utf-8', report=True)
                    return
                self.send_payload(document(_public_state(j), data), 'text/html; charset=utf-8', report=True)
                return
            if path.startswith('/report/'):
                key = path[8:]
                link = REPORT_LINKS.get(key) or archive_link(ROOT, key)
                if not link:
                    self.fail(404, 'Report not found')
                    return
                p = link[0]
                if any((a.is_symlink() for a in (p, *p.parents) if a != HOME and HOME in a.parents)) or not p.is_file() or p.stat().st_size > 9000000:
                    self.fail(404, 'Report missing or oversized')
                    return
                with p.open('rb') as f:
                    data = f.read(9000001)
                if len(data) > 9000000:
                    self.fail(404, 'Report missing or oversized')
                    return
                self.send_payload(data, ('text/plain' if p.suffix == '.md' else 'text/html') + '; charset=utf-8', True)
                return
            if path not in API:
                self.fail(404, 'Not found')
                return
            tick = time.monotonic()
            key = path if path in ('/api/overview', '/api/options', '/api/systems') else None
            with LOCK:
                cached = CACHE.get(key) if key else None
            if cached and tick - cached[0] < 12:
                body = cached[1]
            else:
                body = json.dumps(API[path](q), ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
                if key:
                    with LOCK:
                        CACHE[key] = (tick, body)
            self.send_payload(body, 'application/json; charset=utf-8')
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            self.fail(503, 'This source is temporarily unavailable. Other reports are unaffected.')

    def _read_only(self):
        if not self.valid_host():
            self.fail(403, 'Private loopback only')
            return
        self.fail(405, 'Read-only preview; no actions are available.')
    do_POST = _read_only
    do_PUT = _read_only
    do_PATCH = _read_only
    do_DELETE = _read_only
    do_OPTIONS = _read_only
    do_CONNECT = _read_only
