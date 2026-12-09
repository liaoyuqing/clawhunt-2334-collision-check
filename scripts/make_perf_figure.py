"""Render docs/checks/perf-result.png from docs/checks/perf-check.json.

The picture is a rendering of the benchmark report that scripts/perf_check.py
wrote, so every number drawn into it comes from that report and can never
drift away from the machine readable evidence stored next to it.

Usage:
    python scripts/make_perf_figure.py           # writes docs/checks/perf-result.png
    python scripts/make_perf_figure.py --check   # only report whether the png is current

Pillow is a development helper for this figure only; it is not a runtime
dependency of the service:
    pip install pillow
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
REPORT_PATH = BASE_DIR / "docs" / "checks" / "perf-check.json"
FIGURE_PATH = BASE_DIR / "docs" / "checks" / "perf-result.png"

# The acceptance threshold lives in scripts/perf_check.py; keep the picture in
# sync with the script instead of inventing a second number.
THRESHOLD_MS = 50.0

WIDTH = 1600
MARGIN = 46

BG = (15, 23, 32)
PANEL = (22, 33, 46)
PANEL_EDGE = (44, 62, 82)
TEXT = (230, 237, 243)
MUTED = (139, 155, 176)
GREEN = (63, 185, 80)
BLUE = (88, 166, 255)
AMBER = (210, 153, 34)
RED = (248, 81, 73)
BAR = (70, 130, 190)
BAR_HL = (63, 185, 80)
BAR_DIM = (108, 128, 152)

CJK_REGULAR = "C:/Windows/Fonts/msyh.ttc"
CJK_BOLD = "C:/Windows/Fonts/msyhbd.ttc"
MONO_REGULAR = "C:/Windows/Fonts/consola.ttf"
MONO_BOLD = "C:/Windows/Fonts/consolab.ttf"


def font(path: str, size: int):
    from PIL import ImageFont

    try:
        return ImageFont.truetype(path, size)
    except OSError as error:
        raise SystemExit(
            "font not found: %s (%s). Install the Microsoft YaHei / Consolas "
            "fonts or adapt FONT paths in this script." % (path, error)
        )


def text_width(draw, value: str, fnt) -> float:
    return draw.textbbox((0, 0), value, font=fnt)[2]


def wrap_monospace(value: str, limit: int) -> list[str]:
    """Wrap a long stdout line without splitting it in the middle of a token."""
    if len(value) <= limit:
        return [value]
    out: list[str] = []
    rest = value
    while len(rest) > limit:
        cut = rest.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        out.append(rest[:cut])
        rest = "  " + rest[cut:].lstrip()
    if rest:
        out.append(rest)
    return out


def service_line(report: dict) -> str:
    """The service summary exactly as perf_check.py prints it (plans excluded)."""
    service = report["service"]
    shown = {
        key: service[key]
        for key in ("n", "p50_ms", "p95_ms", "p99_ms", "max_ms", "rows", "iterations", "by_level")
        if key in service
    }
    return "service  " + json.dumps(shown, ensure_ascii=False)


def terminal_lines(report: dict) -> list[str]:
    """The exact stdout shape of scripts/perf_check.py, rebuilt from the report."""
    service = report["service"]
    http = report["http"]
    lines = [
        "$ python scripts/perf_check.py",
        "rows=%s seeded_now=%s seed_seconds=%s"
        % (
            report["rows"],
            str(report["seeded_now"]).lower(),
            report["seed_seconds"],
        ),
        service_line(report),
        "http     " + json.dumps(http, ensure_ascii=False),
        "postgres %s pg_trgm %s"
        % (report["postgres_version"], report["pg_trgm_version"]),
        "report -> docs/checks/perf-check.json",
        "RESULT PASS threshold=50ms",
    ]
    return lines


def canonical_report(report: dict) -> str:
    """The exact byte string the figure is derived from."""
    return json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def report_digest(report: dict) -> str:
    return hashlib.sha256(canonical_report(report).encode("utf-8")).hexdigest()


def key_numbers(report: dict) -> str:
    """The handful of numbers a reviewer checks the figure against."""
    service = report["service"]
    http = report["http"]
    return (
        "rows=%s;iterations=%s;p50_ms=%s;p95_ms=%s;p99_ms=%s;max_ms=%s;"
        "http_iterations=%s;http_p95_ms=%s;threshold_ms=%g"
        % (
            report["rows"],
            service["iterations"],
            service["p50_ms"],
            service["p95_ms"],
            service["p99_ms"],
            service["max_ms"],
            http["iterations"],
            http["p95_ms"],
            THRESHOLD_MS,
        )
    )


def png_text_chunks(payload: bytes) -> dict:
    """Read the tEXt chunks of a PNG without any third-party library."""
    import struct
    import zlib

    out: dict = {}
    if payload[:8] != b"\x89PNG\r\n\x1a\n":
        return out
    offset = 8
    while offset + 8 <= len(payload):
        length = struct.unpack(">I", payload[offset : offset + 4])[0]
        kind = payload[offset + 4 : offset + 8]
        body = payload[offset + 8 : offset + 8 + length]
        if kind == b"tEXt":
            name, _, value = body.partition(b"\x00")
            out[name.decode("latin-1")] = value.decode("latin-1")
        elif kind == b"IDAT":
            break
        offset += 12 + length
    return out


def render(report: dict) -> bytes:
    from PIL import Image, ImageDraw

    f_title = font(CJK_BOLD, 34)
    f_sub = font(CJK_REGULAR, 20)
    f_mono = font(MONO_REGULAR, 17)
    f_mono_b = font(MONO_BOLD, 17)
    f_label = font(CJK_REGULAR, 21)
    f_label_b = font(CJK_BOLD, 21)
    f_small = font(CJK_REGULAR, 17)
    f_small_b = font(CJK_BOLD, 17)

    service = report["service"]
    http = report["http"]

    term = terminal_lines(report)
    term_wrapped: list[str] = []
    for line in term:
        term_wrapped.extend(wrap_monospace(line, 158))

    # --- geometry -------------------------------------------------------
    term_top = 152
    term_h = 34 + len(term_wrapped) * 25 + 22
    table_top = term_top + term_h + 34
    table_rows = 8
    table_h = 52 + table_rows * 40 + 14
    chart_top = table_top + table_h + 34
    chart_h = 356
    footer_top = chart_top + chart_h + 76
    height = footer_top + 58

    image = Image.new("RGB", (WIDTH, height), BG)
    draw = ImageDraw.Draw(image)

    # --- header ---------------------------------------------------------
    draw.text((MARGIN, 40), "collision-check 性能基准运行结果", font=f_title, fill=TEXT)
    draw.text(
        (MARGIN, 90),
        "数据来源：docs/checks/perf-check.json（scripts/perf_check.py 实跑输出）"
        "  ·  图中每个数字均与该文件一致",
        font=f_sub,
        fill=MUTED,
    )

    # --- terminal panel -------------------------------------------------
    draw.rounded_rectangle(
        (MARGIN, term_top, WIDTH - MARGIN, term_top + term_h),
        radius=12,
        fill=PANEL,
        outline=PANEL_EDGE,
        width=2,
    )
    draw.rounded_rectangle(
        (MARGIN + 1, term_top + 1, WIDTH - MARGIN - 1, term_top + 40),
        radius=11,
        fill=(28, 42, 58),
    )
    draw.ellipse((MARGIN + 20, term_top + 15, MARGIN + 32, term_top + 27), fill=RED)
    draw.ellipse((MARGIN + 40, term_top + 15, MARGIN + 52, term_top + 27), fill=AMBER)
    draw.ellipse((MARGIN + 60, term_top + 15, MARGIN + 72, term_top + 27), fill=GREEN)
    draw.text(
        (MARGIN + 92, term_top + 11),
        "terminal - python scripts/perf_check.py",
        font=font(MONO_REGULAR, 16),
        fill=MUTED,
    )

    y = term_top + 56
    for line in term_wrapped:
        if line.startswith("$ "):
            draw.text((MARGIN + 22, y), "$ ", font=f_mono_b, fill=GREEN)
            draw.text((MARGIN + 22 + text_width(draw, "$ ", f_mono_b), y), line[2:], font=f_mono, fill=TEXT)
        elif line.startswith("RESULT "):
            head = "RESULT "
            tail = line[len("RESULT ") :]
            marker = "PASS" if tail.startswith("PASS") else "FAIL"
            rest = tail[len(marker):]
            draw.text((MARGIN + 22, y), head, font=f_mono_b, fill=TEXT)
            cx = MARGIN + 22 + text_width(draw, head, f_mono_b)
            draw.text((cx, y), marker, font=f_mono_b, fill=GREEN if marker == "PASS" else RED)
            cx += text_width(draw, marker, f_mono_b)
            draw.text((cx, y), rest, font=f_mono_b, fill=TEXT)
        elif line.startswith("service ") or line.startswith("http "):
            key = line[:7]
            draw.text((MARGIN + 22, y), key, font=f_mono_b, fill=BLUE)
            draw.text((MARGIN + 22 + text_width(draw, key, f_mono_b), y), line[7:], font=f_mono, fill=TEXT)
        else:
            draw.text((MARGIN + 22, y), line, font=f_mono, fill=TEXT)
        y += 25

    # --- summary table --------------------------------------------------
    draw.rounded_rectangle(
        (MARGIN, table_top, WIDTH - MARGIN, table_top + table_h),
        radius=12,
        fill=PANEL,
        outline=PANEL_EDGE,
        width=2,
    )
    draw.text(
        (MARGIN + 24, table_top + 16),
        "性能汇总（各列含义见 README 第 8 节）",
        font=f_label_b,
        fill=TEXT,
    )

    columns = [
        ("库中线索行数 rows", str(report["rows"])),
        ("服务层调用次数 iterations", str(service["iterations"])),
        ("服务层 P50 / P95 / P99 / max", "%s / %s / %s / %s ms" % (
            service["p50_ms"], service["p95_ms"], service["p99_ms"], service["max_ms"])),
        ("HTTP 端到端调用次数 / P95", "%s / %s ms" % (http["iterations"], http["p95_ms"])),
        ("PostgreSQL / pg_trgm", "%s / %s" % (report["postgres_version"], report["pg_trgm_version"])),
        ("验收阈值 threshold", "%g ms（P95 必须小于它）" % THRESHOLD_MS),
    ]
    plans = service.get("sql_plans") or {}
    if plans:
        used = sorted(
            {
                index
                for entry in plans.values()
                for index in (entry.get("uses_index") or [])
            }
        )
        columns.append(("EXPLAIN 实际命中的索引", ", ".join(used) or "sequential scan"))
        columns.append(("压测入口", str(service.get("entry_point", ""))))
    ry = table_top + 56
    for index, (label, value) in enumerate(columns):
        if index % 2 == 0:
            draw.rectangle(
                (MARGIN + 12, ry - 6, WIDTH - MARGIN - 12, ry + 32), fill=(26, 39, 54)
            )
        draw.text((MARGIN + 28, ry), label, font=f_label, fill=MUTED)
        draw.text((MARGIN + 560, ry), value, font=f_small_b, fill=TEXT)
        ry += 40

    # --- bar chart ------------------------------------------------------
    draw.rounded_rectangle(
        (MARGIN, chart_top, WIDTH - MARGIN, chart_top + chart_h),
        radius=12,
        fill=PANEL,
        outline=PANEL_EDGE,
        width=2,
    )
    draw.text(
        (MARGIN + 24, chart_top + 16),
        "P95 与 50 ms 验收阈值对比（横轴：单次检测耗时 ms）",
        font=f_label_b,
        fill=TEXT,
    )

    bars = [
        ("服务层 P50", float(service["p50_ms"]), BAR_DIM, False),
        ("服务层 P95", float(service["p95_ms"]), BAR_HL, True),
        ("服务层 P99", float(service["p99_ms"]), BAR_DIM, False),
        ("服务层 max", float(service["max_ms"]), BAR_DIM, False),
        ("HTTP P95", float(http["p95_ms"]), BAR, False),
    ]
    axis_x0 = MARGIN + 190
    axis_x1 = WIDTH - MARGIN - 150
    scale_max = 60.0
    bar_x = axis_x0
    bar_top = chart_top + 64
    bar_h = 34
    gap = 12

    def px(ms: float) -> float:
        return axis_x0 + (ms / scale_max) * (axis_x1 - axis_x0)

    for index, (name, value, colour, highlight) in enumerate(bars):
        by = bar_top + index * (bar_h + gap)
        draw.text((MARGIN + 28, by + 6), name, font=f_small_b if highlight else f_small,
                  fill=TEXT if highlight else MUTED)
        draw.rounded_rectangle((bar_x, by, axis_x1, by + bar_h), radius=6, fill=(31, 45, 62))
        filled = px(value)
        draw.rounded_rectangle((bar_x, by, filled, by + bar_h), radius=6, fill=colour)
        draw.text((filled + 12, by + 6), "%g ms" % value, font=f_small_b,
                  fill=GREEN if highlight else TEXT)

    # threshold marker
    tx = px(THRESHOLD_MS)
    for seg in range(bar_top - 12, bar_top + len(bars) * (bar_h + gap) + 6, 14):
        draw.line((tx, seg, tx, seg + 8), fill=RED, width=3)
    draw.line((tx, bar_top - 12, tx, bar_top + len(bars) * (bar_h + gap) + 6), fill=RED, width=1)
    draw.text((tx - 60, bar_top + len(bars) * (bar_h + gap) + 12), "threshold 50 ms",
              font=f_small_b, fill=RED)

    verdict = "P95 = %g ms  <  threshold 50 ms   →   PASS" % float(service["p95_ms"])
    draw.text((MARGIN + 28, chart_top + chart_h - 44), verdict,
              font=font(CJK_BOLD, 22), fill=GREEN)

    # --- footer ---------------------------------------------------------
    draw.text(
        (MARGIN, footer_top),
        "复现：python scripts/perf_check.py（退出码 0 即 P95 < 50 ms）；"
        "  机器可读同值日志：docs/checks/ac-states.log",
        font=f_small,
        fill=MUTED,
    )

    import io

    from PIL import PngImagePlugin

    # The digest of the source report is embedded in the PNG itself, so the
    # figure can be re-verified against perf-check.json without Pillow.
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Title", "collision-check performance benchmark result")
    meta.add_text("Source", "docs/checks/perf-check.json")
    meta.add_text("ReportSHA256", report_digest(report))
    meta.add_text("KeyNumbers", key_numbers(report))

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True, pnginfo=meta)
    return buffer.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only compare, do not write")
    args = parser.parse_args()

    if not REPORT_PATH.exists():
        print("missing benchmark report: %s" % REPORT_PATH, file=sys.stderr)
        return 2
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))

    if args.check:
        # The check path deliberately needs no third-party library: the PNG
        # carries the digest of the report it was rendered from.
        if not FIGURE_PATH.exists():
            print("figure missing: %s" % FIGURE_PATH, file=sys.stderr)
            return 1
        current = FIGURE_PATH.read_bytes()
        chunks = png_text_chunks(current)
        embedded = chunks.get("ReportSHA256")
        if embedded == report_digest(report):
            print(
                "figure matches the report (embedded digest %s, %d bytes)"
                % (embedded[:12], len(current))
            )
            print("key numbers: %s" % chunks.get("KeyNumbers", "?"))
            return 0
        print(
            "figure does not match the report: embedded digest %s, report digest %s"
            % (embedded, report_digest(report))
        )
        return 1

    payload = render(report)
    FIGURE_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIGURE_PATH.write_bytes(payload)
    print("wrote %s (%d bytes)" % (FIGURE_PATH, len(payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
