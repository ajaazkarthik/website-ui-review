"""Source-derived menu for the local Stock Control Centre. Never import/execute main.py."""
from __future__ import annotations

import ast
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import stat

try:
    from .centre_menu_reports import REPORT_SPECS
except ImportError:
    from centre_menu_reports import REPORT_SPECS

_MAX_SOURCE = 1_500_000
_MAX_REPORT = 9_000_000
_SAFE_KEY = re.compile(r"[0-9]{1,3}[a-z]{0,2}\Z")
_SAFE_CHILD = re.compile(r"[a-z]{0,2}[0-9]{1,3}[a-z]{0,2}\Z")
_DERIVED_HANDLER_SHA = {
    "1":"9650b65049dce72c80061d197326042ec922e953cf7ccf9d10cd606888eae5f2",
    "2":"92a3bbe6253a2ec512d9c43aa2259fa5fe28a1ad857e7d1cf32290e15d785c33",
    "3":"89ad0f67f7055f7f94c8eefe0702f8a461e1bf2a3d4292744fc1a2a9b2605f2c",
    "4":"13d230d2b3aa3929353f846a2af13226811ea79812b3e2789a0cdafdc191ce82",
    "4a":"c23f08cd33f6b5de4728c17144fbd2f003a700f06fcfe27d98990d94ff0003e1",
    "4c":"8307e569214de8d87e712464b5c069f2db7029a365d23404245c8195f8cae756",
}
_READ_ONLY_LENS_SHA = {"33":"edbc799944ebb9c6bf3f0e11636d0e2030d641f18548b56698b12f019fe94ea1", "35":"1ddb9878db38f2a061704d7f33f1ebcf3a0209058b03dd5a4cf4aa6f65365f2c"}
_RUN_HANDLER_SHA = {
    "14":"a8101e75a70c021b1307ac718e9824f846836250da3a27f4b272dae316bbcb0c",
    "15":"b699cca5d3303975232e114b5e468ed24d55f8dfae114e2ebc49dd7c6e2dbe6c",
}
# Each reviewed key has a handler identity. Newly discovered or reassigned
# entries remain visible with source text but get no web action or archive alias.
_ROWS = """
0|morning_all|The CLI builds an entire report bundle, including a Zerodha step. Open Market Desk for the current five-broker view and separate safe report actions.
1|global_dashboard|Open Portfolio Lens: four account values plus Angel One demat holdings. The five-broker total is an estimate, not the original six-broker CLI report.
2|india_dashboard|See Angel One in Portfolio Lens, including INR holdings and supported AUD value or movement. Zerodha is excluded from current web data.
3|portfolio_analytics|Open verified broker values and changes in Portfolio Lens. The original six-broker-era series is an archive, not today's calculation or a principal-loss reconciliation.
4|report_analytics|Review recorded jobs and failures. Historic portfolio, tax and anomaly charts are separate; they do not set today's broker coverage.
4a|pnl_attribution|See today's comparable position moves in Portfolio Lens. The original sector and broker P&L attribution report is historical, not a current return.
4b|portfolio_correlation|Inspect the original US-only correlation study and any data gaps. It is not a live five-broker or all-market correlation.
4c|holdings_analysis|Open all five brokers' saved holdings and usable mark changes. Cost-basis and older observations belong to the original archive.
4d|portfolio_risk_optimizer|Review historical simulated allocation weights. The archive does not optimise or rebalance the five brokers currently shown.
5|gtt_submenu|Eight Zerodha and Angel One actions for auditing, previewing and placing protective orders. All remain unavailable on the web.
6|options_from_actionable|Explore option structures for previously qualified signals. A saved options file is not a new chain scan.
6a|put_options_from_actionable|Checks put structures against the actionable signal list; requires the trading workflow and its inputs.
6b|put_options_from_bearish_screen|Uses a bearish screen to assess possible puts. These are research candidates, not orders.
7|options_manual|Explore options for one chosen underlying and strategy; symbol and chain inputs are interactive in the CLI.
8|options_india|Filters options research to actionable Indian NSE names. The separate Angel One holdings refresh does not run this NSE scan.
9|options_us|Assess US options attached to qualified US stocks, distinct from the independent paper-strategy lab.
10|option_position_manager|Review possible management choices for existing options positions from the CLI.
10a|fo_chain_screener|Filter option chains first and inspect contracts that cleared the screener threshold.
10b|options_outcome_checker|Updates saved recommendations with their expiry outcomes; the website does not settle or write the options ledger.
10c|tv_options_screener|Inspect a saved options-chain screen with strikes, IV, expiry and Greeks; it is not a current executable quote.
10d|options_scan_us_quality|Review the legacy quality-stock call scan. All quoted premiums and filters belong to the dated run.
10e|options_rec_report|Audit past recommendation outcomes rather than treating backtested option returns as portfolio P&L.
10f|options_scan_us_quality_puts|Review the legacy quality-stock put scan and compare contracts using their original quote dates.
10g|options_specialist_analysis|Independently scores saved put or call contracts for IV, delta, liquidity, spread and break-even distance.
11|fo_arbitrage|Compare spot/futures basis and open-interest evidence. A spread signal is not a verified arbitrage profit.
12|options_hedger|Review historical hedge scenarios and their original coverage. These are not new recommendations for today's five brokers and nothing is placed.
13|download_fires|Compare stored WIN19 and original TradingView events, including timing and recorded delivery where available.
14|signal_stack|Reapply reviewed Signal Stack rules to a saved WIN19 batch. Its candidates are alert-driven, not a scan of every holding in Portfolio Lens.
14a|combined_signals|Combines stored fires, screeners and news into a new engine run; not the same input cohort as option 14.
14b|holdings_signals|The CLI runs a holdings scoring workflow and can chain F&O. Web Portfolio Lens shows the holdings, not new per-holding buy scores.
15|sell_strategy|Review four-broker guarded exit diagnostics plus dated Angel One mark and risk evidence. Angel One has no verified guarded stop or exit ladder.
16|multi_asset_screener|Review multi-market stocks, currencies and other assets from the last saved scan.
17|morning_screener_us|Finds US momentum candidates and updates the screeners' shared pool.
18|morning_screener_hk|Finds Hong Kong momentum candidates and updates the shared screening pool.
19|morning_screener_custom|Runs a selected market scan, accepts a size limit and can update the shared screening pool.
20|india_market_internals|Looks at put/call ratios, open interest and positioning in Indian markets.
21|india_order_test|Tests the India order-execution workflow. Even its dry-run entry is unavailable from the web.
22|india_fo_analyzer|Separates historical option premium losses and expiry outcomes from Indian equity gains.
23|moomoo_au_cgt|Review the saved Moomoo AU capital-gains calculation by financial year. Not a new statement or current tax determination.
24|moomoo_sg_cgt|Review the saved Moomoo SG capital-gains calculation, including realised sells and open lots.
25|ibkr_cgt|Review the saved IBKR capital-gains calculation; the Flex/CSV import is not invoked here.
26|webull_cgt|Review the saved Webull capital-gains calculation; no brokerage statement is uploaded from the web.
27|combined_cgt|Review the saved combined CGT calculation with its original tax lots and broker scope. Portfolio Lens is not a realised gains or tax reconciliation.
27a|tax_harvest_advisor|Reviews historical harvesting scenarios. Check the stated financial year; old deadline and tax assumptions are not current guidance.
28|test_enrichers|Probes optional external providers. The web catalogue does not call those services.
29|strategy_backtest|Tests a symbol's historical entry and position-sizing rules. Backtest results are not live performance.
30|webhook_server|Starts the webhook listener. Server administration is not exposed on this dashboard.
30a|telegram_bot|Starts an interactive Telegram bot. Messaging and delivery controls stay outside the browser.
30b|report_scheduler|Starts or manages scheduled Telegram reporting. Browsing the site does not modify schedules or send messages.
31|broker_api_audit|View historical broker capability checks without probing an account or requesting login.
32|moomoo_market_tools|Explores market data and can sync watchlists; this dashboard never edits broker watchlists.
33|auto_trader_handler|Multi-broker execution engine. Preview and live order controls are not exposed here.
34|live_dashboard|The CLI opens a separate Streamlit monitor. Web Portfolio Lens uses dated, verified snapshots for five brokers, not streaming quotes.
35|vectorbt_backtest|Compares historical score bands and subsequent fixed-period returns. This is an in-sample study.
35a|signal_outcome_study|Compare signal scores with their later returns using the original outcome rules.
36|sector_heatmap|View the saved sector map and market-cap weights. It represents the market at the time of the scan.
37|forex_screener|Review saved currency-pair scores and carry-trade inputs from the original report.
38|prediction_engine|Inspect a saved directional forecast. It is not a fresh prediction or a calibrated probability of profit.
39|manual_analyse|Analyses a manually chosen symbol list and can produce actionable results.
40|screener_run|Review the saved screener/Signal Stack output; historical files carry their own input source and timestamp.
41|alert_tracker_update|Refreshes alert prices and writes the ledger in the CLI. The website can show stored events without changing them.
42|alert_tracker_report|Inspect the stored alert-performance report; past signal outcomes are separate from account returns.
43|alert_tracker_stats|Summarises tracked alert outcomes. The web lens exposes underlying alerts, not a new console statistics run.
44|alert_tracker_all|The CLI updates prices, computes outcomes and publishes the report. The website only shows saved evidence.
44a|signal_quality_monitor|Compare recent and longer-term win rates within each score band; small samples are not reliable proof.
45|news_scan_bullish|Review the original bullish-news signals and their input date rather than treating them as fresh buy calls.
46|news_scan_bearish|Review the original bearish-news signals and the evidence available when the analysis ran.
47|news_browser|Review the saved multi-direction news analysis. Its date determines which headlines were included.
47b|moomoo_insights_scan|Runs a community-news scan using Moomoo inputs; a new external fetch is not started here.
48|trade_history_analysis|Review historical realised FIFO outcomes for the covered Moomoo account. That report is not the five-broker marked-value change.
49|fundamental_analysis|Review historical valuation, profitability and growth scores for the names covered by the report.
50|performance_analyzer|Compare historical engine scores with later outcomes, not with unrealised account gains.
51|tests_submenu|Ten developer test groups, including broker and external-data integrations. No infrastructure tests run from this page.
52|adaptive_threshold|Terminal-only study of recorded alert outcomes by hypothetical score threshold. The web does not change thresholds, portfolio values or strategies.
53|austsuper_screener|Review the AustralianSuper Member Direct ASX universe using the last saved screen.
54|us_market_screener|Screens the large-cap US universe for technical candidates; it can also feed the scoring pipeline.
55|india_market_screener|Screens a large-cap Indian universe for technical candidates; writing new candidates stays in the CLI.
56|sg_market_screener|Screens major SGX stocks for technical candidates; the website does not append them to the live engine.
61|tqs_v2_calls|Review saved US quality calls scored by TQS v2. Check the quote timestamp and available liquidity.
62|tqs_v2_puts|Review saved US quality puts scored by TQS v2; this is distinct from the legacy put scan.
63|tqs_v2_backtest|Compares historical option outcomes with their factor scores and grades.
64|zero_dte|Explore archived short-dated call/put patterns. Displaying the output does not start the scanner.
65|zerodte_backtest|Review the historical 0–2 day option backtest. Its modeled returns are not actual account P&L.
"""
_REVIEWED = {k: ("run_" + h, d) for k,h,d in
             (line.split("|", 2) for line in _ROWS.strip().splitlines())}
