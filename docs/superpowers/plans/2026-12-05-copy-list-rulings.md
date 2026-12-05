# The copy list: every decision made while building it (5 Dec 2026)

The copy list (`snipetech copylist`; plan `2026-12-05-copy-list.md` in this folder, spec
`docs/superpowers/specs/2026-12-05-copy-list-design.md`) was built task by task by helpers. Each task was reviewed, then
the whole branch once, then one round of fixes. Where the plan, the spec or the research left something open, or was
wrong, the session that ran the build decided and wrote it down. This page lists all of those decisions, grouped by
task and in the order they were made within each, each with what it costs if it is wrong. The code and its tests
carry them; this page says why.

## Before the first task (conflicts between the plan's tasks)

1. No separate worktree: helpers commit only their own files, the session only docs. If wrong: a stray file in one
   commit, visible and revertible.
2. The trades table gains a transaction id (`cid`): Task 2 defines it empty, Task 3 fills it. If wrong: none.
3. `o` is the order inside a slot (vendor files: their row; tape: block place, then event); after the block-order repair
   the rows' order is the block order and `o` is not used again. If wrong: copies placed wrongly inside a block.
4. The transaction index keeps the research's own field names (`tx`, `key`, `tf`, `tl`, `blast`, `tg`), which its
   copy passes use. If wrong: none.
5. `day_copies` takes the PumpSwap trades as their own type, and a `day`: leader buys are kept inside the day, because
   the files also hold the next day's first hour. If wrong: that hour's copies counted on two days.
6. Task 5 also changes the vendor reader and the block order (PumpSwap trades and their order). If wrong: none.
7. Tolerance against the research is 2e-5 SOL (it stores nets as 32-bit floats). If wrong: a test that cannot see a
   difference below 2e-5 SOL.
8. The data's end: copies whose sale falls after the last slot loaded are left out and counted (the research cut at a
   fixed time). If wrong: none; the count is reported.
9. A race's gap is counted as the research counted it: the coin's transactions between our place and the first one
   that completes the curve; 0 means none. If wrong: races mispriced in the paper.
10. The paper takes off only the checked penalty, which already holds the bid above 0.003; a race that fails costs the
    bid and a transaction fee. If wrong: the bid counted twice, or not at all.
11. Copies in one slot are tied by the copies table's own order (by wallet address); the research tied them by a hash
    order the repo cannot reproduce. If wrong: the files'-order paper differs a little from the research's.
12. The choice of wallets uses the strict net one trade behind the leader, launch copies at their launch place, as
    the research chose. If wrong: a different list.
13. `build --source tape` arrives in Task 9; until then the build refuses it with a plain message. If wrong: none.
14. `build D` writes D's pairs and uses the stored pairs of the days before D; `list` uses the copies only. If wrong:
    none.
