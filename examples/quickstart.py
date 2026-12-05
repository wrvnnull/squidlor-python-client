"""Runnable quickstart against the live Squidlor API (no key needed).

    python examples/quickstart.py
"""

from squidlor import SquidlorApiError, SquidlorClient


def main() -> None:
    with SquidlorClient() as client:
        info = client.service_info()
        print(f"{info.name} {info.version} — chains: {', '.join(info.chains)}")

        feeds = client.list_feeds()
        print(f"\n{feeds.count} feeds on chain {feeds.chain_id}:")
        for feed in feeds.feeds:
            if feed.median is not None:
                print(
                    f"  {feed.pair:<10} {feed.median} "
                    f"({feed.healthy_count}/{feed.total_sources} sources healthy)"
                )
            else:
                print(f"  {feed.pair:<10} unavailable: {feed.peek_error}")

        value = client.get_value("BTC/USD")
        print(f"\nBTC/USD on-chain median: {value.value} (raw {value.value_raw})")

        tick = client.get_price("BTC")
        print(f"BTC realtime (off-chain) median: {tick.price} via {sorted(tick.venues)}")

        history = client.get_history("BTC/USD", interval="1h", limit=3)
        print("\nLast hourly medians:")
        for point in history.points:
            print(f"  {point.ts}  {point.median}")

        print(
            "\nRate limit after these calls: "
            f"{client.last_response.rate_remaining}/{client.last_response.rate_limit} "
            f"remaining, tier={client.last_response.tier}"
        )


if __name__ == "__main__":
    try:
        main()
    except SquidlorApiError as err:
        print(f"API error {err.status} ({err.code}): {err.message}")
        raise SystemExit(1) from err
