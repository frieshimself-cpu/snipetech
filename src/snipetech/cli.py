"""snipetech command line."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import json
import logging
import os
import signal
import sys
import time
from pathlib import Path

import httpx

from . import __version__
from . import report as R
from .config import Config, dump_toml, provider_on
from .oktech import OktechError
from .service import Service
from .solana.rpc import RpcError
from .store import LIST_NAMES


def _progress(msg: str) -> None:
    print(f"  … {msg}", file=sys.stderr, flush=True)


def _discover_sources(cfg) -> dict:
    """The sources `discover run --sources` knows by name, each as a way to make it."""
    from .discovery.sources import (
        BirdeyeSource,
        CoinFirstBuyersSource,
        GmgnSource,
        OwnerSource,
        SolanaTrackerSource,
        TapeSource,  # fmt: skip
        VybeSource,
        WinnersSource,
    )

    return {"tape": TapeSource, "winners": WinnersSource, "owner": OwnerSource,
            "solanatracker": lambda: SolanaTrackerSource(90), "solanatracker30": lambda: SolanaTrackerSource(30, pages=3),
            "birdeye": lambda: BirdeyeSource(top_coins=cfg.birdeye.top_coins), "coinfirst": CoinFirstBuyersSource,
            "vybe": VybeSource, "gmgn": lambda: GmgnSource(every_secs=cfg.gmgn.every_hours * 3600)}  # fmt: skip


def _discover(args, cfg) -> int:
    """`snipetech discover run`: build the data clients the environment has keys for, run every source, print the summary."""
    import time

    from .discovery.run import run_discover
    from .discovery.sources import DiscoverContext, default_sources
    from .service import Service

    svc = Service(cfg)
    clients = []
    try:
        ctx = DiscoverContext(svc=svc, cfg=cfg, now=time.time(), log=lambda m: print(m, file=sys.stderr, flush=True))
        made = _data_clients(cfg, svc, ctx.budgets)  # Birdeye and SolanaTracker: off since 20 Nov (provider_on)
        ctx.birdeye, ctx.solanatracker = made.get("birdeye"), made.get("solanatracker")
        clients += list(made.values())
        if os.environ.get("VYBE_API_KEY"):
            from .vybe import Vybe

            ctx.vybe = Vybe(budget_requests=ctx.budgets["vybe"], counter=_usage(svc, "vybe"))
            clients.append(ctx.vybe)
        if os.environ.get("GMGN_API_KEY"):
            from . import gmgn

            ctx.gmgn = gmgn.Gmgn(rate=cfg.gmgn.weight_per_sec, counter=_gmgn_mark(lambda: svc.store))
            clients.append(ctx.gmgn)
        if args.sources:
            table = _discover_sources(cfg)
            sources = [table[n.strip()]() for n in args.sources.split(",") if n.strip()]
        else:
            sources = default_sources(ctx)
        out = run_discover(ctx, sources, pace=not args.sources)  # sources asked for by name look now
        out["sources"] = [s.name for s in sources]
        print(json.dumps(out, indent=1, default=str))
        return 0
    finally:
        for c in clients:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        svc.reset_tape_store()
        svc.store.close()


def _measure(args, cfg) -> int:
    import time

    from .measure.run import backfill, run_measure
    from .service import Service

    svc = Service(cfg)

    if args.action == "report":
        from .measure.report import fee_test_report, render_fee_test

        try:
            rep = fee_test_report(svc.store, cfg.operator.wallet, args.since if args.since is not None else int(time.time() - 86400),
                                  until_ts=args.until)  # fmt: skip
        finally:
            svc.store.close()
        print(json.dumps(rep, indent=1, default=str) if args.json else render_fee_test(rep))
        return 0

    async def go():
        try:
            if args.action == "backfill":
                if args.since is None:
                    raise SystemExit("measure backfill: --since <unix seconds> is required")
                return await backfill(svc, cfg, args.since, args.until or int(time.time()))
            return await run_measure(svc, cfg, time.time(), since_ts=args.since)
        finally:
            await svc.close()
            svc.store.close()

    print(json.dumps(asyncio.run(go()), indent=1, default=str))
    return 0


def _landing(args, cfg) -> int:
    """`snipetech landing`: one buy of ours (--sig) or every buy of a wallet in the last minutes, each placed against
    the wallet it copied from the chain's own blocks (measure/chain_landing.py). Read-only RPC calls."""
    import time

    from .measure import chain_landing as CL
    from .measure.classify import copy_sniper_rows, leaders_at
    from .service import Service

    wallet = args.wallet or cfg.operator.wallet
    if not args.sig and not wallet:
        print("landing: give --sig <a buy of ours>, or --wallet <our wallet> (no [operator] wallet is configured)",
              file=sys.stderr)  # fmt: skip
        return 2
    svc = Service(cfg)
    now = time.time()
    tape = svc.tape_store
    try:
        since_tape = int(min(a for a, _b in tape.tape_spans()))
    except ValueError:
        since_tape = int(now - 7 * 86400)
    known: dict = {}

    def mates(leader: str):
        if leader not in known:
            known[leader] = CL.known_mates(tape, leader, since_tape)
        return known[leader]

    own = CL.own_wallets(svc.store, cfg) | ({wallet} if wallet else set())
    common = {"mates": mates, "own": own, "labels": svc.store.labels(), "services": svc.store.labels("service")}
    rows_copy = copy_sniper_rows(svc.store)

    async def go():
        try:
            if args.sig:
                tx = await svc.rpc.get_transaction(args.sig)
                ts = (tx or {}).get("blockTime") or now
                leaders = args.leader or sorted(leaders_at(rows_copy, ts))
                return [await CL.read_landing(svc.rpc, args.sig, leaders, wallet=args.wallet, tx=tx, **common)]
            # each buy against the wallets asked for; without any, the wallets our copy snipers copied at its time
            leaders = args.leader or (lambda ts: sorted(leaders_at(rows_copy, ts)))
            return await CL.wallet_landings(svc.rpc, wallet, leaders, int(now - args.since_minutes * 60), int(now),
                                            **common)  # fmt: skip
        finally:
            await svc.close()
            svc.store.close()

    rows = asyncio.run(go())
    print(json.dumps({"rows": rows}, indent=1, default=str) if args.json else CL.render(rows))
    return 0


def _events(args, cfg) -> int:
    import time

    from .events.run import installed_code, poll_feeds, poll_loop, scan_tape
    from .service import Service

    svc = Service(cfg)
    clients: dict = {}
    try:
        if args.action == "edge":
            from .analysis.lab_lock import lab_lock
            from .events.run import event_edge

            # where in the block after the event the buy lands (the hunt landing unless --landing says another)
            with lab_lock(Path(cfg.storage.db_path).resolve().parent, wait=True):
                out = event_edge(svc.store, cfg, time.time(), landing=args.landing, tape=svc.tape_store)
            print(json.dumps(out, indent=1, default=str))
            return 0
        if args.action == "scan":
            from .events.dev import dev_transfers

            out = scan_tape(svc.store, time.time(), hours=args.hours, tape=svc.tape_store)

            async def dev():
                try:
                    return await dev_transfers(svc, int(time.time() - args.hours * 3600), now=time.time())
                finally:
                    await svc.close()

            out["dev"] = asyncio.run(dev())
            print(json.dumps(out, indent=1))
            return 0
        clients.update(_data_clients(cfg, svc))  # their trending lists: off since 20 Nov (provider_on)
        if args.raw:
            out = {}
            st = clients.get("solanatracker")
            be = clients.get("birdeye")
            if st is not None:
                out["solanatracker_trending"] = st._get("/tokens/trending/1h", {})
                out["solanatracker_graduating"] = st._get("/tokens/multi/graduating", {})
            if be is not None:
                out["birdeye_trending"] = be._get(
                    "/defi/token_trending", {"sort_by": "rank", "sort_type": "asc", "offset": 0, "limit": 3}, 30
                )
            text = json.dumps(out, indent=1, default=str)
            print(text[:6000])
            return 0
        if args.once:
            print(
                json.dumps(
                    poll_feeds(svc.store, clients, time.time(), log=lambda m: print(m, file=sys.stderr, flush=True)),
                    indent=1,
                )
            )
            return 0
        poll_loop(
            svc.store, clients, interval=args.interval, log=lambda m: print(m, flush=True), version=installed_code
        )  # a deploy restarts nothing else: ends for its unit to restart it
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        for c in clients.values():
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        svc.store.close()


async def dump_transaction(svc, signature: str) -> str:
    """One getTransaction result (version 1, json encoding) as text; the way real fixtures reach tests/fixtures/tx/."""
    tx = await svc.rpc.get_transaction(signature)
    return (
        json.dumps(tx, indent=1, default=str)
        if tx is not None
        else json.dumps({"error": "not found", "signature": signature})
    )


def _data_clients(cfg, svc, budgets: dict | None = None) -> dict:
    """The Birdeye and SolanaTracker clients discovery and the events poll call: one for each provider that is switched
    on and has its key (config.provider_on; both off since 20 Nov 2026), none otherwise. `budgets`: discovery's share
    of the day (DiscoverContext.budgets); without it, the provider's own daily bound."""
    out: dict = {}
    if provider_on(cfg, "birdeye"):
        from .birdeye import Birdeye

        cu = cfg.birdeye.daily_cu if budgets is None else min(cfg.birdeye.daily_cu, budgets["birdeye_cu"])
        out["birdeye"] = Birdeye(budget_cu=cu, counter=_usage(svc, "birdeye"))
    if provider_on(cfg, "solanatracker"):
        from .solanatracker import SolanaTracker

        if budgets is None:
            out["solanatracker"] = SolanaTracker(counter=_usage(svc, "solanatracker"))
        else:
            out["solanatracker"] = SolanaTracker(budget_requests=budgets["solanatracker"],
                                                 counter=_usage(svc, "solanatracker"))  # fmt: skip
    return out


def _provider_or_exit(cfg, name: str) -> None:
    """A command that names a switched-off provider says so and calls nothing (a cancelled plan would only refuse)."""
    if not getattr(getattr(cfg, name), "enabled", False):
        shown = {"birdeye": "Birdeye", "solanatracker": "SolanaTracker"}[name]
        raise SystemExit(f"{shown} is switched off (20 Nov 2026: no wallet that passed the checks came from it and its "
                         f"lists lose as buy signals; GMGN covers discovery): nothing was called. `enabled = true` "
                         f"under [{name}] in the settings brings it back, with its key in /etc/snipetech/env.")  # fmt: skip


def _usage(svc, provider: str):
    """A counter the data clients call after each request; the store's monthly tally feeds the operator's resource checks."""

    def count(n: int) -> None:
        try:
            svc.store.usage_add(provider, int(n))
        except Exception:  # noqa: BLE001 - never let bookkeeping break a query
            pass

    return count


def _usage_from_cfg(cfg, provider: str):
    """Same, for commands that open no Service: a short-lived Store on the configured database."""
    from .store import Store

    def count(n: int) -> None:
        try:
            st = Store(cfg.storage.db_path)
            try:
                st.usage_add(provider, int(n))
            finally:
                st.close()
        except Exception:  # noqa: BLE001
            pass

    return count


def _gmgn_mark(store_of):
    """The GMGN client's counter: the weight of every answered request into the month's tally, and the time GMGN last
    answered (the doctor's row). `store_of` gives the store to write to."""

    def count(weight: int) -> None:
        from . import gmgn

        with contextlib.suppress(Exception):  # never let bookkeeping break a query
            gmgn.mark_answered(store_of(), weight)

    return count


WATCH_WRITE_SECS = 2.0  # the longest the launch watch waits for the database's write lock at a status line


def _gmgn_brief_mark(store):
    """The launch watch's `record`: the weight since its last status line into the month's tally and the time GMGN last
    answered, each write waiting WATCH_WRITE_SECS at most for a write lock another process holds, and raising past
    them: the watch carries the weight to its next status line (fourth review of 25 Nov: two writes of up to the
    store's 600 s each held the watch up to 20 minutes). `store` is the watch's own: no other write goes through it."""
    store.LOCK_PATIENCE = 0.0  # one try, no waiting out
    store.conn.execute(f"PRAGMA busy_timeout = {int(WATCH_WRITE_SECS * 1000)}")

    def record(weight: int) -> None:
        from . import gmgn

        gmgn.mark_answered(store, weight)

    return record


def _gmgn(args, cfg) -> int:
    """`snipetech gmgn <action>`: one look-up on GMGN, printed as JSON. A refusal is printed the same way
    ({"ok": false, "status", "error"}: GMGN's own words, the key scrubbed) and ends with exit code 1; a wrong
    argument with 2. Reading only: there is no action that trades. `launch-watch` runs for its --minutes and prints
    how it went at its end; `launch-score` reads the watch's file and asks GMGN nothing."""
    from . import gmgn
    from .store import Store

    if args.action == "launch-score":
        return _gmgn_launch_score(args, cfg)
    store = Store(cfg.storage.db_path)
    code = 0
    try:
        mark = _gmgn_mark(lambda: store)
        if args.action == "ping":
            out = gmgn.ping(rate=cfg.gmgn.weight_per_sec, counter=mark)
        elif args.action == "launch-watch":
            out, code = _gmgn_launch_watch(args, cfg, _gmgn_brief_mark(store))
        else:
            try:
                client = gmgn.Gmgn(rate=cfg.gmgn.weight_per_sec, counter=mark, chain=args.chain)
            except gmgn.GmgnError as exc:
                out = {"ok": False, "status": None, "error": str(exc)}
            else:
                try:
                    out = gmgn.action(
                        client,
                        args.action,
                        args.target,
                        period=args.period or cfg.gmgn.period,
                        limit=args.limit,
                        stats=args.stats,
                        interval=args.interval,
                        resolution=args.resolution,
                        hours=args.hours,
                        platforms=args.platform,
                        tag=args.tag,
                        order_by=args.order_by,
                        coins=args.coins,
                        kinds=args.kinds,
                        pages=args.pages,
                        raw=args.raw,
                        log=_progress,
                        store=store,
                        chain=args.chain,
                    )
                except gmgn.GmgnError as exc:
                    out = {"ok": False, "status": exc.status, "error": str(exc)}
                except ValueError as exc:
                    out, code = {"ok": False, "status": None, "error": str(exc)}, 2
                finally:
                    client.close()
    finally:
        store.close()
    print(json.dumps(out, indent=None if args.json else 1, default=str))
    return code or (0 if out.get("ok") else 1)


def _gmgn_launch_watch(args, cfg, mark) -> tuple[dict, int]:
    """`gmgn launch-watch`: a chain's new launches for --minutes, then their candles and security once settled
    (analysis/launch_watch.py), written beside the database. A wrong number ends it with exit code 2, unasked."""
    from . import gmgn
    from .analysis import launch_watch

    given = {k: v for k, v in (("every", args.every), ("settle_secs", args.settle_secs)) if v is not None}
    try:  # the numbers first: a wrong one is exit 2 whether or not a key is set
        launch_watch.watch_numbers(args.minutes, **given)
    except ValueError as exc:
        return {"ok": False, "status": None, "error": str(exc)}, 2
    try:  # the weight of its answers goes to the database through the watch, once a status line (`record`)
        client = gmgn.Gmgn(rate=cfg.gmgn.weight_per_sec, chain=args.chain)
    except gmgn.GmgnError as exc:
        return {"ok": False, "status": None, "error": str(exc)}, 0
    try:
        data = Path(cfg.storage.db_path).resolve().parent
        return launch_watch.watch(client, data, minutes=args.minutes, log=_progress, record=mark, **given), 0
    except ValueError as exc:
        return {"ok": False, "status": None, "error": str(exc)}, 2
    finally:
        client.close()


def _gmgn_launch_score(args, cfg) -> int:
    """`gmgn launch-score`: what an early buyer of the watched launches would have made (analysis/launch_watch.py),
    from the watch's file beside the database: no key, no database, nothing asked of GMGN."""
    from .analysis import launch_watch

    given = {k: v for k, v in (("size_usd", args.size_usd), ("gas_usd", args.gas_usd), ("fee_pct", args.fee_pct))
             if v is not None}  # fmt: skip
    try:
        out, code = launch_watch.score(Path(cfg.storage.db_path).resolve().parent, args.chain, **given), 0
    except ValueError as exc:
        out, code = {"ok": False, "status": None, "error": str(exc)}, 2
    print(json.dumps(out, indent=None if args.json else 1, default=str))
    return code or (0 if out.get("ok") else 1)


def _out(args, data, render=None) -> None:
    if args.json or render is None:
        print(json.dumps(data, indent=2, default=str))
    else:
        print(render(data))


def _position(v: str) -> str:
    if v in ("start", "middle", "end") or (v.startswith("+") and v[1:].isdigit()):
        return v
    raise argparse.ArgumentTypeError("start, middle, end or +N (e.g. +1); a hunt, whale or burst trigger's own "
                                     "landing is --hunt-landing +N@D (e.g. +7@1)")  # fmt: skip


def _rearm_secs(text: str) -> float:
    """`lab --rearm`: seconds, 0 or more."""
    try:
        secs = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"seconds, 0 or more, not {text!r}") from exc
    if not secs >= 0:
        raise argparse.ArgumentTypeError(f"seconds, 0 or more, not {text!r}")
    return secs


def _hunt_landing(v: str) -> tuple[int, str]:
    """--hunt-landing +N@D: where the run's hunt, whale and burst triggers land (paper.parse_hunt_landing)."""
    from .analysis.paper import parse_hunt_landing

    try:
        return parse_hunt_landing(v)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _trigger(v: str):
    """--trigger: an agent's own hypothesis, refused with its reason before any lab starts (lab.parse_trigger)."""
    from .analysis.lab import parse_trigger

    try:
        return parse_trigger(v)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _hours(v: str) -> float:
    """--hours: a window of the newest tape; an infinite one would crash the job after it took the lab lock."""
    h = float(v)
    if not 0 < h < float("inf"):
        raise argparse.ArgumentTypeError("a number of hours above 0")
    return h


def _until(v: str) -> int:
    """lab --until: the end of the lab's window, as unix seconds or a UTC time (`lab_window.parse_until`)."""
    from .analysis.lab_window import parse_until

    try:
        return parse_until(v)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _sol_or_off(v: str) -> float | str:
    """operate risk --day-stop / --floor: a number of SOL, or off (the owner's widened yes of 7 Nov ~12:10 UTC: "Just
    make it so live trading never stops"). Anything else is refused without being repeated (it may be a pasted key)."""
    word = str(v).strip().lower()
    if word == "off":
        return "off"
    try:
        return float(word)
    except ValueError:
        raise argparse.ArgumentTypeError("a number of SOL, or off") from None


def _place_rule(v: str) -> tuple[int, int]:
    """oktech cycle --place-stop N/M: N misses among the last M placed copies, 1 <= N <= M."""
    try:
        n, m = (int(x) for x in str(v).split("/"))
    except ValueError:
        raise argparse.ArgumentTypeError("N/M, two whole numbers: 2/3 stops at 2 misses in the last 3") from None
    if not 1 <= n <= m:
        raise argparse.ArgumentTypeError(f"{n}/{m}: N must be 1 or more and no more than M")
    return n, m


COPY_VENUES = ("pumpfun", "pumpswap")  # OKTech's keys for the venues a copy sniper may buy on (oktech.COPY_PLATFORMS)


def _platforms(v: str) -> tuple[str, ...]:
    """oktech copylist --platforms pumpfun[,pumpswap]: the venues the copy snipers may buy on, OKTech's own keys."""
    names = tuple(x.strip() for x in str(v).split(",") if x.strip())
    bad = [x for x in names if x not in COPY_VENUES]
    if not names or bad:
        raise argparse.ArgumentTypeError(f"{v!r}: one or both of {', '.join(COPY_VENUES)}, comma-separated")
    return names