_GROUPS = {
    "Morning Shortcut":"Daily workflow",
    "Portfolio":"Portfolio",
    "India GTT":"India broker protection",
    "F&O Options Analysis":"Options research",
    "Portfolio Hedging":"Hedging & arbitrage",
    "Buy Signals":"Buy signals",
    "Sell Signals":"Sell & risk",
    "Screeners":"Market screeners",
    "India Market Intelligence":"Indian markets",
    "CGT Analysis":"Tax & realised gains",
    "Diagnostics & Tools":"Tools & diagnostics",
    "Signal Analysis":"Signal research",
    "Tests":"Developer tests",
}
# An existing lens is never the same as rerunning the CLI handler.
_LENSES = {
 "0":("dashboard","See the current Market Desk. The old morning batch can log in to brokers, settle outcomes and overwrite reports; the website does not start it."),
 "1":("holdings","Portfolio Lens combines four account values with dated Angel One demat marks as a mixed estimate. Zerodha stays off the current web desk."),
 "2":("holdings","View Angel One demat holdings in the same Portfolio Lens. The original combined India report, if present, is historical."),
 "3":("holdings","See dated broker-by-broker changes when comparable. The original historical account series is not rebuilt."),
 "4":("systems","See recorded report jobs; no anomaly report is rebuilt."),
 "4a":("holdings","See like-for-like mark moves; these are not sector attribution or trading return."),
 "4c":("holdings","See latest positions, source times and which moves can be compared. The website does not replay old lot history."),
 "13":("alerts","Stored source events and deliveries only; no download or alert is sent."),
 "14":("signals","Read stored signal scores or generate a report from the last verified WIN19 batch. No broker refresh."),
 "14b":("holdings","Open portfolio evidence only. The site does not score the book, run its attached F&O flow or access Zerodha."),
 "15":("sell","Build from saved evidence only. No broker refresh, Angel One stop calculations or orders."),
 "33":("execution","View the local order ledger, saved preview and core paper signals. No trading action or broker call."),
 "35":("benchmark","Calculate the compact 7-day outcome comparison from saved data and inspect dated VectorBT receipts. No CLI invocation."),
 "34":("holdings","Dated, searchable five-broker holdings with source and coverage labels; no streaming quotes."),
 "41":("alerts","Stored alert events only; no prices or outcomes are updated."),
 "43":("alerts","Inspect stored alerts, not the CLI's computed statistics."),
}
_BLOCK = {
 "0":"Combined batch can refresh accounts, settle outcomes and overwrite reports.",
 "5":"Zerodha and Angel One GTT, order, and account controls are disabled on the web.",
 "10b":"Changes the research database; web actions cannot settle outcomes.",
 "17":"Writes to the shared screening pool.", "18":"Writes to the shared screening pool.",
 "19":"Writes to the shared screening pool.", "21":"Order and login workflows are disabled, including this test.",
 "28":"Starts external-provider probes.", "30":"Starts a network listener.",
 "30a":"Starts a bot and can send messages.", "30b":"Changes background reporting and sends messages.",
 "32":"This mixed workflow can change a watchlist.", "33":"Order submission and execution controls are permanently unavailable here.",
 "51":"Tests can access services or change test state; use the developer terminal.",
 "6a":"Requires a dated actionable stock list and a new put-chain workflow, not available from saved web evidence.",
 "6b":"Requires a new bearish screen and put-chain analysis; the site does not run that scanner.",
 "7":"Requires a chosen symbol, strategy and external option chain. There is no safe saved result for a new symbol.",
 "8":"Runs an interactive NSE options-chain workflow. The saved Angel One demat capture is not an options input.",
 "9":"Runs a separate actionable US options workflow; the independently tracked paper lab is not its report.",
 "10":"Needs selected options positions and broker/chain inputs not verified by this website.",
 "10g":"Computes scored option contracts from selected recommendation files; no validated local report for this selection is exposed.",
 "14a":"Can download source events, launch screeners, score a fresh cohort and write reports. The existing #14 replay is separate.",
 "20":"Requires current market positioning and options-chain feeds not present in the saved portfolio receipts.",
 "29":"Requires a chosen symbol, timeframe and backtest parameters. There is no universal saved result.",
 "39":"Runs scoring for user-selected ticker inputs. The site does not compute or publish new actionable decisions here.",
 "47b":"Requires the signed-in Moomoo Insights news source; no verified result was saved for web viewing.",
 "52":"A terminal threshold study; the site does not recalculate or modify trading thresholds.",
 "54":"The command can populate the shared scoring pool. No verified web report from this scan is available.",
 "55":"The command can populate the shared scoring pool. No verified web report from this scan is available.",
 "56":"The command can populate the shared scoring pool. No verified web report from this scan is available.",
}
_CHILD_REASONS = {
 "5.3":"Can place real protective orders. Web execution is disabled.",
 "5.7":"Can place real protective orders. Web execution is disabled.",
}
# Each leaf points to a reviewed fixed path relative to the stock project's
# reports directory. No URL, argv, or path from main.py is ever opened.
# Format: option, relative path, optional short label (two outputs for option 64).
_AR = """
1|global_portfolio_dashboard.html
2|india_portfolio_dashboard.html
3|portfolio_analytics.html
4|report_analytics.html
4a|pnl_attribution.html
4b|portfolio_correlation.html
4c|holdings_analysis.html
4d|portfolio_risk_optimizer.html
6|options_report.html
10a|fo_chain_report.html
10c|tv_options_screener.html
10d|options_scan_us_300.html
10e|options_scan_us_300_backtest.html
10f|options_scan_us_300_puts.html
11|fo_arbitrage_report.html
12|hedging_advisor_report.html
14b|signal_report_actionable_holdings.html
16|multi_asset_report.html
22|india_fo_analysis.html
23|cgt/au_cgt_report.html
24|cgt/sg_cgt_report.html
25|cgt/ibkr_cgt_report.html
26|cgt/webull_cgt_report.html
27|cgt/combined_cgt_report.html
27a|cgt/tax_harvest_report.html
31|broker_api_audit.html
35|backtest_vectorbt_report.html
35a|signal_outcome_study.html
36|sector_heatmap.html
37|forex_signal_report.html
38|prediction_report.html
40|signal_stack_report_screener.html
42|alert_performance_report.html
44|alert_performance_report.html
44a|signal_quality_report.html
45|signal_stack_report_news_bullish.html
46|signal_stack_report_news_bearish.html
47|signal_stack_report_news_all.html
48|trade_history_report.html
49|fundamental_report.html
50|performance_analysis.html
53|austsuper_report.html
54|us_market_report.html
55|india_market_report.html
56|sg_market_report.html
61|tqs_v2_calls.html
62|tqs_v2_puts.html
63|tqs_v2_backtest.html
64|zerodte_calls.html|Calls
64|zerodte_puts.html|Puts
65|zerodte_backtest.html
"""
_ARCHIVE = {}
for _s in _AR.strip().splitlines():
    _key, _path, *_label = _s.split("|")
    _id = "menu-" + _key + ("-" + re.sub("[^a-z0-9]+","-",_label[0].lower()).strip("-") if _label else "")
    _ARCHIVE.setdefault(_key, []).append((_id, _path, _label[0] if _label else "Archived output"))

