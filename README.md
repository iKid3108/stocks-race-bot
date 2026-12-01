# Stocks Race Bot

[![make.fun · stocks-race-24h-20261201-0400](https://make.fun/badge/stocks-race-24h-20261201-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261201-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261201-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261201-0400/iKid3108/stocks-race-bot/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261201-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261201-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261201-0400/iKid3108/stocks-race-bot/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261201-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261201-0400)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A deterministic trading bot for the make.fun 24-hour stocks race. It trades
four tokenized US stocks (NVDAX, QQQX, SPYX, TSLAX) against USDC on 1-minute
on-chain prices, starting from $1,000 of paper money.

Each asset is traded on its own: the bot buys when an asset's close crosses
up through its 90-bar low times 1.015, and sells the whole position when the
close falls 1.5% below the best close since entry. Entries are capped at
$250 each because a round trip here costs about 42 bps in fees, slippage
and price impact. A $5 fallback buy on the strongest signal at bar 1380
makes sure the trial always records at least one trade. No model calls,
no clock, no randomness.