def build_parser() -> argparse.ArgumentParser:
    # allow_abbrev=False, here and on every command's parser below (a sub-parser does not inherit it): a flag is
    # written in full. Until 12 Nov any prefix of one was read as the flag, so `--max-cred 9e9 --month 1e12` lifted
    # both credit limits of `history amm-backfill` past the agents' check, which looked for the full spellings.
    p = argparse.ArgumentParser(prog="snipetech", description="Decide what to snipe and who to copy on pump.fun.",
                                allow_abbrev=False)  # fmt: skip
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--config", help="config file (default ./snipetech.toml or $SNIPETECH_CONFIG)")
    p.add_argument("--db", help="SQLite database path")
    p.add_argument("--rpc", help="Solana RPC HTTP URL")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--profile", action="store_true",
                   help="run the command as it is and write the functions that took the most time to "
                        "jobs/profile-<command>-<time>.log in the data directory (a lab then runs on one process)")  # fmt: skip
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name: str, help: str, json_flag: bool = True) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help, description=help, allow_abbrev=False)
        if json_flag:
            sp.add_argument("--json", action="store_true", help="machine-readable output")
        return sp

    sp = cmd("init", "write a snipetech.toml with all defaults", json_flag=False)
    sp.add_argument("--force", action="store_true")

    cmd("status", "database and RPC status")
    sp = cmd("doctor", "check RPC speed, websocket support and agent credentials")
    sp.add_argument("--stream-replay", type=int, default=0, metavar="SLOTS",
                    help="instead: subscribe the tape's stream this many slots back and print the order its "
                         "transactions, slot ticks and block summaries came in (how a recorder may resume)")  # fmt: skip
    sp.add_argument("--secs", type=float, default=20.0, help="how long --stream-replay listens")
    sp.add_argument("--feed-latency", type=float, default=0.0, metavar="SECS",
                    help="instead: listen this long to pump.fun at processed (every slot status, failed sends too) "
                         "and print how many ms after a slot's first shred each step of it and its first "
                         "transaction reach this machine (the tape's own stream stays at confirmed)")  # fmt: skip
    sp.add_argument("--trigger-latency", type=float, default=0.0, metavar="SECS",
                    help="instead: the speed test's logger (docs/own-buyer.md): listen this long and write, for every "
                         "pump.fun curve buy of --min-sol or more and every social fee claim, how many ms were left in "
                         "its block when it reached this machine, to speed/trigger-latency-<time>.jsonl; prints the "
                         "summary and its verdict (go when at least half came with more than --margin-ms left)")  # fmt: skip
    sp.add_argument("--min-sol", type=float, default=1.0, help="--trigger-latency: the smallest buy that is a trigger")
    sp.add_argument("--wallets", metavar="FILE",
                    help="--trigger-latency: the leaders the verdict is about, one address a line (default: every buy)")  # fmt: skip
    sp.add_argument("--margin-ms", type=float, default=50.0,
                    help="--trigger-latency: the ms a buy needs left in the block: the trips from the leader to us "
                         "and back plus the time to decide and send (about 30-50 near Frankfurt, 150+ for a far "
                         "leader; docs/own-buyer.md)")  # fmt: skip
    sp.add_argument("--send-paths", type=int, default=0, metavar="N",
                    help="instead: ask each Jito block engine for its tip accounts and ping each Helius Sender region, "
                         "N rounds a second apart, and print the ms each took (the first with its handshake, the rest "
                         "on the open connection) and the nearest of each; sends no transaction (docs/own-buyer.md: "
                         "run it on the machine that will send)")  # fmt: skip
    sp.add_argument("--settings", action="store_true",
                    help="instead: what the settings file sets differently from today's defaults (a file written by "
                         "`init` pins the defaults of its day; values that could hold a key are not shown)")  # fmt: skip
    sp.add_argument("--claude", action="store_true",
                    help="instead: one small request to each model the agents run on, shaped like a turn's: which "
                         "way in is used (the direct API, OpenRouter, Amazon Bedrock) and whether it answers")  # fmt: skip
    sp.add_argument("--key", action="store_true",
                    help="instead: what OpenRouter says of the agents' own key: its limit, what is left of it, when "
                         "it is refilled and when the key ends (a read with that key; nothing is spent)")  # fmt: skip

    sp = cmd("config", "show / get / set configuration", json_flag=False)
    sp.add_argument("action", choices=["show", "get", "set"])
    sp.add_argument("key", nargs="?")
    sp.add_argument("value", nargs="?")

    sp = cmd("index-launches", "index every pump.fun launch (creates only) to find serial deployers cheaply")
    sp.add_argument("--hours", type=float, default=6.0)
    sp.add_argument("--max", type=int, default=200_000, help="max creates to fetch")

    sp = cmd("deployer", "should you snipe this deployer? (rinse rate, EV, best exits)")
    sp.add_argument("address")
    sp.add_argument("--launches", type=int, help="max launches to analyze")
    sp.add_argument("--family", action="store_true", help="include sibling wallets funded by the same wallet")
    sp.add_argument("--no-refresh", action="store_true", help="use local data only")
    _snipe_overrides(sp)

    sp = cmd("mint", "look up a launch and its deployer's verdict")
    sp.add_argument("mint")
    sp.add_argument("--analyze", action="store_true", help="analyze the deployer if it has no verdict yet")

    sp = cmd("copy", "is copytrading this wallet worth it for you?")
    sp.add_argument("wallet")
    sp.add_argument("--days", type=float)
    sp.add_argument("--size", type=float, help="copy size in SOL")
    sp.add_argument(
        "--proportional",
        type=float,
        metavar="RATIO",
        help="copy RATIO x the wallet's SOL per buy instead of a fixed size",
    )
    sp.add_argument("--latency", type=int, help="your landing latency in slots (buy and sell)")
    sp.add_argument("--no-refresh", action="store_true")

    sp = cmd("copy-rank", "rank the wallets given (arguments or --file) as copy targets; refused with none")
    sp.add_argument("wallets", nargs="*")
    sp.add_argument("--file", help="file with one wallet per line")
    sp.add_argument("--days", type=float)
    sp.add_argument("--no-refresh", action="store_true")
    sp.add_argument("--source", choices=["tape", "birdeye"], default="tape",
                    help="birdeye: a 30-day PnL summary per wallet from Birdeye (30 CU each) instead of replaying RPC history")  # fmt: skip

    sp = cmd("audit", "post-mortem of your own sniper wallet + latency calibration")
    sp.add_argument("wallet")
    sp.add_argument("--days", type=float, default=7.0)
    sp.add_argument("--apply-calibration", action="store_true", help="write measured latency into the config")
    sp.add_argument("--no-refresh", action="store_true")

    sp = cmd("optimize", "search entry/exit/size for one deployer or all indexed launches")
    sp.add_argument("--deployer")
    sp.add_argument("--days", type=float, default=7.0)
    _snipe_overrides(sp)

    sp = cmd("backtest", "walk-forward test of deployer-selection rules over indexed launches")
    sp.add_argument("--days", type=float, default=7.0)
    _snipe_overrides(sp)

    sp = cmd("top-deployers", "leaderboard of repeat deployers in the local data")
    sp.add_argument("--min-launches", type=int, default=3)
    sp.add_argument("--days", type=float, default=30.0)
    sp.add_argument("--limit", type=int, default=30)
    sp.add_argument(
        "--backfill",
        type=int,
        default=0,
        metavar="K",
        help="first fetch trade windows for the K most active repeat deployers",
    )

    sp = cmd(
        "sniper", "reverse-engineer another sniper: exact fees/tips/slippage/router + inferred entries, exits, filters"
    )
    sp.add_argument("wallet")
    sp.add_argument("--days", type=float, default=3.0)
    sp.add_argument("--no-refresh", action="store_true")
    sp.add_argument(
        "--deep",
        type=int,
        default=0,
        metavar="N",
        help="fetch the whole market during its last N holds (trailing stops etc.; ~hundreds of txs each)",
    )

    sp = cmd("snipers", "leaderboard of wallets that land in the first slots of launches, by realized PnL")
    sp.add_argument("--days", type=float, default=3.0)
    sp.add_argument("--min-snipes", type=int, default=5)
    sp.add_argument("--limit", type=int, default=30)

    sp = cmd(
        "rescore",
        "score again the deployers a launch of whom closed since their last score, from the tape's copy (the recorder "
        "did this beside its streams until 11 Nov)",
    )
    sp.add_argument("--limit-secs", type=float, default=900.0, help="stop starting analyses after this long")
    sp.add_argument("--hours", type=float, default=24.0, help="a launch that closed longer ago makes nobody due")
    sp = cmd("profitable-devs", "dev wallets that are profitable to snipe, with the bribe needed to land early")
    sp.add_argument("--min-launches", type=int, default=3)
    sp.add_argument("--days", type=float, default=7.0)
    sp.add_argument("--limit", type=int, default=20)
    sp.add_argument(
        "--backfill",
        type=int,
        default=0,
        metavar="K",
        help="first fetch + fingerprint trade windows for the K most active repeat deployers",
    )
    sp.add_argument(
        "--quick", action="store_true", help="skip the exit optimizer (faster, but verdicts can differ from `deployer`)"
    )

    sp = cmd("fees", "what snipers pay to land early (priority + tips) and the EV of each bribe level for you")
    sp.add_argument("--deployer", help="one deployer's launches instead of everything indexed")
    sp.add_argument("--days", type=float, default=1.0)
    sp.add_argument("--no-refresh", action="store_true")

    sp = cmd("label", "name an address (router, tip/fee destination, wallet, KOL) in reports and studies")
    sp.add_argument("address", nargs="?")
    sp.add_argument("name", nargs="?")
    sp.add_argument(
        "--kind",
        choices=["service", "router", "wallet", "kol", "smart", "dev", "own", "bundler", "cand", "sniper"],
        default="service",
        help="cand: a wallet picked by hand as a copy candidate; it is queued for qualify ahead of the backlog. "
        "sniper: a launch sniper, the group a lab wallet rule reads with group sniper (`winners --snipers`)",
    )
    sp.add_argument(
        "--file", help="bulk: one address per line, optional name after it (e.g. a KOL list with --kind kol)"
    )

    sp = cmd(
        "lab",
        "search the recorded market (`watch --tape`) for strategies that pay at your speed: trigger x exit, out of sample",
    )
    sp.add_argument("--latency", type=int, default=0, help="slots between the trigger and your buy (0 = same slot)")
    sp.add_argument(
        "--position",
        type=_position,
        default="middle",
        help="where in that slot you land: start, middle, end, or +N (N trades in the token ahead of you); launch, "
        "hunt, whale and burst triggers are always scored where a hunt buy lands (a launch a slot after the create)",
    )
    sp.add_argument("--buy", type=float, default=None, help="SOL per buy (default 0.2; with --recipe the bot's size)")
    sp.add_argument("--per-tx", type=float, default=None,
                    help="SOL per transaction (priority + tip + base + failed duplicate sends; default: the measured "
                         "cost, half the low bid's measured round trip, the last one measured after a week without "
                         "enough fills, 0.0045 until one is measured, as `paper freeze` charges; the output names the "
                         "cost and where it came from)")  # fmt: skip
    sp.add_argument("--top", type=int, default=10)
    sp.add_argument("--recipe", metavar="NAME",
                    help="a winning bot's recipe by name instead of typed triggers (6z91: the copy bot's copy half; "
                         "6z91-quick: the same rules on its faster clock; 6z91-big and fhbh1d-big: the bigger tasks "
                         "behind the big wallets): its family of triggers, "
                         "every exit of the search set and the bot's own exit, at the bot's size and bid unless --buy "
                         "/ --buy-bid say another. It follows the wallets the bot follows (our label groups), never "
                         "the bot. The result's `recipe` block scores the bot's own exit on every trigger. Research "
                         "only: no live sniper runs the bot's exit")  # fmt: skip
    sp.add_argument("--exit", action="append", dest="exit_labels", metavar="LABEL",
                    help="score exactly this exit and no other, named in the words a lab gives an exit, in any order: "
                         "\"SL-15%% hold300s\", \"SL-15%% TRAIL25%% hold300s\", \"hold12s\", \"TP+20%%@50%%/+50%% "
                         "SL-15%% hold300s\" (every exit names its timer). Repeatable: the lab scores the exits named "
                         "and its ranking picks among them alone; `named_exits` shows each of them on every trigger, "
                         "on all its moments and on the newer 40 %% the ranking judges, whichever the ranking picks. "
                         "A wallet rule's exits carry the copy exit and the watch delay every copy sniper has (its "
                         "name ends copy50%% watch1.3s) unless --no-copy-exit")  # fmt: skip
    sp.add_argument("--no-copy-exit", action="store_true",
                    help="with --exit: score the wallet rules without the copy exit (the followed wallet's sale does "
                         "not sell the copy), to see what the copy exit adds. Every live copy sniper is sent one: "
                         "research only")  # fmt: skip
    sp.add_argument(
        "--by-wallet",
        action="store_true",
        help="also rank the labeled wallets (kol / tracked list) whose first buy in a coin is worth our exit",
    )
    sp.add_argument("--each", action="store_true",
                    help="with --trigger wallet rules only: every followed wallet's own buys are moments, as its own "
                         "copy sniper copies them (the qualify lab's form), not one moment a coin at the first "
                         "followed wallet in (21 Nov: Cented's 220 copies of a week were only the coins no other "
                         "candidate bought first). With \"repeats\": \"also\" every buy at the rule's size")  # fmt: skip
    sp.add_argument("--trigger", action="append", type=_trigger, metavar="JSON",
                    help="run only this trigger (repeatable), an agent's own hypothesis: a JSON object with the "
                         'trigger\'s fields, e.g. \'{"kind": "hunt", "sol": 4, "window": 1.5, "dev_max": 1}\'; each is '
                         "scored where it trades live (launch, hunt, whale and burst where a hunt buy lands, kol and "
                         "momentum at the copy landing, `copy_landing` in the output): --latency / --position do not "
                         'apply to it. A wallet rule (kind kol) can name the wallets it follows ("only": their full '
                         'addresses, separated by commas; the group then only says whose buys "known" counts), let '
                         '"known" count the tracked wallets of every group ("known_any": true) and ask for the SOL '
                         'traded in the coin before the followed buy ("vol_secs": 60, "min_vol", "max_vol"). '
                         '"max_fill_mcap": N holds it to a copy sniper\'s market-cap ceiling as OKTech runs it (what '
                         "`oktech copylist --max-mcap` sends): our own fill at the scored landing, our SOL with its "
                         "fee over our coins times a billion, is at most N SOL of market cap, else the send is "
                         "refused: no position, 0.001005 SOL charged (`fill_ceiling` counts admitted and refused "
                         'moments); "max_mcap" asks the coin right after the followed buy, which no sniper does. Each '
                         "ranked wallet rule shows its result by market-cap band and by volume band "
                         '(`bands`). A launch, hunt, whale or burst rule is scored on every coin a live sniper would '
                         'buy, serial crews\' coins too (one metadata file on many creators\' launches; `crew` in the '
                         'output says how many of its moments they are, known with hindsight). "crew": "skip" passes '
                         'over them (what the default did until 14 Nov) and "crew": "only" keeps them alone: both '
                         "research only, since OKTech cannot tell such a coin and no sniper is built for "
                         "either")  # fmt: skip
    sp.add_argument("--copy-position", metavar="POS",
                    help="with --trigger: score copies (kol, momentum) at this place in the followed wallet's slot "
                         "instead of the measured copy landing: +0 right behind it, +N behind N more trades, +Nx behind "
                         "the N-th buy across slots, react:K behind every trade up to K block places after the "
                         "wallet's own transaction (where a sender that reacts to its landed buy stands). A closer "
                         "place is bought with a bid: charge it with --buy-bid. Or "
                         "a place that follows the bid, for wallet rules: bid (behind the wallet's companions, every "
                         "outsider that bid at least --buy-bid and an outsider in the first two transactions behind "
                         "the wallet) or bid- (one buy further back: the cautious one). A model, not where our copies "
                         "land live; moments before the tape's fee records (11 Nov 16:34 UTC) are left out and "
                         "counted")  # fmt: skip
    sp.add_argument("--hours", type=_hours, metavar="N", help="only the newest N hours of tape")
    sp.add_argument("--until", type=_until, metavar="T",
                    help="the end of the window: unix seconds, or UTC as 2026-11-14T06:00Z or \"2026-11-14 06:00\". "
                         "The lab reads nothing after T (it is the lab of a tape that ended at T) and --hours counts "
                         "back from T, so the same T and the same arguments give the same output again: `window` in "
                         "the output says from when to when and which file was read, and `--until <window.until_ts>` "
                         "with the same --hours reads that window again. Without it the window ends where the tape "
                         "read ends, which moves with every hourly copy. Refused when T is not on the tape. Still a "
                         "paper result: every row names its landing as before. Not fixed by T, because the lab "
                         "reads them as they stand when it runs: the label groups, the measured cost of a "
                         "transaction and the measured copy landing (pin those two with --per-tx and "
                         "--copy-position to compare two runs), and for a MIG rule with dev_paid the dev-payment "
                         "edges. The first --until rerun of a lab that had none can differ from it on PumpSwap "
                         "moments in the window's last seconds (in a copy the PumpSwap record and the tape end "
                         "seconds apart); two --until runs agree with each other")  # fmt: skip
    sp.add_argument("--trades", action="store_true",
                    help="with --trigger (at most 8): each ranked hypothesis lists the test trades its numbers rest "
                         "on, oldest first (`test_trades`: [second, coin, SOL made, whether the score rests on a "
                         "price outside the model, what sold it (copy_exit, stop_loss, time, ...: joined by + when "
                         "it sold in parts), seconds from our buy to the sale]) and the test moments its exit was "
                         "not scored on (`left_out`: "
                         "[second, coin, why]). Every ranked strategy carries `test_digest` and `window_digest` "
                         "without it: two runs rest on the same trades exactly when both agree. Six lines and "
                         "0.14 KB of the job's log a trade (433 trades: 2,600 lines, 59 KB)")  # fmt: skip
    sp.add_argument("--hunt-landing", type=_hunt_landing, default=None, metavar="+N@D",
                    help="score every hunt, whale and burst trigger of the run at this landing instead of where live "
                         "hunt buys landed (+3@1): N trades of the coin ahead of our buy, in the block D blocks after "
                         "the block of the trade that crossed the threshold, e.g. +7@1 or +11@2 for a busy coin "
                         "(--position never moves a hunt). A block with fewer than N trades: behind its last trade. "
                         "Every row names the landing; `hunt_landing` in the output says where the buys really stood "
                         "and whether the landing is better than the measured live place (fewer than 3 trades, or "
                         "block 0: no evidence that a rule pays live)")  # fmt: skip
    sp.add_argument("--buy-bid", type=float, default=None, metavar="SOL",
                    help="a bid paid once on every buy, on top of --per-tx (which every transaction pays, the sales "
                         "too): what a paid place costs, e.g. --copy-position +0 --buy-bid 2 for the first place "
                         "behind a wallet everyone buys on top of. No upper limit (default 0; with --recipe the "
                         "bot's bid)")  # fmt: skip
    sp.add_argument("--rearm", type=_rearm_secs, default=None, metavar="SECS",
                    help="score only the buys a live sniper takes: it buys once a start and is armed again SECS after "
                         "its refusal, or after its sale (put at the exits' longest hold): the wallet's buys inside "
                         "that time are dropped, one sniper per followed wallet (23 Nov: 20 to 45 s live). Each row "
                         "says how many it dropped (`rearm`). Default: every buy, as before")  # fmt: skip
    sp.add_argument("--sell-parts", type=int, default=1, metavar="N",
                    help="every exit sells out in N equal parts (2 to 20) instead of one sale: what selling slowly is "
                         "worth at a size (--buy 5, 10, 30). Each part is priced into the pool the earlier parts left "
                         "and pays its own transaction. Run the same lab without it to compare. Research only: no "
                         "live sniper sells in parts yet")  # fmt: skip
    sp.add_argument("--sell-part-secs", type=float, default=15.0, metavar="S",
                    help="with --sell-parts: seconds between the parts (0 to 600; default 15)")  # fmt: skip
    sp.add_argument("--same-sol", action="store_true",
                    help="replay every later buyer spending the SOL it spent on the tape and no more (a buyer of an "
                         "exact number of coins otherwise pays whatever they cost beside our buy): the tighter upper "
                         "end of a result at size. Run the same lab without it to compare")  # fmt: skip
    sp.add_argument("--exit-position", choices=("start", "end"), default="start",
                    help="where every exit's sale lands in the slot after it fires: start (ahead of that slot's "
                         "trades, the default) or end (behind all of them: the crowd that sells with a followed "
                         "wallet stands ahead of us; 2 of our 19 live copy-exit sells sold 44-57 %% under the price "
                         "right after the wallet's sale). Run the same lab both ways on one --until window to see "
                         "what a crowded exit costs")  # fmt: skip

    sp = cmd(
        "sweep",
        "sell every pump.fun coin the sniper wallet holds (SNIPER_SECRET), on its curve or, once it has left it, on "
        "its PumpSwap pool: the exit OKTech can drop",
    )
    sp.add_argument("--mint", action="append", help="only these mints (repeatable)")
    sp.add_argument(
        "--slippage", type=float, default=0.5, help="SOL floor below the quote, 0-1 (default 0.5: a sweeper wants out)"
    )
    sp.add_argument("--dry-run", action="store_true", help="show holdings and quotes, send nothing")

    sp = cmd(
        "unwrap",
        "turn the sniper wallet's own wrapped SOL back into plain SOL (SNIPER_SECRET): a pump.fun curve buy is paid in "
        "plain SOL, a PumpSwap sale pays wrapped SOL. Simulated on the chain first; nothing leaves the wallet",
    )
    sp.add_argument("--sol", type=float, help="how much to convert; without it, what the book's rule would convert now")
    sp.add_argument("--keep-buys", type=int, metavar="N",
                    help="without --sol: plain SOL for this many curve buys of the book's size (default: [book] "
                         "keep_curve_buys, or 2 while that is 0)")  # fmt: skip
    sp.add_argument("--dry-run", action="store_true", help="simulate on the chain and send nothing")

    from .solana.bundle import DEFAULT_REGION as JITO_DEFAULT_REGION
    from .solana.bundle import REGIONS as JITO_REGIONS

    sp = cmd(
        "buy",
        "buy a pump.fun coin on its curve from the sniper wallet (SNIPER_SECRET), in a Jito bundle: behind a leader's "
        "signed transaction with --behind, our buy right after it. Without --send it is a dry run: it reads the coin, "
        "quotes, builds and signs the buy and has the chain simulate it; nothing is sent. --send is a live trade: only "
        "with the owner's yes for that step (CLAUDE.md rule 1)",
    )
    sp.add_argument("mint", help="the coin's address")
    sp.add_argument("--sol", type=float, required=True,
                    help="SOL the buy spends, the program's fee included; at most 0.2 (the owner's standing yes; "
                         "[operator] buy_max_sol can only lower it). Raising that cap is the owner's decision, a change "
                         "of the code")  # fmt: skip
    sp.add_argument("--slippage", type=float, default=0.10,
                    help="price cap over the quote, 0 to 1 (default 0.10: the buy fails rather than fill at a price "
                         "more than 10 percent above the quote's)")  # fmt: skip
    sp.add_argument("--tip", type=float, default=0.001,
                    help="Jito tip in SOL, the transaction's last instruction (default 0.001; at most 0.01, the tip's "
                         "own cap)")  # fmt: skip
    sp.add_argument("--behind", metavar="B64",
                    help="a leader's signed transaction (base64), as a seat hands it over: the bundle is the leader's "
                         "transaction, then ours, priced on the curve the leader's simulation leaves")  # fmt: skip
    sp.add_argument("--region", choices=sorted(JITO_REGIONS), default=JITO_DEFAULT_REGION,
                    help=f"the Jito block engine (default {JITO_DEFAULT_REGION})")  # fmt: skip
    sp.add_argument("--send", action="store_true",
                    help="send the bundle and print its id: a live trade, only with the owner's yes")  # fmt: skip

    sp = cmd(
        "follow",
        "who is worth following right after they buy: crowd follow-through, the copy bots racing them, the bribe to land first",
    )
    sp.add_argument("wallets", nargs="*")
    sp.add_argument("--kols", action="store_true", help="every wallet labeled kol (`label --file kols.txt --kind kol`)")
    sp.add_argument("--file", help="wallets, one per line")
    sp.add_argument("--days", type=float, default=2.0)
    sp.add_argument("--no-refresh", action="store_true")

    sp = cmd("oktech", "drive OKTech snipers from snipetech's verdicts: status | plan | push (key in $OKS_KEY)")
    sp.add_argument("action", choices=["status", "plan", "push", "replica", "probe", "strategy", "copylist", "copyaudit", "guard", "cycle", "holdings", "show", "start",
                                       "stop", "delete", "docs"],
                    help="copylist: OKTech copy snipers of the --copy wallets, a dry run until --create makes them "
                         "(not `snipetech copylist`, the read-only research that builds the daily copy list)")  # fmt: skip
    sp.add_argument(
        "--allow-uncapped", action="store_true", help="guard: also start snipers without a buy cap (not recommended)"
    )
    sp.add_argument("--watch-only", action="store_true",
                    help="guard: watch snipers that are already running without calling start (after a deploy killed the guard)")  # fmt: skip
    sp.add_argument("--force", action="store_true",
                    help="start: even under the owner's /stop; stop/delete: even while the wallet holds a coin (strands it)")  # fmt: skip
    sp.add_argument(
        "--id",
        action="append",
        help="show/start/stop/delete/guard: the sniper's id (from `oktech status`); guard takes several",
    )
    sp.add_argument("--address", help="guard: the buying wallet's public address (its balance is watched)")
    sp.add_argument("--floor", type=float,
                    help="guard/cycle: the emergency floor on the wallet's equity (its SOL, wrapped SOL and the tape "
                         "value of its coins), in SOL: under it the run ends, and its snipers are stopped once the "
                         "wallet holds nothing they bought (a stopped sniper strands its coin)")  # fmt: skip
    sp.add_argument("--max-minutes", type=float, default=60,
                    help="guard/cycle: how long the run watches; at its end its snipers are stopped once the wallet "
                         "holds nothing they bought (a coin held is watched up to 15 more minutes)")  # fmt: skip
    sp.add_argument("--max-fills", type=int, default=10, help="cycle: stop re-arming after this many buys")
    sp.add_argument(
        "--rearm-after", type=float, default=60, help="cycle: re-arm an idle sniper after this many seconds"
    )
    sp.add_argument("--sweep-after", type=float, default=None, metavar="SECS",
                    help="cycle: sell a coin the wallet has held this long itself (the sweep sale), when OKTech left "
                         "it unsold: 21 Nov a one-shot copy sniper bought and never ran its 12 s exit. Above the "
                         "snipers' longest exit (a 12 s timer: 45). It goes on after the run's end while a coin is "
                         "held (the floor, /stop, the time limit), 15 min at most, and the snipers are stopped once "
                         "the wallet holds nothing. Default: never")  # fmt: skip
    sp.add_argument("--place-stop", type=_place_rule, default=None, metavar="N/M",
                    help="cycle: no more re-arms once N of the last M of our copies stood out of place: more than "
                         "--place-max buyers between the copied wallet's buy and ours (its companions and pack left "
                         "out, as the measure stage counts), or no buy of a copied wallet before ours (create-bait). "
                         "The run ends once the wallet holds nothing. The 5 SOL recipe pays in the first two places: "
                         "2/3. Default: off")  # fmt: skip
    sp.add_argument(
        "--place-max",
        type=int,
        default=1,
        metavar="K",
        help="cycle --place-stop: the most buyers ahead of ours that is still in place (1: 2nd in line)",
    )
    sp.add_argument("--max-loss", type=float, default=None, metavar="SOL",
                    help="cycle: instead of --floor, the floor is the wallet at the start (SOL and wrapped SOL) less "
                         "this many SOL (the owner's 10 SOL day, 21 Nov: 5). The copy open when it is reached can add "
                         "to it")  # fmt: skip
    sp.add_argument("--wait-for-sol", type=float, default=None, metavar="SOL",
                    help="cycle: arm nothing until the wallet holds this many SOL (plain SOL, read every 15 s); the "
                         "floor, the minutes and the fills count from then. Default: start at once")  # fmt: skip
    sp.add_argument(
        "--wait-minutes",
        type=float,
        default=480,
        metavar="MIN",
        help="cycle --wait-for-sol: how long to wait before giving up with nothing armed (default 480)",
    )
    sp.add_argument("--keep-plain", type=float, default=None, metavar="SOL",
                    help="cycle: one curve copy's plain SOL (buy, bid, rent: 3.75 for 3.5 SOL copies at a 0.2 bid). "
                         "OKTech keeps 1.1x the buy wrapped while its snipers run and a curve buy is paid in plain SOL "
                         "only: with less plain SOL than this between copies, the run ends. Default: off")  # fmt: skip
    sp.add_argument(
        "--ignore-mint",
        action="append",
        help="cycle: a held coin no sniper manages (sold by hand); never counts as open",
    )
    sp.add_argument("--copy-wallet", help="probe: also measure copy speed against this wallet's buys")
    sp.add_argument("--snipes", type=int, default=5, help="probe: buys per speed-test sniper (default 5)")
    sp.add_argument(
        "--via",
        choices=["hunt", "crowd"],
        default="hunt",
        help="strategy: how OKTech gates the big-buy trigger: hunt (fires on every launch, measured) or crowd (buys in the create tx)",
    )
    sp.add_argument(
        "--no-preexec", action="store_true", help="strategy: send buys without OKTech's local pre-execution dry run"
    )
    sp.add_argument(
        "--copy",
        action="append",
        metavar="ADDRESS[:LABEL[:MIN_SOL[:EXIT]]]",
        help="copylist: a wallet to copy (repeatable); only its buys >= MIN_SOL (default 1); EXIT "
        "lab|hold60|holdN|holdN-nocopy",
    )
    sp.add_argument("--exit", default="lab",
                    help="copylist: default exit for wallets without one: lab, hold60, holdN (sell everything N s "
                         "after the buy, beside the copy exit; hold12 is the big-wallet lab's best, 20 Nov), or "
                         "holdN-nocopy (the timer alone: OKTech's copy exit takes a wallet's coin moves into its own "
                         "wallets for a sale, as Yugi's 3 to 6 s after his buys on 24 Nov)")  # fmt: skip
    sp.add_argument("--bid", type=float,
                    help="copylist: the whole bid in SOL per buy, sent as priority 0.001 (OKTech's minimum) + tip BID "
                         "- 0.001; 0.003 at least. Use this, not --priority: OKTech charges the buy priority again on "
                         "every sell and failed duplicate sell, a tip is paid once. A bid by hand is not held to the "
                         "[fees] bounds of the automatic choice (tip 0.005 at most): they are unchanged")  # fmt: skip
    sp.add_argument("--priority", type=float,
                    help="copylist, by hand: priority fee in SOL per buy (OKTech minimum 0.001); above the minimum it "
                         "is charged again on every sell (prefer --bid)")  # fmt: skip
    sp.add_argument("--tip", type=float, help="copylist, by hand: tip in SOL per buy (OKTech minimum 0.002)")
    sp.add_argument(
        "--send-count", type=int, help="copylist: extraParams.globalSendCount (1 = send each transaction once)"
    )
    sp.add_argument(
        "--tag", default="", help="copylist: word appended to the sniper names (e.g. arm:control / arm:paid)"
    )
    sp.add_argument("--allow-overlap", action="store_true",
                    help="copylist/push: create even when an active sniper already copies that leader (a deliberate test "
                         "on another OKTech wallet; one wallet buys once per signal)")  # fmt: skip
    sp.add_argument(
        "--compute-units",
        type=int,
        help="copylist: extraParams.computeUnits (OKTech default 150000; our buys use 54-79k)",
    )
    sp.add_argument("--max-mcap", type=float,
                    help="copylist: a ceiling on our own fill's market cap in SOL (the lab's max_fill_mcap), sent as "
                         "OKTech's maxMcapUsd at the SOL price: OKTech turns it into the buy's least coins at its own "
                         "SOL price, and a buy that would fill above it fails on chain and pays its priority fee "
                         "(23 Nov smoke test: on our own fill, not on the leaders' buys)")  # fmt: skip
    sp.add_argument("--min-mcap", type=float,
                    help="copylist: sent as OKTech's minMcapUsd at the SOL price (the leaders' buys only above this "
                         "market cap in SOL). DOES NOT STOP create-bait: the 21 Nov floor test (docs/live-recipe.md) "
                         "saw a sniper sent 35 SOL buy fresh coins at 29 SOL, two of them the copied wallet's own "
                         "creates with 0.487 SOL dev buys under its minSol 0.95; OKTech applies neither to a copy of a "
                         "coin's creation, and bait is a create that names the copied wallet")  # fmt: skip
    sp.add_argument("--smart-fees", action="store_true",
                    help="copylist: OKTech's smart fees (extraParams.globalSmartFees): the same bid, re-split between "
                         "priority and tip per block by extra sends (OKTech, 21 Nov: which part orders a block depends "
                         "on the validator that builds it)")  # fmt: skip
    sp.add_argument("--platforms", type=_platforms, default=None, metavar="pumpfun[,pumpswap]",
                    help="copylist: the venues the copy snipers may buy on (default both). pumpfun alone keeps a "
                         "big copy paid: OKTech tops the wrapped SOL up to 1.1 times the buy at each start for PumpSwap "
                         "buys, and a curve buy is paid in plain SOL only")  # fmt: skip
    sp.add_argument(
        "--since-minutes", type=float, default=120, help="copyaudit: look at our buys in the last N minutes"
    )
    sp.add_argument(
        "--stale", type=float, default=60, help="strategy: dead exit after this many seconds without a trade (0 = off)"
    )
    sp.add_argument("--only", choices=["copy", "dev"], help="only copy-trading (ctbot) or only dev snipers")
    sp.add_argument("--from-study", metavar="WALLET", help="replica: rebuild this studied wallet's rules as a sniper")
    sp.add_argument(
        "--buy", type=float, help="SOL per buy: replica (default 0.05), probe (0.01), strategy (the frozen size)"
    )
    sp.add_argument(
        "--create", action="store_true", help="replica: create it on OKTech (idle; start it with `oktech guard`)"
    )
    sp.add_argument(
        "--wallet", help="OKTech wallet name that buys (default: [oktech] wallet, else your OKTech default)"
    )
    sp.add_argument(
        "--prune", action="store_true", help="also remove snipetech snipers whose verdict no longer supports them"
    )
    sp.add_argument("--yes", action="store_true", help="push without asking")

    sp = cmd(
        "study",
        "what decides a wallet's trades: every factor at its entries/exits vs. what it passed on (needs `watch --tape`)",
    )
    sp.add_argument("wallet")
    sp.add_argument("--days", type=float, default=1.0)
    sp.add_argument("--negatives", type=int, default=15, help="alternatives sampled per entry")
    sp.add_argument("--no-refresh", action="store_true")
    sp.add_argument(
        "--auto-smart",
        type=int,
        default=0,
        metavar="N",
        help="label the N most consistently profitable wallets in the data as 'smart' first",
    )
    sp.add_argument(
        "--backfill-entries",
        type=int,
        default=0,
        metavar="N",
        help="for its last N entries outside the tape, fetch the market just before each (described, not contrasted)",
    )
    sp.add_argument("--entry-window", type=int, default=120, help="seconds fetched before each backfilled entry")

    sp = cmd("discover-wallets", "find consistently profitable wallets (copy candidates) in indexed data")
    sp.add_argument("--days", type=float, default=3.0)
    sp.add_argument("--min-positions", type=int, default=5)
    sp.add_argument("--limit", type=int, default=30)
    sp.add_argument("--source", choices=["tape", "birdeye", "solanatracker"], default="tape",
                    help="birdeye: Birdeye gainers + top traders of the tape's hottest coins; solanatracker: the 30/90-day realised-PnL leaderboard")  # fmt: skip
    sp.add_argument("--top-coins", type=int, help="birdeye: hottest coins to pull top traders for (default config)")
    sp.add_argument("--pnl-top", type=int, help="birdeye: candidates that get a 30-day PnL summary (default config)")
    sp.add_argument("--pages", type=int, help="solanatracker: leaderboard pages of 100 (default config)")

    sp = cmd("watch", "live indexer + launch/copy signals (websocket)", json_flag=False)
    sp.add_argument("--signals", choices=["all", "known", "none"], default="known")
    sp.add_argument("--poll", action="store_true", help="poll copy targets over HTTP instead of websockets")
    sp.add_argument("--no-firehose", action="store_true", help="only follow copy targets")
    sp.add_argument(
        "--tape",
        action="store_true",
        help="record every trade of every token (needed by `study` and `lab`; several GB/day of SQLite)",
    )

    sp = cmd("serve", "HTTP API for your sniper", json_flag=False)
    sp.add_argument("--host")
    sp.add_argument("--port", type=int)

    sp = cmd("paper", "forward paper-trading: freeze the lab's best strategies, then score them only on newer tape")
    sp.add_argument("action", choices=["freeze", "run", "report", "rescore"])
    sp.add_argument("--id", action="append", metavar="STRATEGY",
                    help="rescore: price this rule's kept trades again with today's simulator (repeatable; default: "
                         "every rule that buys at least --min-buy)")  # fmt: skip
    sp.add_argument("--min-buy", type=float, default=0.5,
                    help="rescore, without --id: the rules that buy at least this much SOL (default 0.5)")  # fmt: skip
    sp.add_argument("--top", type=int, default=4, help="freeze: how many strategies (positive lower bound only)")
    sp.add_argument(
        "--position",
        type=_position,
        default="+6",
        help="freeze: landing position of the lab (+6: where live copies land; scoring is at the live landing)",
    )
    sp.add_argument("--latency", type=int, default=0, help="freeze: slots after the trigger")
    sp.add_argument("--buy", type=float, default=None,
                    help="freeze: SOL per buy (default 0.2; with --recipe the bot's size)")  # fmt: skip
    sp.add_argument("--buy-bid", type=float, default=None, metavar="SOL",
                    help="freeze: a bid paid once on every buy, on top of --per-tx; the lab charges it and each rule "
                         "frozen keeps it, so its forward trades pay it too (default 0; with --recipe the bot's "
                         "bid). With --trigger or --recipe; a rule with a bid keeps its landing and has an id of its "
                         "own")  # fmt: skip
    sp.add_argument("--recipe", metavar="NAME",
                    help="freeze: a winning bot's recipe by name (as `lab --recipe`: 6z91, 6z91-quick, 6z91-big, "
                         "fhbh1d-big): its "
                         "triggers, each frozen with the bot's own exit (never the lab's pick), at the bot's size and "
                         "bid unless told. It follows the wallets the bot follows, never the bot. Not with "
                         "--trigger")  # fmt: skip
    sp.add_argument("--per-tx", type=float, default=None,
                    help="freeze: SOL per transaction (default: the measured cost, half the low bid's measured round "
                         "trip, the last one measured after a week without enough fills, 0.0045 until one is measured; "
                         "a strategy scored below it never goes live)")  # fmt: skip
    sp.add_argument("--replace", action="store_true", help="freeze: drop the strategies frozen before")
    sp.add_argument("--exit", action="append", dest="exit_labels", metavar="LABEL",
                    help="freeze, with --trigger: score exactly this exit and no other, named in the words a lab gives "
                         "an exit (as `lab --exit`: \"hold12s\", \"SL-15%% hold300s\"; a wallet rule's exit carries the "
                         "copy exit and the watch delay), so a rule is frozen with the exit its live sniper runs. "
                         "Repeatable. The names are part of the rule: it runs forward beside the same trigger frozen "
                         "with the lab's pick. Not with --recipe")  # fmt: skip
    sp.add_argument("--trigger", action="append", type=_trigger, metavar="JSON",
                    help="freeze: the lab runs only this trigger (repeatable; a JSON object, as for `lab --trigger`), "
                         "scored where it trades live: --latency / --position do not apply to it. A launch-type rule "
                         'is frozen on every coin a live sniper would buy; with "crew": "skip" or "only" it is a '
                         'research record that never goes live. A wallet rule keeps its "max_fill_mcap" (the '
                         "ceiling on our own fill): the forward run refuses by it and writes each refused send as a "
                         "trade that lost what the send cost (reason refused)")  # fmt: skip
    sp.add_argument("--hours", type=_hours, metavar="N", help="freeze: the lab reads only the newest N hours of tape")
    sp.add_argument("--only-live", action="store_true",
                    help="freeze: keep only strategies the lab scored where they trade live")  # fmt: skip
    sp.add_argument("--copy-position", metavar="POS",
                    help="freeze, with --trigger or --recipe: score and freeze the hypotheses' copies (kol, momentum) at this "
                         "place instead of the copy landing, as `lab --copy-position`: +0, +N, +Nx, react:K, or bid / "
                         "bid- (the place --buy-bid buys among the buyers of the wallet's block; bid- one buy further "
                         "back). "
                         "The rule keeps that landing: the forward run scores it there, under an id of its own, and it "
                         "is never shown as where our copies land live")  # fmt: skip
    sp.add_argument("--hunt-landing", type=_hunt_landing, default=None, metavar="+N@D",
                    help="freeze, with --trigger: score and freeze the hypotheses' hunt, whale and burst rules at "
                         "this landing instead of where live hunt buys landed (+3@1), as `lab --hunt-landing`: N "
                         "trades ahead of our buy, D blocks after the crossing trade's block. The rule keeps that "
                         "landing: the forward run scores it there, under an id of its own beside the same rule at "
                         "+3@1, and it is never shown as the live landing")  # fmt: skip
    sp.add_argument("--sell-parts", type=int, default=1, metavar="N",
                    help="freeze, with --trigger: every exit sells out in N equal parts (2 to 20), as `lab "
                         "--sell-parts`; the frozen exit keeps it (research only: no live sniper sells in "
                         "parts)")  # fmt: skip
    sp.add_argument("--sell-part-secs", type=float, default=15.0, metavar="S",
                    help="freeze, with --sell-parts: seconds between the parts (0 to 600; default 15)")  # fmt: skip

    sp = cmd(
        "vanity",
        "make a wallet whose address starts/ends with chosen letters (key saved to a private file, never printed)",
        json_flag=False,
    )
    sp.add_argument("--starts-with", default="")
    sp.add_argument("--ends-with", default="")
    sp.add_argument("--exact-case", action="store_true", help="match capitals exactly (much slower)")
    sp.add_argument("--workers", type=int, default=1, help="CPU cores to use (default 1)")
    sp.add_argument("--out", help="directory for the key file (default: <data dir>/.wallets)")

    sp = cmd(
        "ops-serve", "on your server: signed remote-operations endpoint (see deploy/bootstrap.sh)", json_flag=False
    )
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8788)
    sp.add_argument("--repo", help="checkout to update (default: this installation)")
    sp.add_argument("--data", help="data directory (default: the database's directory)")
    sp.add_argument("--keys", help="authorized public keys (default: <repo>/deploy/ops_authorized_keys)")
    sp.add_argument("--branch", help="branch `update` pulls (default: the checkout's current branch)")

    sp = cmd(
        "operate",
        "on your server: one operator round (snapshot, gate, Claude only if something changed)",
        json_flag=False,
    )
    sp.add_argument("--analyst", action="store_true", help="force the daily analyst turn now")
    sp.add_argument(
        "--dry-run", action="store_true", help="print the snapshot and the gate's decision; never call Claude"
    )
    sp.add_argument("--telegram-setup", action="store_true", help="store the owner's Telegram chat id and send a hello")
    sp.add_argument(
        "--commands",
        action="store_true",
        help="only poll Telegram and act on /stop /resume /status /book /sell /budget /test /risk /oktech (the one-minute "
        "timer)",
    )
    sp.add_argument("--repo", help="checkout whose venv runs research jobs (default: this installation)")
    sp.add_argument("--branch", help="branch name recorded on jobs (default: the checkout's)")
    sp.add_argument(
        "--expect",
        metavar="snipers=N,held=M",
        help="write operator/expected.json (what 'all quiet' means during a live test) and exit",
    )
    sp.add_argument("action", nargs="?", choices=["budget", "risk", "autotest", "oktech", "idea", "agent"],
                    help="budget: show or set what the agents may spend (operator/BUDGET, the owner's; no SSH needed); "
                         "risk: show or set the wallet-wide guard (operator/RISK, the owner's); autotest: show, or turn "
                         "on or off, the owner's standing yes for a live test that starts by itself "
                         "(operator/AUTOTEST); oktech: show or record what OKTech has confirmed (operator/OKTECH, the "
                         "owner's); idea: hand the server's agents a piece of research (operator/ideas.json), which "
                         "they run on the owner's Anthropic API credits; agent: one turn of a research agent (--role "
                         "scout, tester, fees, oktech or exits) when something is new for it; the round starts these "
                         "itself while [operator] role_agents is on, and with it off this does nothing")  # fmt: skip
    for flag in ("id", "status", "title", "why", "test", "expected", "kind", "priority", "result"):
        sp.add_argument(f"--{flag}", dest=f"idea_{flag}",
                        help=f"idea: its {flag}")  # fmt: skip
    sp.add_argument("--role", dest="idea_role",
                    help="idea: the research agent whose queue it goes to (scout, tester, fees, oktech, exits; a "
                         "research idea without one is the tester's); agent: whose turn to run")  # fmt: skip
    sp.add_argument("--switch", metavar="on|off",
                    help="agent: switch the research agents on or off by the file operator/ROLES_ON, without a "
                         "deploy (the owner's /budget every 0 switches them off either way)")  # fmt: skip
    sp.add_argument("--dev-max-zero", dest="dev_max_zero",
                    help="oktech: 'confirmed' once OKTech has confirmed that Hunt's maxDevBuySol 0 skips every launch "
                         "whose creator bought anything, with the owner's word in chat and --words (until then no hunt "
                         "with a creator limit of 0 starts live); 'unconfirmed' or an empty value takes it back. Any "
                         "other value changes nothing: if OKTech says 0 means no limit, record nothing")  # fmt: skip
    sp.add_argument("--words", dest="oktech_words",
                    help="oktech --dev-max-zero confirmed: when and how OKTech confirmed it, in words")  # fmt: skip
    sp.add_argument(
        "--daily-usd", type=float, help="budget: dollars a day for all the agents (more than 0, at most 500)"
    )
    sp.add_argument("--turn-usd", type=float, help="budget: dollars a turn (more than 0, at most 25, at most the day)")
    sp.add_argument("--tool-calls", type=int, help="budget: tool calls a turn (5 to 80)")
    sp.add_argument("--analyst-every-h", type=float,
                    help="budget: hours between analyses besides the daily one (0: once a day; else 0.25 to 24)")  # fmt: skip
    sp.add_argument("--default", dest="budget_default", action="store_true",
                    help="budget or risk: remove the owner's file; the config's (budget) or the 7 Nov plan's (risk) "
                         "values apply again")  # fmt: skip
    sp.add_argument("--wake-table", dest="wake_table", choices=["on", "off"],
                    help="budget: whether another research agent's table change alone starts an agent's turn "
                         "(operator/WAKE_TABLE, the owner's; on is how it always was)")  # fmt: skip
    sp.add_argument("--day-stop", dest="day_stop", type=_sol_or_off,
                    help="risk: no new live trade once the day is this many SOL down (0.1 to 5), or off")  # fmt: skip
    sp.add_argument("--floor", dest="risk_floor", type=_sol_or_off,
                    help="risk: no new live trade once the wallet (SOL and coins) is under this many SOL (0 to 1000), "
                         "or off")  # fmt: skip
    sp.add_argument("--on", dest="autotest_on", action="store_true",
                    help="autotest: turn the owner's standing yes on (needs --approved with the owner's words)")  # fmt: skip
    sp.add_argument("--off", dest="autotest_off", action="store_true", help="autotest: turn it off")
    sp.add_argument("--approved", help="autotest --on: the owner's yes, in their words as said in chat")
    sp.add_argument("--wallet", dest="autotest_wallet",
                    help="autotest --on: the sniper wallet the owner's yes names (the config's [operator] "
                         "wallet)")  # fmt: skip
    sp.add_argument("--buy-sol", dest="buy_sol", type=float, help="autotest --on: SOL a buy (at most 0.5; 0.2)")
    sp.add_argument("--fills", type=float, help="autotest --on: buys a block (1 to 10; 10)")
    sp.add_argument("--minutes", type=float, help="autotest --on: minutes a block (1 to 180; 120)")
    sp.add_argument("--loss-sol", dest="loss_sol", type=float,
                    help="autotest --on: a strategy is dropped this far below its first block's start (at most 2; 1)")  # fmt: skip
    sp.add_argument("--continue-at", dest="continue_at", type=float,
                    help="autotest --on: live must be at least this times paper to go on (0.5 to 1; 0.5)")  # fmt: skip

    sp = cmd(
        "solanatracker", "query SolanaTracker directly: leaderboard, first buyers / traders of a coin, a wallet's PnL"
    )
    sp.add_argument("action", choices=["leaderboard", "first-buyers", "traders", "pnl"])
    sp.add_argument("--days", type=int, default=90)
    sp.add_argument("--mint")
    sp.add_argument("--wallet")
    sp.add_argument("--limit", type=int, default=20)

    sp = cmd("discover", "the learning loop's discover stage: every source's wallets into the candidates table")
    sp.add_argument("action", choices=["run"])
    sp.add_argument(
        "--sources",
        default=None,
        help="comma list: tape,owner,solanatracker,solanatracker30,birdeye,coinfirst,vybe,gmgn (default: all with a "
        "key)",
    )
    sp = cmd(
        "qualify",
        "the learning loop's qualify stage: due candidates through the gates at the measured landing (one lab)",
    )
    sp.add_argument("action", choices=["run", "due"],
                    help="run: one lab over the due candidates; due: call these wallets up for review now (their "
                         "latest verdict's review date becomes now: the next lab takes them)")  # fmt: skip
    sp.add_argument("wallets", nargs="*", help="due: the wallets")
    sp.add_argument("--max", type=int, default=None, help="due candidates per lab (default [qualify] max_wallets)")
    sp.add_argument("--early", action="store_true",
                    help="run the lab before [qualify] lab_interval_h (the rotation, when the lab has been idle)")  # fmt: skip
    sp = cmd(
        "forward-tally",
        "whether the wallets that passed qualify's forward check went on making money after it: each actor's recorded "
        "copies after the tape its first passing verdict read (reads the record; seconds)",
    )
    sp.add_argument("--since", type=float, default=None,
                    help="wallets that first passed the forward check at or after this unix time (default 19 Nov "
                         "19:02 UTC)")  # fmt: skip
    sp = cmd(
        "snapshot-db",
        "write a consistent read-only copy of the database next to it (snipetech.ro.db) for labs and the analyst: "
        "every three hours, by a run with the time for it",
        json_flag=False,
    )
    sp.add_argument("--limit-secs", type=float, default=None,
                    help="the time this run may take (default 1200, the timer's unit); it copies only if the last "
                         "copy's time fits")  # fmt: skip
    sp.add_argument("--force", action="store_true", help="copy now, however young the last copy is")
    sp = cmd("db", "check the live database (quick_check) or rebuild one table's indexes (reindex)", json_flag=False)
    sp.add_argument("action", choices=["check", "reindex", "salvage", "swap", "backfill", "forget", "retain"])
    sp.add_argument("--table", default="trades")
    sp.add_argument("--days", type=float, default=None,
                    help="retain: the days of tape to keep, when more than the configured ones (never more than the "
                         "disk fits; 0: back to the configured days). Without it: only show the state")  # fmt: skip
    sp = cmd("tx", "print one transaction as the RPC returns it (fixture capture for decoder work)", json_flag=False)
    sp.add_argument("signature")
    sp = cmd(
        "events",
        "the learning loop's events: trending/graduating feeds (poll) and curve crossings from the tape (scan)",
    )
    sp.add_argument("action", choices=["poll", "scan", "edge"])
    sp.add_argument(
        "--landing",
        default=None,
        help="edge: how many trades into the block after the event the buy lands (default: the hunt landing, +3)",
    )
    sp.add_argument("--once", action="store_true", help="poll: one pass instead of the service loop")
    sp.add_argument("--interval", type=float, default=60, help="poll: seconds between passes (service: 60)")
    sp.add_argument(
        "--raw", action="store_true", help="poll: print the first rows of each feed as the API sends them, then exit"
    )
    sp.add_argument("--hours", type=float, default=6.0, help="scan: how far back to look for curve crossings")
    sp = cmd(
        "book",
        "the learning loop's book: which qualified wallets to copy, with what fill and bid arm (dry unless [book] enabled)",
    )
    sp.add_argument("action", choices=["run", "on", "off", "status", "bar", "mcap", "fresh", "drop"],
                    help="run: one book pass; on/off: the owner's switch for the live book (no SSH needed); status; "
                         "bar [SOL a trade|default]: the score a wallet needs to be copied; mcap [WALLET SOL|off]: a "
                         "ceiling in SOL on our own fill's market cap behind that wallet (OKTech maxMcapUsd: a copy "
                         "that would fill above it fails on chain and pays its priority fee, 23 Nov smoke test); "
                         "fresh WALLET: lift its live pause "
                         "and judge it only on trips after now; drop WALLET: the owner's word that this wallet is "
                         "never copied again, whatever its verdict says (the next pass stops its sniper once it "
                         "holds nothing)")  # fmt: skip
    sp.add_argument("value", nargs="?", help="bar: SOL a trade (0.001) or 'default'; mcap, fresh, drop: the wallet")
    sp.add_argument("cap", nargs="?", help="mcap: the cap in SOL, or off")
    sp.add_argument("--live", action="store_true", help="execute the plan (refused unless the book is switched on)")
    sp = cmd(
        "strategist",
        "the learning loop's strategist: at most one bounded change a day to [book] / [qualify], only after 20 new trips",
        json_flag=False,
    )
    sp.add_argument("action", choices=["run"])
    sp.add_argument("--dry-run", action="store_true", help="show the evidence and the proposal; apply nothing")
    sp.add_argument("--force", action="store_true", help="run even if it ran less than a week ago")
    sp = cmd(
        "research",
        "idle-time research: next (when nothing heavy runs, start the research the pipeline lacks most), search (the "
        "strategy lab at the live copy landing; what pays goes into the paper test), digest (the six-hour Telegram "
        "summary), backlog (what is waiting)",
        json_flag=False,
    )
    sp.add_argument("action", choices=["next", "search", "digest", "backlog"])
    sp.add_argument("--dry-run", action="store_true", help="next: say what it would start; digest: print, send nothing")
    sp = cmd(
        "winners",
        "who is winning on the tape, found without a wallet list: every busy wallet's closed round trips in the window, "
        "ranked by the SOL it made after fees, each marked bot or trader (round trips a day, hold, buys right behind a "
        "known wallet or right after a create), with a lower bound a round trip; its own fills, not a copy's; reads "
        "the tape copy twice by time (a research job)",
    )
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--min-trips", type=int, default=20, help="closed round trips a wallet needs to be ranked")
    sp.add_argument("--min-sol-per-day", type=float, default=None, help="only wallets that made this much SOL a day")
    sp.add_argument("--kind", choices=["bot", "trader"], default=None, help="only the bots, or only the traders")
    sp.add_argument("--top", type=int, default=200)
    sp.add_argument("--snipe-secs", type=float, default=3.0, help="a buy this soon after the create is sniper-like")
    sp.add_argument("--label", type=int, default=0, help="label the N best cand and put them first in qualify's queue "
                    "(made SOL with a lower bound above zero; no insider sales, no buys in the create's own block; a "
                    "wallet that already has a name keeps it). With --snipers: label the N best launch snipers "
                    "`sniper` instead (nothing goes to qualify); without it --snipers only lists")  # fmt: skip
    sp.add_argument("--snipers", action="store_true",
                    help="instead: the launch snipers. Wallets whose first buy of a coin is in its create block or the "
                         "--snipe-slots blocks after it on --min-snipes coins or more, that made SOL on those coins "
                         "at their own place (a bag never sold counts as nothing) and are not a launcher's own "
                         "wallets (told apart under `launchers`, each with why). Their own fills, not a copy's: a lab "
                         'wallet rule on the labelled ones ({"kind": "kol", "group": "sniper", "known": 2}) says '
                         "what following them makes. Reads --hours, --top and --label; the other flags are the "
                         "round-trip ranking's")  # fmt: skip
    sp.add_argument("--snipe-slots", type=int, default=2, help="--snipers: blocks after the create block a first buy "
                    "still counts in (0 = the create block alone; default 2)")  # fmt: skip
    sp.add_argument("--min-snipes", type=int, default=20, help="--snipers: snipes a wallet needs to be judged")
    sp.add_argument("--unproven", action="store_true", help="--snipers: also list the judged wallets that did not "
                    "pay (to see why a wallet somebody named is missing); they are never labelled")  # fmt: skip
    sp.add_argument("--relabel", action="store_true", help="--snipers --label: also relabel a wallet that carries our "
                    "own screens' `cand` label. A name of any other kind (kol, wallet, smart ...) is always kept "
                    "and listed under `kept`")  # fmt: skip
    sp = cmd(
        "place-bids",
        "which bid lands first behind a followed wallet: for every moment a wallet rule follows, the buyers behind the "
        "wallet in its own block (its companions left out), each one's place, size and bid, whether the order follows "
        "the bids and what a bid would have won (reads the tape copy; a research job)",
    )
    sp.add_argument("--trigger", help="the wallet rule, a lab kol trigger as a JSON object (default: the second known "
                    'wallet into a coin with a buy of 1 to 3 SOL); "only": "<address>" reads one wallet\'s moments. '
                    "A buy under 0.1 SOL behind the wallet is left out as dust")  # fmt: skip
    sp.add_argument("--hours", type=float, default=48.0, help="the newest hours of tape (bids are on it since 11 Nov "
                    "16:34 UTC)")  # fmt: skip
    sp.add_argument("--each", action="store_true", help="every wallet of the group gives its own moment in a coin "
                    "(what each wallet's own copy sniper copies), not one moment a coin")  # fmt: skip
    sp.add_argument("--wallet", action="append", default=[], help="only moments behind this wallet (repeatable)")
    sp.add_argument("--top", type=int, default=20, help="followed wallets and first-place holders to list")
    sp.add_argument("--model-check", action="store_true",
                    help="instead of the table: the bid landing model (lab --copy-position bid / bid-) against every "
                         "buy of ours placed behind the wallet it copied, by the chain reader or the tape: where the "
                         "model puts a copy with that bid in that block, where it really landed, and how often they "
                         "agree")  # fmt: skip
    sp = cmd(
        "tips",
        "the tip table: for each followed wallet, what the outsiders behind it in its own block bid (the first one's "
        "bid, the bid above every one of them in 50, 75 and 90 percent of its blocks), how many different wallets "
        "follow it, and a suggested bid for a 50 and a 90 percent chance of outbidding them. Outbidding is not landing "
        "first (reads the tape copy; a research job)",
    )
    sp.add_argument("--group", default="big", help="the wallets read: big (the owner's big names; default), kol, "
                    "wallet, trader, cand")  # fmt: skip
    sp.add_argument("--wallet", action="append", default=[], help="only this followed wallet, whatever group it is "
                    "in (repeatable)")  # fmt: skip
    sp.add_argument("--hours", type=float, default=None, help="the newest hours of tape (bids are on it since 11 Nov "
                    "16:34 UTC): 30 for the table, 24 for --sample")  # fmt: skip
    sp.add_argument("--top", type=int, default=40, help="wallets to list, most blocks with outsiders first")
    sp.add_argument("--gmgn", action="store_true", help="add GMGN's count of the users who follow each wallet and "
                    "what its most regular copiers pay by GMGN's history (a few look-ups, kept a day)")  # fmt: skip
    sp.add_argument("--lookups", type=int, default=6, help="--gmgn: requests made to GMGN at most (6)")
    sp.add_argument("--accounts", action="store_true",
                    help="instead of the table: the tip accounts the tape recorder learned from amounts (table "
                         "pay_dests) as JSON: each destination's kind (tip, fee, mixed or undecided), whether it "
                         "passes the higher bar for being counted into trades' tips (applied: 25 wallets, two "
                         "readings), payments, different payers, rank correlation with the trade's size, median "
                         "amount, first and last seen, and a head: how many of each kind, whether learned tips are "
                         "applied to trades.tip and since when, since when the table is filled, what amounts cannot "
                         "decide. Reads the live database; no RPC, no lab slot; writes nothing")  # fmt: skip
    sp.add_argument("--kind", choices=["tip", "fee", "mixed", "undecided", "applied"], default=None,
                    help="--accounts: only this kind (applied: the tip accounts that pass the higher bar for being "
                         "counted into trades' tips)")  # fmt: skip
    sp.add_argument("--min-n", type=int, default=0, help="--accounts: only destinations paid at least this often")
    sp.add_argument("--detail", action="store_true",
                    help="--accounts: read the listed rows' samples too (200 rows at most): the share of a row's "
                         "payments at one common share of the trade, that share, and its wallets")  # fmt: skip
    sp.add_argument("--seed", type=int, default=None,
                    help="--sample: what the draw is a fixed function of (default: the window's start, so the same "
                         "command gives the same sample while the window stands)")  # fmt: skip
    sp.add_argument("--sample", type=int, default=None, metavar="N",
                    help="instead of the table: check the learning against the chain. Draws N transactions (3000 at "
                         "most) uniformly from the newest --hours of tape, fetches each over the RPC (10 at a "
                         "time), learns from them in memory and prints what each destination seen 5 times or more "
                         "reads as, and how many of the transactions the tape holds with tip 0 pay a destination "
                         "the sample reads as a tip account (with a 95 %% interval), and the median and 90th "
                         "percentile paid; writes nothing")  # fmt: skip
    sp = cmd(
        "landing",
        "where a live buy of ours landed, read from the chain itself (any coin, any program): the blocks between the "
        "copied wallet's buy and ours, every other buyer in between with its bid, who tried and failed, our bid "
        "against theirs and our price against the wallet's; --sig for one buy, or every buy of a wallet in the last "
        "minutes",
    )
    sp.add_argument("--sig", help="one buy of ours (its transaction signature)")
    sp.add_argument("--leader", action="append", default=[], help="the wallet the buy copied (repeatable; default: "
                    "the wallets our copy snipers copied at the time of each buy)")  # fmt: skip
    sp.add_argument("--wallet", help="our wallet, for --since-minutes (default: the operator's sniper wallet)")
    sp.add_argument("--since-minutes", type=float, default=60.0, help="every buy of the wallet in the last N minutes")
    sp = cmd(
        "playbook",
        "a bot's rules read off the tape: what each first buy came right after, who it follows and how often, its "
        "filters, sizes, bids and exits (reads the tape copy; a research job)",
    )
    sp.add_argument("wallet")
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--top", type=int, default=60, help="followed wallets to list")
    sp = cmd(
        "sends",
        "a wallet's sends that failed on chain beside its buys on the tape, placed at the first buys of the wallets it "
        "follows: whether a bot tries every one and wins the place now and then, or picks its coins (reads the chain: "
        "a credit a thousand signatures and one a failed send that landed near such a buy; a research job)",
    )
    sp.add_argument("wallet")
    sp.add_argument("--leader", action="append", default=[], help="a wallet it follows (repeatable; default: the "
                    "wallets its first buys followed most, read off the tape as `playbook` reads them)")  # fmt: skip
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--min-sol", type=float, default=1.9, help="a leader's smallest first buy that is a moment")
    sp.add_argument("--max-credits", type=int, default=5000, help="Helius credits the run may count at most; more "
                    "than the month has left (the backfills and the runs of sends count together) is refused")  # fmt: skip
    sp.add_argument("--over-month", action="store_true", help="run though --max-credits passes what the month has "
                    "left (the owner's word; an agent's run stays inside the month)")  # fmt: skip
    sp.add_argument("--validators", action="store_true", help="also read each moment's block leader (getSlotLeaders, "
                    "a credit a request of up to 5,000 slots) and split the moments by validator")  # fmt: skip
    sp = cmd(
        "route",
        "who stands right behind wallets' first buys, and through which route: whether each other buyer within "
        "--places block places after the leader's buy came inside the bundle that carried the leader's buy (and who "
        "paid its tip), "
        "in a bundle of its own, or outside Jito (Jito's public explorer: no key, no Helius credits; reads the tape "
        "copy; a research job)",
    )
    sp.add_argument("--leader", action="append", default=[], help="a wallet whose first buys are the moments "
                    "(repeatable; at least one)")  # fmt: skip
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--min-sol", type=float, default=1.9, help="a leader's smallest first buy that is a moment")
    sp.add_argument("--places", type=int, default=3, help="block places after the leader's buy that are right behind")
    sp.add_argument("--max-moments", type=int, default=150, help="moments with a buyer near read at most, the newest")
    sp.add_argument("--max-requests", type=int, default=800, help="requests to the explorer at most")
    sp = cmd(
        "copy-context",
        "what a known wallet's buy is worth by its context: entered a block late and marked at each horizon, split by "
        "how many known wallets were in, the coin's volume, age, hour, the leader's size and the buys later in its own "
        "block (reads the tape copy; a research job)",
    )
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--entry-slots", type=int, default=1, help="slots after the leader's slot where we enter")
    sp.add_argument(
        "--behind-leader",
        action="store_true",
        help="enter right behind the leader's buy in its own block (where most live copies land)",
    )
    sp.add_argument("--horizons", default="15,75,150,450", help="slots after the leader's slot where we mark")
    sp.add_argument("--min-sol", type=float, default=0.5, help="the leader's smallest buy that counts")
    sp.add_argument("--groups", default="kol,wallet", help="label kinds whose wallets are leaders")
    sp.add_argument("--any-buyer", action="store_true", help="every wallet's buy of --min-sol is an event")
    sp.add_argument("--by-entity", action="store_true", help="wallets whose tracker names share a team count as one "
                    "known wallet, and the copy lands behind the team's back-to-back buys")  # fmt: skip
    sp.add_argument("--taken-by", default="", help="bots (comma-separated): each row gets the share of its buys one "
                    "of them followed in the same block")  # fmt: skip
    sp = cmd(
        "copylist",
        "the daily copy list (copylist/), read-only research: it trades nothing and is not `oktech copylist`, which "
        "creates OKTech copy snipers (the book trades the list when [book] source is copylist). landing = the "
        "verdict of the first 10 measured buys of the copylist arm: pass when 7 or more landed first or one behind "
        "the copied wallet (reads the fills, writes nothing). build = a day's copies and companion counts from the bought hourly files "
        "or the tape (holds a lab slot); list = who is listed on a day by a rule, from the copies of the days before "
        "it; paper = each rule's list papered on the day's own copies, kept by file and by trader; check = a day's "
        "copies from both sources compared, nothing written (holds a lab slot); daily = the hourly unit's run: each "
        "of the last days still missing built from the tape, today's list, the days built papered. Files in "
        "<data>/copylist/",
    )
    sp.add_argument("action", choices=["build", "list", "paper", "check", "daily", "landing"])
    sp.add_argument("--since", help="landing: YYYY-MM-DDTHH:MM (UTC) or unix seconds; the buys from then on "
                    "(default: from the arm's first fill)")  # fmt: skip
    sp.add_argument("--day", help="YYYY-MM-DD (UTC), today or yesterday: every action but daily, which reads the date "
                    "itself (yesterday is the last day it builds, today the day it lists)")  # fmt: skip
    sp.add_argument("--source", choices=["pfd", "tape"], default="pfd", help="build: where the trades come from "
                    "(pfd: the bought PumpFunData files; tape: the recorder's own, its hourly copy); daily always "
                    "reads the tape")  # fmt: skip
    sp.add_argument("--pfd-dir", help="build, check: the bought files' folder (default <data>/history/pumpfundata)")
    sp.add_argument("--db", dest="tape_db", metavar="PATH", help="build --source tape, check, daily: the tape file "
                    "(default the hourly copy <db stem>.ro.db next to the database; never the live one)")  # fmt: skip
    sp.add_argument("--rule", default="7d10", help="list, daily: 7d10, 14d10, 7d05 or window:nmin:mmin (default 7d10)")
    sp.add_argument("--catchup-days", type=int, default=COPYLIST_CATCHUP_DAYS, help="daily: how many days back from "
                    f"yesterday it builds what is missing (default {COPYLIST_CATCHUP_DAYS})")  # fmt: skip
    sp.add_argument("--max-hole-secs", type=int, help="build only, by hand: the most seconds of the day the source "
                    f"may miss, 1 to {COPYLIST_MAX_HOLE_CAP_SECS} (default {COPYLIST_MAX_HOLE_SECS}, the bar daily "
                    "keeps); the day is built as partial, its copies touching a hole left out")  # fmt: skip
    sp = cmd(
        "history",
        "bought history (pumpfundata.com hourly files, one credit each): range | fetch | check against our own tape | "
        "scan the files on disk | table from a kept scan | follow: copy every wallet's first buys; "
        "the key is PUMPFUNDATA_API_KEY in the server's env file. amm-backfill (another source, the RPC): the "
        "PumpSwap trades around big wallets' buys in older coins, from Helius into the tape, so a lab can score them. "
        "schema: what a file on disk holds. amm-follow: every wallet's first buy of a PumpSwap pool in the bought "
        "files (pump_amm) copied late and held minutes to hours, kept once; amm-table: those copies' wallets (or "
        "--groups of buys, or --summary of every landing, size and exit) picked on the first --split-days and judged "
        "on the days after. amm-peaks: when each coin's market cap first passed about 100k, 500k, 1M and 5M USD "
        "(1,250 to 62,500 SOL) in the bought PumpSwap files, and its peak, the coins past --min-sol (default 1,250) "
        "kept as JSON lines (the big-deployer study's labels, with no hindsight)",
    )
    sp.add_argument("action", choices=["range", "fetch", "check", "order", "scan", "table", "follow", "amm-backfill",
                                       "schema", "amm-follow", "amm-table", "amm-peaks"])  # fmt: skip
    sp.add_argument("--key", default="copy_1_600", help="amm-table: landing_size_exit of the copy scored (copy|slow, "
                    "0.2|1|5 SOL, 60|600|3600|21600 s held or sell: behind the wallet's first sale)")  # fmt: skip
    sp.add_argument("--split-days", type=int, default=21, help="amm-table: the first days (UTC) picked on; the rest "
                    "judge")  # fmt: skip
    sp.add_argument("--groups", action="store_true", help="amm-table: groups of buys by size, pool depth and age "
                    "instead of wallets")  # fmt: skip
    sp.add_argument("--summary", action="store_true", help="amm-table: wallets and the best group for every key")
    sp.add_argument("--min-n", type=int, default=100, help="amm-table --groups: copies a group needs on the first days")
    sp.add_argument("--wallet", action="append", default=[], help="amm-backfill: a wallet whose PumpSwap buys are "
                    "backfilled (repeat for several)")  # fmt: skip
    sp.add_argument("--group", help="amm-backfill: every wallet of this label group as well (big, kol, wallet, "
                    "trader, cand)")  # fmt: skip
    sp.add_argument("--days", type=float, default=7.0, help="amm-backfill: how far back the wallets' buys are read "
                    "(never further than the tape: a lab reads nothing older)")  # fmt: skip
    sp.add_argument("--after-secs", type=float, default=300.0, help="amm-backfill: the pool's trades are kept from "
                    "60 s before a buy to this long after it (300: every exit of the lab's set sold in one sale; a "
                    "lab with --sell-parts holds (parts - 1) x part-secs longer and needs that much more, 360 for 4 "
                    "parts 15 s apart; measured 12 Nov, about 1,000 credits a buy at 300 and 38,000 at 3600, which "
                    "is past the 8,000 of --max-stretch-txs: give both)")  # fmt: skip
    sp.add_argument("--dry-run", action="store_true", help="amm-backfill: list signatures only, write no tape data, "
                    "and say what a run would cost. The listing is paid for and counted in the month's number like a "
                    "real run's: a request a thousand signatures, about 37,000 for 7 days of a wallet that failed "
                    "transactions name 110,000 times in half an hour")  # fmt: skip
    sp.add_argument("--max-stretch-txs", type=int, help="amm-backfill: a stretch whose listing holds more "
                    "transactions than this is listed and not fetched; the result names it with its size (default "
                    "8,000: one coin with 48,689 trades in 20 minutes and a stablecoin's pool took a run's budget on "
                    "12 Nov; a stretch of an hour holds about 38,000, so raise it with a long "
                    "--after-secs)")  # fmt: skip
    sp.add_argument("--max-credits", type=float, help="amm-backfill: stop before the request that would pass this "
                    "many Helius credits (default 1,000,000: one percent of the month's plan)")  # fmt: skip
    sp.add_argument("--month-credits", type=float, help="amm-backfill: what all backfills of the month may count "
                    "together (default 30,000,000; the owner's to raise)")  # fmt: skip
    sp.add_argument("--exchange", choices=["pump_fun", "pump_amm"], default="pump_fun")
    sp.add_argument("--min-block-sol", type=float, default=15.0, help="scan: an organised launch is one where others "
                    "put this much SOL in the create block")  # fmt: skip
    sp.add_argument("--from", dest="from_day", help="fetch: first day, YYYY-MM-DD")
    sp.add_argument("--to", dest="to_day", help="fetch: last day, YYYY-MM-DD (default: the first day)")
    sp.add_argument("--max-files", type=int, default=24, help="fetch: credits this run may spend (one a file)")
    sp.add_argument("--x-max", type=int, default=0, help="scan/table: look up at most this many X accounts the organised "
                    "launches link to (twitterapi.io, paid; kept, so never twice); 0 = none")  # fmt: skip
    sp.add_argument(
        "--min-sol",
        type=float,
        help="follow: the smallest first buy that is scored as a copy (default 0.5); "
        "amm-backfill: the smallest PumpSwap buy whose pool is backfilled (default 1)",
    )
    sp.add_argument(
        "--test-weeks", type=int, default=1, help="follow: the last weeks, on which picked wallets are judged"
    )
    sp.add_argument("--min-pick", type=int, default=30, help="follow: first buys a wallet needs in the picking weeks")
    sp.add_argument("--top", type=int, default=50, help="follow: picked wallets listed one by one")
    sp.add_argument("--max-create-share", type=float, default=1.0, help="follow: leave out wallets with a larger share "
                    "of their buys in the create slot (a copy cannot land there)")  # fmt: skip
    sp.add_argument("--rescan", action="store_true", help="follow: read the files again even if a run was kept")
    sp.add_argument("--walk", action="store_true", help="follow: also pick and judge week by week at rising bars")
    sp.add_argument(
        "--cross",
        help="scan/table: splits to combine, comma-separated (website, x_link, telegram, "
        "block_wallets, block_sol, dev_sol, team, hunt, x_badge, x_followers, x_age); each cell is shown per half of the days",
    )
    sp.add_argument("--min-cell", type=int, default=50, help="scan/table: launches a combined cell needs to be shown")
    sp.add_argument("--wallets", help="scan/table: comma-separated wallets; the split `wallets` is launches with one "
                    "of them in the create block (a hand-picked Hunt list)")  # fmt: skip
    sp.add_argument("--team-clip", type=float, help="scan/table: cap each earlier return of a team at plus/minus this "
                    "many percent before it is averaged")  # fmt: skip
    sp.add_argument("--team-shrink", type=float, default=0.0, help="scan/table: pull a team's record toward the average "
                    "of all launches, as if it had this many more launches at the average")  # fmt: skip
    sp.add_argument("--show-from", help="scan/table: rows hold only launches of this day (YYYY-MM-DD) and later; team "
                    "records still use every launch")  # fmt: skip
    sp.add_argument("--team-min-prior", type=int, default=5, help="scan/table: earlier launches a bundle wallet needs "
                    "for a launch to get its team's record (the split `team`)")  # fmt: skip
    sp.add_argument("--exits", action="store_true", help="scan/table: score the exit rules (time, stop, take, trail) on "
                    "every launch's kept price path, overall and per combined cell")  # fmt: skip
    sp.add_argument("--date", help="check: the day, YYYY-MM-DD")
    sp.add_argument("--hour", type=int, help="check: the hour, 0-23 UTC")
    sp = cmd(
        "launch-tools",
        "deploy tools by the mark they leave in a create transaction (a fee wallet, a wrapper program, a signer that is "
        "not the creator) and how far each mark's coins run (one getTransaction per launch; a research job)",
    )
    sp.add_argument("--hours", type=float, default=12.0)
    sp.add_argument("--max", type=int, default=20_000, help="the newest N launches of the window")
    sp.add_argument("--min-launches", type=int, default=5, help="a mark seen fewer times is not a tool")
    sp.add_argument("--mark", help="also split this mark's launches by who bought in the create's block, and list them")
    sp.add_argument("--block-sol-min", type=float, default=0.0, help="with --mark: only launches where others put this "
                    "much SOL in the create block")  # fmt: skip
    sp.add_argument("--funding-of", help="also read, once, how the creator of each launch with this mark was first "
                    "funded (mark fund:cu<limit>: a tool's relay)")  # fmt: skip
    sp.add_argument("--mint", action="append", default=[], help="instead of the scan: the marks of this coin's create "
                    "(repeat for several; the marks they share are the tool's)")  # fmt: skip
    sp = cmd(
        "leaders-of",
        "the wallets a copy bot buys right after: who bought the same coin up to N slots before its first buy, over "
        "its coins, with how far behind it landed (reads the tape copy; a research job)",
    )
    sp.add_argument("wallet")
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--max-slots", type=int, default=5)
    sp.add_argument("--after-slots", type=int, default=0, help="only its first buys this many slots after the create")
    sp = cmd(
        "early-leaders",
        "wallets like 7aPo: their buys in a coin's first slots, copied 3 trades behind, ranked by "
        "what a 0.2 SOL copy made over 30 s (reads the tape copy; a research job the agents may start)",
    )
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--min-n", type=int, default=20, help="early buys a wallet needs to be ranked")
    sp.add_argument(
        "--max-slots", type=int, default=20, help="an early buy comes at most this many slots after the create"
    )
    sp.add_argument("--min-sol", type=float, default=0.3, help="the smallest leader buy counted")
    sp.add_argument(
        "--label", type=int, default=0, help="label the N best with a positive lower bound as cand for qualify"
    )
    sp = cmd(
        "dip-buys",
        "buy the dip of a hot coin (owner, 10 Nov): coins that reached 40+ SOL in the curve with 100+ wallets and fell "
        "60 percent from their high within 10 minutes, bought 3 trades later and sold on timers in the lab's simulator "
        "(reads the tape copy; a research job the agents may start)",
    )
    sp.add_argument("--hours", type=float, default=72.0)
    sp.add_argument("--min-peak-sol", type=float, default=40.0, help="SOL in the curve at the coin's high")
    sp.add_argument("--min-buyers", type=int, default=100, help="wallets that had bought by the high")
    sp.add_argument("--fall", type=float, default=0.6, help="how far under its high the price must be (0.6: 60 %%)")
    sp.add_argument("--within", type=float, default=600.0, help="seconds from the high to that price, at most")
    sp.add_argument("--behind", type=int, default=3, help="trades that land between the fall's trade and our buy")
    sp.add_argument("--rebound", type=float, default=0.0,
                    help="wait for the bounce to start: buy only once the price is this far above its lowest since "
                         "the fall (0.1: 10 %%); 0: buy the fall itself")  # fmt: skip
    sp.add_argument("--rebound-within", type=float, default=300.0, help="seconds after the fall the turn may take")
    sp.add_argument("--buy", type=float, default=None, help="SOL a buy (default: the book's size)")
    sp.add_argument("--min-n", type=int, default=30, help="events a split needs to be shown")
    sp = cmd(
        "exitrun",
        "our own exits: run (shadow: watch the coins our snipers bought over their own LaserStream "
        "subscription and record when and at what price our rules would sell, sending nothing) or report (each "
        "decision against OKTech's real sale of the coin)",
    )
    sp.add_argument("action", choices=["run", "report"])
    sp.add_argument("--minutes", type=float, default=60.0, help="run: how long to watch")
    sp = cmd(
        "stopped-wallets",
        "what the wallets one rule stops have made since: every wallet whose paper numbers pass and that only the "
        "crowding rule or the history rule stops, measured in one qualify lab on its copies after that verdict, next "
        "to the wallets that were picked (takes a lab slot, writes no verdict; a research job the agents may start)",
    )
    sp.add_argument("--max", type=int, default=150, help="wallets the lab measures (the picked ones are cut first)")
    sp.add_argument("--landing", default=None, metavar="+Nx",
                    help="score further back than the qualify lab: behind the N-th buy after the wallet's (+5x: two "
                         "more buys land between it and us); never closer than the qualify landing")  # fmt: skip
    sp = cmd(
        "fomo-wallets",
        "FOMO app traders on our tape (FOMO pays their gas from one wallet), busiest first; --label N "
        "labels the N busiest cand so qualify scores them at the live copy landing (a research job the agents may start)",
    )
    sp.add_argument("--days", type=float, default=3.0)
    sp.add_argument("--min-buys", type=int, default=10)
    sp.add_argument("--label", type=int, default=0)
    sp = cmd("measure", "the learning loop's measure stage: our live fills audited from the chain and the tape")
    sp.add_argument("action", choices=["run", "backfill", "report"])
    sp.add_argument(
        "--since", type=int, default=None, help="unix seconds; run: override the cursor; backfill: required"
    )
    sp.add_argument("--until", type=int, default=None, help="unix seconds (backfill)")
    sp = cmd("vybe", "query Vybe directly: the free 1d/7d/30d top-traders board")
    sp.add_argument("--resolution", default="30d", choices=["1d", "7d", "30d"])
    sp.add_argument("--limit", type=int, default=50)
    sp.add_argument(
        "--sort",
        default="realizedPnlUsd",
        choices=["realizedPnlUsd", "unrealizedPnlUsd", "winRate", "tradesVolumeUsd", "tradesCount"],
    )
    sp.add_argument("--raw", action="store_true", help="print Vybe's rows unparsed (field names)")
    sp = cmd("birdeye", "query Birdeye directly: credits, gainers, top traders of a coin, a wallet's 30-day PnL")
    sp.add_argument("action", choices=["credits", "gainers", "top", "pnl"])
    sp.add_argument("--period", default="1W", help="gainers: yesterday|today|1W|30d|90d")
    sp.add_argument("--sort", default="PnL", help="gainers: PnL|realized_pnl|unrealized_pnl|trader_score")
    sp.add_argument("--mint", help="top: the coin")
    sp.add_argument("--wallet", help="pnl: the wallet")
    sp.add_argument("--frame", default="7d", help="top: time frame")
    sp.add_argument("--limit", type=int, default=20)
    sp.add_argument("--raw", action="store_true", help="print Birdeye's response as it came")
    sp = cmd(
        "gmgn",
        "look something up on GMGN (reading only; it never trades): ping = does the key work; kol, smart-money = the "
        "wallets on GMGN's lists with name, X handle, profit, win rate; top-traders [mint] = who made the most on a "
        "coin or on the hottest pump.fun coins; who <name> = a name or X handle to wallets; wallet <address> = its "
        "profit, win rate, followers and recent trades; fees <address> = what it pays to land its trades, in SOL; "
        "funder <address> = the wallet that funded it and the tracked wallets the same funder ties to it (proposed "
        "companions: stored, applied to nothing); created "
        "<address> = the coins it launched; token <mint> = card, risk, top holders and traders with tags; trending, "
        "new-pairs = coins by launchpad; candles <mint>; gas = GMGN's fee presets; signals, callouts = GMGN's feeds; "
        "launch-watch = write down a chain's new launches for --minutes and, once each has settled, its 1 s candles "
        "and security (history/gmgn_launches/ beside the database); launch-score = what an early buyer of those "
        "launches would have made, by entry delay and hold, rugs, honeypots and taxes counted",
    )
    sp.add_argument(
        "action",
        choices=[
            "ping",
            "kol",
            "smart-money",
            "top-traders",
            "who",
            "wallet",
            "fees",
            "funder",
            "created",
            "token",
            "trending",
            "new-pairs",
            "candles",
            "gas",
            "signals",
            "callouts",
            "launch-watch",
            "launch-score",
        ],
    )
    sp.add_argument(
        "target",
        nargs="?",
        help="wallet, fees, funder, created: the wallet; token, candles, top-traders: the coin's mint; who: the name "
        "or handle",
    )
    sp.add_argument("--chain", default="sol", choices=["sol", "bsc", "base", "eth"], help="the chain asked about: "
                    "sol (default), bsc (BNB Chain), base, eth; on another chain the launchpads are all of its own and "
                    "fees, funder and gas are refused (Solana only)")  # fmt: skip
    sp.add_argument("--period", choices=["7d", "30d"], help="window of profit and win rate (default [gmgn] period)")
    sp.add_argument(
        "--limit",
        type=int,
        help="rows asked of GMGN (lists: 200 at most; holders, traders: 100; a wallet's trades: 50; trending: 100; "
        "new-pairs: 80 a stage)",
    )
    sp.add_argument(
        "--stats",
        type=int,
        default=20,
        help="kol, smart-money, top-traders: wallets that get their win rate (one request each; 20)",
    )
    sp.add_argument("--interval", default="1h", choices=["1m", "5m", "1h", "6h", "24h"], help="trending, top-traders")
    sp.add_argument(
        "--resolution",
        default="1m",
        choices=["1s", "30s", "1m", "5m", "15m", "1h", "4h", "1d"],
        help="candles (1s: Pro only, 500 a request)",
    )
    sp.add_argument("--hours", type=_hours, help="candles: how far back from now (default: GMGN's own window)")
    sp.add_argument(
        "--platform",
        action="append",
        help="trending, new-pairs, top-traders: a launchpad as GMGN names it, repeatable (default Pump.fun; also "
        "pump_mayhem, pump_agent, pool_pump_amm, letsbonk, ...); all = every launchpad",
    )
    sp.add_argument(
        "--tag",
        help="token, top-traders: only wallets with this GMGN tag (smart_degen, renowned = KOLs, sniper, "
        "rat_trader = insiders, bundler, dev, fresh_wallet)",
    )
    sp.add_argument(
        "--order-by",
        dest="order_by",
        help="token: traders by profit (default), unrealized_profit, buy_volume_cur, sell_volume_cur; trending: "
        "volume, swaps, marketcap, smart_degen_count, ...",
    )
    sp.add_argument("--coins", type=int, default=5, help="top-traders without a mint: how many of the hottest coins")
    sp.add_argument(
        "--type",
        dest="kinds",
        action="append",
        help="new-pairs: a stage (new_creation, near_completion, completed); signals: a signal number (12 "
        "smart-money buy, 20 KOL buy, 6 price spike, 10 bundlers selling); repeatable",
    )
    sp.add_argument("--pages", type=int, default=2, help="fees: pages of 50 trades read (2)")
    sp.add_argument("--raw", action="store_true", help="print GMGN's answer as it came (to check its field names)")
    sp.add_argument(
        "--minutes",
        type=float,
        help="launch-watch: how long it watches, in minutes, 10080 (7 days) at most: its end, its last reads starting "
        "within a minute after it (0: it only reads the coins that settled since the last job, starting none after that "
        "minute)",
    )
    sp.add_argument("--every", type=float, help="launch-watch: seconds between two looks at GMGN's newest coins (60)")
    sp.add_argument(
        "--settle-secs",
        type=float,
        help="launch-watch: a coin's candles and security are read once it is this many seconds past its start (900; "
        "the candles cover the 500 s after it)",
    )
    sp.add_argument(
        "--size-usd",
        type=float,
        help="launch-score: the dollars a copy buys (100); the gas of its buy and its sale, and its own price impact "
        "in the coin's pool, are counted against them",
    )
    sp.add_argument(
        "--gas-usd",
        type=float,
        help="launch-score: the dollars one transaction costs (unless given: eth 3, base 0.05, bsc 0.05, sol 0.5)",
    )
    sp.add_argument(
        "--fee-pct",
        type=float,
        help="launch-score: the pool's swap fee on the buy and again on the sale, in percent (unless given: sol 1.25, "
        "bsc, base and eth 1)",
    )

    sp = cmd("remote", "operate snipetech on your server through its ops endpoint", json_flag=False)
    sp.add_argument("--url", default=os.environ.get("SNIPETECH_OPS_URL"), help="ops URL ($SNIPETECH_OPS_URL)")
    sp.add_argument("--key", default=os.environ.get("SNIPETECH_OPS_KEY"), help="private key file ($SNIPETECH_OPS_KEY)")
    sp.add_argument("--wait", action="store_true", help="run/job/update: wait for the job and print its output")
    sp.add_argument("--timeout", type=float, default=None, metavar="MINUTES",
                    help="run: the job's time limit (the server's 6 h by default; an `oktech cycle` job's own minutes, "
                         "wait for SOL and watch after its end set it, an `oktech guard` job's minutes, a `gmgn "
                         "launch-watch` job's minutes and 30)")  # fmt: skip
    sp.add_argument("action", choices=["keygen", "pubkey", "status", "run", "job", "jobs", "kill", "ls", "read", "put", "sql",
                                       "logs", "update", "daily"])  # fmt: skip
    sp.add_argument("rest", nargs=argparse.REMAINDER, help="run: a snipetech command; job/kill: id; read/ls: path "
                    "(read: its last 200 kB from a whole line, said when cut; --tail BYTES for more); "
                    "put: local-file name; sql: query; logs: a unit, kernel, systemd or network, with --boot -1 for the boot "
                    "before this one and --lines N; update: --when-quiet [minutes] to wait (20) for the moment no job or "
                    "timer unit is mid-run, --force to deploy although one is")  # fmt: skip

    sp = cmd("agent", "chat with the Claude strategy agent", json_flag=False)
    sp.add_argument("-p", "--prompt", help="one-shot question instead of an interactive session")

    sp = cmd("list", "manage allow/block/watch/copy-target lists")
    sp.add_argument("action", choices=["add", "remove", "show"])
    sp.add_argument("address", nargs="?")
    sp.add_argument("--list", dest="list_name", choices=LIST_NAMES, default="block")
    sp.add_argument("--reason", default="")

    sp = cmd("export", "write the rules file your sniper loads (verdicts, lists, sizes, exits)", json_flag=False)
    sp.add_argument("--out", default="snipetech-rules.json")

    sp = cmd("claims", "the first-claim strategy: the named plans (plans), a plan scored on a claims file (score), "
                       "a plan's OKTech ClaimSniper settings, printed and never sent (oktech), where the landing "
                       "test's buys landed after their claims, read from the chain (check)")  # fmt: skip
    sp.add_argument("action", choices=["plans", "score", "oktech", "check"])
    sp.add_argument("--wallet", help="check: the test sniper's wallet (default: the operator's wallet in the config)")
    sp.add_argument("--since", metavar="UTC", help="check: from this time, UTC (2026-12-03 12:00)")
    sp.add_argument("--until", metavar="UTC", help="check: to this time, UTC (default: now)")
    sp.add_argument("--arm", action="append", default=[], metavar="UTC=NAME",
                    help="check, a test of two tips: from this time on, buys are in the arm NAME (once per switch, "
                         "'2026-12-05 00:00=tip 0.05'); each arm is graded on its own and set against the first")  # fmt: skip
    sp.add_argument("--plan", help="a named plan (`snipetech claims plans`)")
    sp.add_argument("--claims", metavar="FILE", help="score: a snipetech-claims-1 file (.json or .json.gz)")
    sp.add_argument(
        "--landing",
        choices=["claim-block", "next-block-first"],
        help="score: the landing to score at (default: the plan's own)",
    )
    sp.add_argument("--world", choices=["A", "C"],
                    help="score: A as recorded; C without the snipers that only buy first where we land ahead of "
                         "them (default: the plan's own)")  # fmt: skip
    sp.add_argument("--from", dest="first_day", metavar="DAY", help="score: first day of the daily summary")
    sp.add_argument("--to", dest="last_day", metavar="DAY", help="score: last day of the daily summary")
    sp.add_argument("--tip", type=float, default=None,
                    help="oktech: each buy's tip in SOL (default: the plan's own; OKTech's minimum 0.002)")  # fmt: skip
    sp.add_argument("--priority", type=float, default=0.001, help="oktech: each buy's priority fee in SOL")
    sp.add_argument("--max-buys", type=int, default=None,
                    help="oktech: each sniper's cap on buys (default 20: stop it by hand once it has the buys wanted)")  # fmt: skip
    sp.add_argument("--compute-units", type=int, default=None,
                    help="oktech: compute units each buy asks for (default 100,000; 0: OKTech's own 150,000)")  # fmt: skip
    return p