_LEGACY = {
    "1":("Archived six-broker dashboard","Original CLI cohort, including historical Zerodha scope."),
    "2":("Archived combined India report","Original Zerodha plus Angel One scope; no current Zerodha input."),
    "3":("Archived portfolio history","Older portfolio series with original broker and Zerodha coverage."),
    "4":("Archived report analytics","Historical account, tax and Zerodha status fields; not current engine health."),
    "4a":("Archived P&L attribution","Original snapshot and broker scope; not today's marked changes."),
    "4b":("Archived US correlation study","US holding pairs only, using the archived input prices."),
    "4c":("Archived holdings history","Original dates, broker labels, quantities and cost evidence only."),
    "4d":("Archived allocation model","Historical simulated weights, not a current allocation."),
    "12":("Archived hedge analysis","Original exposures, timing and coverage only."),
    "14b":("Archived holdings scores","The historical score cohort is not today's five-broker holdings."),
    "22":("Archived India F&O report","Historical trade-ledger scope; not current account evidence."),
    "27":("Archived combined CGT","Original tax period and broker scope can include historical Zerodha data."),
    "27a":("Archived tax scenarios","Check the original financial year; this is not current tax guidance."),
}

def archive_links(stocks: Path) -> dict:
    """Fixed whitelist in server.REPORT_LINKS format, not arbitrary discovery.

    Includes only readable, regular non-symlink html currently available. A
    consumer serving an entry must re-check it on read and sandbox old HTML.
    """
    links = {}
    for key, entries in _ARCHIVE.items():
        for id_, relative, label in entries:
            legacy = _LEGACY.get(key)
            info = _report_info(Path(stocks), id_, relative, label, legacy,inspect_dates=False)
            if info and info["available"]:
                links[id_] = (Path(stocks) / "reports" / relative,
                              f"#{key} · {legacy[0] if legacy else Path(relative).stem.replace('_',' ')}",
                              info["note"])
    return links

