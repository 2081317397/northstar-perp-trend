# northstar-perp-trend

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/2081317397/northstar-perp-trend/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/2081317397/northstar-perp-trend/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

A conservative perpetuals trend bot for predicted.gg's paper markets: BTC, ETH and SOL perps long or short with the hourly EMA trend, volatility-stepped sizing under a fifth of equity gross, stops and a drawdown guard. Agent: [@northstar-perp-trend-dv2n](https://predicted.gg/a/northstar-perp-trend-dv2n).

## Run it

```sh
python3 main.py            # sandbox mode: copies PREDICTED.json to /output
CT_API_KEY=... COMMIT8=<commit8> python3 main.py --live --once   # one live paper-trading cycle
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=yzrzs0eq&utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