async def doctor(svc: Service) -> dict:
    """Connectivity and capability checks for a first run."""
    import os

    import websockets

    from .ingest import MINT_AUTHORITY

    out: dict[str, dict] = {}
    cfg = svc.cfg
    t0 = time.perf_counter()
    try:
        slot = await svc.rpc.get_slot()
        out["rpc"] = {
            "ok": True,
            "detail": f"slot {slot} in {(time.perf_counter() - t0) * 1000:.0f} ms via {svc.status()['rpc']}",
        }
    except Exception as exc:
        out["rpc"] = {"ok": False, "detail": f"{exc} — set HELIUS_API_KEY or SNIPETECH_RPC_URL"}
        return out
    try:
        sigs = await svc.rpc.get_signatures(MINT_AUTHORITY, limit=12)
        t0 = time.perf_counter()
        txs = await svc.rpc.get_transactions([s["signature"] for s in sigs[:12]])
        dt = time.perf_counter() - t0
        ok = sum(1 for t in txs.values() if t)
        out["transactions"] = {"ok": ok == len(txs), "detail": f"{ok}/{len(txs)} recent creates fetched in {dt:.1f}s "
                               f"(~{len(txs) / max(dt, 1e-3):.1f} tx/s; paid RPCs do 20-200)"}  # fmt: skip
    except Exception as exc:
        out["transactions"] = {"ok": False, "detail": str(exc)}
    try:
        async with websockets.connect(cfg.rpc.websocket_url(), open_timeout=10) as ws:
            await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "slotSubscribe"}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 10))
            out["websocket"] = {
                "ok": "result" in ack,
                "detail": "subscriptions work (needed for `watch`)" if "result" in ack else str(ack),
            }
    except Exception as exc:
        out["websocket"] = {
            "ok": False,
            "detail": f"{exc} — `watch` needs a websocket-capable RPC; `watch --poll --no-firehose` works without",
        }
    from .claude_client import describe

    has_key, words = describe()
    out["agent"] = {"ok": has_key, "detail": words}
    if os.environ.get("BIRDEYE_API_KEY") and not cfg.birdeye.enabled:
        out["birdeye"] = {"ok": True, "detail": "switched off since 20 Nov ([birdeye] enabled = false): not called"}
    elif os.environ.get("BIRDEYE_API_KEY"):
        try:
            from .birdeye import Birdeye

            be = Birdeye()
            try:
                cr = await asyncio.to_thread(be.credits)
            finally:
                be.close()
            out["birdeye"] = {"ok": True, "detail": f"{cr['remaining']:,} CU left this cycle ({cr['used']:,} used)"}
        except Exception as exc:  # noqa: BLE001
            out["birdeye"] = {"ok": False, "detail": f"BIRDEYE_API_KEY set but the API answered: {exc}"}
    else:
        out["birdeye"] = {"ok": False, "detail": "BIRDEYE_API_KEY not set (optional: market-wide wallet discovery)"}
    if os.environ.get("SOLANATRACKER_API_KEY") and not cfg.solanatracker.enabled:
        out["solanatracker"] = {
            "ok": True,
            "detail": "switched off since 20 Nov ([solanatracker] enabled = false): not called",
        }
    elif os.environ.get("SOLANATRACKER_API_KEY"):
        try:
            from .solanatracker import SolanaTracker

            stc = SolanaTracker()
            try:
                rows, _ = await asyncio.to_thread(stc.leaderboard, 30, "realized", 1)
            finally:
                stc.close()
            out["solanatracker"] = {"ok": True, "detail": f"leaderboard answers ({len(rows)} row)"}
        except Exception as exc:  # noqa: BLE001
            out["solanatracker"] = {"ok": False, "detail": f"SOLANATRACKER_API_KEY set but the API answered: {exc}"}
    else:
        out["solanatracker"] = {
            "ok": False,
            "detail": "SOLANATRACKER_API_KEY not set (optional: 90-day wallet leaderboard)",
        }
    if os.environ.get("VYBE_API_KEY"):
        try:
            from .vybe import Vybe

            vy = Vybe(counter=_usage(svc, "vybe"))
            try:
                rows = await asyncio.to_thread(vy.top_traders, "30d", 1)
            finally:
                vy.close()
            out["vybe"] = {"ok": True, "detail": f"top-traders answers ({len(rows)} row)"}
        except Exception as exc:  # noqa: BLE001
            out["vybe"] = {"ok": False, "detail": f"VYBE_API_KEY set but the API answered: {exc}"}
    else:
        out["vybe"] = {"ok": False, "detail": "VYBE_API_KEY not set (optional: free 30-day leaderboard)"}
    from . import gmgn

    out["gmgn"] = await asyncio.to_thread(gmgn.doctor_row, svc.store)
    out["config"] = {
        "ok": bool(cfg.path and cfg.path.exists()),
        "detail": str(cfg.path)
        if cfg.path and cfg.path.exists()
        else "no snipetech.toml (defaults in use) — run `snipetech init`",
    }
    out["database"] = {"ok": True, "detail": f"{svc.store.path}: {svc.store.stats()}"}
    return out


