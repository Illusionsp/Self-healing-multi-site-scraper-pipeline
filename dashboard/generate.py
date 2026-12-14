from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Dict

from jinja2 import Template

from config.settings import Settings
from core.models import utcnow
from storage.db import Database


DASHBOARD_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>Fleet Health & Market Intelligence</title>
  <style>
    :root { --bg:#0b1020; --card:#131a2e; --muted:#9fb0d0; --text:#e8eefc; --ok:#35d07f; --warn:#ffcc66; --bad:#ff6b6b; }
    body { margin:0; font-family: Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Arial; background:var(--bg); color:var(--text); }
    .wrap { max-width:1200px; margin:0 auto; padding:24px; }
    h1 { margin:0 0 8px 0; font-size:28px; }
    .sub { color:var(--muted); margin-bottom:20px; }
    .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap:16px; }
    .card { background:var(--card); border:1px solid rgba(255,255,255,0.06); border-radius:14px; padding:16px; box-shadow: 0 8px 24px rgba(0,0,0,0.25); }
    .k { color:var(--muted); font-size:12px; letter-spacing:.04em; text-transform:uppercase; }
    .v { font-size:28px; margin-top:6px; }
    .ok { color:var(--ok); } .warn { color:var(--warn); } .bad { color:var(--bad); }
    table { width:100%; border-collapse: collapse; margin-top:10px; }
    th, td { text-align:left; padding:10px 8px; border-bottom:1px solid rgba(255,255,255,0.08); font-size:13px; }
    th { color:var(--muted); font-weight:600; }
    .section { margin-top:18px; }
    .pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; background:rgba(255,255,255,0.08); }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Fleet Health & Market Intelligence</h1>
    <div class="sub">Generated at {{ generated_at }} (local time)</div>

    <div class="grid">
      <div class="card"><div class="k">Fleet Uptime (avg)</div><div class="v {{ 'ok' if uptime_avg >= 95 else ('warn' if uptime_avg >= 80 else 'bad') }}">{{ '%.2f'|format(uptime_avg) }}%</div></div>
      <div class="card"><div class="k">Completeness (avg)</div><div class="v {{ 'ok' if completeness_avg >= 90 else ('warn' if completeness_avg >= 70 else 'bad') }}">{{ '%.2f'|format(completeness_avg) }}%</div></div>
      <div class="card"><div class="k">Products Tracked</div><div class="v">{{ product_count }}</div></div>
      <div class="card"><div class="k">Heal Events</div><div class="v">{{ heal_count }}</div></div>
    </div>

    <div class="section card">
      <div class="k">Self-Healing Timeline</div>
      <table>
        <thead><tr><th>Time</th><th>Site</th><th>Tier</th><th>Reason</th><th>Success</th><th>Notes</th></tr></thead>
        <tbody>
        {% for h in heals %}
          <tr>
            <td class="mono">{{ h.created_at }}</td>
            <td>{{ h.site_id }}</td>
            <td><span class="pill">Tier {{ h.tier }}</span></td>
            <td>{{ h.reason }}</td>
            <td class="{{ 'ok' if h.success else 'bad' }}">{{ 'yes' if h.success else 'no' }}</td>
            <td>{{ h.notes }}</td>
          </tr>
        {% else %}
          <tr><td colspan="6">No heal events yet.</td></tr>
        {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="section card">
      <div class="k">Price Trends (latest records)</div>
      <table>
        <thead><tr><th>Scraped At</th><th>Site</th><th>Category</th><th>Price</th><th>Currency</th></tr></thead>
        <tbody>
        {% for p in prices[:30] %}
          <tr>
            <td class="mono">{{ p.scraped_at }}</td>
            <td>{{ p.site_id }}</td>
            <td>{{ p.category }}</td>
            <td>{{ '%.2f'|format(p.price) }}</td>
            <td>{{ p.currency }}</td>
          </tr>
        {% else %}
          <tr><td colspan="5">No price history yet.</td></tr>
        {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="section card">
      <div class="k">Category Distribution</div>
      <table>
        <thead><tr><th>Category</th><th>Count</th></tr></thead>
        <tbody>
        {% for cat, cnt in category_dist %}
          <tr><td>{{ cat }}</td><td>{{ cnt }}</td></tr>
        {% else %}
          <tr><td colspan="2">No data.</td></tr>
        {% endfor %}
        </tbody>
      </table>
    </div>

    <div class="section card">
      <div class="k">Recent Runs</div>
      <table>
        <thead><tr><th>ID</th><th>Site</th><th>Status</th><th>Pages</th><th>Sel Ver</th><th>Heals</th><th>Latency ms</th><th>Uptime %</th></tr></thead>
        <tbody>
        {% for r in runs[:20] %}
          <tr>
            <td class="mono">{{ r.id }}</td>
            <td>{{ r.site_id }}</td>
            <td>{{ r.status }}</td>
            <td>{{ r.pages_scraped }}</td>
            <td>{{ r.selector_version_used or '-' }}</td>
            <td>{{ r.heal_count }}</td>
            <td>{{ '%.1f'|format(r.latency_ms or 0) }}</td>
            <td>{{ '%.2f'|format(r.uptime_pct or 0) }}</td>
          </tr>
        {% else %}
          <tr><td colspan="8">No runs yet.</td></tr>
        {% endfor %}
        </tbody>
      </table>
    </div>

  </div>
</body>
</html>
"""


def generate_dashboard(settings: Settings, db: Database) -> Path:
    summary = db.fetch_summary()
    runs = summary["runs"]
    heals = summary["heals"]
    dom_events = summary["dom_events"]
    prices = summary["prices"]

    uptime_avg = 100.0
    if runs:
        uptime_avg = sum(float(r.get("uptime_pct") or 0) for r in runs) / max(len(runs), 1)

    # completeness from dom_events
    if dom_events:
        completeness_avg = (sum(float(d.get("completeness") or 0) for d in dom_events) / len(dom_events)) * 100.0
    else:
        completeness_avg = 100.0

    cat_counts = Counter([p.get("category") or "unknown" for p in prices])
    category_dist = sorted(cat_counts.items(), key=lambda x: x[1], reverse=True)

    html = Template(DASHBOARD_TEMPLATE).render(
        generated_at=utcnow().strftime("%Y-%m-%d %H:%M:%SZ"),
        uptime_avg=uptime_avg,
        completeness_avg=completeness_avg,
        product_count=summary.get("product_count", 0),
        heal_count=len(heals),
        heals=heals,
        prices=prices,
        category_dist=category_dist,
        runs=runs,
    )
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.dashboard_path.write_text(html, encoding="utf-8")
    return settings.dashboard_path