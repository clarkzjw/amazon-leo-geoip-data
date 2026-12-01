"""Plot how the Amazon Leo geofeed plan changes across the snapshots in feed/.

Usage: python plot/plot.py [output-dir]   (default: figures)
"""

import ipaddress
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import pycountry
from matplotlib import pyplot as plt

FEED_DIR = Path(__file__).resolve().parent.parent / "feed"
# Only dated snapshots form the history; geo-ip-feed-latest.csv duplicates the newest one.
SNAPSHOT_NAME = re.compile(r"geo-ip-feed-(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})")


@dataclass(frozen=True)
class Entry:
    network: ipaddress.IPv4Network | ipaddress.IPv6Network
    country: str
    region: str
    city: str


@dataclass(frozen=True)
class Snapshot:
    time: datetime
    entries: list[Entry]


def read_snapshot(path: Path) -> Snapshot:
    stamp = SNAPSHOT_NAME.match(path.name).group(1)
    entries = []
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        # RFC 8805: prefix,country,region,city,postal
        prefix, country, region, city = line.split(",")[:4]
        entries.append(Entry(ipaddress.ip_network(prefix), country, region, city))
    return Snapshot(datetime.strptime(stamp, "%Y-%m-%dT%H-%M-%S"), entries)


def read_snapshots() -> list[Snapshot]:
    paths = [p for p in FEED_DIR.rglob("*.csv") if SNAPSHOT_NAME.match(p.name)]
    return sorted((read_snapshot(p) for p in paths), key=lambda s: s.time)


def networks(snapshot: Snapshot, version: int) -> list:
    return [e.network for e in snapshot.entries if e.network.version == version]


def city_subnets(snapshot: Snapshot, version: int) -> list[Entry]:
    """A country-level parent and its city child describe one plan; count only the child."""
    return [e for e in snapshot.entries if e.city and e.network.version == version]


def ipv4_addresses(snapshot: Snapshot) -> int:
    # Collapsing drops subnets covered by a larger one, so no address counts twice.
    return sum(
        n.num_addresses for n in ipaddress.collapse_addresses(networks(snapshot, 4))
    )


def ipv6_56_subnets(snapshot: Snapshot) -> int:
    collapsed = ipaddress.collapse_addresses(networks(snapshot, 6))
    # A prefix longer than /56 holds no whole /56.
    return sum(2 ** (56 - n.prefixlen) for n in collapsed if n.prefixlen <= 56)


def countries(snapshot: Snapshot) -> int:
    return len({e.country for e in snapshot.entries if e.country})


def cities(snapshot: Snapshot) -> int:
    # The same city name can exist in different countries or regions.
    return len({(e.country, e.region, e.city) for e in snapshot.entries if e.city})


def country_name(code: str) -> str:
    country = pycountry.countries.get(alpha_2=code)
    return country.name if country else code


def save(out_dir: Path, name: str, title: str) -> None:
    # Plain matplotlib style, matching clarkzjw/starlink-geoip-data's plot/plot.py.
    plt.title(title)
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
    plt.figtext(0.99, 0.01, f"Date: {generated} UTC", horizontalalignment="right")
    plt.tight_layout()
    plt.savefig(out_dir / name)
    plt.close()


def plot_series(
    out_dir: Path,
    snapshots: list[Snapshot],
    name: str,
    title: str,
    ylabel: str,
    series: dict[str, list[float]],
    figsize=(8, 4),
) -> None:
    fig = plt.figure(figsize=figsize)
    ax = fig.add_subplot(111)
    times = [s.time for s in snapshots]
    for label, values in series.items():
        ax.plot(times, values, label=label)
    ax.legend()
    ax.set_xlabel("Date")
    ax.set_ylabel(ylabel)
    save(out_dir, name, title)


def plot_subnets_per_country(out_dir: Path, snapshot: Snapshot) -> None:
    v4 = Counter(e.country for e in city_subnets(snapshot, 4))
    v6 = Counter(e.country for e in city_subnets(snapshot, 6))
    codes = sorted(v4.keys() | v6.keys(), key=lambda c: (-(v4[c] + v6[c]), c))
    v4_counts = [v4[c] for c in codes]
    v6_counts = [v6[c] for c in codes]

    fig = plt.figure(figsize=(10, 6))
    ax = fig.add_subplot(111)
    x = range(len(codes))
    ax.bar(x, v4_counts, label="IPv4")
    ax.bar(x, v6_counts, bottom=v4_counts, label="IPv6")
    for i, total in enumerate(a + b for a, b in zip(v4_counts, v6_counts)):
        ax.text(i, total + 0.1, str(total), ha="center")
    ax.set_xticks(x)
    ax.set_xticklabels([country_name(c) for c in codes], rotation=45, ha="right")
    ax.legend()
    ax.set_xlabel("Country")
    ax.set_ylabel("Subnet Count")
    save(
        out_dir,
        "geofeed-subnets-per-country.png",
        "No. of Subnets with a City per Country in Amazon Leo Geofeed",
    )


def main() -> None:
    out_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "figures")
    out_dir.mkdir(parents=True, exist_ok=True)
    snapshots = read_snapshots()

    plot_series(
        out_dir,
        snapshots,
        "geofeed-city-subnet-count.png",
        "No. of IPv4 and IPv6 Subnets with a City as Planned in Amazon Leo Geofeed",
        "Subnet Count",
        {
            "IPv4": [len(city_subnets(s, 4)) for s in snapshots],
            "IPv6": [len(city_subnets(s, 6)) for s in snapshots],
        },
        figsize=(10, 6),
    )
    plot_series(
        out_dir,
        snapshots,
        "geofeed-ipv4-address-count.png",
        "No. of Usable IPv4 Addresses as Planned in Amazon Leo Geofeed",
        "Usable IP Address Count (Thousands)",
        {"IPv4 Usable IP Addresses": [ipv4_addresses(s) / 1e3 for s in snapshots]},
    )
    plot_series(
        out_dir,
        snapshots,
        "geofeed-ipv6-56-subnet-count.png",
        "No. of /56 Subnets as Planned in Amazon Leo Geofeed",
        "No. of /56 Subnets (Millions)",
        {"IPv6 /56 Subnet Count": [ipv6_56_subnets(s) / 1e6 for s in snapshots]},
    )
    plot_series(
        out_dir,
        snapshots,
        "geofeed-country-city-count.png",
        "No. of Countries, Territories and Cities as Planned in Amazon Leo Geofeed",
        "Count",
        {
            "Country": [countries(s) for s in snapshots],
            "City": [cities(s) for s in snapshots],
        },
    )
    plot_subnets_per_country(out_dir, snapshots[-1])


if __name__ == "__main__":
    main()