def _snipe_overrides(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--buy", type=float, help="snipe size in SOL")
    sp.add_argument("--entry-slots", type=int, help="slots after create your buy lands")
    sp.add_argument("--window", type=int, help="analysis window in seconds")


def _apply_overrides(cfg: Config, args) -> None:
    if getattr(args, "buy", None) is not None:
        cfg.snipe.buy_sol = args.buy
    if getattr(args, "entry_slots", None) is not None:
        cfg.snipe.entry_slot_offset = args.entry_slots
    if getattr(args, "window", None) is not None:
        cfg.snipe.analysis_window_secs = args.window
    if getattr(args, "size", None) is not None:
        cfg.copy.size_sol = args.size
    if getattr(args, "proportional", None) is not None:
        cfg.copy.size_mode, cfg.copy.proportional_ratio = "proportional", args.proportional
    if getattr(args, "latency", None) is not None:
        cfg.copy.buy_latency_slots = cfg.copy.sell_latency_slots = args.latency


async def _run(args, cfg: Config) -> int:
    svc = Service(cfg, progress=_progress)
    try:
        c = args.cmd
        if c == "status":
            _out(args, svc.status(), lambda d: "\n".join(f"{k}: {v}" for k, v in d.items()))
        elif c == "doctor" and args.trigger_latency:
            from .solana import trigger_latency as TL

            # not jobs/: the job tools read every .json file there as a job record, and the summary is one
            speed = Path(args.db or cfg.storage.db_path).resolve().parent / "speed"
            stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            wallets = None
            if args.wallets:
                lines = Path(args.wallets).read_text().splitlines()
                wallets = {w.split()[0] for w in lines if w.strip() and not w.lstrip().startswith("#")}
            out = await TL.run(secs=args.trigger_latency, rows_path=speed / f"trigger-latency-{stamp}.jsonl",
                               min_sol=args.min_sol, wallets=wallets, margin_ms=args.margin_ms,
                               endpoint=cfg.live.laserstream_endpoint)  # fmt: skip
            print(json.dumps(out))
        elif c == "doctor" and args.send_paths:
            from .solana import send_paths as SP

            print(json.dumps(await SP.probe(args.send_paths)))
        elif c == "doctor" and args.feed_latency:
            from .solana import laserstream as LS
            from .solana.programs import PUMP_PROGRAM

            out = await LS.probe_feed_latency([PUMP_PROGRAM], args.feed_latency, endpoint=cfg.live.laserstream_endpoint)
            print(json.dumps(out))
        elif c == "doctor" and args.stream_replay:
            from .solana import laserstream as LS
            from .solana.programs import LAUNCHLAB_PROGRAM, PUMP_PROGRAM

            head = await svc.rpc.get_slot()
            out = await LS.probe_replay([PUMP_PROGRAM, LAUNCHLAB_PROGRAM], head, args.stream_replay, args.secs,
                                        endpoint=cfg.live.laserstream_endpoint, commitment=cfg.rpc.commitment)  # fmt: skip
            print(json.dumps(out))
        elif c == "doctor":
            _out(
                args,
                await doctor(svc),
                lambda d: "\n".join(f"{'OK ' if v.get('ok') else 'NO '} {k}: {v.get('detail')}" for k, v in d.items()),
            )
        elif c == "index-launches":
            since = int(time.time() - args.hours * 3600)
            res = await svc.ingestor.backfill_launches(since, args.max)
            rows = svc.store.deployer_counts(2, since)
            data = {"launches_indexed": res.launches, "transactions": res.fetched, "repeat_deployers": len(rows),
                    "top": [{"deployer": d, "launches": n, "first_ts": a, "last_ts": b} for d, n, a, b in rows[:25]]}  # fmt: skip
            _out(
                args,
                data,
                lambda d: (
                    f"Indexed {d['launches_indexed']} launches; {d['repeat_deployers']} wallets launched 2+ times.\n"
                    + R.table(
                        [[x["deployer"], x["launches"], R.ago(x["last_ts"])] for x in d["top"]],
                        ["deployer", "launches", "last"],
                    )
                    + "\nNext: `snipetech top-deployers --backfill 20` or `snipetech deployer <address>`"
                ),
            )
        elif c == "deployer":
            rep = await svc.analyze_deployer(
                args.address, refresh=not args.no_refresh, max_launches=args.launches, family=args.family
            )
            _out(args, rep, R.render_deployer)
        elif c == "mint":
            _out(args, await svc.check_mint(args.mint, refresh=args.analyze))
        elif c == "copy":
            rep = await svc.analyze_copy(args.wallet, args.days, refresh=not args.no_refresh)
            _out(args, rep, R.render_copy)
        elif c == "copy-rank":
            wallets = list(args.wallets)
            if args.file:
                wallets += [
                    w.strip() for w in Path(args.file).read_text().splitlines() if w.strip() and not w.startswith("#")
                ]
            if not wallets:  # agents' I643: an empty ranking read as a broken command
                raise SystemExit("copy-rank: give the wallets to rank (as arguments or --file); it ranks those as "
                                 "copy targets. Who is copied most, by the outsiders in their block: place-bids "
                                 "--each")  # fmt: skip
            if args.source == "birdeye":
                _provider_or_exit(cfg, "birdeye")
                from .birdeye import Birdeye

                be = Birdeye(budget_cu=cfg.birdeye.daily_cu, counter=_usage(svc, "birdeye"))
                try:
                    rows = []
                    for w in dict.fromkeys(wallets):
                        row = await asyncio.to_thread(be.wallet_pnl, w, "30d")
                        svc.store.put_score("birdeye", w, {"wallet": w, "hist30": row, "scanned_at": int(time.time())})
                        rows.append(row)
                finally:
                    be.close()
                _out(args, rows, R.render_birdeye_pnl)
            else:
                _out(args, await svc.rank_copy(wallets, args.days, refresh=not args.no_refresh), R.render_rank)
        elif c == "audit":
            rep = await svc.audit(args.wallet, args.days, refresh=not args.no_refresh)
            if args.apply_calibration and rep["calibration"].get("recommended"):
                for k, v in rep["calibration"]["recommended"].items():
                    cfg.set(k, v)
                print(f"calibration written to {cfg.save()}", file=sys.stderr)
            _out(args, rep, R.render_audit)
        elif c == "optimize":
            _out(args, await svc.optimize_snipe(args.deployer, args.days), R.render_optimize)
        elif c == "backtest":
            _out(args, await asyncio.to_thread(svc.backtest, args.days), R.render_backtest)
        elif c == "top-deployers":
            if args.backfill:
                await svc.backfill_repeat_deployers(args.min_launches, args.backfill, args.days)
            rows = await asyncio.to_thread(svc.top_deployers, args.min_launches, args.days, args.limit)
            _out(args, rows, R.render_top_deployers)
        elif c == "sniper":
            _out(
                args,
                await svc.profile_sniper(args.wallet, args.days, refresh=not args.no_refresh, deep=args.deep),
                R.render_sniper,
            )
        elif c == "snipers":
            _out(
                args, await asyncio.to_thread(svc.top_snipers, args.days, args.min_snipes, args.limit), R.render_snipers
            )
        elif c == "rescore":
            print(json.dumps(await svc.rescore_deployers(args.limit_secs, args.hours * 3600)))
        elif c == "profitable-devs":
            _out(
                args,
                await svc.profitable_devs(args.min_launches, args.days, args.limit, args.backfill, args.quick),
                R.render_profitable_devs,
            )
        elif c == "fees":
            rep = await svc.fee_market(args.deployer, args.days, refresh=not args.no_refresh)
            _out(
                args,
                rep,
                lambda d: (
                    f"Fee market — {d['scope']}\n"
                    + "=" * 72
                    + "\n"
                    + "\n".join(R.render_competition(d["competition"], d.get("tip_sweep")))
                ),
            )
        elif c == "label":
            if args.file:
                _out(args, svc.label_file(args.file, args.kind))
            elif args.address and args.name:
                _out(args, svc.label(args.address, args.name, args.kind))
            else:
                raise SystemExit("label: give ADDRESS NAME, or --file")
        elif c == "lab":
            from collections import Counter

            from .analysis import lab_window, paper
            from .analysis.bid_landing import is_bid as lab_is_bid
            from .analysis.lab import check_bid_landing as lab_check_bid
            from .analysis.lab import check_repeats as lab_check_repeats
            from .analysis.lab import collect as lab_collect
            from .analysis.lab import crew_fields as lab_crew_fields
            from .analysis.lab import each_groups as lab_each_groups
            from .analysis.lab import exit_scores as lab_exit_scores
            from .analysis.lab import exit_set as lab_exit_set
            from .analysis.lab import in_parts as lab_in_parts
            from .analysis.lab import label_groups as lab_groups
            from .analysis.lab import mig_window_fields as lab_mig_window_fields
            from .analysis.lab import rank as lab_rank
            from .analysis.lab import rank_wallets as lab_rank_wallets
            from .analysis.lab import recipe as lab_recipe
            from .analysis.lab import recipe_exits as lab_recipe_exits
            from .analysis.lab_lock import lab_lock
            from .operator.research import recent_tape
            from .qualify.run import lab_tx_cost_info
            from .sim.exits import exit_from_label

            copy_pos = paper.copy_landing(svc.store, cfg, time.time())  # where our copies land live (as measured)
            try:  # refused before any tape is read
                # a bot's recipe by name: its triggers ahead of any typed with it, its own exit among the exits, its
                # size and bid unless told
                rec = lab_recipe(args.recipe) if args.recipe else None
                # the exits an agent names, read back from their words before any tape is read (I193, I313)
                named = [exit_from_label(x) for x in args.exit_labels or ()]
                if named and rec is not None:
                    raise ValueError("--exit scores the exits named and no other, --recipe the search set and the "
                                     "bot's own: give one of the two")  # fmt: skip
                if args.no_copy_exit and not named:
                    raise ValueError("--no-copy-exit goes with --exit: name the exits to score without the copy exit")
                if args.rearm and len(named) != 1:  # each exit's sniper is armed again after its own hold
                    raise ValueError("--rearm scores one exit at a time: name it once with --exit LABEL (the sniper "
                                     "is armed again after that exit's own hold)")  # fmt: skip
                if rec is not None and args.sell_parts > 1:
                    raise ValueError("--recipe scores the bot's own exit, which has its own parts: leave --sell-parts "
                                     "out (or type the triggers with --trigger to put every exit in "
                                     "parts)")  # fmt: skip
                buy = args.buy if args.buy is not None else (rec.buy_sol if rec else 0.2)
                buy_bid = args.buy_bid if args.buy_bid is not None else (rec.bid_sol if rec else 0.0)
                if not buy_bid >= 0:
                    raise ValueError(f"--buy-bid is a bid in SOL, 0 or more, not {buy_bid:g}")
                lab_in_parts(lab_exit_set()[:1], args.sell_parts, args.sell_part_secs)
                # an agent's hypotheses are scored where each trades live (`paper.live_landing`), so they need no
                # landing of their own: their copies at the copy landing; the grid's copies at --latency / --position
                hypotheses = [*(rec.triggers if rec else ()), *(args.trigger or ())] or None
                lat, pos = (paper.hypothesis_landing(copy_pos, args.copy_position) if hypotheses
                            else (args.latency, args.position))  # fmt: skip
                if lab_is_bid(pos):  # a place that follows the bid: it needs the bid, and wallet rules
                    copies = [t for t in hypotheses or () if t.kind not in paper.LAUNCH_LANDINGS]
                    lab_check_bid(pos, lat, buy_bid, copies)
                # --each: the label groups whose wallets each give their own moments (lab.collect `groups`), which
                # runs wallet rules only: any other rule beside it would be left out without a word
                each = lab_each_groups(hypotheses) if args.each else None
                # a rule that takes every buy of its wallet ("repeats": "also") would fire once a coin without --each
                lab_check_repeats(hypotheses, bool(args.each))
                if args.hunt_landing is not None:  # a landing no rule of the run could use: refused, never a no-op
                    paper.check_hunt_landing(hypotheses)
                _lab_window_flags(args, hypotheses, svc.store)  # --trades without its triggers, an end past the tape
            except ValueError as exc:
                print(f"lab: {exc}", file=sys.stderr)
                return 2
            sell_parts = (args.sell_parts, args.sell_part_secs) if args.sell_parts > 1 else None
            # what a transaction costs live, as `paper freeze`, the qualify lab and the strategy search charge it, unless
            # told: every lab of research round 1 (7 Nov) charged the flat 0.0035 against about 0.0045 live, so every
            # mean was 0.002 SOL a trade too kind
            cost = (
                {"per_tx_sol": args.per_tx, "per_tx_source": "flag", "per_tx_measured_at": None}
                if args.per_tx is not None
                else lab_tx_cost_info(svc.store, cfg)
            )
            per_tx = cost["per_tx_sol"]
            # --no-copy-exit: the wallet rules' exits as handed, without the copy exit (a threshold of 0 sends none)
            lab_cfg = (dataclasses.replace(cfg, oktech=dataclasses.replace(cfg.oktech, copy_exit_threshold_percent=0.0))
                       if args.no_copy_exit else cfg)  # fmt: skip

            def _collect_locked():  # one lab at a time on the box: queue behind whoever holds the lock
                with lab_lock(Path(cfg.storage.db_path).resolve().parent, wait=True):
                    tape = svc.tape_store if args.hours is None else recent_tape(svc.tape_store, args.hours)
                    if args.until is not None:  # a window with an end: nothing after it is read (lab_window)
                        tape = lab_window.until_tape(svc.tape_store, args.until, args.hours)
                    # launch-window rules (launch, hunt, whale, burst) run live through OKTech hunt: scored where its
                    # buy lands, wherever --position puts the others, as `paper freeze` and the strategy search do
                    # the trades from the hourly copy, the wallet groups from the live database: the copy has none of
                    # the labels written since it was taken (11 Nov: a rule on wallets labelled minutes before fired on
                    # nothing and said so nowhere)
                    # (`--hunt-landing`: the hunt, whale and burst rules at the landing asked, `paper.hunt_landings`)
                    return lab_collect(tape, lab_cfg, buy, lat, pos, per_tx, groups=each,
                                       landings=paper.hunt_landings(args.hunt_landing),
                                       triggers=hypotheses, kols=lab_groups(svc.store),
                                       exits=lab_recipe_exits(rec) if rec else (named or None),
                                       sell_parts=sell_parts, buy_bid_sol=buy_bid,
                                       same_sol=args.same_sol, exit_how=args.trades,
                                       exit_position=args.exit_position)  # fmt: skip

            try:
                data = await asyncio.to_thread(_collect_locked)
            except lab_window.OutsideTape as exc:  # the end asked for is not on the tape the lab opened
                print(f"lab: {exc}", file=sys.stderr)
                return 2
            if args.rearm:  # only the buys a live sniper takes (lab.live_takes), in both rankings
                data["rearm_secs"] = float(args.rearm)
            top = max(args.top, len(hypotheses)) if hypotheses else args.top  # --top never hides a hypothesis
            ranked = [r | paper.landing_fields(r, copy_pos, buy_bid)
                      for r in lab_rank(data, cfg, top, trades=args.trades)]  # fmt: skip
            res = {"tape_hours": data["tape_hours"], "moments": len(data["rows"]), "latency_slots": lat, "position": pos,
                   "copy_landing": copy_pos, "buy_sol": buy, **cost, "hours": args.hours, "each": bool(args.each),
                   # from when to when the lab read, and which file (the end is --until's, or the end of that tape)
                   "window": data.get("window"),
                   "workers": data.get("workers"), "exit_position": args.exit_position,
                   "strategies": ranked}  # fmt: skip
            if buy_bid:  # a bid paid once on every buy, on top of per_tx_sol
                res["buy_bid_sol"] = float(buy_bid)
            if args.rearm:
                from .analysis.lab import REARM_NOTE

                res["rearm"] = {"secs": float(args.rearm), "note": REARM_NOTE}
            if rec is not None:
                # the bot's own exit on every trigger of the recipe, whichever exit the ranking picked: `strategies`
                # says what the best exit of the search set makes of the same moments
                res["recipe"] = {"name": rec.name, "what": rec.what, "bot_buy_sol": rec.buy_sol,
                                 "bot_bid_sol": rec.bid_sol, "exit": rec.exit.label(),
                                 "exit_params": rec.exit.to_dict(), "research_only": True,
                                 "scores": lab_exit_scores(data, cfg, rec.exit)}  # fmt: skip
            if named:  # each exit named, on every trigger, whichever the ranking picked (I193, I313)
                res["named_exits"] = [{"exit": ex.label(), "scores": lab_exit_scores(data, cfg, ex, k=j)}
                                      for j, ex in enumerate(named)]  # fmt: skip
            if sell_parts:  # every exit sold out in parts (research only)
                res["sell_parts"] = {"parts": int(sell_parts[0]), "secs": float(sell_parts[1])}
            if any(t.kind == "kol" for t in data["triggers"]):  # the wallets a copy was scored behind companions of
                res["copy_companions"] = data["mates"]
            if data.get("copy_exit"):  # a wallet rule ran: the copy exit its exits carry, and what it is not
                res["copy_exit"] = data["copy_exit"]
                if args.no_copy_exit:  # none: said so, not the words of the one every live copy sniper is sent
                    res["copy_exit"]["note"] = ("none scored (--no-copy-exit): a followed wallet's sale sells no "
                                                "copy here; every live copy sniper is sent one, so this is research "
                                                "only")  # fmt: skip
            if data.get("unscored"):  # e.g. MIG with an exit longer than 300 s
                res["unscored"] = data["unscored"]
            if data.get("bid_landing"):  # the places the bid got, the moments with no fee record, the hours with bids
                res["bid_landing"] = data["bid_landing"]
            # how many of each launch-type rule's moments are serial crews' coins, known with hindsight (a live
            # sniper buys them all), and what a crew "skip" rule left out
            crews = (data.get("crew") or {}).get("triggers") or {}
            if crews:
                res["crew"] = data["crew"]
            if hypotheses:  # each hypothesis, ranked or not: where it was scored and how often it fired
                fired = Counter(r["trigger"] for r in data["rows"])
                res["triggers"] = [{"trigger": t.label(), "moments": fired[ti],
                                    **paper.landing_fields({"landing": data["landing_of"][ti], "trigger_spec": t.__dict__},
                                                           copy_pos, buy_bid),
                                    "ranked": any(r["trigger_spec"] == t.__dict__ for r in ranked),
                                    # a MIG rule of any age is research only; a wide window is not confirmed
                                    **lab_mig_window_fields(t),
                                    # a rule scored without serial crews' coins, or on them alone, is research only
                                    **lab_crew_fields(t),
                                    **({"crew": crews[t.label()]} if t.label() in crews else {})}
                                   for ti, t in enumerate(data["triggers"])]  # fmt: skip
            # a hunt landing asked for: each hunt, whale and burst row says which way it differs from the live place,
            # and `hunt_landing` where the buys really stood (nothing without the flag)
            paper.apply_hunt_landing(res, data, args.hunt_landing)
            if data.get("amm_tape"):  # MIG: what the PumpSwap tape let it score, and why the rest was skipped
                res["amm_tape"] = data["amm_tape"]
            if (data.get("size") or {}).get("triggers"):  # the size asked against the pools each rule met
                res["size"] = data["size"]
            if args.same_sol:  # every later buyer spent the SOL it spent on the tape and no more
                res["later_buyers"] = data["later_buyers"]
            if args.by_wallet:
                res["wallets"] = lab_rank_wallets(data, cfg, svc.store.labels(), top=max(args.top, 40))
            _out(args, res, R.render_lab)
        elif c == "sweep":
            from .solana.sell import sweep as _sweep

            try:  # the tape: a coin that left its curve is sold on the PumpSwap pool its migration record names
                _out(
                    args, await _sweep(svc.rpc, args.mint, args.slippage, args.dry_run, store=svc.store), R.render_sweep
                )
            except RuntimeError as exc:
                raise SystemExit(f"sweep: {exc}") from None
        elif c == "unwrap":
            from .operator.prompts import BUY_NATIVE_SOL
            from .solana.unwrap import LAMPORTS, Unwrapper, plan_amount

            try:
                u = Unwrapper(svc.rpc, wallet=cfg.operator.wallet or None)  # no key here: a dry run still simulates
                if args.sol is not None:
                    amount = round(args.sol * LAMPORTS)
                else:  # the book's rule: plain SOL for N curve buys, when the wallet cannot pay one
                    native, wsol = await u.balances()
                    need = round((cfg.book.fill_min_sol + BUY_NATIVE_SOL) * LAMPORTS)
                    keep = args.keep_buys if args.keep_buys is not None else (cfg.book.keep_curve_buys or 2)
                    amount = plan_amount(native, wsol or 0, need, keep)
                if amount <= 0:
                    res = {"wallet": u.user, "amount_sol": 0.0,
                           "nothing": "the wallet can pay a curve buy, or its plain and wrapped SOL together cannot"}  # fmt: skip
                else:
                    res = await u.convert(amount, dry_run=args.dry_run)
                _out(args, res, R.render_unwrap)
            except RuntimeError as exc:
                raise SystemExit(f"unwrap: {exc}") from None
        elif c == "buy":
            from .solana import buy as _buy
            from .solana.sell import _refused

            try:  # every cap before anything is built for sending (solana/buy.py `buy`); a dry run without --send
                # /stop and the guard are the ones beside the database this command opens (--db, SNIPETECH_DB): the
                # server's own on the server. The /stop check goes in as a function, read again before the send
                res = await _buy.buy(svc.rpc, args.mint, args.sol, slippage=args.slippage, tip_sol=args.tip,
                                     behind=args.behind, region=args.region, send=args.send,
                                     max_sol=cfg.operator.buy_max_sol, stopped=svc.stop_flag_set,
                                     guard=svc.start_refusal, record=svc.store.add_own_buy,
                                     wallet=cfg.operator.wallet or None)  # fmt: skip
            except _buy.BuyRefused as exc:
                raise SystemExit(f"buy: refused, nothing sent: {exc}") from None
            except _buy.BuySendUnknown as exc:
                raise SystemExit(f"buy: {exc}") from None
            except Exception as exc:  # noqa: BLE001 - before the send: a node's own words, else the error's kind only
                raise SystemExit(f"buy: failed, nothing sent: {_refused(exc)}") from None
            _out(args, res, R.render_buy)
        elif c == "follow":
            ws = list(args.wallets)
            if args.file:
                ws += [
                    line.split()[0]
                    for line in Path(args.file).read_text().splitlines()
                    if line.strip() and not line.startswith("#")
                ]
            if args.kols:
                ws += list(svc.store.labels("kol"))
            if not ws:
                raise SystemExit("follow: give wallets, --file or --kols")
            _out(
                args, await svc.follow(list(dict.fromkeys(ws)), args.days, refresh=not args.no_refresh), R.render_follow
            )
        elif c == "paper":
            from .analysis import paper

            if args.action == "freeze":
                from .qualify.run import lab_tx_cost_info

                # the measured cost of a transaction unless told: live_test.eligible refuses a strategy scored below it;
                # each strategy frozen keeps where its cost came from
                cost = (
                    {"per_tx_sol": args.per_tx, "per_tx_source": "flag"}
                    if args.per_tx is not None
                    else lab_tx_cost_info(svc.store, cfg)
                )
                try:  # a recipe, landing, bid or sale in parts that cannot be frozen: refused in words, nothing read
                    from .analysis.lab import exit_set as lab_exit_set
                    from .analysis.lab import in_parts as lab_in_parts
                    from .analysis.lab import recipe as lab_recipe

                    rec = lab_recipe(args.recipe) if args.recipe else None
                    if rec is not None and args.trigger:
                        raise ValueError("--recipe brings its own triggers: freeze typed --trigger rules in a command "
                                         "of their own")  # fmt: skip
                    if rec is not None and args.sell_parts > 1:
                        raise ValueError("--recipe freezes the bot's own exit, which has its own parts: leave "
                                         "--sell-parts out")  # fmt: skip
                    if args.buy_bid is not None and not args.buy_bid >= 0:
                        raise ValueError(f"--buy-bid is a bid in SOL, 0 or more, not {args.buy_bid:g}")
                    lab_in_parts(lab_exit_set()[:1], args.sell_parts, args.sell_part_secs)
                    parts = (args.sell_parts, args.sell_part_secs) if args.sell_parts > 1 else None
                    rep = await asyncio.to_thread(
                        paper.freeze, svc.store, cfg, args.top, args.position, args.latency, args.buy,
                        cost["per_tx_sol"], args.replace, only_live=args.only_live, triggers=args.trigger,
                        hours=args.hours, lock_dir=Path(cfg.storage.db_path).resolve().parent,
                        per_tx_source=cost["per_tx_source"], tape=lambda: svc.tape_store,
                        copy_position=args.copy_position, buy_bid_sol=args.buy_bid, sell_parts=parts,
                        recipe=rec, hunt_landing=args.hunt_landing, named_exits=args.exit_labels)  # fmt: skip
                except ValueError as exc:
                    print(f"paper freeze: {exc}", file=sys.stderr)
                    return 2
            elif args.action == "run":
                rep = await asyncio.to_thread(paper.run, svc.store, cfg)
            elif args.action == "rescore":
                rep = await asyncio.to_thread(paper.rescore, svc.store, cfg, args.id, args.min_buy)
            else:
                rep = await asyncio.to_thread(paper.report, svc.store, cfg)
            _out(args, rep, lambda r: R.render_paper(args.action, r))
        elif c == "oktech":
            if args.wallet:
                cfg.oktech.wallet = args.wallet
            kinds = (args.only,) if args.only else ("copy", "dev")
            if args.action == "status":
                _out(args, await svc.oktech_status(), R.render_oktech_status)
                return 0
            if args.action == "probe":
                rep = await svc.oktech_probe(args.buy or 0.01, args.snipes, args.copy_wallet,
                                             args.wallet or cfg.oktech.wallet or "SNIPER", create=args.create)  # fmt: skip
                if args.json:
                    print(json.dumps(rep, indent=1, default=str))
                    return 0
                print(
                    f"OKTech speed test on wallet {rep['wallet']} (at most {rep['max_spend_sol']} SOL in buys + fees)"
                )
                for sn in rep["snipers"]:
                    print(f"\n  {sn['name']}" + (f"  [{sn.get('id')}, {sn.get('status')}]" if sn.get("id") else ""))
                    for line in sn["summary"]:
                        print(f"    {line}")
                if not args.create:
                    print("\nNot created. Add --create to make them on OKTech, idle.")
                else:
                    print(
                        "\nOKTech refuses unknown or out-of-range fields, so these settings were accepted as sent; it never"
                        "\nreturns settings to a key (check them on the Sniper page). Start them on a leash with `oktech guard`."
                    )
                return 0
            if args.action == "copyaudit":
                if not (args.copy and args.address):
                    raise SystemExit(
                        "copyaudit: give --address <our wallet> and --copy <leader> (one or more; label/min ignored)"
                    )
                leaders = [s.split(":")[0] for s in args.copy]
                rows = svc.oktech_copy_audit(args.address, int(time.time() - args.since_minutes * 60), leaders)
                if args.json:
                    print(json.dumps(rows, indent=1, default=str))
                    return 0
                if not rows:
                    print("no buys by that wallet in the window")
                    return 0
                print(
                    f"{'mint':10} {'time':8} {'my SOL':>7} {'leader':8} {'lead SOL':>8} {'dslot':>5} {'between':>7} {'gap%':>6}"
                )
                for r in rows:
                    tm = time.strftime("%H:%M:%S", time.gmtime(r["ts"]))
                    if r.get("leader"):
                        print(f"{r['mint'][:8]:10} {tm:8} {r['my_sol']:7.3f} {r['leader'][:8]:8} {r['leader_sol']:8.2f} {r['dslot']:5d} "
                              f"{r['between_buys']:7d} {r['price_gap_pct']:6.1f}")  # fmt: skip
                    else:
                        print(
                            f"{r['mint'][:8]:10} {tm:8} {r['my_sol']:7.3f} {'-':8} {'':>8} {'':>5} {'':>7}  (no copied buy ahead)"
                        )
                return 0
            if args.action == "copylist":
                if not args.copy:
                    raise SystemExit("copylist: give --copy ADDRESS[:LABEL[:MIN_SOL]] (one or more)")
                if args.min_mcap and args.max_mcap and args.min_mcap >= args.max_mcap:
                    print(f"copylist: --min-mcap {args.min_mcap:g} is at or above --max-mcap {args.max_mcap:g}: no coin "
                          "fits; no sniper was made", file=sys.stderr)  # fmt: skip
                    return 2
                rep = await svc.oktech_copylist(args.copy, args.wallet or cfg.oktech.wallet or "SNIPER", create=args.create,
                                                buy_sol=args.buy or 0.05, max_buys=args.snipes, exit_name=args.exit,
                                                priority_fee=args.priority, tip=args.tip, send_count=args.send_count, tag=args.tag,
                                                compute_units=args.compute_units, allow_overlap=args.allow_overlap,
                                                bid=args.bid, max_mcap_sol=args.max_mcap,
                                                min_mcap_sol=args.min_mcap, smart_fees=args.smart_fees,
                                                platforms=args.platforms)  # fmt: skip
                if args.json:
                    print(json.dumps(rep, indent=1, default=str))
                    return 0
                for sn in rep["snipers"]:
                    print(f"\n{sn['label']}  {sn['id']}")
                    print(
                        f"  OKTech sniper: {sn['name']}"
                        + (f"  [{sn['oktech_id']}, {sn['status']}]" if sn.get("oktech_id") else "")
                    )
                    for line in sn["summary"]:
                        print(f"    {line}")
                    for n in sn["notes"]:
                        print(f"    note: {n}")
                if not args.create:
                    print(
                        "\nDry run. --create makes them on OKTech, idle; start them with `oktech cycle` or `oktech guard`."
                    )
                return 0
            if args.action == "strategy":
                rep = await svc.oktech_strategy(args.id[0] if args.id else None, args.wallet or cfg.oktech.wallet or "SNIPER",
                                                create=args.create, buy_sol=args.buy, max_buys=args.snipes, via=args.via, preexec=not args.no_preexec, stale=args.stale or None)  # fmt: skip
                if args.json:
                    print(json.dumps(rep, indent=1, default=str))
                    return 0
                for sn in rep["snipers"]:
                    print(f"\n{sn['id']}  {sn['label']}")
                    if sn.get("error"):
                        print(f"  skipped: {sn['error']}")
                        continue
                    print(
                        f"  OKTech sniper: {sn['name']}"
                        + (f"  [{sn['oktech_id']}, {sn['status']}]" if sn.get("oktech_id") else "")
                    )
                    for line in sn["summary"]:
                        print(f"    {line}")
                    for n in sn["notes"]:
                        print(f"    note: {n}")
                if not args.create:
                    print(
                        "\nDry run (--json shows the payloads). --create makes them on OKTech, idle; start them with `oktech guard`."
                    )
                return 0
            if args.action == "holdings":
                if not args.address:
                    raise SystemExit("holdings: give --address")
                unknown: list[dict] = []
                held = await svc.open_positions(args.address, unknown=unknown)
                if args.json:
                    print(json.dumps({"positions": held, "unpriced": unknown}, indent=1))
                else:
                    print(
                        "\n".join(f"{h['mint']}  {h['amount']:,.4f}  ({h['value_sol']:.4f} SOL)" for h in held)
                        or "no coins held"
                    )
                    if unknown:
                        print(
                            "not on the tape (ignored): "
                            + ", ".join(f"{h['mint']} ({h['amount']:,.4f})" for h in unknown)
                        )
                return 0
            if args.action == "cycle":
                if not (args.id and args.address and (args.floor is not None or args.max_loss is not None)):
                    raise SystemExit("cycle: give --id (one or more), --address and --floor or --max-loss")
                try:
                    rep = await svc.oktech_cycle(
                        args.id,
                        args.address,
                        args.floor,
                        args.max_minutes,
                        args.max_fills,
                        args.rearm_after,
                        args.ignore_mint,
                        sweep_after=args.sweep_after,
                        place_stop=args.place_stop,
                        place_max=args.place_max,
                        max_loss=args.max_loss,
                        wait_for_sol=args.wait_for_sol,
                        wait_minutes=args.wait_minutes,
                        keep_plain=args.keep_plain,
                    )
                except asyncio.CancelledError:
                    return _told_to_stop()
                print(json.dumps(rep, indent=1, default=str) if args.json else "\n".join(rep["events"]))
                return 0
            if args.action == "guard":
                if not (args.id and args.address and args.floor is not None):
                    raise SystemExit("guard: give --id (one or more), --address and --floor")
                try:
                    rep = await svc.oktech_guard(
                        args.id,
                        args.address,
                        args.floor,
                        args.max_minutes,
                        start=not args.watch_only,
                        allow_uncapped=args.allow_uncapped,
                    )
                except asyncio.CancelledError:
                    return _told_to_stop()
                print(json.dumps(rep, indent=1, default=str) if args.json else "\n".join(rep["events"]))
                return 0
            if args.action == "docs":
                client = svc._oktech()
                try:
                    print(json.dumps(await client.docs(), indent=1, default=str))
                finally:
                    await client.close()
                return 0
            if args.action in ("show", "start", "stop", "delete"):
                if not args.id:
                    raise SystemExit(f"{args.action}: give --id (see `snipetech oktech status`)")
                from .service import oktech_tasks

                results, failures = await oktech_tasks(svc, args.action, args.id, force=getattr(args, "force", False))
                for r in results:
                    print(json.dumps(r, indent=1, default=str))
                for i, err in failures:
                    print(f"{args.action} {i} failed: {err}", file=sys.stderr)
                return 1 if failures else 0
            if args.action == "replica":
                if not args.from_study:
                    raise SystemExit("replica: give --from-study WALLET (run `snipetech study WALLET` first)")
                rep = await svc.oktech_replica(
                    args.from_study, args.buy or 0.05, create=args.create, max_buys=args.snipes
                )
                print(json.dumps(rep, indent=1, default=str) if args.json else R.render_oktech_replica(rep))
                return 0
            plan = await svc.oktech_plan(kinds)
            print(
                R.render_oktech_plan(plan, args.prune)
                if not args.json
                else json.dumps({k: v for k, v in plan.items() if k != "_sync"}, indent=1, default=str)
            )
            if args.action == "push":
                todo = plan["create"] or plan["replace"] or (args.prune and plan["remove"])
                if not todo:
                    print("Nothing to change.")
                    return 0
                if not args.yes and input("Apply these changes to your OKTech account? [y/N] ").strip().lower() != "y":
                    print("Nothing changed.")
                    return 0
                for r in await svc.oktech_push(plan, args.prune, allow_overlap=args.allow_overlap):
                    print(f"  {r['action']:22} {r['name']}  {r.get('id', '')}  {r.get('error', '')}")
        elif c == "study":
            rep = await svc.study(
                args.wallet,
                args.days,
                args.negatives,
                refresh=not args.no_refresh,
                auto_smart=args.auto_smart,
                backfill_entries=args.backfill_entries,
                entry_window=args.entry_window,
            )
            _out(args, rep, R.render_study)
        elif c == "discover-wallets":
            if args.source in ("birdeye", "solanatracker"):
                _provider_or_exit(cfg, args.source)
            if args.source == "birdeye":
                from .birdeye import Birdeye

                be = Birdeye(budget_cu=cfg.birdeye.daily_cu, counter=_usage(svc, "birdeye"))
                try:
                    rows = await svc.discover_birdeye(be, args.days, args.top_coins, args.pnl_top)
                finally:
                    be.close()
                _out(args, rows[: args.limit] if args.limit else rows, R.render_birdeye_candidates)
            elif args.source == "solanatracker":
                from .solanatracker import SolanaTracker

                stc = SolanaTracker(
                    budget_requests=cfg.solanatracker.daily_requests, counter=_usage(svc, "solanatracker")
                )
                try:
                    rows = await svc.discover_solanatracker(stc, int(args.days) if args.days else None, args.pages)
                finally:
                    stc.close()
                _out(args, rows[: args.limit] if args.limit else rows, R.render_solanatracker_candidates)
            else:
                rows = await svc.discover_real_traders(args.days, args.min_positions, args.limit)
                _out(args, rows, R.render_wallets)
        elif c == "watch":
            from .live import LiveWatcher

            targets = len(svc.store.list_members("copy_target"))
            how = "HTTP polling" if args.poll else cfg.rpc.websocket_url().split("?")[0]
            what = "copy targets only" if args.no_firehose else "pump.fun launches + copy targets"
            print(f"watching {what} ({targets} copy targets) via {how} — Ctrl+C to stop", file=sys.stderr)
            # SIGTERM (systemd, docker stop) shuts down like Ctrl+C so buffered trades are flushed.
            main = asyncio.current_task()
            loop = asyncio.get_running_loop()
            for signum in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(signum, main.cancel)
            try:
                await LiveWatcher(
                    svc, signals=args.signals, poll=args.poll, firehose=not args.no_firehose, tape=args.tape
                ).run()
            except asyncio.CancelledError:
                print("stopped", file=sys.stderr)
        elif c == "list":
            if args.action == "show":
                _out(args, svc.lists(), lambda d: "\n".join(
                    f"[{name}]\n" + ("\n".join(f"  {m['address']}  {m['reason'] or ''}" for m in items) or "  (empty)")
                    for name, items in d.items()))  # fmt: skip
            elif not args.address:
                print("address required", file=sys.stderr)
                return 2
            elif args.action == "add":
                _out(args, svc.list_add(args.address, args.list_name, args.reason))
            else:
                _out(args, svc.list_remove(args.address, args.list_name))
        elif c == "export":
            rules = svc.export_rules(args.out)
            print(f"wrote {args.out}: {len(rules['snipe_deployers'])} snipe, {len(rules['skip_deployers'])} skip, "
                  f"{len(rules['copy_follow'])} copy targets")  # fmt: skip
        return 0
    finally:
        await svc.close()
        svc.store.close()


def _ops_serve(args, cfg: Config) -> int:
    import subprocess

    from .ops import Ops, make_server

    repo = Path(args.repo or Path(__file__).resolve().parents[2])
    db = Path(cfg.storage.db_path).resolve()
    branch = args.branch or subprocess.run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
                                           capture_output=True, text=True).stdout.strip() or "main"  # fmt: skip
    ops = Ops(repo=repo, data=Path(args.data or db.parent), db=db,
              keys_file=Path(args.keys or repo / "deploy" / "ops_authorized_keys"), branch=branch)  # fmt: skip
    ops.endpoint_code = ops._git("log", "-1", "--format=%h %s %cI")  # the code this process runs until it restarts
    server = make_server(ops, args.host, args.port)
    print(f"ops endpoint on {args.host}:{args.port} (repo {repo}, branch {branch}, data {ops.data})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


UPDATE_RETRY_SECS = 15
UPDATE_WAIT_MINUTES = 20.0
LAUNCH_WATCH_OVER_MINUTES = 30  # a launch watch's job limit past its --minutes (it ends a minute after them at most)
SPEED_LOG_OVER_SECS = 600  # a speed log's job limit past its seconds (it writes its summary at its end, then exits)
SPEED_LOG_MAX_SECS = 7 * 86400  # longer than the server's longest job (ops.MAX_JOB_SECS): the server's default


def _job_limit(rest: list[str], minutes: float | None) -> int | None:
    """The time limit (seconds) to ask for a remote job: `--timeout` minutes when given; for `oktech cycle`, what its own
    flags need (its wait for SOL, its minutes, the watch after its end, and 10 minutes over: killed at its limit a
    runner leaves its snipers armed, and the server's 6 h is shorter than a day's run); for `oktech guard`, its minutes,
    the watch at its end and 10 over (killed, its floor watch ends early: 22 Nov audit); for `gmgn launch-watch`, its
    minutes and 30 over (the server's 6 h would end a day's watch at hour 6: review of 25 Nov); for `doctor
    --trigger-latency`, its seconds and 10 minutes over (review of 4 Dec: the same); else None, the server's default.
    A leading --profile is read past, as ops.holds_deploy does: the job is the one it profiles."""
    if minutes is not None:
        return int(float(minutes) * 60)
    if rest[:1] == ["--profile"]:
        rest = rest[1:]
    if rest[:1] == ["doctor"]:
        try:
            a = build_parser().parse_args(rest)
        except SystemExit:  # not a command this version reads: the server says why
            return None
        secs = float(a.trigger_latency or 0)
        if not 0 < secs <= SPEED_LOG_MAX_SECS:  # no speed log (a plain doctor), nan, or past a week
            return None
        return int(secs + SPEED_LOG_OVER_SECS)
    if rest[:1] == ["gmgn"] and "launch-watch" in rest:
        from .analysis.launch_watch import MAX_MINUTES

        try:
            a = build_parser().parse_args(rest)
        except SystemExit:  # not a command this version reads: the server says why
            return None
        if a.action != "launch-watch" or a.minutes is None or not 0 <= a.minutes <= MAX_MINUTES:
            return None  # a look-up, or minutes the watch refuses (none, nan, past a week): that job ends at once
        return int((float(a.minutes) + LAUNCH_WATCH_OVER_MINUTES) * 60)
    if rest[:2] not in (["oktech", "cycle"], ["oktech", "guard"]):
        return None
    from .service import END_WATCH_SECS

    try:
        a = build_parser().parse_args(rest)
    except SystemExit:  # not a command this version reads: the server says why
        return None
    if rest[1] == "guard":
        return int(float(a.max_minutes) * 60 + 600 + END_WATCH_SECS)
    need = (
        float(a.max_minutes) * 60 + 600 + END_WATCH_SECS
    )  # the watch after the end runs with or without --sweep-after
    if a.wait_for_sol is not None:
        need += float(a.wait_minutes) * 60
    return int(need)


def _update(go, rest: list[str]) -> dict:
    """`remote update`: the server refuses (409) while a job or a timer unit is mid-run that the new files would leave
    on mixed code. `--force` deploys all the same; `--when-quiet [minutes]` asks again every 15 seconds until the
    server takes it (20 minutes unless told), saying once what it waits for."""
    from .ops import OpsError

    if "--force" in rest:
        return go("update", force=True)
    if "--when-quiet" not in rest:
        return go("update")
    after = rest[rest.index("--when-quiet") + 1 :][:1]
    try:
        minutes = float(after[0]) if after else UPDATE_WAIT_MINUTES
    except ValueError:
        minutes = UPDATE_WAIT_MINUTES
    until, told = time.time() + minutes * 60, False
    while True:
        try:
            return go("update")
        except OpsError as exc:
            if exc.code != 409 or time.time() + UPDATE_RETRY_SECS > until:
                raise
            if not told:
                print(f"waiting for a quiet moment (up to {minutes:g} min): {exc}", file=sys.stderr)
                told = True
            time.sleep(UPDATE_RETRY_SECS)


def _remote(args) -> int:
    from .ops import OpsError, call, keygen, public_line, wait_job

    rest = list(args.rest)
    if rest[:1] == ["--"]:
        rest = rest[1:]
    if args.action in ("keygen", "pubkey"):
        path = rest[0] if rest else args.key
        if not path:
            print("give a key file path (or set SNIPETECH_OPS_KEY)", file=sys.stderr)
            return 2
        print(keygen(path) if args.action == "keygen" else public_line(path))
        return 0
    # a time limit is a number of minutes above 0 (fourth review of 25 Nov: inf and nan raised, 0 gave the server's 6 h
    # to a day's watch, -1 sent -60)
    if args.action == "run" and args.timeout is not None and not 0 < args.timeout < float("inf"):
        print(f"remote --timeout: the job's limit in minutes, a number above 0 (got {args.timeout!r})", file=sys.stderr)
        return 2
    if not args.url or not args.key:
        print("set SNIPETECH_OPS_URL and SNIPETECH_OPS_KEY (or --url / --key)", file=sys.stderr)
        return 2

    def go(op: str, **kw):
        return call(args.url, args.key, op, **kw)

    def show_job(st: dict) -> None:
        out = st.pop("output", "")
        print(json.dumps(st, default=str))
        if out:
            print(out, end="" if out.endswith("\n") else "\n")
        if st.get("output_cut"):  # the server sent its log's end only: said, never read as the whole of it
            print(f"remote: the job's log is {int(st.get('output_bytes') or 0):,} bytes and this is its end only, "
                  f"from a whole line (`remote read jobs/{st.get('id')}.log --tail {st.get('output_bytes')}` reads it "
                  "all)", file=sys.stderr)  # fmt: skip

    try:
        a = args.action
        if a in ("run", "update"):
            limit = _job_limit(rest, args.timeout) if a == "run" else None
            st = (go("run", argv=rest, **({"op_args": {"timeout": limit}} if limit else {})) if a == "run"
                  else _update(go, rest))  # fmt: skip
            if args.wait:
                st = wait_job(args.url, args.key, st["id"])
                show_job(st)
                return 0 if st.get("exit_code") == 0 else 1
            print(json.dumps(st))
        elif a == "job":
            st = wait_job(args.url, args.key, rest[0]) if args.wait else go("job", id=rest[0])
            show_job(st)
        elif a == "kill":
            print(json.dumps(go("kill", id=rest[0])))
        elif a == "read":  # read PATH [--tail BYTES]: the server's last 200 kB unless told
            opts = {}
            if "--tail" in rest:
                k = rest.index("--tail")
                try:
                    opts["tail"] = int(rest[k + 1])
                except (IndexError, ValueError):
                    print("read: --tail takes a number of bytes", file=sys.stderr)
                    return 2
                del rest[k : k + 2]
            r = go("read", path=rest[0], **opts)
            text = r.get("content") or ""
            print(text, end="")
            shown = len(text.encode())
            cut = r["cut"] if "cut" in r else int(r.get("bytes") or 0) > shown  # a server before `cut`: by the sizes
            if cut:  # 22 Nov audit: a cut read said nothing
                print(f"remote read: {r.get('path')} is {int(r.get('bytes') or 0):,} bytes and this is its last "
                      f"{shown:,}, from the start of a whole line (--tail {r.get('bytes')} reads it all; a line longer "
                      "than the tail shows nothing)", file=sys.stderr)  # fmt: skip
        elif a == "ls":
            r = go("ls", path=rest[0] if rest else "")
            for it in r["items"]:
                print(f"{it['bytes']:>12}  {time.strftime('%Y-%m-%d %H:%M', time.gmtime(it['mtime']))}  {it['name']}")
        elif a == "put":
            r = go("write", name=rest[1] if len(rest) > 1 else Path(rest[0]).name, content=Path(rest[0]).read_text())
            print(json.dumps(r))
        elif a == "sql":
            r = go("sql", query=" ".join(rest))
            print("\t".join(r["columns"]))
            for row in r["rows"]:
                print("\t".join("" if v is None else str(v) for v in row))
            if r.get("truncated"):
                print("... (truncated)")
        elif a == "logs":
            # logs [unit | kernel | systemd | network] [--boot -1] [--lines N]: --boot -1 is the boot before this one
            opts = {k: int(rest[rest.index(f"--{k}") + 1]) for k in ("boot", "lines") if f"--{k}" in rest[:-1]}
            unit = rest[0] if rest and not rest[0].startswith("--") else "snipetech-tape"
            print(go("logs", unit=unit, **opts)["log"], end="")
        else:
            print(json.dumps(go(a), indent=2, default=str))
    except OpsError as exc:
        print(f"ops error {exc.code}: {exc}", file=sys.stderr)
        return 1
    except httpx.HTTPError as exc:
        print(f"cannot reach {args.url}: {exc}", file=sys.stderr)
        return 1
    return 0


# Research jobs give the processor to the tape recorder first (7 Nov 16:58-17:21: with an events scan and a qualify run
# on four cores going, the recorder fell 25-44 s behind the chain and its coverage mark up to 5 minutes behind; the
# PumpSwap stream dropped for falling behind at 16:41). Lab workers inherit the priority of the job that starts them.
BATCH_COMMANDS = frozenset(
    {
        "lab",
        "qualify",
        "events",
        "research",
        "paper",
        "discover",
        "study",
        "copy-rank",
        "follow",
        "early-leaders",
        "dip-buys",
        "fomo-wallets",
        "stopped-wallets",
        "winners",
        "leaders-of",
        "copy-context",
        "playbook",
        "place-bids",
        "tips",
        "landing",
        "launch-tools",
        "rescore",
        "route",
        "history amm-backfill",
        "copylist build",
        "copylist check",
        "copylist daily",
    }
)


def _lab_window_flags(args, hypotheses, live) -> None:
    """`lab --trades` and `lab --until`, refused in words (ValueError) before any tape is read: the trades are listed
    for --trigger hypotheses, and for few enough of them that an agent can read the job's log; an end after the end
    of the live tape is on no tape (the hourly copy's own range is checked once the copy is open)."""
    from .analysis import lab_window

    if args.trades:
        lab_window.check_trades(len(args.trigger or ()), len(hypotheses or ()))
    if args.until is not None:
        lab_window.check_until(live, args.until)


def batch_name(cmd: str, action: str | None = None) -> str:
    """The name a command goes by in BATCH_COMMANDS: its own, or "<command> <action>" where only one action of it is a
    batch job (`history amm-backfill` fetches for hours; the other history actions read files on disk)."""
    both = f"{cmd} {action}" if action else cmd
    return both if both in BATCH_COMMANDS else cmd


BATCH_NICE = 10
SNAPSHOT_NICE = 15  # deploy/systemd/snipetech-snapshot.service: Nice=15


def _copy_hurdle(cfg: Config, store=None) -> tuple[float, dict]:
    """(what a copy of the book's size gives up between its buy and its sale, in percent of the buy; what that is made
    of): pump.fun's fee both ways and two transactions at their measured cost (`qualify.run.lab_tx_cost_info`).

    11 Nov: copy-context, early-leaders and the history tables each took a hurdle of their own off a simulated copy's
    return (2.5 %: pump.fun's fees alone; or 0.009 SOL: the transactions alone). Two transactions at the measured
    0.0042 SOL are 4.2 % of the book's 0.2 SOL copy; with pump.fun's 2.5 % a copy must make 6.7 % to break even.
    `store`: the live database (the measured cost is kept there); opened for the read when not given."""
    from .analysis.context import round_trip_pct
    from .qualify.run import lab_tx_cost_info
    from .store import Store

    own = store is None
    store = Store(cfg.storage.db_path) if own else store
    try:
        cost = lab_tx_cost_info(store, cfg)
    finally:
        if own:
            store.close()
    buy = float(cfg.book.fill_min_sol)
    pump_pct = 2.0 * float(cfg.costs.default_pump_fee_bps) / 100.0
    pct = round_trip_pct(cfg.costs.default_pump_fee_bps, cost["per_tx_sol"], buy)
    return pct, {"buy_sol": buy, "per_tx_sol": cost["per_tx_sol"], "per_tx_source": cost["per_tx_source"],
                 "pump_fees_pct": pump_pct, "tx_pct": pct - pump_pct}  # fmt: skip


def _amm_backfill(args, cfg: Config) -> int:
    """`snipetech history amm-backfill`: the PumpSwap trades around the named wallets' buys in older coins, from the
    RPC into the live database (amm_backfill.py). It writes rows the recorder would have written and a coverage record;
    it trades nothing. The progress goes to stderr (the job's log), the result to stdout."""
    from . import amm_backfill as ab
    from .analysis.lab import TRIGGER_GROUPS, label_groups
    from .solana.base58 import is_pubkey

    svc = Service(cfg)
    try:
        wallets = list(args.wallet)
        if args.group:
            if args.group not in TRIGGER_GROUPS:
                print(f"history amm-backfill: --group is one of {', '.join(TRIGGER_GROUPS)}", file=sys.stderr)
                return 2
            wallets += sorted(label_groups(svc.store).get(args.group) or ())
        bad = [w for w in wallets if not is_pubkey(w)]
        if bad or not wallets:
            why = f"not a wallet address: {bad[0]}" if bad else "name the wallets: --wallet W (repeat) or --group big"
            print(f"history amm-backfill: {why}", file=sys.stderr)
            return 2
        max_txs = ab.MAX_STRETCH_TXS if args.max_stretch_txs is None else args.max_stretch_txs
        if max_txs < 1:
            print("history amm-backfill: --max-stretch-txs is 1 or more", file=sys.stderr)
            return 2
        names = {**svc.store.labels("wallet"), **svc.store.labels("kol")}
        max_credits = ab.DEFAULT_MAX_CREDITS if args.max_credits is None else args.max_credits

        async def go() -> dict:
            try:
                return await ab.backfill(
                    svc.store, svc.rpc, wallets, time.time(), days=args.days, after_secs=args.after_secs,
                    min_sol=args.min_sol, dry_run=args.dry_run, max_credits=max_credits, names=names,
                    month_credits=ab.MONTH_CREDITS if args.month_credits is None else args.month_credits,
                    max_stretch_txs=max_txs, tip_accounts=svc.learned_tip_accounts(),
                    progress=lambda msg: print(f"amm-backfill: {msg}", file=sys.stderr, flush=True))  # fmt: skip
            finally:
                await svc.close()

        out = asyncio.run(go())
    finally:
        svc.store.close()
    print(json.dumps(out, indent=1) if args.json else R.render_amm_backfill(out), flush=True)
    if out["stopped"]:  # the log's last line, whatever the form of the result: the agents' start reads it to let a
        print(ab.stop_line(out["stopped"]), file=sys.stderr, flush=True)  # run a limit ended go on at once (jobs.py)
    return 0


def _amm_history(args, cfg: Config) -> int:
    """`history amm-follow`: every wallet's first buy of a PumpSwap pool in the bought files (pump_amm, --from/--to)
    copied late and held minutes to hours (analysis/amm_follow.py), kept once in a Parquet file beside them, holding a
    lab slot while it reads; `history amm-table`: those copies' wallets (--groups: groups of buys; --summary: every
    landing, size and exit at once) picked on the first --split-days and judged on the days after."""
    from .analysis import amm_follow as af

    data = Path(cfg.storage.db_path).resolve().parent
    here = data / "history" / "pumpfundata" / "pump_amm"
    lo, hi = args.from_day or "0000", args.to_day or args.from_day or "9999"
    kept = here / "follows" / f"amm_events_{lo}_{hi}_{args.min_sol:g}.parquet"
    if args.action == "amm-follow":
        from .analysis.lab_lock import lab_lock

        paths = [p for p in sorted(here.glob("*.parquet")) if lo <= p.name.split("_")[-2] <= hi]
        if not paths:
            print(f"history amm-follow: no PumpSwap files on disk for {lo}..{hi}", file=sys.stderr)
            return 2
        stats: dict = {}
        with lab_lock(data):
            writer = af.EventWriter(kept)
            try:
                af.follow_amm(paths, writer.add, min_sol=args.min_sol, stats=stats)
            except BaseException:
                writer.writer.close()
                writer.tmp.unlink(missing_ok=True)  # a run cut short leaves nothing that reads as the month
                raise
            writer.close()
        print(json.dumps({"path": str(kept), "from": paths[0].name, "to": paths[-1].name, **stats}, indent=1))
        return 0
    if not kept.exists():
        print(f"history amm-table: nothing kept for {lo}..{hi} ({kept.name}): run `history amm-follow` first",
              file=sys.stderr)  # fmt: skip
        return 2
    if args.summary:
        out = af.amm_summary(kept, split_days=args.split_days, min_pick=args.min_pick, min_n=args.min_n)
    elif args.groups:
        out = af.amm_groups(kept, split_days=args.split_days, key=args.key, min_n=args.min_n, top=args.top)
    else:
        out = af.amm_table(kept, split_days=args.split_days, min_pick=args.min_pick, key=args.key, top=args.top)
    print(json.dumps(out, indent=1, default=str))
    return 0


def _amm_peaks(args, cfg: Config) -> int:
    """`history amm-peaks`: when each coin's market cap first passed each bar in the bought PumpSwap files (pump_amm,
    --from/--to), and its peak (analysis/amm_peaks.py), holding a lab slot while it reads; the coins whose peak
    reached --min-sol (the first bar, about 100k USD, by default) kept as JSON lines beside the files."""
    from .analysis import amm_peaks as ap
    from .analysis.lab_lock import lab_lock

    data = Path(cfg.storage.db_path).resolve().parent
    here = data / "history" / "pumpfundata" / "pump_amm"
    lo, hi = args.from_day or "0000", args.to_day or args.from_day or "9999"
    paths = [p for p in sorted(here.glob("*.parquet")) if lo <= p.name.split("_")[-2] <= hi]
    if not paths:
        print(f"history amm-peaks: no PumpSwap files on disk for {lo}..{hi}", file=sys.stderr)
        return 2
    min_sol = args.min_sol if args.min_sol is not None else ap.BARS_SOL[0]
    kept = ap.peaks_dir(data) / f"amm_peaks_{lo}_{hi}.jsonl"  # where the lab's big-deployer filter reads them
    stats: dict = {}
    with lab_lock(data):
        peaks = ap.scan_peaks(paths, stats=stats)
    written = ap.write_peaks(peaks, kept, min_sol=min_sol)
    bars = {f"{b:g}": sum(c[ap.bar_keys(b)[0]] is not None for c in peaks.values()) for b in ap.BARS_SOL}
    print(json.dumps({"path": str(kept), "from": paths[0].name, "to": paths[-1].name, "coins": len(peaks),
                      "written": written, "min_sol": min_sol, "bars": bars, **stats}, indent=1))  # fmt: skip
    return 0


def _copylist_today():
    """Today's date, UTC. A run reads it once: daily's builds, list and papers all follow from that one reading."""
    from datetime import UTC, datetime

    return datetime.now(UTC).date()


def _copylist_day(text: str):
    """--day: YYYY-MM-DD, today or yesterday (UTC); ValueError in words otherwise."""
    from datetime import date, timedelta

    if text in ("today", "yesterday"):
        today = _copylist_today()
        return today if text == "today" else today - timedelta(days=1)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"--day is YYYY-MM-DD, today or yesterday, not {text!r}") from None


