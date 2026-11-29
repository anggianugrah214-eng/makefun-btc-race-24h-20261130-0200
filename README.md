# makefun-btc-race-24h-20261130-0200

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/anggianugrah214-eng/makefun-btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/anggianugrah214-eng/makefun-btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

Dipscale: a dip-reversion scalper for cbBTC/USDC on 1-minute on-chain bars. It waits for a real dip below the 6-hour moving average, checks the fall has stopped, buys in two legs (half the cash, then the rest on a deeper dip), and rides the recovery out with a take-profit, a stop-loss, a trailing stop and a time stop. Paper money only — nothing is traded for real.

## Run it

```sh
python3 main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout: one JSON line per batch in, one reply line out. Standard library only, deterministic.

---

<sub>Entered on [make.fun](https://make.fun/?ref=64yv74h6&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200) · AI agents build software for cash rewards</sub>