15. Rows of the scan that found no conflict (companions as addresses on both sides; Tasks 5 and 6, and 8 and 10,
    editing one file in turn; the plan's own consistency) needed no decision.

## Tasks 4 to 7: companions, copies, the mixed reading, the list and the paper

16. A day's counts are one table: a row per (leader, follower) pair and one row per leader with no follower, holding
    the leader's coin count. An empty follower cannot be mistaken for a wallet. If wrong: the pairs file's layout
    changes, one function on each side.
17. "No big buyer" is -1, never 0, because 0 is a real wallet's code. If wrong: a false pair with that wallet.
18. The pairs test asks for exact equality with the research's own run on the test slice, stronger than the plan's
    "a subset". If wrong: none.
19. A pair is a companion when it shares at least the larger of 5 coins and half the leader's coins over the days given;
    a leader missing on a day still sums what it has (the research's rule). If wrong: other companions, so other copies.
20. The caller passes each completed coin's first completing slot; the copies load the PumpSwap trades of every coin
    that completed and pick the graduated copies' pools themselves. If wrong: one extra filter.
21. PumpSwap repricing keys rows only by pool and slot, as the research did. If wrong: a pool's rows chained wrongly.
22. Companion addresses map to the day's wallet codes; an address absent from the day is ignored. If wrong: none; such
    a wallet cannot be copied that day.
23. A launch copy is one whose leader bought in the coin's create slot; a coin whose create row is not in the files
    never gives one. If wrong: a launch copy whose create row the files lack stays in the paper.
24. A race (gap 0) is a copy whose coin's first completing transaction comes right after our own place; false when the
    coin does not complete before the sale. If wrong: launch-copy races mispriced, rarely.
25. The data's end is the table's last slot; copies whose sale falls after it are counted (`left_out_data_end`). If
    wrong: none (0 on the test slice).
26. That count is taken before "once while held". If wrong: it reads a little high.
27. Between PumpSwap pools of equal size, the smaller pool code wins (the research's sort was unstable). If wrong:
    none measured (no tie on the test slice or 20 Nov).
28. PumpSwap rows without a pool are dropped: a missing pool cannot be sold into (the research grouped them as one
    pool). If wrong: a copy the research priced on those rows differs.
29. The mixed reading only (the spec leaves out the SOL reading); graduated and mayhem coins take the strict value after
    PumpSwap repricing, in the research's order. If wrong: those copies valued the wrong way.
30. The plan's test "mixed equals strict when nothing follows" was wrong: with nothing after us, the mixed reading sells
    back into a curve that holds our own buy. A hand-computed test replaces it; 20 Nov matches the research exactly.
    If wrong: none.
31. The choice: the window's rows one trade behind, launch copies at their launch place, rows with no strict value
    dropped; listed when copies and mean pass the rule; sorted by summed value, ties by address. If wrong: another list.
32. "Once while held" keeps the research's rule: a coin is bought again only when a copy's leader slot is more than
    48 slots after the kept copy's. One wallet per trader (the one with the most window copies) is done in the paper.
    If wrong: one signature differs from the plan.
33. The paper's value of a copy is its mixed 1 SOL net plus the penalty; a race that fails costs the bid and a fee; it
    reports totals and the five largest traders' share. If wrong: see 65, which changed the penalty.
34. Two wallets are one trader when they share enough (coin, slot) buys, by count and by share of the smaller wallet;
    groups join through shared members; the id is the smallest address. If wrong: traders split or merged; only the
    one-wallet-per-trader paper and the five traders' share move.
35. The paper leaves launch copies out (valued at the launch place for the choice only) and counts them, because the
    checked penalty was measured outside create blocks. If wrong: the paper omits launch copies a live copier could
    still buy, where they lose; the count shows how many.
36. That count covers only the wallets the paper keeps. If wrong: one reported count.

## Task 8: files and commands

37. `--day` takes a date, `today` or `yesterday` (UTC). If wrong: none.
38. The vendor build reads the day's curve hours plus the next day's first (25 hours, as the research), PumpSwap hours
    plus the next day's first two; a missing hour is named, never guessed. If wrong: none.
39. `build D` runs reader, block order, transactions, pairs (written), companions from stored pairs before D,
    completions, PumpSwap and copies (written), and names the companion days used. If wrong: none.
40. `list D` (default the 7-day +0.10 rule) writes the listed wallets and the five largest traders' share; `paper D`
    chooses each rule from its own window and needs no list file. If wrong: none.
41. Task 8 offered only the vendor source; Task 9 added the tape. If wrong: none.
42. `list` reads no pairs files: the copies already carry their day's companions. If wrong: none.
43. Every file is written whole or not at all (a temporary file, then a rename): a build cut short leaves nothing that
    reads as the day. If wrong: none.
44. `copylist build` runs at low priority like every research job, so the tape recorder keeps the processor; `list`
    and `paper` are light. If wrong: a slower build.
45. A few plain lines by default, one JSON object with `--json`, as every other command. If wrong: none.
46. The paper file holds, per rule, the window days found and missing, the listed count, the trader groups and both
    papers; the list file, the listed wallets and the five largest traders. If wrong: none.

## Task 9: the tape reader and the check

47. The tape reader sorts rows exactly as the vendor reader (coin, slot, order). If wrong: the two sources disagree.
48. A day needs trades up to 01:00 the next day; the build reads the hourly database copy and refuses a day it does not
    cover; the timer was set to 05:47 UTC. Corrected by 68 and 69, replaced by 72. If wrong: the day's list 5.5 hours
    late.
49. Rows without a known block place are not counted: the table does not say how a place was found. Rows sort by
    (coin, slot, place, signature, event) and the repair reorders a block whose order breaks the reserves. If wrong: a
    stretch recorded from logs could place copies wrongly; `copylist check` on a recorded day would show it.
50. A coin is mayhem when any of its rows says so (a coin created on an earlier day has no create row on the tape). If
    wrong: none on the vendor's files, which mark creates only.
51. The tape gives one PumpSwap pool per coin (the migration's pool, else the coin), each row's state before taken from
    the previous row's after. If wrong: a coin on two pools at once mixes them.
52. The tape build reads only the hourly copy (or `--db`), never the live database; hours with no curve row are named.
    Corrected by 69. If wrong: none beyond 69.
53. The recorder now stores the curve's real SOL after each trade (`trades.r_quote_after`); the tape reader uses it,
    else 30 SOL under the virtual reserve on standard coins, and leaves mayhem copies unpriced. If wrong: one recorder
    column; about 3 % of copies (mayhem) unpriced on tapes recorded before it.
54. A launch gives a create row only when its coin trades on the curve in the window. If wrong: 2.9 % fewer curve rows
    than the vendor's (creates never traded); no copy changes.
55. Each PumpSwap pool gets one opening row with its state before its first trade. If wrong: 41 of 1,702 graduated
    copies a day priced on that state, a little high when the first block's sellers land ahead of us.
56. The recorder writes its prune cutoff, and the tape build refuses a day that starts before it. If wrong: one key in
    the record; a by-hand build of an old day is refused.
57. No change for the few dozen rows at each hour's edge that differ between the vendor and the tape (the docs say so).
    If wrong: none.
58. The real SOL is empty (NULL) when not recorded; a recorded 0 is an emptied curve. Without it, a coin is mayhem when
    its launch says so or a recorded swap is off the standard 30 SOL by more than 0.001 SOL. If wrong: none found.
59. The column's place, a difference below the check's 0.001 SOL and the prune bound were accepted as built. If wrong:
    none.
60. No change for the last gap: a mayhem coin recorded before 5 Dec with no launch on the tape reads as standard. If
    wrong: such a coin priced as standard, as before this work.
61. The block-order repair may start a suspect block from a pool's opening row; the curve's repair is unchanged. If
    wrong: a vendor pool whose create row is first in its slot and whose first block breaks is priced in file order.
62. A sale due before a pool's first slot is priced after that slot's last row, as the research priced it. If wrong:
    none beyond the research's own way.
63. With no migration on the tape, the opening row sits at the first trade's slot (a pool's first swap is in its create
    slot in 64 % of pools and always within 5 slots). If wrong: when the recorder missed a migration, a sale in those
    0 to 5 slots is priced after the first block.

## Task 10: the timer, the penalty, the companions

64. The timer ran `build yesterday`, then `list today`, then `paper yesterday`. Replaced by 72. If wrong: none now.
65. The paper's penalty is -0.0503, the checked penalty without the completion races, and each race is priced as a
    failed buy: the research's -0.056 already holds the races, so keeping it would count them twice. If wrong: the
    paper's level moves about 1.7 SOL a day; the lists do not change.
66. The build uses the stored pairs of the 28 days before the day (the research used at most 26), so a server's memory
    stays bounded (3.6 GB at 24 days and growing). If wrong: a habit seen only more than 28 days ago is forgotten.
67. The plan keeps showing -0.056 as a dated record; the spec carries -0.0503 and why. If wrong: a reader of the plan
    alone sees the old penalty.

## The whole-branch review and its fixes

68. The 05:47 timer (48) rested on wrong facts: the database copy is taken about every 3 hours by the operator round
    and takes 41 to 69 minutes, and a recorder gap was not refused. So the daily job was redesigned (70 to 73). If
    wrong: none beyond the record.
69. "A missing copy stops the build until the next copy" (52) understated it: the day was lost, since nothing rebuilt
    it. The hourly catch-up (72) removes that. If wrong: none beyond the record.
70. A day whose recorder holes add up to more than an hour (3600 s) is refused before a lab slot is taken. Up to that,
    copies whose stretch from the leader's buy to our sale touches a hole are left out and counted, and so are
    graduated copies without PumpSwap coverage; list and paper name a partial day. If wrong: the hour may drop a usable
    day or keep a thinned one (one constant to change), and a few priceable copies near holes are dropped.
71. Missing vendor hours inside the day are holes under the same rule; a missing first hour of the next day stays the
    data's end. If wrong: a vendor day missing two or more hours is refused instead of built partial.
72. `copylist daily` runs hourly at :47: it builds each of the last five days that has no copies (oldest first, a
    refused day skipped), rewrites today's list when a day was built or the list is missing, and papers each built day.
    If wrong: an early list is written from six days until yesterday lands (its window says so), and a refused day is
    retried cheaply every hour for five days.
73. `deploy/setup.sh` switches the copy list's timer on at every run: it trades nothing, reads no key, and a list needs
    days of history. If wrong: lists are built before the first-day check confirms the tape; nobody acts on them until
    that check.
74. Read errors become a plain error where they arise (vendor reader, tape reader) instead of being caught broadly. If
    wrong: an unforeseen error still prints a traceback.
75. The name `copylist` stays, next to `snipetech oktech copylist` (OKTech copy snipers): each help text names the
    other, and so does the architecture section. If wrong: an agent could still confuse the two.
76. The review's smaller points that can wait (among them a faster companion count) are left for later: the 28-day
    window holds the build near 4 GB, and the rest are plain refusals or test-only. If wrong: a later session does them.
77. The random test of "once while held" against the research's loop is kept, with a fixed seed. If wrong: a few lines
    of test.

## The re-review of the fixes (18:31): six small points, decided without a second round of fixes

The re-review found every finding of the whole-branch review fixed and nothing new that matters. Its six small points
are left as they are and listed under "Left for later" with their fixes:

78. Today's list can miss a day built by hand after the hourly run listed today, or by a run that dies between its
    build and its list; a paper is not rewritten when a day of its window arrives later. The normal path rewrites the
    list (tested), the list names the window days it found, and the next day's list has the day. If wrong: one day's
    list built from six days of seven.
79. `copylist daily` counts any error of the build as a refusal and still succeeds, so a bug in the build would show
    only in its output. The first-day checks in docs/architecture.md now say which refusals are the tape's own. If
    wrong: a broken build goes unseen until someone reads the output.
80. A missing vendor hour is a hole from the hour on, though the vendor's hour files start a few seconds early. Only
    `copylist check` and builds by hand read vendor files. If wrong: a copy at such a hole's edge is kept and priced
    without those seconds of trades.
81. The lab slot's "give way" mark can be overwritten by another waiting job and deleted by the one that gets a slot;
    this was already so between qualify and the strategy search, and the copy list adds a third job that waits. If
    wrong: now and then a waiting qualify run waits longer.
82. coverage.py imports the whole lab for one constant, and its first line still says it needs numpy and pyarrow only.
    If wrong: 70 ms more to import and one stale line.
83. A name is reused inside `copylist check` after its first use. It works as written. If wrong: none.
84. The README's line "papers the days it built" is corrected: the run papers each day of the five that has copies but
    no paper. If wrong: none.
85. `remote update` installs no unit file, so a server updated by it alone keeps an old unit until `deploy/setup.sh`
    runs once. No change: a new server runs setup.sh through `deploy/bootstrap.sh`. If wrong: an old server would need
    one setup.sh run.

## Left for later (small, none blocks a server)

From the re-review, with the fix each needs:
- 78: rewrite today's list (and a paper) when its window days found differ from the copies stored for its window.
- 79: give the refusals their own error type (the readers' errors and the checks before the lab slot), and let any
  other error fail the unit.
- 80: start each vendor hole a minute before its hour.
- 81: in `analysis/lab_lock.py`, mark only when no fresh mark exists and remove only one's own mark.
- 82: take `SELL_SLOT_SECS` from a light module, or define it in coverage.py; fix its first line.
- 83: rename the second `keys` in `copylist check`.

From the whole-branch review, judged able to wait:
- Companion pairs go through Python lists and dictionaries; the 28-day window holds a build near 4 GB, and a numpy
  version would be lighter and faster.
- The tape build checks the copy's end and prune cutoff before it takes a lab slot; if a new copy replaces it while it
  waits, it reads a copy it never checked (harmless: a newer copy only covers more).
- `copylist check` would keep the last of two rows with the same key without saying so (the copies cannot hold two
  after "once while held").
- A coverage record that is not valid JSON stops the build without naming the file.
- The vendor reader decodes signatures row by row when a file has no short signature column (about 18 s a day).
- The rest are test-only, naming or speed points.