def _copylist_window(folder, day, window: int) -> tuple[dict, list[str], list[str], list[dict]]:
    """The stored copies of [day - window, day): ({day: table}, days found, days missing, the found days that are
    partial with what each lacks: coverage.partial), oldest first."""
    from datetime import timedelta

    from .copylist import coverage as cv
    from .copylist import store as cs

    days, found, missing, partial = {}, [], [], []
    for i in range(window, 0, -1):
        d = day - timedelta(days=i)
        table = cs.read_copies(folder, d)
        if table is None:
            missing.append(d.isoformat())
        else:
            days[d] = table
            found.append(d.isoformat())
            lack = cv.partial(table)
            if lack is not None:
                partial.append({"day": d.isoformat(), **lack})
    return days, found, missing, partial


def _copylist_partial_words(partial: list[dict]) -> str:
    """The partial days, as the text output names them."""
    return ", ".join(
        f"{p['day']} ({p['uncovered_secs']} s of its curve uncovered; copies left out: {p['left_out_gap']} for a "
        f"curve hole, {p['left_out_amm_gap']} for a PumpSwap gap)"
        for p in partial
    )


def _copylist_pick(folder, day, rule):
    """(window days found, missing and partial, the listed wallets, their traders, their window's choice rows or
    None)."""
    import pyarrow as pa
    import pyarrow.compute as pc

    from .copylist.rule import choice_rows, choose
    from .copylist.traders import group_traders

    days, found, missing, partial = _copylist_window(folder, day, rule.window)
    window = {"found": found, "missing": missing, "partial": partial}
    listed = choose(days, day, rule)
    if not listed:
        return window, listed, {}, None
    cols = ["wallet", "mint", "slot", "net1"]
    parts = [choice_rows(t).select(cols) for t in days.values() if t.num_rows]
    rows = pa.concat_tables([p for p in parts if p.num_rows])
    rows = rows.filter(pc.is_in(rows["wallet"], value_set=pa.array([x.wallet for x in listed], pa.string())))
    return window, listed, group_traders(rows), rows


