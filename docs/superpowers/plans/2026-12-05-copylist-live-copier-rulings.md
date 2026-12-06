# The live copier: every decision made while building it (5-6 Dec 2026)

The live copier (`[book] source = "copylist"`: the book trades the daily copy list, one OKTech sniper per listed
trader; plan `2026-12-05-copylist-live-copier.md` in this folder, spec
`docs/superpowers/specs/2026-12-05-copy-list-design.md`, "The live copier (second plan)") was built task by task by
helpers on 5 and 6 Dec. Each task was reviewed, then the whole branch once, then one round of fixes and one check of
those fixes. Where the plan or the spec left something open, or was wrong, the session that ran the build decided and
wrote it down. This page lists all of those decisions, grouped by task and in the order they were made, each with what
it costs if it is wrong. The code and its tests carry them; this page says why. Nothing here has run: no server runs
this code yet.

## Before the first task (conflicts between the plan's tasks)

1. The copier's arm (`copylist`) is kept out of the arms verdict mode hands out, and out of the arm notes, from Task 1
   on, so each task leaves verdict mode as it was. If wrong: none; Task 2 would have done it.
2. The copier's arm is kept out of the landing the qualify lab reads (measure/run.py): the copy list's bid is not the
   verdict copies' bid. If wrong: one line to revert.
3. The agents' book line names the copier's arm only in copylist mode and says what is booked (the copy list or the
   verdicts); Task 1 took its first half, Task 3 the rest. If wrong: a line.
4. Tests compare bids and fills with `pytest.approx`, because the sent bid is split by subtraction. If wrong: none.
5. Task 4 imports the arm's name (`COPYLIST_ARM`) rather than writing `'copylist'`. If wrong: none.

A note made here, that removing an arm breaks the measure stage, was wrong (found at the final review): the measure
stage returns no arm for one it does not know. The arm is retired, never deleted, either way.

## Task 1: the book's reading of the copy list

6. Tests the helper wrote after its code were not redone; the task review checked that each fails against a plausible
   bug. Older lint findings in measure/run.py were left alone. If wrong: a weak test, which the final review could still
   catch.

## Task 2: the plan trades the list

7. With no copy list fill set, a sniper is stopped with the reason "no copy list fill is set", and only while the wallet
   holds nothing. If wrong: two lines.