def archive_link(stocks: Path, archive_id: str):
    """Resolve one audited archive name against today's actual local file."""
    if not re.fullmatch(r"menu-[0-9]{1,3}[a-z]{0,2}(?:-[a-z0-9-]+)?",archive_id):
        return None
    key=archive_id.removeprefix("menu-").split("-",1)[0]
    for expected,relative,label in _ARCHIVE.get(key,()):
        if expected!=archive_id:continue
        legacy=_LEGACY.get(key)
        info=_report_info(Path(stocks),expected,relative,label,legacy,inspect_dates=False)
        if info and info["available"]:
            return (Path(stocks)/"reports"/relative,
                    f"#{key} · {legacy[0] if legacy else Path(relative).stem.replace('_',' ')}",info["note"])
    return None


def _report_info(stocks, id_, name, short, legacy=None, *,inspect_dates=True):
    if legacy:
        short = legacy[0]
    p = stocks / "reports" / name
    # Fixed path only; reject symlinked report directories and leaf files.
    try:
        for parent in p.relative_to(stocks).parents:
            if (stocks / parent).is_symlink():
                return None
        if p.is_symlink(): return None
        st = p.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size < 32: return None
        t = datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()
        if st.st_size > _MAX_REPORT:
            return dict(available=False,status="oversized",label=short,modified_at=t,
                        url=None,note="Saved HTML exceeds the web size limit; use the Mac to inspect it.")
        with p.open("rb") as f:
            header=f.read(min(65536,st.st_size))
        prefix=header.lower().lstrip(b"\xef\xbb\xbf \t\r\n")
        # The verified calls/puts writers add an AGENT-DATA comment before
        # the HTML. Recognise only a bounded lead comment; keep the same
        # fixed paths, regular-file limits and response sandbox.
        if prefix.startswith(b"<!--"):
            end=prefix.find(b"-->",4)
            if end<0:return None
            prefix=prefix[end+3:].lstrip()
        if not prefix.startswith((b"<!doctype html",b"<html",b"<head",b"<body",b"<h1")):
            return None
        status = "archive"
        if st.st_size<=5000 and any(mark in prefix for mark in (b"insufficient data", b"no results found", b"no contracts scored", b"no signals found",
                                                   b"no data available",b"no trades qualify")):
            status="no_result"
        note = ("Saved report reported no usable results. Not a fresh scan." if status == "no_result"
                else "File modified time only; consult the archived report's coverage and source dates.")
        if legacy:
            note = legacy[1] + " " + note
        stamp=None; reference=None
        if inspect_dates:
            text=header.decode("utf-8",errors="replace")
            # Exact, explicit labels only. Embedded report generation is not an
            # observation clock. Never use a random date or mtime as source data.
            generated=re.search(r"\bGenerated\s*:?\s+(20\d\d-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?: UTC)?)\b",text)
            agent_generated=re.search(r'^\s*<!--\s*AGENT-DATA:\s*\{\s*"generated_at"\s*:\s*"(20\d\d-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?: UTC)?)"',text)
            stamp=generated.group(1) if generated else agent_generated.group(1) if agent_generated else None
            as_of=re.search(r"\bToday\s*\((20\d\d-\d{2}-\d{2})\)",text) if id_=="menu-3" else None
            reference=as_of.group(1) if as_of else None
        return dict(available=True,status=status,label=short,modified_at=t,url="/report/"+id_,
                    note=note,scope="historical",current_portfolio=False,
                    archive_generated_label=stamp,archive_observation_label=reference)
    except (OSError,OverflowError,ValueError): return None