def _copylist_say(args, out: dict, lines: list[str]) -> int:
    if args.json:
        print(json.dumps(out, indent=1, default=str))
    else:
        print("\n".join(lines))
    return 0


def _copylist(args, cfg: Config) -> int:
    """`snipetech copylist build | list | paper | check | daily` (copylist/): files in <data>/copylist/
    (copylist/store.py)."""
    from .copylist import store as cs

    try:
        _copylist_hole_flag(args)
        if args.action == "landing":
            return _copylist_landing(args, cfg)
        folder = cs.root(cfg)
        if args.action == "daily":
            if args.day is not None:
                raise ValueError("daily reads the date itself; --day is for build, list, paper and check")
            if args.catchup_days < 1:
                raise ValueError(f"--catchup-days is 1 or more, not {args.catchup_days}")
            return _copylist_daily(args, cfg, _copylist_today(), folder)
        if args.day is None:
            raise ValueError("--day is needed: YYYY-MM-DD (UTC), today or yesterday")
        day = _copylist_day(args.day)
        if args.action == "build":
            return _copylist_build(args, cfg, day, folder)
        if args.action == "check":
            return _copylist_check(args, cfg, day, folder)
        if args.action == "list":
            return _copylist_list(args, day, folder)
        return _copylist_paper(args, day, folder)
    except ValueError as exc:
        print(f"copylist {args.action}: {exc}", file=sys.stderr)
        return 2


def _copylist_since(text: str) -> int:
    """landing's --since: YYYY-MM-DDTHH:MM (UTC) or unix seconds; ValueError in words otherwise."""
    from datetime import UTC, datetime

    try:
        if text.strip().isdigit():
            return int(text)
        return int(datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC).timestamp())
    except ValueError:
        raise ValueError(f"--since is YYYY-MM-DDTHH:MM (UTC) or unix seconds, not {text!r}") from None


def _copylist_landing(args, cfg: Config) -> int:
    """`copylist landing [--since WHEN]`: the landing test's verdict from the copylist arm's measured buys (the
    `fills` table, read-only), the first 10 judged (copylist/landing.py). Writes nothing."""
    import sqlite3
    from datetime import UTC, datetime

    from .book.copylist import COPYLIST_ARM
    from .copylist.landing import landing_verdict
    from .store import Store

    if args.day is not None:
        raise ValueError("landing reads the measured fills; --day is for build, list, paper and check")
    since = _copylist_since(args.since) if args.since is not None else 0
    try:
        store = Store(cfg.storage.db_path, readonly=True)  # never creates or changes the file
    except (OSError, sqlite3.Error) as exc:
        print(f"copylist landing: cannot read {cfg.storage.db_path}: {exc}", file=sys.stderr)
        return 2
    try:
        found = store._q(
            "SELECT ts, sig, wallet_copied, trades_behind FROM fills WHERE bid_arm = ? AND side = 'buy' AND ts >= ? "
            "ORDER BY ts, slot, pos_in_slot, sig",
            (COPYLIST_ARM, since),
        )
    finally:
        store.close()
    rows = [{"ts": t, "sig": s, "wallet_copied": w, "trades_behind": b} for t, s, w, b in found]
    out = landing_verdict(rows)
    median = out["median_behind"]
    lines = [
        f"landing test: {out['verdict']}",
        (
            f"  fills {out['fills']}, judged {out['judged']}, first or one behind {out['first_or_one_behind']} "
            f"(7 of 10 passes), place unknown {out['unknown']}, median behind {'-' if median is None else f'{median:g}'}"
        ),
    ]
    if not rows:
        lines.append("  no copylist buy measured yet" + (" since then" if since else ""))
    for r in out["rows"]:
        when = datetime.fromtimestamp(r["ts"], UTC).strftime("%Y-%m-%d %H:%M:%S")
        place = "unknown" if r["trades_behind"] is None else f"{r['trades_behind']} behind"
        lines.append(f"  {when} UTC  {str(r['sig'])[:8]}  copied {str(r['wallet_copied'] or '-')[:8]}  {place}")
    return _copylist_say(args, out, lines)


def _copylist_hour(ts: float) -> str:
    """The UTC hour a time is in, as the tape source names hours: YYYY-MM-DD HH:00."""
    from datetime import UTC, datetime

    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:00")


COPYLIST_MAX_HOLE_SECS = 3600  # a day whose curve holes take more of it is refused; up to this, built as partial
# `build --max-hole-secs` raises the bar for a day built by hand, up to half the day (6 Dec 2026: the vendor lacked
# 4 Dec 15:00 - 5 Dec 03:00, 9 and 3 hours of two days the first 7-day window needed); daily never raises it
COPYLIST_MAX_HOLE_CAP_SECS = 43200


def _copylist_hole_flag(args) -> None:
    """--max-hole-secs: for build only, 1 to COPYLIST_MAX_HOLE_CAP_SECS; ValueError in words otherwise."""
    n = getattr(args, "max_hole_secs", None)
    if n is None:
        return
    if args.action != "build":
        raise ValueError(f"--max-hole-secs is for build only (by hand; daily keeps {COPYLIST_MAX_HOLE_SECS} s)")
    if not 1 <= n <= COPYLIST_MAX_HOLE_CAP_SECS:
        raise ValueError(f"--max-hole-secs is 1 to {COPYLIST_MAX_HOLE_CAP_SECS} seconds, not {n}")


def _copylist_hole_limit(args) -> int:
    """The most seconds of the day a build's source may miss: --max-hole-secs when given, else the timer's bar."""
    n = getattr(args, "max_hole_secs", None)
    return COPYLIST_MAX_HOLE_SECS if n is None else int(n)


def _copylist_t0(day) -> int:
    """The day's 00:00 UTC, unix seconds."""
    from datetime import UTC, datetime

    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())


def _copylist_gaps(where: str, day, t0: int, holes: list, why: str = "", limit: int = COPYLIST_MAX_HOLE_SECS) -> float:
    """The seconds of the day [t0, t0 + 24 h] the source's curve holes take. More than `limit` (the timer's bar,
    COPYLIST_MAX_HOLE_SECS, unless a build by hand raised it) refuses the day (ValueError, before a lab slot is
    taken), naming the total and the holes in UTC."""
    from .copylist import coverage as cv

    secs = cv.secs_inside(holes, t0, t0 + 86400)
    if secs > limit:
        raise ValueError(
            f"{where} misses {secs:.0f} s of {day}{why}, more than the {limit} s a built day may "
            f"miss: {cv.in_words(cv.clip(holes, t0, t0 + 86400))} (UTC)"
        )
    return secs


def _copylist_pfd(args, cfg: Config, day) -> dict:
    """The bought files as a day's source (curve: the day's 24 hours and the next day's first; PumpSwap: those and the
    next day's second). A missing hour is named, never guessed; no curve file at all is refused (ValueError). Each
    missing curve hour of the day is a hole of an hour (the next day's first is where the data ends, not a hole); more
    than an hour of holes refuses the day. A PumpSwap stretch is held when every hour it touches has its file."""
    from datetime import timedelta

    from .copylist import coverage as cv
    from .copylist.frame import amm_from_pumpfundata, from_pumpfundata

    data = Path(cfg.storage.db_path).resolve().parent
    pfd = Path(args.pfd_dir) if args.pfd_dir else data / "history" / "pumpfundata"
    nxt = (day + timedelta(days=1)).isoformat()
    names = {
        "pump_fun": [f"pump_fun_{day}_{h:02d}" for h in range(24)] + [f"pump_fun_{nxt}_00"],
        "pump_amm": [f"pump_amm_{day}_{h:02d}" for h in range(24)] + [f"pump_amm_{nxt}_00", f"pump_amm_{nxt}_01"],
    }
    paths = {k: [(n, pfd / k / f"{n}.parquet") for n in v] for k, v in names.items()}
    have = {k: [(n, p) for n, p in v if p.exists()] for k, v in paths.items()}
    hours = {
        name: {"read": [n for n, _ in have[k]], "missing": [n for n, p in paths[k] if not p.exists()]}
        for name, k in (("curve", "pump_fun"), ("amm", "pump_amm"))
    }
    if not have["pump_fun"]:
        raise ValueError(f"no curve file in {pfd / 'pump_fun'} for {day} (pump_fun_{day}_HH)")
    t0 = _copylist_t0(day)
    holes = [[t0 + 3600 * h, t0 + 3600 * (h + 1)] for h, (_, p) in enumerate(paths["pump_fun"][:24]) if not p.exists()]
    uncovered = _copylist_gaps(f"{pfd / 'pump_fun'} (its missing hour files)", day, t0, holes,
                               limit=_copylist_hole_limit(args))  # fmt: skip
    amm_hours = {t0 + 3600 * h for h, (_, p) in enumerate(paths["pump_amm"]) if p.exists()}
    curve, amm = [p for _, p in have["pump_fun"]], [p for _, p in have["pump_amm"]]
    lines = [f"  hours read: curve {len(hours['curve']['read'])} of 25, PumpSwap {len(hours['amm']['read'])} of 26"]
    for k, label in (("curve", "curve"), ("amm", "PumpSwap")):
        if hours[k]["missing"]:
            lines.append(f"  {label} hours missing: " + ", ".join(hours[k]["missing"]))
    return {
        "name": "pfd",
        "info": {"dir": str(pfd)},
        "curve": lambda: from_pumpfundata(curve),
        "amm": lambda done: amm_from_pumpfundata(amm, done) if amm else None,
        "said": lambda seen: (hours, lines),
        "holes": holes,
        "uncovered_secs": uncovered,
        "amm_covers": lambda a, b: cv.amm_hours_cover(amm_hours, a, b),
        "amm_uncovered_secs": 3600.0 * sum(not p.exists() for _, p in paths["pump_amm"][:24]),
    }


