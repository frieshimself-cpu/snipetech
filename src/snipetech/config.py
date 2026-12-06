"""Configuration: a TOML file (default ./snipetech.toml) plus environment overrides.

Every number that changes a profitability verdict lives here so you can calibrate it to
*your* sniper: landing latency, sizes, priority fees / tips, bot fees. Run
`snipetech calibrate <your-sniper-wallet>` to measure latency from your own history.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PATH = Path(os.environ.get("SNIPETECH_CONFIG", "snipetech.toml"))


@dataclass
class RpcConfig:
    http_url: str = "https://api.mainnet-beta.solana.com"
    ws_url: str = ""  # derived from http_url when empty
    max_rps: float = 8.0  # public RPC is ~10 rps; raise for Helius/Triton/QuickNode
    max_concurrency: int = 8
    timeout_secs: float = 30.0
    max_retries: int = 6
    commitment: str = "confirmed"

    def websocket_url(self) -> str:
        if self.ws_url:
            return self.ws_url
        return self.http_url.replace("https://", "wss://", 1).replace("http://", "ws://", 1)


@dataclass
class CostConfig:
    priority_fee_sol: float = 0.0002  # compute-budget fee you pay per transaction
    tip_sol: float = 0.001  # Jito / sender tip per transaction
    platform_fee_bps: int = 0  # bot or terminal fee per trade (e.g. 100 = 1%)
    default_pump_fee_bps: int = 125  # only used when no on-chain fee rate is available
    monthly_fixed_cost_sol: float = 0.0  # RPC / VPS / bot subscription, for break-even math

    def per_tx_sol(self) -> float:
        return self.priority_fee_sol + self.tip_sol


@dataclass
class ExitConfig:
    take_profit: float = 1.0  # +100%; 0 disables
    tp_sell_fraction: float = 1.0  # fraction of the bag sold at take-profit
    stop_loss: float = 0.35  # -35%; 0 disables
    trailing_stop: float = 0.0  # e.g. 0.3 = sell 30% below the peak; 0 disables
    trailing_activation: float = 0.0  # only trail after this gain
    max_hold_secs: float = 120.0
    sell_on_dev_sell: bool = True  # exit when the dev / bundle wallets start dumping


@dataclass
class SnipeConfig:
    buy_sol: float = 0.5
    entry_slot_offset: int = 1  # slots after the create tx your buy lands (0 = same slot)
    entry_position: str = "+3"  # start | middle | end of the landing slot, or +N: N trades of that slot ahead of you
    exit_latency_slots: int = 1  # slots between seeing a trigger and your sell landing
    analysis_window_secs: int = 900
    max_launches: int = 150  # launches per deployer to analyze
    min_launches: int = 5  # below this a verdict is INSUFFICIENT_DATA
    rinse_window_secs: int = 30  # insiders dumping within this window = rinse
    rinse_dump_fraction: float = 0.5  # share of insider bag sold to count as a dump
    runner_multiple: float = 2.0  # position value multiple that counts as a runner
    competition_slots: int = 3  # outside buyers landing within this many slots of the create are "snipers"
    exit: ExitConfig = field(default_factory=ExitConfig)


@dataclass
class CopyConfig:
    size_sol: float = 0.5
    size_mode: str = "fixed"  # fixed | proportional
    proportional_ratio: float = 0.1  # copier SOL per target SOL when proportional
    max_size_sol: float = 5.0
    buy_latency_slots: int = 1
    sell_latency_slots: int = 1
    landing_position: str = "middle"
    lookback_days: float = 14.0
    max_signatures: int = 5000
    min_positions: int = 10
    crowd_window_slots: int = 3


@dataclass
class VerdictConfig:
    confidence: float = 0.8  # one-sided bootstrap confidence for the EV lower bound
    min_ev_sol: float = 0.0  # EV lower bound needed for SNIPE / COPY
    recent_launches: int = 5  # window used for behaviour-change warnings
    bootstrap_samples: int = 2000


@dataclass
class StorageConfig:
    db_path: str = "snipetech.db"
    live_window_secs: int = 900  # keep live trades this long after each launch
    retain_days: float = 30.0


@dataclass
class ApiConfig:
    host: str = "127.0.0.1"
    port: int = 8787
    api_key: str = ""  # if set, required as `X-API-Key`


@dataclass
class LiveConfig:
    webhook_url: str = ""
    index_amm: bool = False  # also index all PumpSwap trades (heavy)
    # the tape keeps the PumpSwap trades of coins that left their pump.fun curve within this many seconds (MIG snipes,
    # the migration-sell exit); 0 = off
    amm_recent_secs: int = 1800
    rescore_interval_secs: int = 120
    funder_lookup: bool = True  # resolve who funded brand-new deployer wallets
    source: str = "auto"  # auto (LaserStream for the tape when HELIUS_API_KEY is set) | laserstream | logs
    laserstream_endpoint: str = "laserstream-mainnet-fra.helius-rpc.com:443"
    # The tape learns from amounts which accounts trades tip (table pay_dests; `snipetech tips --accounts`). False:
    # it only learns, and a trade's tip is written from the fixed list of landing-service accounts, as before. True:
    # a transfer to an APPLIED learned account (25 wallets in a full sample, read as tip at two flushes in a row)
    # counts into the trade's tip too, and is written apart as trades.tip_learned. The history backfills read with the
    # same accounts. On since 14 Nov 2026: the sixteen applied accounts were read one by one (Axiom's rotating tip
    # accounts, 179 to 206 wallets each, medians of 0.0002 to 0.0013 SOL) and 1,000 transactions fetched from the
    # chain agreed with the table on every destination both decided.
    apply_learned_tips: bool = True


@dataclass
class CopierConfig:
    """The live copytrader (`snipetech copytrade`). Paper mode unless `executor` says otherwise."""

    executor: str = "paper"  # paper | webhook (orders to your own bot) | native (signs and sends itself)
    webhook_url: str = ""  # webhook: where orders are POSTed (HMAC-signed with $SNIPETECH_WEBHOOK_SECRET)
    keypair_path: str = ""  # native: Solana CLI keypair JSON (or $SNIPETECH_KEYPAIR)
    size_sol: float = 0.1
    size_mode: str = "fixed"  # fixed | proportional (to the copied wallet's buy)
    proportional_ratio: float = 0.1
    min_size_sol: float = 0.01
    max_size_sol: float = 1.0
    min_leader_sol: float = 0.05  # ignore the copied wallet's dust buys
    slippage_bps: int = 1500  # min tokens out vs the price right after the copied buy
    priority_fee_sol: float = 0.0005
    tip_sol: float = 0.0
    venues: str = "curve,amm"  # pump.fun curve, PumpSwap
    mirror_sells: bool = True  # sell the same fraction when the copied wallet sells
    take_profit: float = 0.0  # own exits on top of mirroring; 0 = off (1.0 = +100%)
    stop_loss: float = 0.5  # sell everything at -50%
    trailing_stop: float = 0.0
    max_hold_secs: float = 0.0
    max_open_positions: int = 5
    max_total_sol: float = 2.0  # capital in open positions at once
    daily_loss_limit_sol: float = 1.0  # stop opening positions after losing this much today
    cooldown_secs: int = 600  # no re-entry into a token after exiting it
    skip_deployer_verdicts: str = "AVOID,BLOCK"
    paper_latency_ms: int = 400  # paper fills use the market this long after the copied trade
    commitment: str = "processed"  # wallet streams: processed is fastest


@dataclass
class OktechConfig:
    """OKTech Sniper API (`snipetech oktech ...`). The key comes from $OKS_KEY, never this file."""

    base_url: str = "https://oktech.me/api/sniper-api/v1"
    wallet: str = ""  # the imported OKTech wallet that buys, by name; empty: the book asks OKTech for its wallet SNIPER
    tip_share: float = 0.7  # how a recommended bribe splits into tip (rest: priority fee)
    copy_exit_threshold_percent: float = 50.0  # ctbot: sell when the copied wallet sells at least this much
    copy_min_wallets: int = 1  # ctbot: copied wallets that must buy within the window
    copy_time_window_ms: int = 10_000
    jetstream: bool = True  # ctbot speedMode
    preconf: bool = True  # the account is approved; OKTech ignores the flag on task types it gates (harmless to ask)
    max_snipers: int = 20  # the older sync never plans more than this many (OKTech now runs at most 40 at once)
    # verdict snipers (`oktech push`): capped like every other sniper, and never bigger than this per buy
    verdict_max_buys: int = 5
    max_buy_sol: float = 1.0
    # Sells: OKTech signs every sell on up to three nonce accounts and sends all (measured 5-8 Nov); one lands, the
    # others fail with pump error 6023 and pay their priority fee plus the base fee, while a failed send's tip is
    # refunded. So the sell bid is carried by the tip (sell_tip_sol, autoSell.sellTipAmount) and the priority
    # (sell_priority_sol, autoSell.sellPriorityFeeSol) is near zero. CORRECTED 12 Nov (docs/oktech-playbook.md, 1d;
    # fees.SELL_SENDS_PER_SALE): OKTech does not charge this number on a sell. 18 of 19 landed sells and 25 of 28
    # failed twins since 8 Nov paid the sniper's BUY priority, not one paid 0.0001; what keeps the twins cheap is a
    # buy priority at OKTech's minimum (the bid in the tip: fees.bid_in_tip). The number is still sent, in case OKTech
    # starts to honour it. 8 Nov, before the
    # split: 0.008 SOL of twins on 0.119 SOL gross. Never the buy bid on either. The fee policy (fees.py) may raise the
    # tip per kind of sniper inside [fees] bounds. sell_priority_sol is the base every builder falls back to;
    # sell_tip_sol is the copy kind's base (it priced the live copies' sells) and the verdict dev sniper's: the other
    # kinds (hunt, launch, MIG, probe) bid their [fees] minimum, 0.001, what they bid before the split.
    sell_tip_sol: float = 0.002
    sell_priority_sol: float = 0.0001
    # Compute-unit limit per buy (extraParams.computeUnits). OKTech's default is 150,000; our buys used 54-79k. The leader
    # ranks by fee per CU, so a tighter limit at the same SOL fee bids higher. Unset = OKTech's default; set it per arm
    # from measured consumption (fills.cu_used), never below the largest buy seen.
    compute_units: int | None = None

    @property
    def sell_fee_sol(self) -> float:
        """Deprecated (8 Nov): the one sell fee that priced both the landed sell's tip and each failed twin's priority.
        Readable as the sell bid (sell_tip_sol). A file or a `config set` that still sets it sets the bid only: the
        server's file may carry `sell_fee_sol = 0.002` from the 6 Nov audit fix, and the near-zero priority is the fix,
        so the alias never puts sell_priority_sol back to what each twin paid, whichever order the keys come in."""
        return self.sell_tip_sol

    @sell_fee_sol.setter
    def sell_fee_sol(self, value: float) -> None:
        tip = float(value)
        # an info line, not a warning: the alias is supported as it is, and as a warning it opened every job's log
        logging.getLogger("snipetech.config").info(
            "[oktech] sell_fee_sol is deprecated: it sets sell_tip_sol (the bid) to %g and leaves sell_priority_sol "
            "(sent with every sell, not used under the buy priority) at %g; rename it to sell_tip_sol",
            tip,
            self.sell_priority_sol,
        )
        self.sell_tip_sol = tip


# The kinds of sniper the fee policy (fees.py) prices apart: a copy of a leader (ctbot), a hunt (OKTech hunt mode), a
# launch sniper (normal mode on new launches: dev, replica, whale), a MIG sniper, a probe (the speed test).
FEE_KINDS = ("copy", "hunt", "launch", "mig", "probe")
FEE_NUMBERS = ("buy_priority", "buy_tip", "sell_tip", "sell_priority")


def _fee_bounds_today(kind: str) -> dict[str, dict[str, float]]:
    """The owner's outer bounds per number, at today's values: the minimum is what each kind's sniper paid before the
    8 Nov split (the sell tip: copies 0.002, every other builder 0.001), the tips may go to 0.005 (the [autotune] bound
    on the control arm's tip), the buy priority never moves (OKTech charges it again on every exit), the sell priority
    may go back to 0.002 (what it was before the split) if sells stop landing."""
    return {
        "buy_priority": {"min": 0.001, "max": 0.001},
        "buy_tip": {"min": 0.002, "max": 0.005},
        "sell_tip": {"min": 0.002 if kind == "copy" else 0.001, "max": 0.005},
        "sell_priority": {"min": 0.0001, "max": 0.002},
    }


def _default_fee_bounds() -> dict[str, dict[str, dict[str, float]]]:
    return {kind: _fee_bounds_today(kind) for kind in FEE_KINDS}


@dataclass
class FeesConfig:
    """Fees per task (fees.py). `bounds`: the owner's outer bounds per kind and number, never tunable. `tune`: the
    strategist's per-kind caps, which may move only inside the owner's (its overlay writes `fees.tune.<kind>.<number>.
    max`, each checked against `bounds`; a `.min` is never the strategist's, since a raised minimum is a raised bid
    with no evidence); they start equal to the owner's. The policy picks each number inside the two: the owner's
    minimum unless 10+ fills at a higher tip landed measurably earlier than 10+ at the lower one."""

    bounds: dict[str, dict] = field(default_factory=_default_fee_bounds)
    tune: dict[str, dict] = field(default_factory=_default_fee_bounds)


@dataclass
class AgentConfig:
    model: str = "claude-opus-5-5"
    effort: str = "high"
    max_tokens: int = 16000


# USD per million tokens (cache_write: the 5-minute cache; cache_write_1h: the hour's, which the tools and the
# instructions of the operator's and the analyst's turns are written to). Checked against the pricing page on 11 Nov.
DEFAULT_OPERATOR_PRICES: dict[str, float] = {
    "in": 2.0,
    "out": 10.0,
    "cache_read": 0.1,
    "cache_write": 2.5,
    "cache_write_1h": 4.0,  # the operator's model, claude-sonnet-5-5
    "analyst_in": 8.0,
    "analyst_out": 40.0,
    "analyst_cache_read": 0.2,
    "analyst_cache_write": 10.0,
    "analyst_cache_write_1h": 16.0,  # the analyst's model, claude-fable-5-2
    "strategist_in": 4.0,
    "strategist_out": 20.0,
    "strategist_cache_read": 0.2,
    "strategist_cache_write": 5.0,
    "strategist_cache_write_1h": 8.0,  # the strategist's model, claude-opus-5-5
}

# The server's file is `init`'s dump of every default of its day and the owner does not edit it, so a default that
# changes here would never reach the server. A value in the file that equals one of these retired defaults is not a
# choice and follows the new default; any other value is the owner's and stays. 10 Nov: the analyst moved from
# claude-opus-5-5 (owner: "ok do it"), and the price table of 6 Nov overstated every line of the spend ledger.
# 11 Nov: `[snipe] entry_position` "middle" (the middle of the block after the create) was never measured; a launch-
# triggered buy lands behind that block's first three buys (`paper.HUNT_LANDING`). The server's file said "middle", so
# the deployer verdicts stayed there after the default moved (3,208 scores written at "1@middle").
RETIRED_DEFAULTS: dict[str, tuple] = {
    "operator.analyst_model": ("claude-opus-5-5",),
    "snipe.entry_position": ("middle",),
    # 6 Nov 19:04 (2e399af): the paid bid arm is retired and nothing explores
    "book.explore_share": (0.2,),
    # preconfirmations: off in the server's file since the 4 Nov install, asked for by the code since 6 Nov. The owner
    # said yes on 11 Nov 21:50 UTC (it changes how live buys are placed). To switch them off again change the default
    # in OKTechConfig: a `false` in the server's file is this old dump and is not read.
    "oktech.preconf": (False,),
}
# The strategist's bounds, rule by rule: a rule in the file that equals one of these is the dump of an old default and
# follows today's (or none). 6 Nov 21:02 (09477d9): the control arm's tip may go to 0.005 SOL, not 0.05 (the fill is
# the arm's fee over max_fee_share, so a higher tip makes every buy bigger); the priority fee is never the
# strategist's and the paid arm is retired, so their rules went. The server's file kept all four until 11 Nov.
RETIRED_BOUNDS: dict[str, tuple[dict, ...]] = {
    "book.bid_arms.control.tip": ({"min": 0.002, "max": 0.05}, {"min": 0.002, "max": 0.02}),
    "book.bid_arms.control.priority": ({"min": 0.001, "max": 0.05},),
    "book.bid_arms.paid.priority": ({"min": 0.001, "max": 0.05},),
    "book.bid_arms.paid.tip": ({"min": 0.002, "max": 0.05},),
}
RETIRED_OPERATOR_PRICES: dict[str, tuple] = {
    "in": (3.0,),
    "out": (15.0,),
    "cache_read": (0.3,),
    "cache_write": (3.75,),
    "analyst_in": (5.0,),
    "analyst_out": (25.0,),
    "analyst_cache_read": (0.5,),
    "analyst_cache_write": (6.25,),
}


@dataclass
class OperatorConfig:
    """The server-side operator: a 15-minute snapshot, Claude only when something changed (docs/superpowers/specs)."""

    wallet: str = ""  # the sniper wallet to watch (public key)
    # The most SOL one buy of our own buyer may spend (`snipetech buy`, solana/buy.py), the program's fee included: the
    # owner's standing yes of 12 Nov 2026 covers live tests up to 0.2 SOL a buy (and 2 SOL lost a day). This setting
    # can only lower the cap: solana/buy.py BUY_MAX_SOL holds it at 0.2 whatever is written here, and a value that is
    # no finite number above 0 is refused. Raising the ceiling is the owner's decision, said in chat for that step, and
    # a reviewed change of the code; no agent, strategist or session raises it on its own
    buy_max_sol: float = 0.2
    # coins the owner said to ignore (an airdropped token, a coin kept on purpose): the unsold-coin watch never
    # alerts on them and neither the watch nor the book counts them as held
    ignore_mints: list[str] = field(default_factory=list)
    daily_usd: float = 15.0  # no more Claude calls today past this
    turn_usd: float = 2.0  # one turn stops after the response that crosses this
    max_jobs: int = 3  # research jobs running at once (one `lab` at a time regardless)
    max_tool_calls: int = 20
    equity_alert_sol: float = 0.1
    tape_stale_secs: int = 300
    analyst_after_utc: str = "06:00"
    # an analyst turn also every this many hours since the last one, besides the daily one (0: once a day only). New
    # on 7 Nov, so the server's file (a dump of the old defaults) does not pin it; the owner's /budget overrides it
    analyst_every_h: float = 2.0
    # The four specialised research agents (operator/roles.py: wallet scout, strategy tester, fee and place analyst,
    # OKTech features analyst) take the analyst's turns between the daily analyses, each with its own commands, queue
    # and share of the day's dollars. Off: nothing of theirs starts and the round runs as before. New on 12 Nov, so
    # the server's file does not pin it and this default is what the server runs: to switch them on, True here (and in
    # tests/test_config_drift.py) and a deploy; the owner's `/budget every 0` switches them off without one.
    role_agents: bool = False
    # Whether another role's table change alone starts a research agent's turn (roles.role_due). True: as it was until
    # 14 Nov, when 32 of 105 turns (31 $) ran only for that. False: the other tables still come in every opening
    # message; a handed idea, a fill, an ended job and the three-hour look still wake a role. New on 14 Nov, so the
    # server's file does not pin it; the owner's `/budget wake table on|off` (operator/WAKE_TABLE) wins over it.
    wake_on_table: bool = True
    digest_hour_utc: int = 7  # the daily Telegram digest goes out in the first round after this hour (UTC)
    model: str = "claude-sonnet-5-5"  # the 15-minute health check
    analyst_model: str = "claude-fable-5-2"  # the research thinking (analyst turns and post-mortems)
    strategist_model: str = "claude-opus-5-5"  # the daily settings review
    max_tokens: int = 8000
    analyst_max_tokens: int = 16000
    effort: str = "medium"
    prices: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_OPERATOR_PRICES))


@dataclass
class BirdeyeConfig:
    """Birdeye Data API (docs/birdeye.md). The key is BIRDEYE_API_KEY in the environment."""

    # Switched off 20 Nov 2026 with the owner's yes ("As long as ur sure we no longer need it"): no wallet that ever
    # passed qualify came from it, its history covers only its own finds, and its trending list loses as a buy signal
    # (-0.010 SOL a 0.2 SOL trade over 210); GMGN covers discovery. Off: no call at all (provider_on).
    enabled: bool = False
    daily_cu: int = 250_000  # compute units a day a scan may spend (plan: 8 M a month)
    top_coins: int = 30  # hottest coins from the tape whose top traders become candidates
    pnl_top: int = 100  # candidates that get a 30-day PnL summary (30 CU each)
    gainers_periods: list[str] = field(default_factory=lambda: ["1W", "30d"])
    top_trader_frame: str = "7d"
    min_trades: int = 5


@dataclass
class SolanaTrackerConfig:
    """SolanaTracker Data API (Advanced plan: 200 k requests a month). Key: SOLANATRACKER_API_KEY."""

    # Switched off 20 Nov 2026 with Birdeye (see BirdeyeConfig.enabled): 40 of the week's 50,685 candidates came from
    # it, none ever qualified, and its trending and graduating lists lose as buy signals (-0.013 and -0.012 SOL a
    # 0.2 SOL trade over 3,329 and 7,202).
    enabled: bool = False
    daily_requests: int = 6000
    pages: int = 5  # leaderboard pages of 100 per scan
    days: int = 90
    max_trades: int = 3000  # above this a wallet is a bot, not a trader to copy
    min_win_rate: float = 35.0
    max_single_share: float = 0.6  # profit share allowed from one coin
    min_realized_usd: float = 500.0
    max_single_token_pct: float = 60.0  # server-side filter


# the data providers that can be switched off, by their section in the settings, and the key each one reads
PROVIDER_KEYS = {"birdeye": "BIRDEYE_API_KEY", "solanatracker": "SOLANATRACKER_API_KEY"}


def provider_on(cfg: Config, name: str) -> bool:
    """Whether a data provider is to be called: switched on in its section ([birdeye] / [solanatracker] enabled) and
    its key in the environment. Discovery, the events poll, the credit probe and every command that names one ask."""
    return bool(getattr(getattr(cfg, name), "enabled", False)) and bool(os.environ.get(PROVIDER_KEYS[name]))


@dataclass
class GmgnConfig:
    """GMGN's query API (docs/research/2026-11-12-gmgn-api.md): reading only. The key is GMGN_API_KEY in the
    environment, never in this file."""

    every_hours: float = 1.0  # the discover stage asks GMGN at most this often, however often it runs
    weight_per_sec: float = 10.0  # what one job spends of the plan's rate (Pro: 50 a second, shared by key and IP)
    feed_limit: int = 200  # newest trades read from each of GMGN's lists (KOL, smart money): its maximum
    period: str = "30d"  # the window of a wallet's profit and win rate: 7d or 30d
    stats_top: int = 40  # candidates that get their own statistics (win rate, coins traded, name): one request each
    trending_coins: int = 5  # hottest pump.fun coins whose top traders become candidates (0: none)
    traders_per_coin: int = 50
    max_wallets: int = 300  # candidates a run brings at most
    label: bool = False  # off until the names are checked against real answers (12 Nov): name the wallets GMGN names: kind `kol` for its KOLs, `wallet` for the other named ones


@dataclass
class AutotuneConfig:
    """What the strategist (`snipetech strategist run`, daily 05:10 UTC once 20 new round trips arrived) may change by itself, and how far.
    A key not in `bounds` is never touched; a proposal outside them becomes a question on Telegram instead of a
    change. `min`/`max` are absolute, `rel_min`/`rel_max` multiply the current value, `choices` lists the allowed
    strings. `book.enabled`, wallets, keys and sizes above these ceilings are never tunable."""

    enabled: bool = True
    turn_usd: float = 10.0  # one Opus turn a day at most (only with 20 new trips), cut off at this
    # where the strategist writes its changes: a small TOML next to the database (the owner's file under /etc stays
    # untouched and root-owned); merged over the file for [book] and [qualify] only. Empty = <db dir>/autotune.toml
    overlay: str = ""
    bounds: dict[str, dict] = field(default_factory=lambda: {
        "book.fill_max_sol": {"min": 0.1, "max": 1.0},
        "book.min_score": {"rel_min": 0.5, "rel_max": 2.0},
        "book.explore_share": {"min": 0.0, "max": 0.3},
        # a bid is raised only through the tip: OKTech charges the buy priority fee again on every exit (never tunable)
        # 0.005 at most: the fill is the arm's fee over max_fee_share, so a higher tip would make every buy bigger
        "book.bid_arms.control.tip": {"min": 0.002, "max": 0.005},
        "book.live_kill_n": {"min": 5, "max": 15},  # live copies before a losing wallet is paused
        "book.min_copy_sol": {"min": 0.1, "max": 2.0},  # the smallest leader buy copied (a wallet's own floor wins)
        "qualify.max_gap3_pct": {"min": 5, "max": 30},
        "qualify.min_n_tape": {"min": 10, "max": 40},
        "qualify.landing_pos": {"choices": ["+3", "+6", "+9"]},
    })  # fmt: skip


@dataclass
class ResourcesConfig:
    """Thresholds for the operator's resource checks (credits, data-API usage, SOL float, disk)."""

    anthropic_credit_usd: float = 100.0  # what the owner loaded; `config set` records when
    anthropic_alert_pct: float = 20.0
    anthropic_min_days: float = 3.0
    birdeye_alert_pct: float = 15.0
    solanatracker_month_requests: int = 200_000
    solanatracker_alert_pct: float = 15.0
    vybe_month_credits: int = 25_000
    vybe_alert_pct: float = 15.0
    disk_alert_gb: float = 30.0
    sol_float_margin: float = 0.2
    oktech_fail_alert: int = 3


@dataclass
class BookConfig:
    """The live book's bounds (phase 4 builds the policy; phase 1 only reads these for the SOL float check)."""

    enabled: bool = False
    daily_risk_sol: float = 2.0
    fill_min_sol: float = 0.2
    fill_max_sol: float = 1.0
    max_wallets: int = 6
    equity_floor_sol: float = 3.0
    day_stop_sol: float = 1.0
    min_score: float = 0.005  # SOL per trade lower bound at the landing (verdict score) to be copied
    explore_share: float = 0.0  # share of wallets run on the alternative bid arm (none left: the paid arm is retired)
    # a "retired" arm is never assigned; it stays defined so measure can still tell its old fills by their fee. The
    # paid arm landed no earlier on 6 Nov, and OKTech charges the buy priority fee again on every exit
    bid_arms: dict[str, dict] = field(
        default_factory=lambda: {
            "control": {"priority": 0.001, "tip": 0.002},
            "paid": {"priority": 0.02, "tip": 0.02, "retired": True},
            "copylist": {"priority": 0.001, "tip": 0.009},  # the copy list's own bid (book/copylist.py), never explored
        }
    )
    send_count: int = 1
    max_fee_share: float = 0.03  # an arm's fee may be at most this share of the fill
    live_n: int = 10  # live fills before a wallet's live mean outranks its paper score
    live_kill_n: int = 5  # live trips after which a wallet whose upper bound (2 x mean - lower) is below 0 is paused, whatever its paper score
    max_buys_per_sniper: int = 3  # OKTech totalSnipes per book sniper: a sniper still selling a coin is never stopped, so this bounds how far it can overrun a stop (the book replaces spent snipers)
    retire_after_buys: int = 1  # buys the book relies on per sniper (used as 1 to max_buys_per_sniper - 1): after them, once the wallet holds nothing, the sniper is deleted and replaced, so its spare buys and the cap-using last one are never relied on
    min_copy_sol: float = 0.3  # copy only the wallet's buys of at least this size
    # Plain SOL kept for this many curve buys by turning the wallet's own wrapped SOL back (solana/unwrap.py; the
    # owner's yes of 11 Nov): a curve buy is paid whole in plain SOL. 0: nothing is converted. Only the owner's.
    # 2 since 12 Nov 14:56 UTC, when the owner's 0.05 SOL test was read on the chain (docs/live-recipe.md).
    keep_curve_buys: int = 2
    # The exit a new book sniper gets (book/policy.exit_for). "fixed": lab for every wallet, as always. "per_wallet": the
    # wallet's own exit from its verdict when the lab kept one on unseen moments, its family is in verified_exits and it
    # passes oktech.validate_exit; lab otherwise. A running sniper keeps its exit until it is replaced. Only the owner
    # switches either (config.NEVER_TUNABLE_KEYS). verified_exits: the families each of whose rules has sold a live coin.
    exit_mode: str = "fixed"
    verified_exits: list[str] = field(default_factory=lambda: ["lab", "hold60"])
    # Where the book's wallets come from. "verdicts": the qualify stage's verdicts, as always. "copylist": the daily
    # copy list (book/copylist.py), one wallet per trader, at the copy list's own bid and exit. Only the owner's.
    source: str = "verdicts"
    copylist_fill_sol: float = 0.2  # SOL of each buy of a copy-list sniper
    copylist_min_leader_sol: float = 0.95  # copy only a listed wallet's buys of at least this size (SOL)
    # most traders (one wallet each) the copy list runs at once: OKTech runs at most 40 snipers a key at once (40
    # running of its 200 tasks, docs/oktech-audit-2026-11-06.md); a run makes at most 18 (book/run.CREATES_PER_RUN)
    copylist_max_traders: int = 40
    # the copy list's live test ends itself: once the bot's buys since the book was switched on (operator/BOOK_ON)
    # reach this many, a run switches the book off (book/run._test_ended); 0: never. Only the owner's
    copylist_stop_after_buys: int = 0
    # a copy list is traded only when it was chosen from at least this many days of copies, or its rule's whole window
    # when that is shorter (book/copylist.window_short; a partial day counts as found). Only the owner's
    copylist_min_window_days: int = 7


@dataclass
class QualifyConfig:
    """The qualify stage's gates (docs/superpowers/specs/2026-11-06-learning-loop-design.md, Stage 3)."""

    landing_pos: str = "+6"  # the landing the by-wallet lab measures at (the live copy test's regime)
    min_hist_trades: int = 20
    max_hist_trades: int = 3000  # above this the wallet is a bot
    min_win_rate: float = 35.0  # percent
    min_realized_usd: float = 500.0
    max_single_share: float = 0.6  # one coin may not be more than this share of the realized profit
    min_venue_share: float = 0.5  # share of the wallet's trades on pump.fun venues (curve, amm)
    min_n_tape: int = 20
    min_n_tape_strong: int = 10  # enough when the history is strong
    strong_win_rate: float = 60.0
    strong_coins: int = 50
    max_gap3_pct: float = 15.0  # median price gap to the 3rd follower above this = too crowded for our landing
    review_qualified_h: int = 24  # a wallet that waits on its forward check, one kept armed, one that yields
    # a qualified wallet, the kind the book copies (19 Nov 2026): due again after an hour, so every regular lab
    # measures it. Looked at once a day, an armed wallet's two looks were 24.5 h apart and a lab fix reached it a day
    # late. Only the look comes sooner: the rules it is held to are the same
    review_copied_h: int = 1
    review_candidate_h: int = 72
    review_retired_h: int = 168
    lab_interval_h: float = 2.0  # at most one qualify lab per this many hours (the lab is the heavy job)
    max_wallets: int = 300  # due candidates measured per lab
    # The score at the size that pays, beside the verdict (21 Nov 2026): the verdict is scored at the book's 0.2 SOL
    # fill with no bid, where nothing can pay; the edge is at 5 SOL with a 0.2 bid, a market-cap ceiling, in the first
    # two places (labs a5f6b5, 15062c). Each measured wallet's buys of `size_floor_sol` or more, its repeats in a coin
    # too (what a copy sniper sent that minSol copies), between the two market caps (in SOL; the floor at the wallet's
    # buy, the ceiling on our own fill, as OKTech's maxMcapUsd holds it since the 23 Nov smoke test, a refused send
    # charged its priority fee: the ceiling is where the profit is; no floor by default, since the 21 Nov floor test
    # showed OKTech's minMcapUsd does not stop a copy of a buy in a fresh coin), at `size_sol` with `size_bid_sol` at
    # `size_position` on `size_exit`.
    # The place is the one that bid has bought live: the 7 buys at a 0.2 SOL bid on 21-22 Nov stood 1 to 3 buyers
    # behind, 2.1 on average, so the score stands 3rd in line ("+2x"; "+1x" until 23 Nov, a place nobody held).
    # Said, never a gate. size_sol 0: no size score
    size_sol: float = 5.0
    size_bid_sol: float = 0.2
    size_floor_sol: float = 0.95
    size_min_mcap_sol: float = 0.0
    size_max_mcap_sol: float = 100.0  # the ceiling on our own fill (the lab's max_fill_mcap), as maxMcapUsd runs it
    size_position: str = "+2x"
    size_exit: str = "hold12"


@dataclass
class MeasureConfig:
    """The measure stage: live fills audited every five minutes (spec Stage 5)."""

    half_life_days: float = 7.0  # live expectancy decay
    min_arm_fills: int = 30  # fills on one arm before its p75 position becomes the qualify landing
    overlap_secs: int = 600  # re-read this much before the last run (late tape rows)
    lookback_days: int = 7  # window for the bid model and the live expectancy


@dataclass
class LabConfig:
    """The strategy lab (analysis/lab.py collect)."""

    # worker processes one lab spreads its coins over: 0 = every CPU but two (the tape recorder and the services keep
    # theirs), at most 12; 1 = one process, as before 7 Nov. Same results whatever the number.
    workers: int = 0


@dataclass
class Config:
    rpc: RpcConfig = field(default_factory=RpcConfig)
    costs: CostConfig = field(default_factory=CostConfig)
    snipe: SnipeConfig = field(default_factory=SnipeConfig)
    copy: CopyConfig = field(default_factory=CopyConfig)
    verdict: VerdictConfig = field(default_factory=VerdictConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    api: ApiConfig = field(default_factory=ApiConfig)
    live: LiveConfig = field(default_factory=LiveConfig)
    copier: CopierConfig = field(default_factory=CopierConfig)
    oktech: OktechConfig = field(default_factory=OktechConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    operator: OperatorConfig = field(default_factory=OperatorConfig)
    birdeye: BirdeyeConfig = field(default_factory=BirdeyeConfig)
    solanatracker: SolanaTrackerConfig = field(default_factory=SolanaTrackerConfig)
    gmgn: GmgnConfig = field(default_factory=GmgnConfig)
    resources: ResourcesConfig = field(default_factory=ResourcesConfig)
    qualify: QualifyConfig = field(default_factory=QualifyConfig)
    measure: MeasureConfig = field(default_factory=MeasureConfig)
    book: BookConfig = field(default_factory=BookConfig)
    autotune: AutotuneConfig = field(default_factory=AutotuneConfig)
    lab: LabConfig = field(default_factory=LabConfig)
    fees: FeesConfig = field(default_factory=FeesConfig)
    path: Path | None = field(default=None, compare=False, repr=False)
    env_keys: list[str] = field(
        default_factory=list, compare=False, repr=False
    )  # values that came from the environment
    overlay_path: str | None = field(
        default=None, compare=False, repr=False
    )  # the strategist's overlay, when it was read

    @classmethod
    def load(cls, path: str | Path | None = None, overlay: bool = True) -> Config:
        """The owner's file, then the environment, then (unless `overlay` is False) the strategist's overlay."""
        p = Path(path) if path else DEFAULT_PATH
        cfg = cls()
        if p.exists():
            with p.open("rb") as fh:
                _apply(cfg, tomllib.load(fh))
        cfg.path = p
        _apply_env(cfg)
        if overlay:
            _apply_overlay(cfg)
        return cfg

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d.pop("path", None)
        d.pop("env_keys", None)
        d.pop("overlay_path", None)
        return d

    def get(self, dotted: str) -> Any:
        obj: Any = self
        for part in dotted.split("."):
            obj = getattr(obj, part)
        return obj

    def set(self, dotted: str, value: Any) -> Any:
        """Set `section.key` (or `snipe.exit.key`), coercing to the field's type."""
        parts = dotted.split(".")
        obj: Any = self
        for part in parts[:-1]:
            obj = getattr(obj, part)
        name = parts[-1]
        if dataclasses.is_dataclass(obj) and isinstance(getattr(type(obj), name, None), property):
            prop = getattr(type(obj), name)  # a deprecated alias (oktech.sell_fee_sol): its setter does the work
            if prop.fset is None:
                raise KeyError(f"config key {dotted!r} is read-only")
            setattr(obj, name, _coerce(value, type(getattr(obj, name))))
            return getattr(obj, name)
        if not dataclasses.is_dataclass(obj) or name not in {f.name for f in dataclasses.fields(obj)}:
            raise KeyError(f"unknown config key {dotted!r}")
        current = getattr(obj, name)
        coerced = _coerce(value, type(current))
        setattr(obj, name, coerced)
        if dotted in self.env_keys:  # an explicit set is written to the file even where the environment overrides it
            self.env_keys.remove(dotted)
        return coerced

    def save(self, path: str | Path | None = None) -> Path:
        """Write the config file atomically. Values that came from the environment (the Helius key inside the RPC
        URLs, SNIPETECH_* overrides) are written back as the file had them, never as the environment set them."""
        p = Path(path) if path else (self.path or DEFAULT_PATH)
        data = self.to_dict()
        if self.env_keys:
            base = Config()
            if p.exists():
                with p.open("rb") as fh:
                    _apply(base, tomllib.load(fh))
            for dotted in self.env_keys:
                _set_nested(data, dotted, base.get(dotted))
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(dump_toml(data))
        os.replace(tmp, p)
        self.path = p
        return p


OVERLAY_SECTIONS = ("book", "qualify", "fees")  # in [fees] only the strategist's `tune` max leaves (fee_tune_rule)
OVERLAY_FORBIDDEN_WORDS = ("enabled", "wallet", "key", "token", "secret", "url", "path")
# the owner's limits: never changed by the strategist or its overlay, whatever [autotune] bounds lists
NEVER_TUNABLE_KEYS = frozenset({
    "book.max_buys_per_sniper", "book.retire_after_buys", "book.daily_risk_sol", "book.day_stop_sol",
    "book.equity_floor_sol", "book.max_wallets", "book.exit_mode", "book.verified_exits", "book.keep_curve_buys",
    "book.source", "book.copylist_fill_sol", "book.copylist_min_leader_sol", "book.copylist_max_traders",
    "book.copylist_stop_after_buys", "book.copylist_min_window_days",
})  # fmt: skip


def never_tunable(key: str) -> str | None:
    """Why the strategist may never change `key`, or None. The daily caps, the wallet count and the buys a sniper may
    make stay the owner's; so does the buy priority fee, which OKTech charges again on the landed sell of every exit
    (7 of 7 fee-test sells, 6 Nov), so raising it raises the cost of every exit; switches, wallets and keys too."""
    k = key.lower()
    if key in NEVER_TUNABLE_KEYS:
        return "an owner-only limit"
    if k.startswith("book.bid_arms.copylist."):
        return "the copy list's bid is the one its paper scored"
    if k.startswith("book.bid_arms.") and k.endswith(".priority"):
        return "the buy priority fee is charged again on every exit"
    if k.startswith("fees.bounds"):
        return "the owner's outer fee bounds"
    if any(w in k for w in OVERLAY_FORBIDDEN_WORDS):
        return "switches, wallets, keys and paths are the owner's"
    return None


def fee_tune_rule(fees: FeesConfig, key: str) -> dict | None:
    """The rule a strategist's fee key (`fees.tune.<kind>.<number>.max`) is checked against: the owner's outer bounds
    for that kind and number, as {"min", "max"}. None for any other key, an unknown kind or number, or a leaf other
    than max: a `.min` is never the strategist's, because a raised minimum is a bid raised on no fills, the thing the
    policy's rule of evidence forbids (the 6 Nov fee test). So the per-kind caps move inside the owner's bounds and
    never past them, without an [autotune] entry per key."""
    parts = key.split(".")
    if len(parts) != 5 or parts[:2] != ["fees", "tune"] or parts[4] != "max":
        return None
    kind, number = parts[2], parts[3]
    outer = (fees.bounds.get(kind) or {}).get(number)
    if not isinstance(outer, dict) or kind not in FEE_KINDS or number not in FEE_NUMBERS:
        return None
    return {"min": float(outer["min"]), "max": float(outer["max"])}


def overlay_path_for(cfg: Config) -> Path:
    return (
        Path(cfg.autotune.overlay)
        if cfg.autotune.overlay
        else Path(cfg.storage.db_path).resolve().parent / "autotune.toml"
    )


def _leaves(d: dict[str, Any], prefix: str) -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    for k, v in d.items():
        out += _leaves(v, f"{prefix}.{k}") if isinstance(v, dict) else [(f"{prefix}.{k}", v)]
    return out


def _get_leaf(cfg: Any, dotted: str) -> Any:
    obj: Any = cfg
    for part in dotted.split("."):
        obj = obj.get(part) if isinstance(obj, dict) else getattr(obj, part, None)
        if obj is None:
            return None
    return obj


def _overlay_value_ok(rule: dict, value: Any, base: Any) -> bool:
    """An overlay value is applied only while it passes the owner's rule today: one of its choices, or a finite number
    inside its absolute and relative limits (relative to the owner's own value, read before the overlay)."""
    import math

    if "choices" in rule:
        return value in rule["choices"]
    if isinstance(value, bool):
        return False
    try:
        v = float(value)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(v):
        return False
    lo, hi = rule.get("min"), rule.get("max")
    try:
        ref = float(base) if base is not None else None
    except (TypeError, ValueError):
        ref = None
    if ref is not None and "rel_min" in rule:
        lo = ref * float(rule["rel_min"]) if lo is None else max(float(lo), ref * float(rule["rel_min"]))
    if ref is not None and "rel_max" in rule:
        hi = ref * float(rule["rel_max"]) if hi is None else min(float(hi), ref * float(rule["rel_max"]))
    return (lo is None or v >= float(lo) - 1e-12) and (hi is None or v <= float(hi) + 1e-12)


def _set_leaf(cfg: Any, dotted: str, value: Any) -> bool:
    """Set one existing leaf (a dataclass field or a key of a dict field), coerced to its current type; siblings stay."""
    obj: Any = cfg
    *parents, last = dotted.split(".")
    for part in parents:
        obj = obj.get(part) if isinstance(obj, dict) else getattr(obj, part, None)
        if obj is None:
            return False
    if isinstance(obj, dict):
        if last not in obj or isinstance(obj[last], dict):
            return False
        obj[last] = _coerce(value, type(obj[last]))
        return True
    if dataclasses.is_dataclass(obj) and hasattr(obj, last) and not isinstance(getattr(obj, last), dict):
        setattr(obj, last, _coerce(value, type(getattr(obj, last))))
        return True
    return False


def _apply_overlay(cfg: Config) -> None:
    """The strategist's changes (autotune.toml in the data directory) on top of the owner's file, leaf by leaf: only
    [book] and [qualify] keys that the owner's [autotune] bounds list and that are not owner-only (`never_tunable`).
    Anything else in that file is ignored, so a hand-edited or stale overlay cannot lift a daily cap."""
    try:
        path = overlay_path_for(cfg)
        if not path.exists():
            return
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return
    for section in OVERLAY_SECTIONS:
        if isinstance(data.get(section), dict):
            for key, value in _leaves(data[section], section):
                rule = cfg.autotune.bounds.get(key) or fee_tune_rule(cfg.fees, key)
                if rule is None or never_tunable(key) is not None:
                    continue
                if _overlay_value_ok(rule, value, _get_leaf(cfg, key)):
                    _set_leaf(cfg, key, value)
    cfg.overlay_path = str(path)


def _set_nested(d: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    for part in parts[:-1]:
        d = d.setdefault(part, {})
    d[parts[-1]] = value


def _coerce(value: Any, target: type) -> Any:
    if target is type(None):  # an optional field (e.g. oktech.compute_units): a number when the text is one
        if value is None or (isinstance(value, str) and value.strip().lower() in ("", "none", "null")):
            return None
        for cast in (int, float):
            try:
                return cast(value)
            except (TypeError, ValueError):
                continue
        return value
    if target in (list, tuple):
        if isinstance(value, (list, tuple)):
            return list(value)
        return [v.strip() for v in str(value).split(",") if v.strip()]
    if target is bool:
        if isinstance(value, str):
            v = value.strip().lower()
            if v in {"1", "true", "yes", "on"}:
                return True
            if v in {"0", "false", "no", "off"}:
                return False
            raise ValueError(f"not a boolean: {value!r}")
        return bool(value)
    if target is int:
        return int(float(value))
    if target is float:
        return float(value)
    return str(value)


def _merge_fee_table(current: dict[str, dict], value: dict[str, Any]) -> None:
    """Merge a [fees] table (kind -> number -> {min, max}) over the defaults, leaf by leaf."""
    for kind, numbers in value.items():
        if not isinstance(numbers, dict):
            continue
        slot = current.setdefault(kind, {})
        for number, rule in numbers.items():
            if isinstance(rule, dict):
                slot[number] = {**slot.get(number, {}), **{k: float(v) for k, v in rule.items()}}


def _apply(obj: Any, data: dict[str, Any], prefix: str = "") -> None:
    for key, value in data.items():
        if not hasattr(obj, key):
            continue
        current = getattr(obj, key)
        dotted = f"{prefix}.{key}" if prefix else key
        if dataclasses.is_dataclass(current) and isinstance(value, dict):
            _apply(current, value, dotted)
        elif isinstance(current, dict) and isinstance(value, dict):
            if isinstance(obj, AutotuneConfig) and key == "bounds":
                # per rule: a partial rule keeps the default's other limits; `off = true` (or an empty table) removes it
                for k, rule in value.items():
                    if rule in RETIRED_BOUNDS.get(k, ()):
                        continue  # the file's dump of an old default rule, not the owner's choice
                    if not isinstance(rule, dict) or not rule or rule.get("off"):
                        current.pop(k, None)
                    else:
                        current[k] = {**current.get(k, {}), **rule}
            elif isinstance(obj, FeesConfig):
                # per kind, per number: a file that sets [fees.bounds.copy.buy_tip] max keeps every sibling; the
                # strategist's tune starts from the owner's bounds unless the file sets tune itself
                _merge_fee_table(current, value)
                if key == "bounds" and "tune" not in data:
                    obj.tune = {k: {n: dict(r) for n, r in v.items()} for k, v in current.items()}
            elif isinstance(obj, OperatorConfig) and key == "prices":
                current.update({k: v for k, v in value.items() if v not in RETIRED_OPERATOR_PRICES.get(k, ())})
            else:
                current.update(value)  # a dict field (e.g. operator.prices) is merged over its defaults
        elif value in RETIRED_DEFAULTS.get(dotted, ()):
            continue  # the file's dump of an old default, not the owner's choice
        else:
            setattr(obj, key, _coerce(value, type(current)))


# a setting whose name has one of these words may hold a key or an address: the drift says it differs, never its value
HIDDEN_WORDS = frozenset({"key", "keys", "token", "secret", "url", "urls", "password", "wallet", "wallets", "keypair",
                          "webhook", "endpoint"})  # fmt: skip


def _hidden(dotted: str) -> bool:
    return any(word in HIDDEN_WORDS for part in dotted.lower().split(".") for word in part.split("_"))


def settings_drift(path: str | Path) -> dict[str, Any]:
    """What the settings file sets, against today's defaults (`doctor --settings`). The server's file is `init`'s dump
    of every default of its day, so each line of `differs` is either somebody's choice or a default that changed in the
    code and never reached this machine; a line of `retired` is one of the latter that the loader already replaces.

    `differs`: {setting: {"file": its value, "default": today's}}, or {"hidden": True} where the name could hold a
    key. `retired`: {setting: {"file": the old default, "now": the value in force}}. `unknown`: settings no code reads.
    `same`: how many settings the file sets to today's default."""
    p = Path(path)
    out: dict[str, Any] = {"path": str(p), "differs": {}, "retired": {}, "unknown": [], "same": 0}
    if not p.exists():
        return out
    with p.open("rb") as fh:
        _drift(Config(), tomllib.load(fh), "", out)
    out["differs"], out["retired"] = dict(sorted(out["differs"].items())), dict(sorted(out["retired"].items()))
    out["unknown"].sort()
    return out


def _drift(obj: Any, data: dict[str, Any], prefix: str, out: dict[str, Any]) -> None:
    for key, value in data.items():
        dotted = f"{prefix}.{key}" if prefix else key
        free = isinstance(obj, dict)  # a table of the file's own keys (operator.prices, the fee and autotune bounds)
        if not free and not hasattr(obj, key):
            out["unknown"] += [leaf for leaf, _ in _leaves(value, dotted)] if isinstance(value, dict) else [dotted]
            continue
        current = obj.get(key) if free else getattr(obj, key)
        if prefix == "autotune.bounds" and value in RETIRED_BOUNDS.get(key, ()):
            out["retired"][dotted] = {"file": value, "now": current}
        elif isinstance(value, dict):
            table = current if dataclasses.is_dataclass(current) or isinstance(current, dict) else {}
            _drift(table, value, dotted, out)
        elif value in RETIRED_DEFAULTS.get(dotted, ()) or (
            prefix == "operator.prices" and value in RETIRED_OPERATOR_PRICES.get(key, ())
        ):
            out["retired"][dotted] = {"file": value, "now": current}
        elif current is not None and _same(value, current):
            out["same"] += 1
        else:
            out["differs"][dotted] = {"hidden": True} if _hidden(dotted) else {"file": value, "default": current}


def _same(value: Any, current: Any) -> bool:
    try:
        return bool(_coerce(value, type(current)) == current)
    except (TypeError, ValueError):
        return False


_ENV = {
    "SNIPETECH_RPC_URL": "rpc.http_url",
    "SNIPETECH_WS_URL": "rpc.ws_url",
    "SNIPETECH_RPC_RPS": "rpc.max_rps",
    "SNIPETECH_DB": "storage.db_path",
    "SNIPETECH_RETAIN_DAYS": "storage.retain_days",
    "SNIPETECH_API_KEY": "api.api_key",
    "SNIPETECH_WEBHOOK_URL": "live.webhook_url",
    "SNIPETECH_MODEL": "agent.model",
}


def _apply_env(cfg: Config) -> None:
    for env, dotted in _ENV.items():
        if os.environ.get(env):
            cfg.set(dotted, os.environ[env])
            cfg.env_keys.append(dotted)
    # Convenience: HELIUS_API_KEY alone is enough to use Helius mainnet.
    if os.environ.get("HELIUS_API_KEY") and not os.environ.get("SNIPETECH_RPC_URL"):
        key = os.environ["HELIUS_API_KEY"]
        cfg.rpc.http_url = f"https://mainnet.helius-rpc.com/?api-key={key}"
        cfg.rpc.ws_url = f"wss://mainnet.helius-rpc.com/?api-key={key}"
        cfg.env_keys += ["rpc.http_url", "rpc.ws_url"]
        if cfg.rpc.max_rps <= 8 and not os.environ.get("SNIPETECH_RPC_RPS"):
            cfg.rpc.max_rps = 40
            cfg.env_keys.append("rpc.max_rps")


def _toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def _toml_key(k: str) -> str:
    """A bare key when TOML allows it, else a quoted one (the [autotune] bounds are keyed by dotted config paths)."""
    return k if _BARE_KEY.match(k) else _toml_value(k)


def dump_toml(data: dict[str, Any], prefix: str = "") -> str:
    scalars = {
        k: v for k, v in data.items() if not isinstance(v, dict) and v is not None
    }  # TOML has no null: a None is left out
    tables = {k: v for k, v in data.items() if isinstance(v, dict)}
    lines: list[str] = []
    if prefix and scalars:
        lines.append(f"[{prefix}]")
    for k, v in scalars.items():
        lines.append(f"{_toml_key(k)} = {_toml_value(v)}")
    if scalars:
        lines.append("")
    for k, v in tables.items():
        lines.append(dump_toml(v, f"{prefix}.{_toml_key(k)}" if prefix else _toml_key(k)))
    return "\n".join(lines)