8. Copylist mode writes no notes about the verdict arms, which it never uses. If wrong: one note line.
9. One sniper per trader across two days. The run reads today's list and, for links only, yesterday's: a trader's
   wallets are joined by the same trader id on either day, or by a wallet listed on both days, so a trader whose chosen
   wallet changed overnight is not copied twice while the old wallet's sniper still runs. In copylist mode these links
   are the list's alone; the qualify lab's links between wallets are not mixed in. Nothing older than yesterday is read.
   If wrong: one more file read a run; a trader whose id changes with no wallet in common can still get a second sniper
   for a day (the architecture's gaps say so).
10. Until Task 3, a copylist create's exit would have gone out under the lab's name: no change, because Task 3 sends the
    list's exit and nothing was deployed between tasks. If wrong: none.
11. After the owner switches the source, a stopped sniper of the other mode that never bought is replaced on the new
    terms while the wallet holds nothing, never restarted on the old ones; with a coin held, or holdings unread, it is
    started as before. If wrong: a few lines; the alternative was up to 1-3 buys on the old terms after a switch.
12. A pause records which mode wrote it and holds only in that mode; a pause in one mode replaces the other mode's
    record for the wallet. Otherwise a copylist pause, dated by its day (20261205), would hold a verdict wallet out
    until a lab version above that number, that is for good. In copylist mode the pause line says the next day's list
    lifts it. If wrong: one field in a record.

## Task 3: the book run

13. A first ruling, that a banned wallet takes its whole trader out in copylist mode, was replaced by 17 before the
    review.
14. A list file that exists but is not a list (an empty or `null` file included) counts as unreadable, and nothing is
    traded. If wrong: one line.
15. The list's notes go to the owner once a day, in the run's one message while live; an exit OKTech cannot be sent
    gives one line a day, not one per wallet. If wrong: a line.
16. The helper's extra note texts and its held pages were accepted; wording the owner reads was fixed where it took a
    few lines. If wrong: wording.
17. In copylist mode only the owner's own drops take a trader out (all of its wallets), not discovery's automatic bans
    (bots, exchanges, protocol wallets). `book drop` writes the wallet into its own owner-drop record, which copylist
    mode reads; "banned" keeps its meaning in verdict mode. The paper scored the list as it is, bots included. If wrong:
    a wallet discovery flags is copied, as the paper assumed. A drop made before this change would not count (none
    exists: the old server's database is gone); a database restored from before 5 Dec needs each drop made again.
18. A copy list floor (`[book] copylist_min_leader_sol`, the smallest leader buy copied) that is not a positive number
    books nobody, as an unset fill does, and the reason names the missing setting. A floor of 0 would otherwise go to
    OKTech as minSol 0 and copy every dust buy, which the paper never scored. If wrong: a few lines; an owner who wants
    every buy copied sets a tiny positive floor.
19. `book.live_kill_n` (the live trips after which a losing wallet is paused) stays tunable by the strategist, 5 to 15,
    in copylist mode too. If wrong: a losing listed wallet runs up to 10 more 0.2 SOL trips before its pause.
20. The fee overlay can lower how far measured sells raise a copy sniper's sell tip, the copier's included: no change
    (older than this build, never below the owner's sell tip, never raises a fee). If wrong: a sale's tip is raised less
    than the measured sells would raise it.
21. `book.send_count` is not in the strategist's default bounds; adding it is the owner's own config edit. If wrong:
    none.
22. The digest's book line says why the book trades nobody ("on but not trading: <reason>") instead of "copying 2
    wallet(s)". If wrong: a few lines to revert.

## Task 4: the landing verdict

23. Task 4 was started while Task 3's last check ran: it builds only on Task 1's arm name and touches other files. Its
    open points were decided in the dispatch: buys are ordered by time, slot, place in the slot and signature; no
    copier buy yet reads as waiting with 0 fills (exit 0); `--day` is refused with `landing` (exit 2), as with `daily`;
    a failed send is not a buy; the plain output gives the verdict, the counts and one line per judged buy. If wrong: a
    wait.

## Task 5: the record

24. The helper's choices in the record were accepted: the owner-drop record dated by its commit (5 Dec, 23:52 UTC), the
    recipe's heading in the file's own pattern, "about 301 copies a day" with its source, "halts after 10 buys" as
    approximate, and the facts it added, kept for the review to check against the code (two were wrong and corrected by
    25 and 26). If wrong: wording.
25. The landing test is switched on only with `/book on` or `snipetech remote --wait run book on`; `[book] enabled`
    stays false in the file, because the off commands only remove the switch file and could not end a test started
    there. Whoever started the test switches it off. If wrong: none in money; one route fewer.
26. The test starts only on a list whose window shows 7 days found and none missing; a partial day (at most an hour of
    holes) counts as found and is named in the entry, because the test judges landing only. Later also in code (32).
    If wrong: a list chosen with up to an hour missing on some days; the landing it measures is still real.
27. The owner's one root paste also sets `[operator] wallet`, the sniper wallet's public key: a fresh install leaves it
    empty, and neither the book nor the measure stage runs without it. If wrong: one line to remove.
28. The recipe checks before the start that OKTech's snipers buy from the wallet `[operator] wallet` names. Corrected at
    the final review: an empty `[oktech] wallet` makes the book ask OKTech for its wallet named `SNIPER` (not "the
    default wallet"), and the risk is a stop that strands a coin, not a retire. Later also in code (34). If wrong: one
    more check for whoever starts the test.

## The whole-branch review and its fixes

29. One round of fixes took both important findings, the three questions the build had left for the review, a shutdown
    handler, and the small points worth doing before a server; the rest waits (below). The owner wants the bot to run
    unattended and no server exists yet, so the guards go in before the code is ever used. If wrong: a larger round of
    fixes to check.
30. At most 40 traders (was 80): OKTech runs at most 40 snipers a key at once, of the 200 tasks it keeps; the spec's 80
    read the 200 as running snipers. `[oktech] max_snipers` keeps its value (the older sync's cap) with a corrected
    comment. Measured on the repo's paper over the 18 whole days, at 1 SOL: the best 40 by list mean make +23.15 SOL a
    day against +23.31 for every listed trader, worst day +11.40 for both
    (docs/research/2026-12-05-copy-list-holdout.md, "The copier trades the best 40 traders"). If wrong: about 0.2 SOL a
    day on paper.
31. The fixes' values, where the review left the choice open:
    - a run makes at most 18 snipers (OKTech takes 20 creates a minute) and begins none 60 s after its first, best
      first; the rest wait five minutes for the next run;
    - a run stopped by its 4-minute limit, or by hand, still sends its message;
    - a buy's arm is the arm of the sniper that copied it, when the snipers following that leader at the buy name one
      arm between them and the fee fits it; otherwise the fee rule, as before (an untipped buy of the copier's had been
      filed under control);
    - a wallet's live mean is divided by the fill before it is ranked against the list's means (per 1 SOL); the live
      record holds no buy sizes, so the mean is divided, not each trip;
    - a list file is refused when its day is not the day in its name, or when a wallet's `copies` is not a number;
    - a floor that rounds to 0 at OKTech's three decimals counts as unset;
    - the drop's reply says the trader's other wallets leave the list too.
    If wrong: each is a few lines.
32. The copier trades a list only when its window holds at least 7 found days (the rule's whole window if shorter;
    `[book] copylist_min_window_days`, owner-only); a partial day counts as found, a list that does not say its window
    counts as short, and the owner is told once a day. The paper scored only whole 7-day windows. If wrong: one lost day
    pauses the copier for up to 7 days, unless the owner pastes a lower number or the day is rebuilt from bought files.
33. The test ends itself: `[book] copylist_stop_after_buys` (0 = never, owner-only; the test's paste sets 10). The first
    run that finds that many buys of ours since the switch-on switches the book off, stops its snipers once the wallet
    holds nothing, and tells the owner once. With `[book] enabled = true` it cannot, and a note says so. If wrong: the
    test ends a buy or two late (38); the day stop bounds the loss.
34. The book checks that OKTech has a wallet named `[oktech] wallet` (empty: `SNIPER`) before any create, start, retire
    or stop; without it, or with an answer it cannot read, it makes, starts and stops nothing and tells the owner once a
    day. It checks the name only: no recorded OKTech answer gives an address, so the owner's check of the address stays
    (docs/oktech-playbook.md, question 42). If wrong: a `SNIPER` wallet with another address passes (the owner's check
    covers it), and while the name is missing a running sniper is not stopped (each is capped at 3 buys).
35. To give up the copier, set `source` back to `verdicts`; retiring the arm does nothing in copylist mode. Docs only.
    If wrong: one line.

## The check of the fixes (6 Dec, about 03:50): five small points, decided without a second round of fixes

36. A failed create counts toward the 18, and the "N wait" line goes out on every run that leaves creates waiting: if
    OKTech refused every new sniper while more than 18 were wanted, the owner would get that line every 5 minutes, and
    its reason hides the refusals. Left for later: counting attempts is right for OKTech's limit, and the state costs
    noise, not SOL. If wrong: a Telegram line every 5 minutes until `/book off` or a fix.
37. `/book status` counts the creates the plan wanted (40) where the run made 18. Left for later. If wrong: a wrong
    count on the first runs of a new list.
38. The recipe's "the test ends itself at its 10th buy": the book reads the count once a run, so buys between runs, and
    buys by snipers kept while the wallet holds a coin (up to 3 each), come on top. Left to the test's entry in
    docs/live-recipe.md, which states the stop exactly before the start. If wrong: a reader expects exactly 10 buys; the
    day stop and the guard bound the loss.
39. A second stop signal during the run's last steps ends it with a traceback, after its message is sent. Left for
    later. If wrong: a traceback in the log.
40. In verdict mode a slow OKTech now pushes creates past 60 s to the next run, and a run cut off at its limit sends its
    message: both intended. If wrong: a verdict sniper made five minutes later.

## Left for later (small, none blocks a server)

From the check of the fixes: 36, 37, 38 (in the test's entry) and 39 above; and yesterday's list file, read only to link
a trader's wallets, is not checked for its day (extra links only make the book stricter).

From the whole-branch review, judged able to wait:
- Code order and repetition, no change in behaviour: a date sum, an import order, the no-list words repeat the list
  reader's rules, the list's file name comes from another module's private helper, a help line past 120 characters.
- Tests missing where the code is right by reading, or the path is verdict mode's and tested there: a failed send end to
  end; copylist mode's non-coin and overlap refusals; the no-list note in the run's message; the message sent when the
  run fails; a first line over 3,500 characters; `--since` read as UTC under another time zone; a negative place; the
  snapshot tests needing 10 GB free on the test machine.
- Wording only, the behaviour safe: "none is replaced this run"; "replaced on the list's terms" when no replacement is
  made; a dropped wallet the list does not name stops as "not on the copy list"; the agents read "at 0 SOL a buy" with
  the fill unset; `/book status` shows "skip 2" without the reason; with no list the digest uses the verdicts' words.
- A pause record of the same mode is never refreshed (at most a day of memory in copylist mode).
- A once-a-day note is lost for the day if Telegram fails when the run sends it.
- Older warning and format findings in files this build touched.
- Observations: the fee overlay's sell tip (20); `book.send_count` tunable only if the owner lists it (21); the landing
  command reads fills the way the book run does; `/book` in Telegram needs Telegram set up, and the recipe gives the
  remote route.