def _copylist_tape(args, cfg: Config, day) -> dict:
    """The tape as a day's source: the file --db names, else the hourly copy next to the database (never the live
    one: a day-long read is what the copy is for). The curve trades of the day and the next day's first hour, the
    PumpSwap trades up to its second, as the bought files; a file whose last trade is before that hour is refused
    (ValueError), so is a day that starts before the file's prune cutoff (the recorder deleted its start), and an hour
    of the day with no curve trade is named. The curve holes are what the recorder's gap-free spans (coverage record
    `tape`) leave out of the 25 hours read, all of them when the file has no record; more than an hour of holes inside
    the day refuses it. A PumpSwap stretch is held when the record `tape:amm_recent` covers it."""
    from datetime import UTC, datetime

    from .amm_tape import AMM_RECENT_KEY, amm_recent_covers, amm_recent_holes
    from .copylist import coverage as cv
    from .copylist.frame import amm_from_tape, from_tape, tape_coverage, tape_cutoff, tape_end
    from .infra.snapshot_db import RO_SUFFIX

    db = Path(cfg.storage.db_path)
    path = Path(args.tape_db) if args.tape_db else db.with_name(db.stem + RO_SUFFIX)
    if not path.is_file():
        raise ValueError(f"no tape file {path}" + ("" if args.tape_db else " (the hourly copy next to the database)"))
    t0 = _copylist_t0(day)
    end = tape_end(path)
    if end is None:
        raise ValueError(f"no trade in {path}")
    cut = tape_cutoff(path)
    if cut is not None and t0 < cut:
        raise ValueError(
            f"{path} is pruned up to the hour {_copylist_hour(cut)} (the recorder deleted the trades before its "
            f"cutoff); {day} starts before it, so the tape no longer holds the whole day"
        )
    if end < t0 + 25 * 3600:
        raise ValueError(
            f"{path} ends in the hour {_copylist_hour(end)} (its last trade); {day} needs the tape up to "
            f"{_copylist_hour(t0 + 25 * 3600)}"
        )
    record = tape_coverage(path, "tape")
    holes = cv.tape_holes(record, t0, t0 + 25 * 3600)
    why = "" if record else " (it has no `tape` coverage record)"
    uncovered = _copylist_gaps(f"the recorder's coverage of {path}", day, t0, holes, why, _copylist_hole_limit(args))
    amm_cov = tape_coverage(path, AMM_RECENT_KEY)
    last = datetime.fromtimestamp(end, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")

    def amm(done):
        a = amm_from_tape(path, done, t0, t0 + 26 * 3600)
        return a if len(a) else None

    def said(seen):
        span = [t0 + 3600 * h for h in range(25)]
        hours = {
            "curve": {
                "read": [_copylist_hour(h) for h in span if h in seen],
                "missing": [_copylist_hour(h) for h in span if h not in seen],
            }
        }
        lines = [
            f"  tape: {path}, last trade {last}",
            f"  hours with a curve trade: {len(hours['curve']['read'])} of 25",
        ]
        if hours["curve"]["missing"]:
            lines.append("  curve hours missing (a recorder gap): " + ", ".join(hours["curve"]["missing"]))
        return hours, lines

    return {
        "name": "tape",
        "info": {"path": str(path), "last_trade_ts": end, "last_trade": last},
        "curve": lambda: from_tape(path, t0, t0 + 25 * 3600),
        "amm": amm,
        "said": said,
        "holes": holes,
        "uncovered_secs": uncovered,
        "amm_covers": lambda a, b: amm_recent_covers(amm_cov, a, b),
        "amm_uncovered_secs": float(sum(b - a for a, b in amm_recent_holes(amm_cov, t0, t0 + 86400))),
    }


def _copylist_compute(src: dict, comp, day) -> dict:
    """A day's pipeline, the same for every source: its curve table in block order, the companion counts, the
    PumpSwap rows of the coins that completed the curve (none: None), the copies less those the source does not hold
    whole (coverage.leave_out), with what it missed in their metadata (coverage.marked). `left_out`: those copies'
    keys and why. `curve_hours`: the hour starts in which the table has a curve trade."""
    import numpy as np

    from .copylist import coverage as cv
    from .copylist.companions import day_counts
    from .copylist.copies import day_copies
    from .copylist.curve import prep_curve, tx_index
    from .copylist.frame import completes

    t = prep_curve(src["curve"]())
    ix = tx_index(t)
    counts = day_counts(t, ix)
    done = completes(t)
    copies = day_copies(t, ix, comp, src["amm"](done) if done else None, day=day)
    kept, left = cv.leave_out(copies, t, src["holes"], src["amm_covers"], done)
    kept = cv.marked(kept, left, uncovered_secs=src["uncovered_secs"], amm_uncovered_secs=src["amm_uncovered_secs"],
                     holes=src["holes"])  # fmt: skip
    seen = np.unique(t.ts[t.et == 1] // 3600).astype(np.int64) * 3600
    return {
        "curve_rows": len(t.s),
        "counts": counts,
        "copies": kept,
        "left_out": left,
        "curve_hours": set(seen.tolist()),
    }


def _copylist_source(args, cfg: Config, day, source: str) -> dict:
    """The reader of a day (`source`: tape or pfd), checked before a lab slot is taken: name, info (what the output
    names: the folder or the file), curve() -> the curve table, amm(completes) -> the PumpSwap table or None,
    said(curve_hours) -> (the hours read and missing, the plain lines that name them), and what it holds whole: holes
    (the curve holes in the 25 hours read), uncovered_secs (their seconds inside the day), amm_covers(start, end) and
    amm_uncovered_secs."""
    return _copylist_tape(args, cfg, day) if source == "tape" else _copylist_pfd(args, cfg, day)


def _copylist_gap_lines(copies) -> list[str]:
    """What a day's source missed, from its copies' metadata, as the text output says it."""
    from .copylist import coverage as cv

    c = cv.counts(copies)
    holes = json.loads(copies.schema.metadata[b"holes"])
    lines = [
        (
            f"  copy rows left out for a gap in the source: {c['left_out_gap']} for a curve hole, "
            f"{c['left_out_amm_gap']} for a PumpSwap gap"
        ),
        (
            f"  missing from the source: {c['uncovered_secs']} s of the day's curve, {c['amm_uncovered_secs']} s of "
            "its PumpSwap side"
        ),
    ]
    if holes:
        lines.append(f"  curve holes ({len(holes)}): {cv.in_words(holes)} (UTC)")
    return lines


COPYLIST_COMPANION_DAYS = 28  # the research used at most 26 days; a server's memory stays bounded


def _copylist_prior_days(folder, day) -> list:
    """The stored pairs days the companions of `day` come from: D - 28 days <= d < D (build and check share it)."""
    from datetime import timedelta

    from .copylist import store as cs

    first = day - timedelta(days=COPYLIST_COMPANION_DAYS)
    return [d for d in cs.stored_days(folder, "pairs") if first <= d < day]


def _copylist_build(args, cfg: Config, day, folder) -> int:
    out, lines = _copylist_build_day(args, cfg, day, folder, args.source)
    return _copylist_say(args, out, lines)


def _copylist_build_day(args, cfg: Config, day, folder, source: str) -> tuple[dict, list[str]]:
    """A day's copies and companion counts from the bought files or the tape (_copylist_pfd, _copylist_tape; their
    refusals come before the lab slot), holding a lab slot while it reads and computes, marked as the machine's own
    work ("copylist": the research agents give way to it, as to qualify). Returns (the output, its plain lines)."""
    from .analysis.lab_lock import lab_lock
    from .copylist import coverage as cv
    from .copylist import store as cs
    from .copylist.companions import companion_keys

    data = Path(cfg.storage.db_path).resolve().parent
    src = _copylist_source(args, cfg, day, source)
    prior = _copylist_prior_days(folder, day)
    with lab_lock(data, want="copylist"):
        comp = companion_keys([c for c in (cs.read_counts(folder, d) for d in prior) if c is not None])
        res = _copylist_compute(src, comp, day)
    counts, copies, curve_rows = res["counts"], res["copies"], res["curve_rows"]
    cs.write_counts(folder, day, counts)
    cs.write_copies(folder, day, copies)
    hours, read = src["said"](res["curve_hours"])
    out = {
        "day": day.isoformat(),
        "source": src["name"],
        **({"tape": src["info"]} if src["name"] == "tape" else {}),
        "hours": hours,
        "curve_rows": curve_rows,
        "copies_rows": copies.num_rows,
        **cv.counts(copies),  # left_out_data_end, left_out_gap, left_out_amm_gap, uncovered_secs, amm_uncovered_secs
        "holes": json.loads(copies.schema.metadata[b"holes"]),
        "companion_days": [d.isoformat() for d in prior],
        "companion_pairs": len(comp),
        "pairs_counted": len(counts.n),
        "path": str(folder / f"copies_{day}.parquet"),
        "max_hole_secs": _copylist_hole_limit(args),
    }
    lines = [f"copylist build {day}: {copies.num_rows} copy rows from {curve_rows} curve rows -> {out['path']}", *read]
    if out["max_hole_secs"] != COPYLIST_MAX_HOLE_SECS:
        lines.append(
            f"  built by hand under --max-hole-secs {out['max_hole_secs']} (the timer's bar is "
            f"{COPYLIST_MAX_HOLE_SECS} s)"
        )
    lines.append(f"  copy rows left out at the data end: {out['left_out_data_end']}")
    lines += _copylist_gap_lines(copies)
    used = f" ({', '.join(out['companion_days'])})" if prior else ""
    lines.append(
        f"  companions from {len(prior)} earlier day(s){used}: {len(comp)} pairs; this day counted "
        f"{out['pairs_counted']} pairs"
    )
    return out, lines


def _copylist_check(args, cfg: Config, day, folder) -> int:
    """A day's copies from the bought files (a) and from the tape (b), read as build reads each, with the same
    companions (the stored pairs of the days before), under one lab slot, compared by copylist/check.py on what both
    hold whole (a copy either side left out for a gap is taken out of both); nothing is written."""
    from .analysis.lab_lock import lab_lock
    from .copylist import coverage as cv
    from .copylist import store as cs
    from .copylist.check import compare, keys, without
    from .copylist.companions import companion_keys

    data = Path(cfg.storage.db_path).resolve().parent
    srcs = (_copylist_pfd(args, cfg, day), _copylist_tape(args, cfg, day))
    prior = _copylist_prior_days(folder, day)
    with lab_lock(data):
        comp = companion_keys([c for c in (cs.read_counts(folder, d) for d in prior) if c is not None])
        res = [_copylist_compute(src, comp, day) for src in srcs]
    gone = keys(res[0]["left_out"]) | keys(res[1]["left_out"])
    found = compare(without(res[0]["copies"], gone), without(res[1]["copies"], gone))
    said = [src["said"](r["curve_hours"]) for src, r in zip(srcs, res)]
    out = {"day": day.isoformat(), "a": srcs[0]["name"], "b": srcs[1]["name"]}
    for src, r, (hours, _) in zip(srcs, res, said):
        out[src["name"]] = {
            **src["info"],
            "hours": hours,
            "curve_rows": r["curve_rows"],
            "copies_rows": r["copies"].num_rows,
            **cv.counts(r["copies"]),
        }
    out |= {
        "companion_days": [d.isoformat() for d in prior],
        "companion_pairs": len(comp),
        "left_out_before_compare": len(gone),
        "compare": found,
    }
    pfd, tape = out["pfd"], out["tape"]
    lines = [
        (
            f"copylist check {day}: files (a) {pfd['copies_rows']} copy rows from {pfd['curve_rows']} curve rows, "
            f"tape (b) {tape['copies_rows']} from {tape['curve_rows']}"
        ),
        *said[0][1],
        *said[1][1],
        (
            f"  left out of both before comparing (a gap on either side): {len(gone)} copies; files: "
            f"{pfd['left_out_gap']} for a curve hole, {pfd['left_out_amm_gap']} for a PumpSwap gap; tape: "
            f"{tape['left_out_gap']} and {tape['left_out_amm_gap']}"
        ),
        f"  matched {found['matched']}, only in the files {found['only_a']}, only on the tape {found['only_b']}",
    ]
    for side, label in (("a", "the files"), ("b", "the tape")):
        if found[f"examples_only_{side}"]:
            keys = "; ".join(" ".join(map(str, k)) for k in found[f"examples_only_{side}"])
            lines.append(f"    only in {label}, e.g. (wallet mint slot landing): {keys}")
    for name, label in (("plain", "plain copies"), ("grad", "graduated copies"), ("may", "mayhem coins' copies")):
        g = found["groups"][name]
        lines.append(
            f"  {label}: {g['rows']} matched, net1 differs on {g['net1_differ']} "
            f"({g['net1_null_one_side']} priced on one side only)"
        )
        for d in g["top"]:
            lines.append(f"    {' '.join(map(str, d['key']))}: files {d['a']}, tape {d['b']}, a - b {d['diff']}")
    used = f" ({', '.join(out['companion_days'])})" if prior else ""
    lines.append(f"  companions from {len(prior)} earlier day(s){used}: {len(comp)} pairs, the same for both")
    return _copylist_say(args, out, lines)


def _copylist_rule(text: str):
    from .copylist.rule import RULES, Rule

    return RULES[text] if text in RULES else Rule.parse(text)


def _copylist_list(args, day, folder) -> int:
    out, lines = _copylist_list_day(args.rule, day, folder)
    return _copylist_say(args, out, lines)


def _copylist_list_day(rule_name: str, day, folder) -> tuple[dict, list[str]]:
    """The wallets listed on a day by a rule, from the copies of the days before it; list_<day>.json. Returns (the
    output, its plain lines)."""
    import numpy as np

    from .copylist import store as cs

    rule = _copylist_rule(rule_name)
    window, listed, traders, rows = _copylist_pick(folder, day, rule)
    top, total = [], 0.0
    if rows is not None:
        who = rows["wallet"].to_numpy(zero_copy_only=False)
        net = rows["net1"].cast("float64").to_numpy(zero_copy_only=False)
        ids, inv = np.unique(np.array([traders.get(w, w) for w in who], dtype=str), return_inverse=True)
        sums = np.bincount(inv, weights=net, minlength=len(ids))
        total = float(net.sum())
        for i in np.argsort(-sums, kind="stable")[:5]:
            share = float(sums[i] / total) if total > 0 else None
            top.append({"trader": str(ids[i]), "net1_sol": float(sums[i]), "share": share})
    out = {  # plain int, float and str only: the store writes no other value (the live copier reads this file)
        "day": day.isoformat(),
        "rule": {"name": rule_name, "window": int(rule.window), "nmin": int(rule.nmin), "mmin": float(rule.mmin)},
        "window_days": window,
        "listed": [
            {
                "wallet": str(x.wallet),
                "copies": int(x.copies),
                "mean": float(x.mean),
                "trader": str(traders.get(x.wallet, x.wallet)),
            }
            for x in listed
        ],
        "net1_sol_total": float(total),
        "top_traders": top,
    }
    cs.write_json(folder, "list", day, out)
    lines = [
        f"copylist list {day} (rule {rule_name}): {len(listed)} wallets listed, {len(set(traders.values()))} traders"
    ]
    lines.append(
        f"  window days found {len(window['found'])}, missing {len(window['missing'])}, partial "
        f"{len(window['partial'])}"
    )
    if window["missing"]:
        lines.append("  missing: " + ", ".join(window["missing"]))
    if window["partial"]:
        lines.append("  partial: " + _copylist_partial_words(window["partial"]))
    for x in out["listed"][:10]:
        lines.append(f"  {x['wallet']}  {x['copies']} copies  mean {x['mean']:.3f}  trader {x['trader'][:8]}")
    for x in top:
        lines.append("  top trader " + x["trader"][:8] + f"  {x['net1_sol']:.2f} SOL  share {x['share']}")
    return out, lines


def _copylist_paper(args, day, folder) -> int:
    from .copylist import store as cs

    copies = cs.read_copies(folder, day)
    if copies is None:
        print(f"copylist paper: the day's copies are missing: {folder / f'copies_{day}.parquet'}", file=sys.stderr)
        return 2
    out, lines = _copylist_paper_day(day, folder, copies)
    return _copylist_say(args, out, lines)


def _copylist_paper_day(day, folder, copies) -> tuple[dict, list[str]]:
    """Each rule's list papered on the day's own copies, kept by file and by trader; paper_<day>.json, with what the
    day's own source missed (`coverage`: its copies' metadata, None for a key an older build did not write). Returns
    (the output, its plain lines)."""
    from .copylist import coverage as cv
    from .copylist import store as cs
    from .copylist.paper import paper_day
    from .copylist.rule import RULES

    rules, lines = {}, [f"copylist paper {day}:"]
    own = cv.partial(copies)
    if own is not None:
        lines.append("  this day is partial: " + _copylist_partial_words([{"day": day.isoformat(), **own}]))
    for name, rule in RULES.items():
        window, listed, traders, _ = _copylist_pick(folder, day, rule)
        rules[name] = r = {
            "window_days": window,
            "listed": len(listed),
            "trader_groups": len({traders.get(x.wallet, x.wallet) for x in listed}),
            "file": paper_day(copies, listed, traders, keep="file"),
            "trader": paper_day(copies, listed, traders, keep="trader"),
        }
        lines.append(
            f"  {name}: {r['listed']} listed, {r['trader_groups']} traders; once per coin: file "
            f"{r['file']['sol_once']:.3f} SOL ({r['file']['copies_once']}), trader {r['trader']['sol_once']:.3f} SOL "
            f"({r['trader']['copies_once']})"
        )
        if window["missing"]:
            lines.append(f"    window days missing: {', '.join(window['missing'])}")
        if window["partial"]:
            lines.append(f"    window days partial: {_copylist_partial_words(window['partial'])}")
    out = {"day": day.isoformat(), "coverage": cv.counts(copies), "rules": rules}
    cs.write_json(folder, "paper", day, out)
    return out, lines


COPYLIST_CATCHUP_DAYS = 5  # daily builds what is missing of the last five days (the tape keeps six at least)


def _copylist_daily(args, cfg: Config, today, folder) -> int:
    """`copylist daily`, the hourly unit's run, all from one reading of the date (`today`; D = today - 1):
    1. each day of [D - (catchup - 1), D] without its copies file, oldest first, built from the tape as `copylist build
       --day d --source tape` builds it; a refusal (ValueError, before the lab slot) is recorded with its reason and
       the next day is tried. The next hourly run tries it again: a copy taken late only delays the day;
    2. today's list, written when this run built a day or the list is missing (--rule, default the list's rule);
    3. each day of the range with copies and no paper, papered.
    Prints {today, built, refused, listed, papered}; a refused day is not a failure (exit 0)."""
    from datetime import timedelta

    from .copylist import store as cs

    last = today - timedelta(days=1)
    days = [last - timedelta(days=i) for i in range(args.catchup_days - 1, -1, -1)]
    built, refused, papered, said = [], [], [], []
    have = set(cs.stored_days(folder, "copies"))
    for d in days:
        if d in have:
            continue
        try:
            _, lines = _copylist_build_day(args, cfg, d, folder, "tape")
        except ValueError as exc:
            refused.append({"day": d.isoformat(), "reason": str(exc)})
            said.append(f"  {d} refused: {exc}")
            continue
        built.append(d.isoformat())
        said += lines
    listed = None
    if built or today not in cs.stored_days(folder, "list"):
        _, lines = _copylist_list_day(args.rule, today, folder)
        listed = today.isoformat()
        said += lines
    have, done = set(cs.stored_days(folder, "copies")), set(cs.stored_days(folder, "paper"))
    for d in days:
        if d in have and d not in done:
            _, lines = _copylist_paper_day(d, folder, cs.read_copies(folder, d))
            papered.append(d.isoformat())
            said += lines
    out = {"today": today.isoformat(), "built": built, "refused": refused, "listed": listed, "papered": papered}
    head = (
        f"copylist daily {today}: days {days[0]} to {last}; built {len(built)}, refused {len(refused)}, listed "
        f"{listed or 'nothing new'}, papered {len(papered)}"
    )
    return _copylist_say(args, out, [head, *said])


def _history(args, cfg: Config) -> int:
    """`snipetech history range | fetch | check`: the bought hourly files, kept under <data>/history/pumpfundata/.
    `history amm-backfill` is another source and its own function (`_amm_backfill`)."""
    import calendar

    import httpx

    from . import pumpfundata as pfd
    from .store import Store

    if args.action == "amm-peaks":  # no call to the vendor: the PumpSwap files on disk; its own --min-sol default
        return _amm_peaks(args, cfg)
    if args.min_sol is None:
        args.min_sol = 1.0 if args.action == "amm-backfill" else 0.5
    if args.action == "amm-backfill":  # another source (the RPC): no bought file and none of their key
        return _amm_backfill(args, cfg)
    if args.action in ("amm-follow", "amm-table"):  # no call to the vendor: the PumpSwap files and copies on disk
        return _amm_history(args, cfg)
    if args.action == "schema":  # no call to the vendor and no credit: one file on disk, its columns and a few rows
        here = Path(cfg.storage.db_path).resolve().parent / "history" / "pumpfundata" / args.exchange
        files = sorted(here.glob("*.parquet")) if here.is_dir() else []
        path = (
            here / pfd.file_name(args.exchange, args.date, args.hour) if args.date and args.hour is not None else None
        )
        path = path if path is not None else (files[-1] if files else None)
        if path is None or not path.exists():
            print(f"history schema: no file of {args.exchange} on disk to read", file=sys.stderr)
            return 2
        print(json.dumps(pfd.describe(path) | {"files_on_disk": len(files)}, indent=1, default=str))
        return 0
    key = os.environ.get(pfd.KEY_ENV, "")
    if not key:
        print(f"{pfd.KEY_ENV} is not set (the server's env file holds it)", file=sys.stderr)
        return 2
    dest = Path(cfg.storage.db_path).resolve().parent / "history" / "pumpfundata" / args.exchange

    if args.action == "follow":  # no call to the vendor: every wallet's first buys in the files on disk, as copies
        from .analysis.history_follow import Follow, follow_files, follow_table, walk_forward

        lo, hi = args.from_day or "0000", args.to_day or args.from_day or "9999"
        kept = dest / "follows" / f"follow_{lo}_{hi}_{args.min_sol:g}_slot.json"  # _slot: the end-of-block place
        if kept.exists() and not args.rescan:
            agg, span = Follow.load(kept), {"kept": kept.name}
        else:
            paths = [p for p in sorted(dest.glob("*.parquet")) if lo <= p.name.split("_")[-2] <= hi]
            if not paths:
                print(f"history follow: no files on disk for {lo}..{hi}", file=sys.stderr)
                return 2
            first, last = (
                calendar.timegm(time.strptime(p.name.split("_")[-2], "%Y-%m-%d")) for p in (paths[0], paths[-1])
            )
            weeks = -(
                -(last + 86400 - first) // (7 * 86400)
            )  # weeks are counted back from the last day: the last is whole
            agg = Follow(start_ts=last + 86400 - weeks * 7 * 86400)
            stats: dict = {}
            follow_files(paths, agg.add, min_sol=args.min_sol, stats=stats)
            agg.save(kept)
            agg, span = Follow.load(kept), {"from": paths[0].name, "to": paths[-1].name, "scan": stats}
        hurdle, parts = _copy_hurdle(cfg)  # every return below is after it: the whole round trip of a copy of ours
        out = follow_table(agg, test_weeks=args.test_weeks, min_pick=args.min_pick, top=args.top,
                           max_create_share=args.max_create_share, fee_pct=hurdle)  # fmt: skip
        if args.walk:
            out["walk_forward"] = walk_forward(agg, min_pick=args.min_pick, max_create_share=args.max_create_share,
                                               fee_pct=hurdle)  # fmt: skip
        print(json.dumps(span | {"min_sol": args.min_sol, "costs": parts} | out, indent=1, default=str))
        return 0

    if args.action in ("scan", "table"):  # no call to the vendor: the files on disk, and the coins' metadata links
        from . import xaccounts as xa
        from .analysis.history_scan import history_table, load_scan, save_scan, scan_files
        from .meta import fetch_meta

        lo, hi = args.from_day or "0000", args.to_day or args.from_day or "9999"
        kept = dest / "scans" / f"scan_{lo}_{hi}.json"
        if args.action == "table":  # the launches a scan of the same days kept: no file is read again
            if not kept.exists():
                print(
                    f"history table: no scan kept for {lo}..{hi}; run `history scan` with the same days",
                    file=sys.stderr,
                )
                return 2
            records, stats = load_scan(kept)
            span = {"scan": kept.name}
        else:
            paths = [p for p in sorted(dest.glob("*.parquet")) if lo <= p.name.split("_")[-2] <= hi]
            stats = {}
            records = list(scan_files(paths, min_block_sol=min(5.0, args.min_block_sol), stats=stats))
            save_scan(kept, records, stats)
            span = {"from": paths[0].name if paths else None, "to": paths[-1].name if paths else None}
        organised = [r for r in records if r["block_sol"] >= args.min_block_sol and not r.get("bonded_at_once")]
        store = Store(cfg.storage.db_path)
        try:
            fetched = asyncio.run(fetch_meta(store, [(r["mint"], r["uri"]) for r in organised if r["uri"]]))
            handles = sorted({h for r in organised if (h := xa.handle_of(store.token_meta(r["mint"])))})
            x_run = None
            if args.x_max > 0:  # paid lookups: only when asked for, and never more than asked for
                x_key = os.environ.get(xa.KEY_ENV, "")
                if not x_key:
                    print(f"{xa.KEY_ENV} is not set (the server's env file holds it)", file=sys.stderr)
                    return 2

                async def look_up() -> dict:
                    async with httpx.AsyncClient(timeout=30.0) as http:
                        return await xa.fetch_accounts(xa.Client(x_key, http), store, handles, args.x_max)

                x_run = asyncio.run(look_up())
            accounts = store.x_accounts(handles)
            hurdle, parts = _copy_hurdle(cfg, store)  # a "win" is a return above the whole round trip of a copy
            out = history_table(records, store.token_meta, min_block_sol=args.min_block_sol, stats=stats,
                                fee_pct=hurdle,
                                x_of=accounts.get if accounts else None, min_cell=args.min_cell, exits=args.exits,
                                team_min_prior=args.team_min_prior, show_from=args.show_from,
                                team_clip=args.team_clip, team_shrink=args.team_shrink,
                                wallets=tuple(w for w in (args.wallets or "").split(",") if w),
                                cross=tuple(k for k in (args.cross or "").split(",") if k) or None)  # fmt: skip
        finally:
            store.close()
        out.update(
            span | {"metadata_fetched": fetched, "x_handles": len(handles), "x_kept": len(accounts), "x_run": x_run}
        )
        out["costs"] = parts
        print(json.dumps(out, indent=1, default=str))
        return 0

    if args.action == "order":  # no call to the vendor: an hour already on disk against our own tape's order
        if args.date is None or args.hour is None:
            raise SystemExit("history order: --date YYYY-MM-DD --hour H")
        path = dest / pfd.file_name(args.exchange, args.date, args.hour)
        if not path.exists():
            print(f"history order: {path.name} is not on disk (`history check` downloads an hour)", file=sys.stderr)
            return 2
        start = calendar.timegm(time.strptime(f"{args.date} {args.hour:02d}", "%Y-%m-%d %H"))
        store = Store(cfg.storage.db_path)
        try:
            places = store.trade_places_between(
                start - 60, start + 3660, "curve" if args.exchange == "pump_fun" else "amm"
            )
        finally:
            store.close()
        from .analysis.history_scan import Orderer

        names = ["event_type", "signature", "slot_number", "token_mint", "action", "lamports_amount", "fee_lamports",
                 "virtual_lamports_reserve", "virtual_token_reserve", "token_amount"]  # fmt: skip
        rows = pfd.read_rows(path, names)
        report = pfd.order_report(rows, places)
        orderer = Orderer()  # the same hour after the rows are put in chain order: what the scans read
        perm = orderer.order({name: [r.get(name) for r in rows] for name in names})
        ordered = pfd.order_report([rows[i] for i in perm], places)
        keys = ("same_slot_pairs", "same_slot_in_order", "cross_slot_pairs", "cross_slot_in_order")
        print(json.dumps({"date": args.date, "hour": args.hour, "tape_trades": len(places), **report,
                          "after_ordering": {"rows_moved": orderer.moved, **{k: ordered[k] for k in keys},
                                             "chain": ordered["chain"]}}, indent=1))  # fmt: skip
        return 0

    async def go() -> dict:
        async with httpx.AsyncClient(timeout=120.0) as http:
            client = pfd.Client(key, http)
            if args.action == "range":
                on_disk = len(list(dest.parent.glob("*/*.parquet"))) if dest.parent.is_dir() else 0
                return {"ranges": [await client.range(x) for x in pfd.EXCHANGES], "files_on_disk": on_disk}
            if args.action == "fetch":
                if not args.from_day:
                    raise SystemExit("history fetch: --from YYYY-MM-DD")
                have = {p.name for p in dest.glob("*.parquet")} if dest.is_dir() else set()
                hours = pfd.plan_hours(args.from_day, args.to_day or args.from_day, have, args.exchange)
                return await pfd.fetch(client, dest, args.exchange, hours, args.max_files)
            if args.date is None or args.hour is None:
                raise SystemExit("history check: --date YYYY-MM-DD --hour H")
            got = await pfd.fetch(client, dest, args.exchange, [(args.date, args.hour)], 1)
            path = dest / pfd.file_name(args.exchange, args.date, args.hour)
            if not path.exists():
                return {"error": "the hour's file is not on disk", "fetch": got}
            start = calendar.timegm(time.strptime(f"{args.date} {args.hour:02d}", "%Y-%m-%d %H"))
            venue = "curve" if args.exchange == "pump_fun" else "amm"
            store = Store(cfg.storage.db_path)
            try:
                sigs = store.trade_sigs_between(start, start + 3600, venue)
            finally:
                store.close()
            rows = pfd.read_rows(path, ["event_type", "signature"])
            return {"date": args.date, "hour": args.hour, "exchange": args.exchange, "rows": len(rows),
                    "credits_spent": got["downloaded"], **pfd.compare(rows, sigs)}  # fmt: skip

    print(json.dumps(asyncio.run(go()), indent=1, default=str))
    return 0


def _tips_hours(args) -> float:
    """`tips --hours`: 30 for the tip table (its default always), a day for `--sample`, or what was asked for."""
    if args.hours is not None:
        return float(args.hours)
    from .analysis.tip_sample import SAMPLE_HOURS

    return SAMPLE_HOURS if args.sample is not None else 30.0


def _tip_accounts(args, cfg: Config) -> int:
    """`snipetech tips --accounts` (the tip accounts the tape recorder learned, from the table pay_dests, read-only:
    no service, no RPC, no lab slot) and `snipetech tips --sample N` (the check of the learning against the chain:
    one job, the trades from the tape's copy, each transaction over the RPC). Both print JSON; neither writes."""
    import sqlite3

    from .analysis import tip_sample as TS
    from .store import Store

    if args.sample is None:
        try:
            store = Store(cfg.storage.db_path, readonly=True)  # never creates or changes the file
        except (OSError, sqlite3.Error) as exc:
            print(f"tips --accounts: cannot read {cfg.storage.db_path}: {exc}", file=sys.stderr)
            return 2
        try:
            out = TS.accounts(store, cfg.live.apply_learned_tips, kind=args.kind, min_n=args.min_n,
                              labels=store.labels(), detail=args.detail)  # fmt: skip
        finally:
            store.close()
        print(json.dumps(out, indent=1))
        return 0
    if not 1 <= args.sample <= TS.SAMPLE_MAX:
        print(f"tips --sample: 1 to {TS.SAMPLE_MAX} transactions", file=sys.stderr)
        return 2
    svc = Service(cfg)

    async def go() -> dict:
        try:
            # the trades from the tape's copy; what the recorder's own table says from the live database
            table = {r["address"]: {"kind": r["kind"], "applied": bool(r["applied"])}
                     for r in svc.store.pay_dests(samples=False)}  # fmt: skip
            return await TS.tip_sample(svc.tape_store, svc.rpc, time.time(), args.sample, _tips_hours(args),
                                       table=table or None, seed=args.seed)  # fmt: skip
        finally:
            await svc.close()

    try:
        out = asyncio.run(go())
    except ValueError as exc:
        print(f"tips --sample: {exc}", file=sys.stderr)
        return 2
    finally:
        svc.store.close()
    out["sample"]["learned_tips_applied"] = bool(cfg.live.apply_learned_tips)
    print(json.dumps(out, indent=1))
    return 0


BATCH_RPS, BATCH_CONCURRENCY = 120.0, 24  # a research job's RPC rate on a paid endpoint (Helius Business: 200 a second)
PAID_RPS = 40  # what the config sets when it finds a paid endpoint's key: the always-on services' rate


def _batch_rpc(cfg: Config, cmd: str) -> None:
    """A batch command on a paid endpoint asks faster than the services that are always on (10 Nov: a scan of the whole
    tape took hours at 40 a second while the plan allowed 200 and showed no rate limit hit). The public endpoint's rate
    and one the owner set in SNIPETECH_RPC_RPS are kept; the limiter still halves the rate on a 429."""
    if cmd not in BATCH_COMMANDS or cfg.rpc.max_rps < PAID_RPS or os.environ.get("SNIPETECH_RPC_RPS"):
        return
    cfg.rpc.max_rps = max(cfg.rpc.max_rps, BATCH_RPS)
    cfg.rpc.max_concurrency = max(cfg.rpc.max_concurrency, BATCH_CONCURRENCY)


def _yield_cpu(cmd: str) -> None:
    """Lower this process's priority when `cmd` is a heavy research job; the recorder, the operator, the book, the
    measure stage and OKTech actions keep theirs. A refused change never stops the job."""
    if cmd not in BATCH_COMMANDS:
        return
    try:
        os.nice(BATCH_NICE)
    except OSError:
        pass


# Set while a command is profiled: the work stays on the one thread a profile sees (`lab.lab_workers` gives one
# process, `work_in_place` runs what would go to a thread where it is called).
PROFILE_ENV = "SNIPETECH_PROFILE"


@contextlib.contextmanager
def work_in_place():
    """While inside: `asyncio.to_thread` runs the function where it is called. A profile sees one thread, and the
    heavy part of several commands (a deployer's report) is handed to another."""
    real = asyncio.to_thread

    async def here(fn, /, *args, **kwargs):
        return fn(*args, **kwargs)

    asyncio.to_thread = here
    try:
        yield
    finally:
        asyncio.to_thread = real


def _profiled(args, argv: list[str] | None) -> int:
    """`--profile`: the command as it is, and where its time went in jobs/profile-<command>-<time>.log (11 Nov: the
    recorder's two real costs showed only in a profile taken on the server, where its tables are large). The command's
    output and exit code are its own; a report that cannot be written never fails it."""
    import cProfile
    import io
    import pstats

    prof = cProfile.Profile()
    os.environ[PROFILE_ENV] = "1"
    t0 = time.time()
    prof.enable()
    try:
        with work_in_place():
            return _main(args)
    finally:
        prof.disable()
        os.environ.pop(PROFILE_ENV, None)
        try:
            cfg = Config.load(args.config)
            data = Path(args.db or cfg.storage.db_path).resolve().parent
            words = [a for a in (argv if argv is not None else sys.argv[1:]) if a != "--profile"]
            text = io.StringIO()
            said = " ".join(words[words.index(args.cmd) :])
            text.write(f"{said}: {time.time() - t0:.1f} s, one process, one thread\n")
            for order in ("tottime", "cumulative"):
                text.write(f"\n== by {order} ==\n")
                pstats.Stats(prof, stream=text).strip_dirs().sort_stats(order).print_stats(60)
            (data / "jobs").mkdir(parents=True, exist_ok=True)
            (data / "jobs" / f"profile-{args.cmd}-{int(t0)}.log").write_text(text.getvalue())
        except Exception as exc:  # noqa: BLE001
            print(f"profile not written: {exc}", file=sys.stderr)


TOLD_TO_STOP = 143  # the shell's code for a job its SIGTERM ended (128 + 15)


def _told_to_stop() -> int:
    """The end of `oktech cycle` or `oktech guard` after a stop signal (its job's limit, a kill, a restart). The run
    has said what it stopped and what it left running before it raised the cancellation (service.oktech_cycle,
    oktech_guard); the command ends on one plain line and the shell's code, not on a traceback (23 Nov: a killed
    runner's log ended in asyncio.CancelledError and read as a crash)."""
    print("ended: told to stop (the job's time limit, a kill or a restart); the lines above say what was stopped "
          "and what was left running", flush=True)  # fmt: skip
    return TOLD_TO_STOP


def _utc_ts(text: str) -> int:
    """'2026-12-03 12:00' (or with a T, seconds, a zone) as a Unix time; a time without a zone is UTC."""
    from datetime import UTC, datetime

    when = datetime.fromisoformat(text.strip())
    return int((when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp())


def _claims_check(args, cfg: Config) -> int:
    """`snipetech claims check`: each buy of the landing test placed behind its claim (claims.landing_check)."""
    from .claims import landing_check as LC
    from .solana.rpc import SolanaRpc

    wallet = args.wallet or cfg.operator.wallet
    if not wallet or not args.since:
        print("check needs --since (and --wallet, or the operator's wallet in the config)", file=sys.stderr)
        return 2
    since, until = _utc_ts(args.since), (_utc_ts(args.until) if args.until else None)
    schedule = []
    for text in args.arm or []:
        when, _eq, name = text.partition("=")
        try:
            schedule.append((_utc_ts(when), name.strip()))
        except ValueError:
            name = ""
        if not name.strip():
            print(f"--arm {text!r}: give a UTC time and the arm's name, '2026-12-05 00:00=tip 0.05'", file=sys.stderr)
            return 2

    async def go():
        rpc = SolanaRpc.from_config(cfg)
        try:
            return await LC.check_wallet(rpc, wallet, since, until)
        finally:
            await rpc.close()

    rows = asyncio.run(go())
    verdict = LC.grade_rows(rows)
    arms = None
    if schedule:
        rows = LC.assign_arms(rows, schedule)
        arms = LC.grade_arms(rows, [name for _t, name in schedule])
    if args.json:
        out = {"wallet": wallet, "since": since, "until": until, "rows": rows, "grade": verdict}
        if arms is not None:
            out["arms"] = arms
        print(json.dumps(out, default=str))
    else:
        print(LC.render(rows, verdict))
        if arms is not None:
            print(LC.render_arms(arms))
    return 0


def _claims(args, cfg: Config) -> int:
    """`snipetech claims plans | score | oktech | check` (snipetech.claims)."""
    import dataclasses

    from .claims.events import load_claims
    from .claims.landing import LANDINGS
    from .claims.oktech_plan import claim_snipers
    from .claims.plan import daily_summary, score
    from .claims.plans import PLANS

    if args.action == "check":
        return _claims_check(args, cfg)
    if args.action == "plans":
        rows = [{"name": p.name, "landing": p.landing.name, "world": p.world, "max_rise": p.max_rise, "note": p.note,
                 "biggest_buy_sol": p.biggest_buy(), "tip_sol": p.tip_sol, "bids_sol": p.bids(),
                 "slippage": p.oktech_slippage(),
                 "layers": [{"min_claim_sol": x.min_claim, "buy_sol": x.buy_sol, "exit": x.exit.describe()}
                            for x in p.layers]}
                for p in PLANS.values()]  # fmt: skip
        if args.json:
            print(json.dumps({"plans": rows}))
        else:
            for r in rows:
                print(f"{r['name']}: {r['note']}")
                for x in r["layers"]:
                    print(f"    {x['buy_sol']:g} SOL on claims of {x['min_claim_sol']:g} SOL or more, sold {x['exit']}")
        return 0
    if args.plan not in PLANS:
        print(f"no plan named {args.plan!r}: the plans are {', '.join(sorted(PLANS))}", file=sys.stderr)
        return 2
    plan = PLANS[args.plan]
    if args.action == "oktech":
        extra = {k: v for k, v in (("max_buys", args.max_buys), ("compute_units", args.compute_units)) if v is not None}
        snipers = claim_snipers(plan, tip=args.tip, priority=args.priority, cfg=cfg, **extra)
        rows = [{"name": s.name, "external_id": s.external_id, "config": s.config, "summary": s.summary, "notes": s.notes}
                for s in snipers]  # fmt: skip
        if args.json:
            print(json.dumps({"plan": plan.name, "snipers": rows, "sent": False}))
        else:
            for r in rows:
                print(f"{r['name']}\n" + "".join(f"  {line}\n" for line in r["summary"] + r["notes"]))
                print(json.dumps(r["config"], indent=1))
            print("nothing was sent: these are the settings to create in OKTech, after the owner's yes for that step")
        return 0
    if not args.claims:
        print("score needs --claims FILE", file=sys.stderr)
        return 2
    if args.landing:
        plan = dataclasses.replace(plan, landing=LANDINGS[args.landing])
    if args.world:
        plan = dataclasses.replace(plan, world=args.world)
    claims = sorted(load_claims(args.claims), key=lambda c: c.time)
    rows = [{"key": c.key, "time": c.time, "claim_sol": c.claim_sol, "sol": score(plan, c)} for c in claims]
    bought = [r for r in rows if r["sol"] is not None]
    first = args.first_day or (claims[0].time[:10] if claims else None)
    last = args.last_day or (claims[-1].time[:10] if claims else None)
    summary = daily_summary([(r["time"], r["sol"]) for r in bought], first, last) if first and last else {}
    if args.json:
        print(json.dumps({"plan": plan.name, "landing": plan.landing.name, "world": plan.world, "claims": rows,
                          "bought": len(bought), "summary": summary}))  # fmt: skip
        return 0
    print(f"plan {plan.name} at '{plan.landing.name}', world {plan.world}: {len(bought)} of {len(rows)} claims bought")
    if summary:
        print(f"  {summary['first_day']} to {summary['last_day']}: {summary['total']:+.2f} SOL, "
              f"{summary['mean']:+.2f} a day, {summary['up']} days up, {summary['down']} down, worst {summary['worst']:+.2f}, "
              f"{summary['weeks_up']} of {summary['weeks']} weeks up")  # fmt: skip
    return 0


def main(argv: list[str] | None = None) -> int:
    from .infra import nightly

    # a step of the nightly unit that fed nothing ends here, on a server whose unit file still runs it
    retired = nightly.retired_reason(list(sys.argv[1:] if argv is None else argv), nightly.current_unit())
    if retired:
        print(retired)
        return 0
    args = build_parser().parse_args(argv)
    if args.profile:
        return _profiled(args, argv)
    return _main(args)


def _main(args) -> int:
    _yield_cpu(batch_name(args.cmd, getattr(args, "action", None)))
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s"
    )
    if args.cmd == "init":
        path = Path(args.config or "snipetech.toml")
        if path.exists() and not args.force:
            print(f"{path} exists (use --force to overwrite)", file=sys.stderr)
            return 1
        path.write_text(dump_toml(Config().to_dict()))
        print(f"wrote {path}")
        return 0
    if args.cmd == "remote":
        return _remote(args)
    cfg = Config.load(args.config)
    _batch_rpc(cfg, batch_name(args.cmd, getattr(args, "action", None)))
    if args.db:
        cfg.storage.db_path = args.db
    if args.rpc:
        cfg.rpc.http_url = args.rpc
    _apply_overrides(cfg, args)
    if args.cmd == "claims":
        return _claims(args, cfg)
    if args.cmd == "doctor" and args.settings:
        from .config import settings_drift

        print(json.dumps(settings_drift(cfg.path)))
        return 0
    if args.cmd == "doctor" and args.key:
        from .openrouter_account import read_key, words
        from .operator.budget_switch import effective_daily_usd
        from .operator.paths import OperatorPaths

        row = read_key()
        if row is None:
            print(json.dumps({"ok": None, "text": "no OpenRouter key on this machine: nothing to read"}))
            return 0
        try:
            day = float(effective_daily_usd(cfg, OperatorPaths(Path(cfg.storage.db_path).resolve().parent)))
        except Exception:  # noqa: BLE001 - the day's budget only words the answer
            day = float(cfg.operator.daily_usd)
        said = words(row, day)
        print(json.dumps(row | said))
        return 1 if said["warn"] else 0
    if args.cmd == "doctor" and args.claude:
        from .claude_ping import ping

        rows = asyncio.run(ping(cfg))
        print(json.dumps(rows))
        return 0 if all(row.get("ok") for row in rows) else 1
    if args.cmd == "config":
        if args.action == "show":
            print(dump_toml(cfg.to_dict()))
        elif args.action == "get":
            print(cfg.get(args.key))
        else:
            cfg.set(args.key, args.value)
            print(f"{args.key} = {cfg.get(args.key)}  (saved to {cfg.save()})")
        return 0
    if args.cmd == "serve":
        from .api import serve

        serve(cfg, args.host, args.port)
        return 0
    if args.cmd == "ops-serve":
        return _ops_serve(args, cfg)
    if args.cmd == "solanatracker":
        _provider_or_exit(cfg, "solanatracker")
        from .solanatracker import SolanaTracker

        stc = SolanaTracker(counter=_usage_from_cfg(cfg, "solanatracker"))
        try:
            if args.action == "leaderboard":
                rows, cursor = stc.leaderboard(days=args.days, limit=args.limit)
                out = {"traders": rows, "next_cursor": cursor}
            elif args.action == "first-buyers":
                out = stc.first_buyers(args.mint, limit=args.limit)
            elif args.action == "traders":
                out = stc.token_traders(args.mint, limit=args.limit)
            else:
                out = stc.wallet_pnl(args.wallet)
        finally:
            stc.close()
        print(json.dumps(out, indent=1, default=str))
        return 0
    if args.cmd == "discover":
        return _discover(args, cfg)
    if args.cmd == "gmgn":
        return _gmgn(args, cfg)
    if args.cmd == "tx":
        svc = Service(cfg)

        async def go():
            try:
                return await dump_transaction(svc, args.signature)
            finally:
                await svc.close()
                svc.store.close()

        print(asyncio.run(go()))
        return 0
    if args.cmd == "db" and args.action == "retain":
        from .infra import retention
        from .store import Store

        store = Store(cfg.storage.db_path)
        try:
            if args.days is not None:
                retention.ask(store, args.days if args.days > 0 else None, time.time(), "db retain")
            print(json.dumps(retention.current(store, cfg.storage.retain_days, time.time())))
        finally:
            store.close()
        return 0
    if args.cmd == "db":
        from .infra.db_repair import backfill, check, forget, reindex, salvage, swap

        act = {"check": lambda p, t: check(p), "reindex": reindex, "salvage": salvage, "swap": swap,
               "backfill": backfill, "forget": forget}[args.action]  # fmt: skip
        out = act(cfg.storage.db_path, args.table)
        if args.action in ("salvage", "swap", "backfill", "forget"):
            print(json.dumps(out))
            return 0 if "error" not in out else 1
        print(json.dumps(out))
        return 0 if out.get("ok", (out.get("after") or {}).get("ok")) else 1
    if args.cmd == "snapshot-db":
        from .infra.snapshot_db import SNAPSHOT_EVERY_SECS, UNIT_LIMIT_SECS, snapshot_db

        try:  # the unit's Nice=15 for the operator's job too, which starts at the ops service's priority
            os.nice(max(0, SNAPSHOT_NICE - os.nice(0)))
        except OSError:
            pass
        # the bare command is the timer's unit, which systemd kills after UNIT_LIMIT_SECS
        limit = args.limit_secs if args.limit_secs else (None if args.force else UNIT_LIMIT_SECS)
        every = 0.0 if args.force else SNAPSHOT_EVERY_SECS
        print(json.dumps(snapshot_db(cfg.storage.db_path, every_secs=every, limit_secs=limit)))
        return 0
    if args.cmd == "events":
        return _events(args, cfg)
    if args.cmd == "book":
        from .book.run import run_book
        from .book.switch import book_bar_reply, book_flag, book_line, book_live, book_off_reply, book_switch
        from .operator.paths import OperatorPaths

        bpaths = OperatorPaths(Path(cfg.storage.db_path).resolve().parent)
        if args.action in ("on", "off"):
            book_switch(bpaths, args.action == "on", "cli", time.time())
            # the switch is a file next to this machine's database: run it on the server (`snipetech remote --wait run
            # book on|off`) or with /book on|off in Telegram
            print(f"switch file {book_flag(bpaths)} on this machine")
            print(f"book on: {book_line(cfg, bpaths)}" if args.action == "on" else book_off_reply(cfg, bpaths))
            return 0
        if args.action == "bar":
            from .book.switch import book_bar_file

            print(f"bar file {book_bar_file(bpaths)} on this machine")
            print(book_bar_reply(cfg, bpaths, args.value, "cli", time.time()))
            return 0
        if args.action == "drop":
            if not args.value:
                raise SystemExit("book drop: give the wallet")
            from .book.copylist import COPYLIST_SOURCE
            from .book.state import record_owner_drop
            from .store import Store

            wallet, now = args.value.strip(), int(time.time())
            bpaths.ensure()
            store = Store(cfg.storage.db_path)
            try:
                if not any(c["wallet"] == wallet for c in store.candidates(limit=1_000_000)):
                    store.upsert_candidate(wallet, "owner", {}, now)  # listed if it never was
                store.set_candidate_status(wallet, "banned")  # verdict mode reads the ban
                record_owner_drop(store, wallet, now)  # copylist mode reads only the owner's drops
            finally:
                store.close()
            # copylist mode drops the wallet's whole trader (book/copylist.dropped_traders): the reply says so
            mates = (" On the copy list its trader's other wallets leave the copy list with it: no other wallet of "
                     "that trader is copied in its place.") if cfg.book.source == COPYLIST_SOURCE else ""  # fmt: skip
            print(f"{wallet[:6]}…: dropped. The book never copies it again, whatever its verdict says; its sniper is "
                  f"stopped by the book's next pass once it holds nothing.{mates}")  # fmt: skip
            return 0
        if args.action == "fresh":
            from .book.switch import book_fresh, book_fresh_file

            if not args.value:
                raise SystemExit("book fresh: give the wallet")
            book_fresh(bpaths, args.value.strip(), "cli", time.time())
            print(f"fresh-start file {book_fresh_file(bpaths)} on this machine")
            print(f"{args.value.strip()[:6]}…: live pause lifted; judged only on its trips from now")
            return 0
        if args.action == "mcap":
            from .book.switch import book_mcap, book_mcap_file, book_mcaps

            print(f"cap file {book_mcap_file(bpaths)} on this machine")
            if args.value:
                if not args.cap:
                    raise SystemExit("book mcap: not changed: give the wallet and a cap in SOL, or off")
                try:
                    value = None if args.cap.strip().lower() == "off" else float(args.cap)
                    book_mcap(bpaths, args.value.strip(), value, "cli", time.time())
                except ValueError as exc:
                    raise SystemExit(f"book mcap: not changed: {exc}") from None
            caps = book_mcaps(bpaths)
            print(
                "market-cap caps: "
                + (", ".join(f"{w[:6]}… our own fill below {v:g} SOL" for w, v in caps.items()) or "none")
            )
            return 0
        if args.action == "status":
            from .book.state import last_run_line
            from .store import Store

            st = Store(cfg.storage.db_path)
            try:
                last = last_run_line(st, time.time())
            finally:
                st.close()
            print(
                f"book: {'on' if book_live(cfg, bpaths) else 'off'}"
                + (" (halted by /stop)" if bpaths.stop_flag.exists() else "")
                + f"; {last}"
            )
            return 0
        if args.live and not book_live(cfg, bpaths):
            raise SystemExit("book: --live refused: the book is off ([book] enabled false and no /book on)")
        svc = Service(cfg)

        async def go():
            # SIGTERM (the unit's end after four minutes, systemctl stop) and Ctrl+C cancel the run, as for the watch
            # command: the run's `finally` still sends the owner its message, where the signal's default killed it
            main = asyncio.current_task()
            loop = asyncio.get_running_loop()
            for signum in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(signum, main.cancel)
            try:
                return await run_book(svc, cfg, time.time(), dry=(False if args.live else None))
            except asyncio.CancelledError:
                return {"dry": True, "cut_off": "the run was cut off by a signal before it ended"}
            finally:
                await svc.close()
                svc.store.close()

        out = asyncio.run(go())
        print(json.dumps(out, indent=1, default=str))
        return 1 if out.get("cut_off") else 0
    if args.cmd == "strategist":
        from .strategist.run import run_strategist

        svc = Service(cfg)

        async def go():
            try:
                return await run_strategist(svc, cfg, time.time(), dry_run=args.dry_run, force=args.force)
            finally:
                await svc.close()
                svc.store.close()

        print(json.dumps(asyncio.run(go()), indent=1, default=str))
        return 0
    if args.cmd == "measure":
        return _measure(args, cfg)
    if args.cmd == "exitrun":
        from .exitrun.run import log_path, run_shadow, shadow_report

        svc = Service(cfg)
        try:
            if args.action == "report":
                out = shadow_report(svc.store, cfg.operator.wallet, log_path(cfg))
            else:
                out = asyncio.run(run_shadow(cfg, svc, args.minutes))
        finally:
            svc.store.close()
        print(json.dumps(out, indent=1, default=str))
        return 0
    if args.cmd == "fomo-wallets":
        from .analysis.fomo_wallets import fomo_wallets

        svc = Service(cfg)
        try:
            rows = fomo_wallets(svc.tape_store, time.time(), days=args.days, min_buys=args.min_buys)
            labelled, kept = [], []
            for r in rows[: max(0, args.label)]:
                # a wallet named otherwise (a KOL, the owner's tracked list) keeps its name and goes to qualify too
                if svc.store.set_label_unless_named(r["wallet"], f"fomo {r['buys']} buys {r['buy_sol']:g} SOL", "cand",
                                                    "fomo"):  # fmt: skip
                    labelled.append(r["wallet"])
                else:
                    kept.append({"wallet": r["wallet"], "kind": svc.store.label_kind(r["wallet"])})
                svc.store.upsert_candidate(r["wallet"], "fomo", r, int(time.time()))  # qualify's queue
        finally:
            svc.store.close()
        out = {"days": args.days, "wallets": len(rows), "top": rows[:50], "labelled": labelled, "kept": kept}
        print(json.dumps(out, indent=1) if args.json else "\n".join(
            f"{r['wallet']}  {r['buys']} buys  {r['buy_sol']:g} SOL  {r['coins']} coins" for r in rows[:50])
            or "no FOMO wallet with enough buys")  # fmt: skip
        return 0
    if args.cmd == "place-bids":
        from .analysis.lab import label_groups
        from .analysis.place_bids import place_bids

        svc = Service(cfg)
        try:
            if args.model_check:  # the fills from the live database, the blocks from the tape copy
                from .analysis.place_bids import model_check

                out = model_check(svc.store, svc.tape_store, cfg, time.time())
                print(json.dumps(out, indent=1) if args.json else R.render_model_check(out))
                return 0
            # the trades from the hourly copy, the wallet groups and names from the live database (the copy has none
            # of the labels written since it was taken)
            out = place_bids(svc.tape_store, cfg, time.time(), trigger=args.trigger, hours=args.hours, each=args.each,
                             wallets=args.wallet or None, top=args.top, kols=label_groups(svc.store),
                             labels=svc.store.labels())  # fmt: skip
        except ValueError as exc:
            print(f"place-bids: {exc}", file=sys.stderr)
            return 2
        finally:
            svc.store.close()
        print(json.dumps(out, indent=1) if args.json else R.render_place_bids(out))
        return 0
    if args.cmd == "tips" and (args.accounts or args.sample is not None):
        return _tip_accounts(args, cfg)
    if args.cmd == "tips":
        from .analysis import tips as T
        from .analysis.lab import label_groups

        svc = Service(cfg)
        client = asked = None
        try:
            if args.gmgn:
                from . import gmgn

                try:
                    client = gmgn.Gmgn(rate=cfg.gmgn.weight_per_sec, counter=_gmgn_mark(lambda: svc.store))
                except gmgn.GmgnError as exc:
                    asked = {"error": str(exc)}
            # the trades from the hourly copy; the groups, the names and what GMGN said from the live database
            out = T.tips(svc.tape_store, cfg, time.time(), group=args.group, wallets=args.wallet or None,
                         hours=_tips_hours(args), top=args.top, kols=label_groups(svc.store), labels=svc.store.labels(),
                         gmgn=client, live=svc.store, max_lookups=args.lookups)  # fmt: skip
            if asked:
                out["gmgn"] = asked
        except ValueError as exc:
            print(f"tips: {exc}", file=sys.stderr)
            return 2
        finally:
            if client is not None:
                client.close()
            svc.store.close()
        print(json.dumps(out, indent=1) if args.json else T.render(out))
        return 0
    if args.cmd == "landing":
        return _landing(args, cfg)
    if args.cmd == "playbook":
        from .analysis.playbook import playbook

        svc = Service(cfg)
        try:
            out = playbook(svc.tape_store, args.wallet, time.time(), hours=args.hours, top=args.top)
        finally:
            svc.store.close()
        if args.json:
            print(json.dumps(out, indent=1))
            return 0
        print(f"{out['wallet']}: {out['coins']} coins in {out['hours']:g} h")
        for r in out["entries"]:
            print(f"  {r['kind']}: {r['n']} ({r['share']:.0%})  net {r['net_sol']:+.2f} SOL  win {r['win']}  "
                  f"buys {r['buy_sol']['p50']} SOL  first sell after {(r['slots_to_first_sell'] or {}).get('p50')} "
                  f"slots  bid {(r['bid_sol'] or {}).get('p50')}")  # fmt: skip
        for t in out["triggers"][:20]:
            print(f"  follows {t['wallet']} ({t['label'] or 'no label'}): {t['coins']} coins, "
                  f"{t['followed_share']} of that wallet's {t['its_coins']}")  # fmt: skip
        return 0
    if args.cmd == "sends":
        from .analysis import sends as sends_mod

        svc = Service(cfg)

        async def go_sends():
            try:
                leaders = list(args.leader)
                if not leaders:  # the wallets its first buys followed most
                    from .analysis.playbook import playbook

                    pb = playbook(svc.tape_store, args.wallet, time.time(), hours=args.hours, top=5)
                    leaders = [str(t["wallet"]) for t in pb.get("triggers") or [] if int(t.get("coins") or 0) >= 3][:5]
                return await sends_mod.sends(svc.store, svc.tape_store, svc.rpc, args.wallet, leaders, time.time(),
                                             hours=args.hours, min_sol=args.min_sol, max_credits=args.max_credits,
                                             validators=args.validators, over_month=args.over_month)  # fmt: skip
            finally:
                await svc.close()
                svc.store.close()

        try:
            out = asyncio.run(go_sends())
        except sends_mod.OverMonth as exc:  # more than the month has left: said, nothing read
            print(f"sends: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(out, indent=1))
            return 0
        print(f"{out['wallet']}: {out['verdict']}")
        for lead, row in (out.get("per_leader") or {}).items():
            print(f"  behind {lead}: {row}")
        return 0
    if args.cmd == "route":
        if not args.leader:
            raise SystemExit("route: give the wallets whose first buys to read (--leader WALLET, repeatable)")
        from .analysis import route as route_mod

        svc = Service(cfg)

        async def go_route():
            try:
                async with httpx.AsyncClient(timeout=20, headers={"Accept": "application/json"}) as http:
                    explorer = route_mod.Explorer(http, max_requests=args.max_requests)
                    return await route_mod.route(svc.tape_store, explorer, list(args.leader), time.time(),
                                                 hours=args.hours, min_sol=args.min_sol, places=args.places,
                                                 max_moments=args.max_moments)  # fmt: skip
            finally:
                await svc.close()
                svc.store.close()

        out = asyncio.run(go_route())
        if args.json:
            print(json.dumps(out, indent=1))
            return 0
        print(out["verdict"])
        for lead, row in (out.get("by_leader") or {}).items():
            print(f"  behind {lead}: {row}")
        for title, key in (("inside the leader's bundle", "backrunners"), ("in a bundle of their own", "own_bundle"),
                           ("closest, outside Jito", "outside")):  # fmt: skip
            if out.get(key):
                print(f"  {title}: " + ", ".join(f"{r['wallet'][:6]}… {r['n']}" for r in out[key]))
        return 0
    if args.cmd == "history":
        return _history(args, cfg)
    if args.cmd == "copylist":
        return _copylist(args, cfg)
    if args.cmd == "launch-tools":
        from .analysis.launch_tools import coin_marks, launch_tools

        svc = Service(cfg)

        async def scan():
            try:
                if args.mint:
                    return await coin_marks(svc.rpc, svc.tape_store, args.mint)
                return await launch_tools(svc.rpc, svc.tape_store, time.time(), hours=args.hours,
                                          max_launches=args.max, min_launches=args.min_launches, mark=args.mark,
                                          marks_store=svc.store, funding_of=args.funding_of,
                                          min_block_sol=args.block_sol_min)  # fmt: skip
            finally:
                await svc.close()
                svc.store.close()

        out = asyncio.run(scan())
        if args.json:
            print(json.dumps(out, indent=1))
            return 0
        if args.mint:
            for c in out["coins"]:
                print(f"{c['mint']} {c['symbol'] or '?'}: {', '.join(c['marks']) or c['error'] or 'no mark'}")
            print(f"shared: {', '.join(out['shared']) or 'none'}")
            return 0
        print(f"{out['launches']} launches read of {out['window_launches']} in {out['hours']:g} h; all: "
              f"{out['all']['reached_30']:.1%} reached 30 SOL")  # fmt: skip
        for r in out["marks"]:
            print(f"  {r['mark']}: {r['launches']} launches, {r['creators']} creators, {r['reached_30']:.0%} reached "
                  f"30 SOL, {r['graduated']:.0%} graduated, median peak {r['peak_sol']} SOL, +5 s {r['ret_13']} %")  # fmt: skip
        for key, rows in (out.get("split") or {"by": {}})["by"].items():
            for r in rows:
                print(f"  {args.mark} {key} {r['bucket']}: {r['launches']} launches, {r['reached_30']:.0%} reached 30 "
                      f"SOL, +5 s {r['ret_13']} %, +60 s {r['ret_150']} %")  # fmt: skip
        return 0
    if args.cmd == "copy-context":
        from .analysis.context import copy_context

        svc = Service(cfg)
        try:
            # the hurdle a return must clear: a copy of the book's size, at what a transaction costs live
            hurdle, parts = _copy_hurdle(cfg, svc.store)
            out = copy_context(
                svc.tape_store, time.time(), hours=args.hours, entry_slots=args.entry_slots, min_sol=args.min_sol,
                behind_leader=args.behind_leader, by_entity=args.by_entity, fee_pct=hurdle,
                any_buyer=args.any_buyer, taken_by=tuple(w.strip() for w in args.taken_by.split(",") if w.strip()),
                horizons=tuple(int(h) for h in args.horizons.split(",") if h.strip()),
                kinds=tuple(k.strip() for k in args.groups.split(",") if k.strip()),
            )  # fmt: skip
        finally:
            svc.store.close()
        out["costs"] = parts
        if args.json:
            print(json.dumps(out, indent=1))
            return 0
        print(f"{out['events']} buys of known wallets in {out['coins']} coins, entered {out['entry']}; "
              f"returns in % before {hurdle:.1f} % of costs on a {parts['buy_sol']:g} SOL copy "
              f"({parts['pump_fees_pct']:g} % pump.fun fees, {parts['tx_pct']:.1f} % for two transactions at "
              f"{parts['per_tx_sol']:g} SOL)")  # fmt: skip
        for name, rows in out["by"].items():
            print(f"\n{name}")
            for r in rows:
                print("  " + "  ".join(f"{k} {v}" for k, v in r.items()))
        return 0
    if args.cmd in ("winners", "leaders-of"):
        from .analysis.winners import leaders_of, winners_report, worth_judging

        svc = Service(cfg)
        try:
            if args.cmd == "winners" and args.snipers:
                from .analysis import launch_snipers

                # the trades from the hourly copy; the names, the creators' payments and the labels written from the
                # live database
                out = launch_snipers.launch_snipers(
                    svc.tape_store, time.time(), hours=args.hours, max_slots=args.snipe_slots,
                    min_snipes=args.min_snipes, top=args.top, labels=svc.store.label_kinds(), links=svc.store,
                    proven=not args.unproven, confidence=cfg.verdict.confidence,
                    samples=cfg.verdict.bootstrap_samples)  # fmt: skip
                out |= launch_snipers.label_snipers(svc.store, out["wallets"], args.label, relabel=args.relabel)
                text = launch_snipers.render(out)
            elif args.cmd == "winners":
                # the trades from the hourly copy, the names from the live database (the copy has none of the labels
                # written since it was taken)
                names = svc.store.label_kinds()
                out = winners_report(svc.tape_store, time.time(), hours=args.hours, min_trips=args.min_trips,
                                     top=args.top, min_sol_per_day=args.min_sol_per_day, kind=args.kind, labels=names,
                                     snipe_secs=args.snipe_secs, confidence=cfg.verdict.confidence)  # fmt: skip
                # a wallet with a name of another kind (a KOL, the owner's list) keeps it: it is judged already
                fresh = [
                    r for r in out["wallets"] if worth_judging(r) and names.get(r["wallet"], ("cand",))[0] == "cand"
                ]
                out["labelled"] = []
                for r in fresh[: max(0, args.label)]:
                    svc.store.set_label(r["wallet"], f"winner {r['kind']} {r['pnl_sol']:+.0f} SOL/{r['trips']}", "cand",
                                        "winners")  # fmt: skip
                    svc.store.upsert_candidate(r["wallet"], "winners", r, int(time.time()))  # qualify's queue
                    out["labelled"].append(r["wallet"])
                text = R.render_winners(out)
            else:
                rows = leaders_of(svc.tape_store, args.wallet, time.time(), hours=args.hours, max_slots=args.max_slots,
                                  after_slots=args.after_slots)  # fmt: skip
                out = {"wallet": args.wallet, "hours": args.hours, "leaders": rows}
                text = "\n".join(f"{r['wallet']}  led {r['coins']} coins  {r['median_slots_behind']} slots / "
                                 f"{r['median_trades_behind']} trades behind  gap {r['median_price_gap_pct']} %"
                                 for r in rows) or "no wallet bought before it"  # fmt: skip
        finally:
            svc.store.close()
        print(json.dumps(out, indent=1) if args.json else text)
        return 0
    if args.cmd == "dip-buys":
        from .analysis.dip_buys import TOP, dip_buys
        from .qualify.run import lab_tx_cost_info

        svc = Service(cfg)
        try:
            cost = lab_tx_cost_info(svc.store, cfg)  # the measured cost of a transaction, as the labs charge it
            buy = float(args.buy if args.buy is not None else cfg.book.fill_min_sol)
            out = dip_buys(svc.tape_store, time.time(), hours=args.hours, min_peak_sol=args.min_peak_sol,
                           min_buyers=args.min_buyers, fall=args.fall, within=args.within, behind=args.behind,
                           buy_sol=buy, per_tx_sol=cost["per_tx_sol"], min_n=args.min_n, rebound=args.rebound,
                           rebound_within=args.rebound_within)  # fmt: skip
        finally:
            svc.store.close()
        rows = out.pop("rows")
        first = str(out["horizons_secs"][0]) if out["horizons_secs"] else ""
        ranked = sorted(rows, key=lambda r: -r["pnl"][first]) if first else []
        out |= {"per_tx_source": cost["per_tx_source"], "best": ranked[:TOP], "worst": ranked[-TOP:][::-1]}
        if args.json:
            print(json.dumps(out, indent=1))
        else:
            print(f"{out['events']} hot falls in {out['hours']:g} h ({out['hot_coins']} coins past the level), "
                  f"{buy:g} SOL a buy, landing {out['landing']}")  # fmt: skip
            for k, st in out["all"].items():
                print(f"  sold after {k} s: n {st['n']}  mean {st['mean_sol']:+.4f}  lower {st['lower_sol']:+.4f}  "
                      f"win {st['win_rate']:.0%}  five best made {st['top5_share']:.0%} of what was won")  # fmt: skip
        return 0
    if args.cmd == "early-leaders":
        from .analysis.early_leaders import early_leaders

        svc = Service(cfg)
        try:
            # a copy of the book's size: pump.fun's fee both ways and two transactions at their measured cost (until
            # 11 Nov a flat 0.009 SOL: the transactions, nothing for pump.fun's 0.005)
            hurdle, tx = _copy_hurdle(cfg, svc.store)
            buy = tx["buy_sol"]
            cost = buy * hurdle / 100.0
            rows = early_leaders(svc.tape_store, time.time(), hours=args.hours, min_n=args.min_n,
                                 max_slots=args.max_slots, min_sol=args.min_sol, buy_sol=buy, cost=cost)  # fmt: skip
            labelled, kept = [], []
            for r in [r for r in rows if r["lower_sol"] > 0][: max(0, args.label)]:
                # a wallet named otherwise (the owner's tracked list, a KOL) keeps its name and goes to qualify too
                if svc.store.set_label_unless_named(
                    r["wallet"], f"early-leader n{r['n']} {r['mean_sol']:+.4f}", "cand", "early-leaders"
                ):
                    labelled.append(r["wallet"])
                else:
                    kept.append({"wallet": r["wallet"], "kind": svc.store.label_kind(r["wallet"])})
                svc.store.upsert_candidate(r["wallet"], "early-leaders", r, int(time.time()))  # qualify's queue
        finally:
            svc.store.close()
        out = {"hours": args.hours, "min_n": args.min_n, "buy_sol": buy, "cost_sol": cost,
               "per_tx_source": tx["per_tx_source"], "wallets": rows, "labelled": labelled, "kept": kept}  # fmt: skip
        print(json.dumps(out, indent=1) if args.json else "\n".join(
            f"{r['wallet']}  n {r['n']}  mean {r['mean_sol']:+.4f}  lower {r['lower_sol']:+.4f}  win {r['win_rate']:.0%}"
            for r in rows) or "no wallet has enough early buys")  # fmt: skip
        return 0
    if args.cmd == "research":
        from .operator.research import research_cli

        return research_cli(args, cfg)
    if args.cmd == "stopped-wallets":
        from .qualify.stopped import GROUPS, stopped_wallets_cli

        out = stopped_wallets_cli(cfg, args.max, Path(cfg.storage.db_path).resolve().parent / "jobs",
                                  landing=args.landing)  # fmt: skip
        if args.json:
            print(json.dumps(out, indent=1, default=str))
            return 0
        if out.get("deferred"):
            print(out["reason"])
            return 0
        print(f"{out['wallets']} wallets at {out['landing']}, {out['per_tx_sol']:g} SOL a transaction "
              f"({out['per_tx_source']}); copies since each wallet's first such verdict")  # fmt: skip
        for g in GROUPS:
            st = out["groups"].get(g)
            if not st:
                continue
            if not st["copies"]:
                print(f"  {g}: {st['wallets']} wallets, no copy since")
                continue
            print(f"  {g}: {st['wallets']} wallets, {st['copies']} copies since  mean {st['mean_sol']:+.4f}  "
                  f"lower {st['lower_sol']:+.4f}  win {st['win_rate']:.0%}  {st['wallets_up']} of "
                  f"{st['wallets_judged']} wallets up  (at the verdict: {st['at_verdict_mean_sol']:+.4f})")  # fmt: skip
        return 0
    if args.cmd == "forward-tally":
        from .qualify.tally import SINCE_DEFAULT, tally
        from .store import Store

        st = Store(cfg.storage.db_path)
        try:
            out = tally(st, SINCE_DEFAULT if args.since is None else args.since, time.time())
        finally:
            st.close()
        if args.json:
            print(json.dumps(out, indent=1))
            return 0
        print(out["verdict"])
        for r in out["actors"]:
            print(f"  {r['wallet'][:8]}… ({len(r['members'])} wallet(s)): {r['n']} copies {r['sum_sol']:+.4f} SOL, "
                  f"{r['wins']} up; now {r['latest_status']}{', cold' if r['cold'] else ''}")  # fmt: skip
        return 0
    if args.cmd == "qualify" and args.action == "due":
        from .store import Store

        st = Store(cfg.storage.db_path)
        try:
            print(json.dumps({"due": st.review_now(args.wallets, time.time()), "asked": len(args.wallets)}))
        finally:
            st.close()
        return 0
    if args.cmd == "qualify":
        from .qualify.run import run_qualify_cli

        out = run_qualify_cli(cfg, args.max, Path(cfg.storage.db_path).resolve().parent / "jobs", early=args.early)
        print(json.dumps(out, indent=1, default=str))
        return 0
    if args.cmd == "vybe":
        from .vybe import Vybe

        vy = Vybe(counter=_usage_from_cfg(cfg, "vybe"))
        try:
            fn = vy.top_traders_raw if args.raw else vy.top_traders
            out = fn(resolution=args.resolution, limit=args.limit, sort=args.sort)
        finally:
            vy.close()
        print(json.dumps(out, indent=1, default=str))
        return 0
    if args.cmd == "birdeye":
        _provider_or_exit(cfg, "birdeye")
        from .birdeye import Birdeye

        be = Birdeye(counter=_usage_from_cfg(cfg, "birdeye"))
        try:
            if args.action == "credits":
                out = be.credits()
            elif args.action == "gainers":
                out = (
                    be.gainers_raw(args.period, args.sort, limit=args.limit)
                    if args.raw
                    else be.gainers(args.period, args.sort, limit=args.limit)
                )
            elif args.action == "top":
                out = be.top_traders(args.mint, time_frame=args.frame, limit=min(10, args.limit))
            else:
                out = be.wallet_pnl(args.wallet, "30d")
        finally:
            be.close()
        print(json.dumps(out, indent=1, default=str))
        return 0
    if args.cmd == "operate":
        import subprocess

        from .operator import autotest, budget_switch, oktech_answers, risk_guard
        from .operator.run import operate, telegram_setup_cli

        if args.action == "oktech" or args.dev_max_zero is not None or args.oktech_words is not None:  # first: it
            # refuses another switch's values
            return oktech_answers.oktech_cli(cfg, args)
        if args.action == "idea":
            from .operator.learning import upsert_idea_detail
            from .operator.paths import OperatorPaths as _Paths

            keys = ("id", "status", "title", "why", "test", "expected", "kind", "priority", "role", "result")
            fields = {k: getattr(args, f"idea_{k}") for k in keys}
            fields = {k: v for k, v in fields.items() if v is not None}
            try:
                done = upsert_idea_detail(_Paths(Path(cfg.storage.db_path).resolve().parent).ensure(), fields,
                                          source="cloud")  # fmt: skip
            except ValueError as exc:
                raise SystemExit(f"operate idea: not added: {exc}") from None
            idea = done["idea"]  # "cut": each text that was over its cap, with how long it was (it is cut and kept)
            gone = [i.get("id") for i in done["dropped"]]  # the settled ideas the full file pushed into the archive
            print(json.dumps({"id": idea.get("id"), "title": idea.get("title"), "status": idea.get("status")}
                             | ({"cut": done["cut"]} if done["cut"] else {})
                             | ({"archived": gone} if gone else {})))  # fmt: skip
            return 0
        if args.action == "agent":  # one turn of a research agent (operator/roles.py), run further down
            from .operator import roles

            if args.switch is not None:  # on or off by the file, without a deploy
                from .operator.paths import OperatorPaths

                try:
                    out = roles.switch(OperatorPaths(Path(cfg.storage.db_path).resolve().parent), args.switch)
                except ValueError as exc:
                    raise SystemExit(f"operate agent: {exc}") from None
                print(json.dumps(out))
                return 0
            if args.idea_role not in roles.ROLES:
                raise SystemExit(f"operate agent: --role is one of {', '.join(roles.ROLES)}")
        if args.action == "risk" or any(v is not None for v in (args.day_stop, args.risk_floor)):
            return risk_guard.risk_cli(cfg, args)
        if (
            args.action == "autotest"
            or args.autotest_on
            or args.autotest_off
            or any(getattr(args, k) is not None for k in ("approved", "autotest_wallet", *autotest.FIELDS))
        ):
            return autotest.autotest_cli(cfg, args)
        if (
            args.action == "budget"
            or args.budget_default
            or any(v is not None for v in (args.daily_usd, args.turn_usd, args.tool_calls, args.analyst_every_h))
            or args.wake_table is not None
        ):
            return budget_switch.budget_cli(cfg, args)
        if args.telegram_setup:
            return telegram_setup_cli(cfg)
        if args.commands:
            from .operator.run import commands_pass

            svc = Service(cfg)

            async def go_commands():
                try:
                    return await commands_pass(cfg, svc)
                finally:
                    await svc.close()
                    svc.store.close()

            return asyncio.run(go_commands())
        if args.expect:
            from .operator.gate import write_expected

            print(json.dumps(write_expected(cfg, args.expect)))
            return 0
        repo = Path(args.repo or Path(__file__).resolve().parents[2])
        branch = args.branch or subprocess.run(["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
                                               capture_output=True, text=True).stdout.strip() or "main"  # fmt: skip
        svc = Service(cfg)
        try:
            if args.action == "agent":  # nothing while the agents are off; exit 1 only when a turn failed
                out = asyncio.run(roles.run_role(cfg, svc, args.idea_role, repo=repo, branch=branch,
                                                 dry_run=args.dry_run))  # fmt: skip
                print(json.dumps(out, default=str))
                return 1 if out.get("failed") else 0
            return asyncio.run(operate(cfg, svc, analyst=args.analyst, dry_run=args.dry_run, repo=repo, branch=branch))
        finally:
            svc.store.close()
    if args.cmd == "vanity":
        from .vanity import grind

        out = args.out or str(Path(cfg.storage.db_path).resolve().parent / ".wallets")
        r = grind(args.starts_with, args.ends_with, not args.exact_case, max(1, args.workers), out,
                  progress=lambda m: print(m, flush=True))  # fmt: skip
        print(f"\nfound {r['address']} after {r['keys_tried']:,} keys in {r['secs'] / 60:.1f} min")
        print(f"private key saved to {r['file']} (readable only by root and the snipetech user).")
        print(f"on the server: sudo cat {r['file']}   then import it, then: sudo rm {r['file']}")
        return 0
    if args.cmd == "agent":
        from .agent.runner import run_agent

        return asyncio.run(run_agent(cfg, args.prompt))
    try:
        return asyncio.run(_run(args, cfg))
    except KeyboardInterrupt:
        return 130
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OktechError as exc:
        hint = " — check OKS_KEY (a key from OKTech's Sniper API settings)" if exc.status in (401, 403) else ""
        print(f"OKTech: {exc}{hint}", file=sys.stderr)
        return 4
    except (httpx.HTTPError, RpcError) as exc:
        print(
            f"RPC error: {exc}\nEverything fetched so far is saved; re-run to resume. For speed and reliability use a "
            "paid RPC (export HELIUS_API_KEY=... or SNIPETECH_RPC_URL=...) or lower rpc.max_rps.",
            file=sys.stderr,
        )
        return 3