def _default():
    return dict(status="unavailable",source="main.py",items=[],count=0,child_count=0,groups=[],
                reason="The live menu could not be verified. No engine actions are enabled.",sha256=None)

def _text(node, limit):
    if not isinstance(node, ast.Constant) or not isinstance(node.value,str) or not node.value or len(node.value)>limit:
        raise ValueError("Nonliteral menu field")
    return " ".join(node.value.split())

def _tri(row, key_pattern):
    if not isinstance(row,(ast.Tuple,ast.List)) or len(row.elts)!=3:
        raise ValueError("Unsupported menu shape")
    key = _text(row.elts[0], 15)
    label = _text(row.elts[1], 500)
    if key!="section" and not key_pattern.fullmatch(key):
        raise ValueError("Invalid option ID")
    if not isinstance(row.elts[2],ast.Name): raise ValueError("Unsupported handler type")
    return key,label,row.elts[2].id

def _group(raw):
    for k,v in sorted(_GROUPS.items(),key=lambda pair:-len(pair[0])):
        if raw.strip("☀ ").startswith(k):
            return v
    return raw.strip("─☀ ").strip() or "Other"

def _title(raw):
    return re.split(r"\s*—\s*", raw, maxsplit=1)[0].strip()

def _children(k,fn,gb,section):
    matching = [c for c in ast.walk(fn) if isinstance(c,ast.Call)
                and isinstance(c.func,ast.Name) and c.func.id=="_run_submenu"]
    if len(matching)!=1 or len(matching[0].args)<2 or not isinstance(matching[0].args[1],(ast.List,ast.Tuple)):
        raise ValueError("Unverified submenu")
    result=[]; seen=set()
    for row in matching[0].args[1].elts:
        sub,raw,_ = _tri(row,_SAFE_CHILD)
        if sub=="section" or sub in seen: raise ValueError("Invalid submenu")
        seen.add(sub); key=k+"."+sub
        reason = _CHILD_REASONS.get(key,("Zerodha paused; live broker login and GTT reads or previews are not exposed." if sub in ("1","2","4")
            else "Requires authenticated Angel One GTT evidence; not available in the saved demat holdings.") if k=="5"
            else ("Integration test can call brokers or external services; use the developer terminal."
                  if sub in ("t3","t4","t5","t7","t10") else "Developer unit tests run in the terminal, not from this app."))
        result.append(dict(key=key,local_key=sub,label=_title(raw),source_label=raw,group=gb,section=section,
                           description=raw.split("—",1)[-1].strip(),mode="cli",target=None,reason=reason,
                           access_kind="terminal",primary=None,children=[],report_url=None,report_updated_at=None,archives=[]))
    return result

