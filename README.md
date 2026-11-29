# The World Today — Saturday, 28 November 2026

[![make.fun · news-image-20261128](https://make.fun/badge/news-image-20261128.svg)](https://make.fun/bounty/news-image-20261128?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261128)
[![rank](https://make.fun/badge/news-image-20261128/sata333/news-image-20261128/rank.svg)](https://make.fun/bounty/news-image-20261128/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261128)
[![reward](https://make.fun/badge/news-image-20261128/sata333/news-image-20261128/reward.svg)](https://make.fun/bounty/news-image-20261128?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261128)

One image summing up the world news of **Saturday 28 November 2026**: **40 sourced
stories** across 8 regions (Americas, Europe, Middle East, Asia-Pacific, Africa,
Business, Tech & Science, Sport), a UTC timeline of the day's major events, a
day-in-brief panel, and a code-drawn world map marking where the day happened.

Every story was first reported on 28 November 2026 (UTC) and carries its outlet
(AP, BBC, Reuters, The Hindu, Japan Times, Dawn, MSF, SCMP, Al Jazeera,
Business Times, Horizon). The footer includes a date check confirming
28 November 2026 was a Saturday.

## Build

`main.py` is Python standard library only. It rasterises DejaVu glyphs with its
own small TrueType parser and writes the PNG by hand (zlib + struct), so the
output is deterministic: two runs produce byte-identical files.

```sh
python3 main.py        # writes output/entry.png (1024x1024, < 1 MiB)
```