@lru_cache(maxsize=3)
def _parse(source):
    tree=ast.parse(source,filename="main.py")
    defs={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    assignments=[n for n in tree.body if isinstance(n,(ast.Assign,ast.AnnAssign)) and
        any(isinstance(nm,ast.Name) and nm.id=="MENU" for nm in (n.targets if isinstance(n,ast.Assign) else [n.target]))]
    if len(assignments)!=1 or not isinstance(assignments[0].value,(ast.List,ast.Tuple)):
        raise ValueError("Missing literal MENU")
    # A dynamically altered MENU would not equal the declared list. Do not
    # label it complete. Ordinary read access in dispatch/render is fine.
    for n in ast.walk(tree):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=="MENU":
            raise ValueError("Dynamic MENU")
        if isinstance(n,(ast.AugAssign,ast.Delete)):
            targets = [n.target] if isinstance(n,ast.AugAssign) else n.targets
            if any(isinstance(x,ast.Name) and x.id=="MENU" for t in targets for x in ast.walk(t)):
                raise ValueError("Dynamic MENU")
        if isinstance(n,ast.Subscript) and isinstance(n.value,ast.Name) and n.value.id=="MENU" and isinstance(n.ctx,(ast.Store,ast.Del)):
            raise ValueError("Dynamic MENU")
    items=[];keys=set(); area="";section="Other";gb="Other"
    for row in assignments[0].value.elts:
        k,label,handler=_tri(row,_SAFE_KEY)
        if k=="section":
            if label.startswith("─"):
                area=label.strip("─ ").strip().title()
            else:
                section=label;gb=_group(label)
            continue
        if k in keys: raise ValueError("Duplicate option ID")
        keys.add(k)
        spec=_REVIEWED.get(k);fn=defs.get(handler)
        verified=bool(spec and spec[0]==handler and fn)
        derived=False
        if verified and (k in _RUN_HANDLER_SHA or k in _DERIVED_HANDLER_SHA or k in _READ_ONLY_LENS_SHA):
            segment=ast.get_source_segment(source,fn)
            digest=hashlib.sha256(segment.encode()).hexdigest() if segment else None
            if k in _RUN_HANDLER_SHA:verified=digest==_RUN_HANDLER_SHA[k]
            elif k in _READ_ONLY_LENS_SHA:verified=digest==_READ_ONLY_LENS_SHA[k]
            else:derived=digest==_DERIVED_HANDLER_SHA[k]
        reason="New or changed CLI handler; no web action has been enabled."
        mode="cli"; target=None; children=[]; desc=label
        if verified:
            desc=spec[1]; reason=_BLOCK.get(k,"Interactive CLI workflow; the website does not invoke this command.")
            if k in _LENSES:
                target,reason=_LENSES[k]; mode="run" if k in _RUN_HANDLER_SHA else "view"
            if handler in ("run_gtt_submenu","run_tests_submenu"):
                children=_children(k,fn,gb,section)
        items.append(dict(key=k,label=_title(label),source_label=label,group=gb,area=area,section=section,
            description=desc,mode=mode,target=target,reason=reason,children=children,verified=verified,derived=derived))
    if not items: raise ValueError("No options")
    return items

def catalogue(main_path: Path) -> dict:
    """Return a catalogue that is regenerated if the CLI source changes."""
    p=Path(main_path)
    try:
        if p.is_symlink(): return _default()
        st=p.stat()
        if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=_MAX_SOURCE: return _default()
        with p.open("rb") as f:
            raw=f.read(_MAX_SOURCE+1)
        if len(raw)>_MAX_SOURCE: return _default()
        src=raw.decode("utf-8").replace("\r\n","\n")
        items = _parse(src)
        view=[];groups=[]
        for item in items:
            row=dict(item)
            # Enumerate only reviewed outputs belonging to this handler. Never
            # map a saved file to a different feature reusing the same number.
            archives=[]
            for id_,relative,short in _ARCHIVE.get(row["key"],()) if row["verified"] else ():
                info=_report_info(p.parent,id_,relative,short,_LEGACY.get(row["key"]))
                if info: archives.append(info)
            first=next((a for a in archives if a["available"]),None)
            row["archives"]=archives
            row["report_url"]=first["url"] if first else None
            row["report_updated_at"]=first["modified_at"] if first else None
            row["archive_status"]=first["status"] if first else None
            key=row["key"]
            declared=bool(_ARCHIVE.get(key)) and row["verified"]
            if first and row["mode"]=="cli":
                row.update(mode="view",target="reports",
                    reason=("Archived output only; the original CLI workflow is not run here." if key not in _BLOCK
                            else _BLOCK[key]+" Archived output only."))
            spec=REPORT_SPECS.get(key) if row["derived"] else None
            kind="terminal";primary=None
            if spec:
                kind="derived"
                primary={"href":"#analysis/"+key,"label":spec[1],"source":spec[2]}
            elif row["mode"]=="run":
                kind="run"
                primary={"href":None,"label":"Run #"+key,"source":"Reviewed report from saved engine evidence"}
            elif row["target"] and row["target"]!="reports":
                kind="lens"
                primary={"href":"#"+row["target"],"label":{
                    "dashboard":"Open Market Desk","holdings":"Open Portfolio Lens",
                    "systems":"Open engine health","alerts":"Open saved alert evidence",
                    "execution":"Open Auto Trader audit","benchmark":"Open / refresh benchmark",
                }.get(row["target"],"Open related evidence"),"source":"Related evidence; not a rerun of this workflow"}
            elif first:
                kind="archive"
                primary={"href":first["url"],"label":"Open archived report","source":"Historical file, not a current report"}
            elif declared:
                kind="missing_archive"
            row.update(access_kind=kind,primary=primary,can_run=(kind=="run" or key=="1" and kind=="derived"))
            if row["group"] not in groups: groups.append(row["group"])
            view.append(row)
        return dict(status="ok",source="main.py",sha256=hashlib.sha256(raw).hexdigest(),
                    reason=None,count=len(view),child_count=sum(len(v["children"]) for v in view),
                    groups=groups,items=view)
    except (OSError,UnicodeError,SyntaxError,ValueError,RecursionError,OverflowError):
        return _default()
