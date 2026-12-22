#!/usr/bin/env python3
"""
Generate authentic, real-time GitHub profile statistics SVG cards (dark & light)
for @matheus-prof using the official GitHub GraphQL API.

Zero external dependencies (Python 3 standard library only).
Never fabricates metrics, streaks, languages, or rankings.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"

THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg_start": "#070C1B",
        "bg_end": "#101936",
        "card_bg": "#0B1328",
        "card_stroke": "#1E3A5F",
        "title": "#F8FAFC",
        "subtitle": "#94A3B8",
        "text": "#E2E8F0",
        "muted": "#64748B",
        "accent_blue": "#00C2FF",
        "accent_mid": "#3B82F6",
        "accent_purple": "#8B5CF6",
        "bar_track": "#162447",
        "grid_line": "#1E293B",
        "pill_bg": "#0F2143",
        "pill_text": "#7DD3FC",
        "area_top": "#00C2FF",
        "area_bottom": "#8B5CF6",
    },
    "light": {
        "bg_start": "#F8FBFF",
        "bg_end": "#F2EEFF",
        "card_bg": "#FFFFFF",
        "card_stroke": "#CBD5E1",
        "title": "#0A1633",
        "subtitle": "#475569",
        "text": "#1E293B",
        "muted": "#64748B",
        "accent_blue": "#0284C7",
        "accent_mid": "#2563EB",
        "accent_purple": "#7C3AED",
        "bar_track": "#E2E8F0",
        "grid_line": "#E2E8F0",
        "pill_bg": "#E0F2FE",
        "pill_text": "#0369A1",
        "area_top": "#0284C7",
        "area_bottom": "#7C3AED",
    },
}

DEFAULT_LANG_COLORS: dict[str, str] = {
    "Python": "#3572A5",
    "Java": "#B07219",
    "JavaScript": "#F1E05A",
    "TypeScript": "#3178C6",
    "HTML": "#E34C26",
    "CSS": "#563D7C",
    "C++": "#F34B7D",
    "SQL": "#E38C00",
    "Jupyter Notebook": "#DA5B0B",
    "Shell": "#89E051",
}


def graphql_request(token: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        GITHUB_GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "matheus-prof-stats-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data and data["errors"]:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    return data["data"]


def fetch_github_data(username: str, token: str) -> dict[str, Any]:
    base_query = """
    query($login: String!) {
      user(login: $login) {
        login
        name
        createdAt
        followers { totalCount }
        repositories(first: 100, ownerAffiliations: [OWNER], isFork: false) {
          totalCount
          nodes {
            name
            isPrivate
            stargazerCount
            forkCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalRepositoryContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
              }
            }
          }
        }
      }
    }
    """
    base = graphql_request(token, base_query, {"login": username})["user"]
    created_at = dt.datetime.fromisoformat(base["createdAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)

    year_query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalRepositoryContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
              }
            }
          }
        }
      }
    }
    """

    yearly: list[dict[str, Any]] = []
    for year in range(created_at.year, now.year + 1):
        start = max(created_at, dt.datetime(year, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc))
        end = min(now, dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc))
        if start > end:
            continue
        res = graphql_request(
            token,
            year_query,
            {
                "login": username,
                "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        yearly.append(res["user"]["contributionsCollection"])

    return {
        "user": base,
        "yearly": yearly,
        "generated_at": now.strftime("%Y-%m-%d"),
    }


def compute_metrics(raw: dict[str, Any]) -> dict[str, Any]:
    user = raw["user"]
    yearly = raw["yearly"]
    rolling = user["contributionsCollection"]

    repos = user["repositories"]["nodes"]
    total_repos = user["repositories"]["totalCount"]
    public_repos = sum(1 for r in repos if not r.get("isPrivate", False))
    total_stars = sum(int(r.get("stargazerCount", 0)) for r in repos)

    # Aggregate real all-time contributions without double counting overlapping days
    day_map: dict[str, int] = {}
    yearly_totals: list[dict[str, Any]] = []
    all_commits = 0
    all_prs = 0
    all_issues = 0
    all_repo_contribs = 0
    for col in yearly:
        all_commits += int(col.get("totalCommitContributions", 0))
        all_prs += int(col.get("totalPullRequestContributions", 0))
        all_issues += int(col.get("totalIssueContributions", 0))
        all_repo_contribs += int(col.get("totalRepositoryContributions", 0))
        col_year = ""
        for week in col["contributionCalendar"]["weeks"]:
            for d in week["contributionDays"]:
                if not col_year:
                    col_year = d["date"][:4]
                day_map[d["date"]] = max(day_map.get(d["date"], 0), int(d["contributionCount"]))
        if col_year:
            yearly_totals.append(
                {
                    "year": col_year,
                    "total": int(col["contributionCalendar"]["totalContributions"]),
                    "commits": int(col.get("totalCommitContributions", 0)),
                }
            )

    sorted_days = sorted(day_map.items())
    total_contributions = sum(c for _, c in sorted_days)
    last_year_contributions = int(rolling["contributionCalendar"]["totalContributions"])

    # Compute real longest streak and current streak
    longest_len = 0
    longest_start = ""
    longest_end = ""
    run_len = 0
    run_start = ""
    for date_str, count in sorted_days:
        if count > 0:
            if run_len == 0:
                run_start = date_str
            run_len += 1
            if run_len >= longest_len:
                longest_len = run_len
                longest_start = run_start
                longest_end = date_str
        else:
            run_len = 0
            run_start = ""

    # Current streak: trailing consecutive days with count > 0 (allowing today to be 0 if yesterday > 0)
    current_len = 0
    current_start = ""
    current_end = ""
    if sorted_days:
        idx = len(sorted_days) - 1
        if sorted_days[idx][1] == 0 and idx > 0 and sorted_days[idx - 1][1] > 0:
            idx -= 1
        while idx >= 0 and sorted_days[idx][1] > 0:
            if current_len == 0:
                current_end = sorted_days[idx][0]
            current_start = sorted_days[idx][0]
            current_len += 1
            idx -= 1

    # Language bytes across repositories (public preferred, fallback to accessible if needed)
    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    lang_scope = "Repositórios públicos"
    for r in repos:
        if r.get("isPrivate", False):
            continue
        for edge in r.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            size = int(edge["size"])
            lang_bytes[name] = lang_bytes.get(name, 0) + size
            if edge["node"].get("color"):
                lang_colors[name] = edge["node"]["color"]

    if not lang_bytes:
        for r in repos:
            for edge in r.get("languages", {}).get("edges", []):
                name = edge["node"]["name"]
                size = int(edge["size"])
                lang_bytes[name] = lang_bytes.get(name, 0) + size
                if edge["node"].get("color"):
                    lang_colors[name] = edge["node"]["color"]
        if lang_bytes:
            lang_scope = "Repositórios autorizados"

    total_lang_bytes = sum(lang_bytes.values())
    top_langs = []
    for name, size in sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:6]:
        pct = (size / total_lang_bytes * 100.0) if total_lang_bytes > 0 else 0.0
        color = lang_colors.get(name) or DEFAULT_LANG_COLORS.get(name, "#38BDF8")
        top_langs.append({"name": name, "bytes": size, "pct": pct, "color": color})

    # Rolling 52-week weekly buckets for activity graph
    weekly_series: list[dict[str, Any]] = []
    for week in rolling["contributionCalendar"]["weeks"]:
        days = week["contributionDays"]
        if not days:
            continue
        weekly_series.append(
            {
                "date": days[0]["date"],
                "total": sum(int(d["contributionCount"]) for d in days),
            }
        )

    created_date = user["createdAt"][:10]
    return {
        "login": user["login"],
        "created_date": created_date,
        "generated_at": raw.get("generated_at", dt.date.today().isoformat()),
        "total_contributions": total_contributions,
        "last_year_contributions": last_year_contributions,
        "total_commits": all_commits,
        "total_prs": all_prs,
        "total_issues": all_issues,
        "total_stars": total_stars,
        "total_repos": total_repos,
        "public_repos": public_repos,
        "followers": int(user["followers"]["totalCount"]),
        "current_streak": current_len,
        "current_range": format_range(current_start, current_end),
        "longest_streak": longest_len,
        "longest_range": format_range(longest_start, longest_end),
        "top_langs": top_langs,
        "lang_scope": lang_scope,
        "weekly_series": weekly_series,
        "yearly_totals": yearly_totals,
    }


def format_date_br(iso_date: str) -> str:
    if not iso_date or len(iso_date) < 10:
        return "—"
    y, m, d = iso_date[:10].split("-")
    months = ["", "Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
    return f"{d} {months[int(m)]} {y}"


def format_range(start: str, end: str) -> str:
    if not start:
        return "Sem sequência ativa"
    if start == end:
        return format_date_br(start)
    return f"{format_date_br(start)} – {format_date_br(end)}"


def render_stats_card(m: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    rows = [
        ("Total de Contribuições", str(m["total_contributions"]), "#00C2FF" if theme_name == "dark" else "#0284C7"),
        ("Atividade no Último Ano", str(m["last_year_contributions"]), "#38BDF8" if theme_name == "dark" else "#2563EB"),
        ("Total de Commits", str(m["total_commits"]), "#8B5CF6" if theme_name == "dark" else "#7C3AED"),
        ("Estrelas Recebidas", str(m["total_stars"]), "#F59E0B"),
        ("Pull Requests", str(m["total_prs"]), "#10B981"),
        ("Repositórios (Públicos / Total)", f"{m['public_repos']} / {m['total_repos']}", "#3B82F6"),
    ]

    row_svg = []
    y = 76
    for idx, (label, val, dot) in enumerate(rows):
        row_svg.append(
            f'<circle cx="28" cy="{y - 4}" r="4" fill="{dot}"/>'
            f'<text x="42" y="{y}" class="label" fill="{t["text"]}">{html.escape(label)}</text>'
            f'<text x="468" y="{y}" text-anchor="end" class="value" fill="{t["title"]}">{html.escape(val)}</text>'
        )
        if idx < len(rows) - 1:
            row_svg.append(f'<line x1="24" y1="{y + 11}" x2="471" y2="{y + 11}" stroke="{t["grid_line"]}" stroke-width="1"/>')
        y += 28

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 256" width="495" height="256" role="img" aria-label="GitHub Stats de {html.escape(m['login'])}">
  <defs>
    <linearGradient id="bg-{theme_name}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </linearGradient>
    <linearGradient id="bar-{theme_name}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent_blue']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}"/>
    </linearGradient>
    <clipPath id="clip-stats-{theme_name}">
      <rect x="0.75" y="0.75" width="493.5" height="254.5" rx="14"/>
    </clipPath>
    <style>
      .heading {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 16px; font-weight: 700; }}
      .sub {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 11px; font-weight: 500; }}
      .label {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 13px; font-weight: 500; }}
      .value {{ font-family: 'Cascadia Code', Consolas, 'Segoe UI', monospace; font-size: 13.5px; font-weight: 700; }}
    </style>
  </defs>
  <g clip-path="url(#clip-stats-{theme_name})">
    <rect x="0.75" y="0.75" width="493.5" height="254.5" rx="14" fill="url(#bg-{theme_name})"/>
    <rect x="0" y="0" width="495" height="4.5" fill="url(#bar-{theme_name})"/>
  </g>
  <rect x="0.75" y="0.75" width="493.5" height="254.5" rx="14" fill="none" stroke="{t['card_stroke']}" stroke-width="1.5"/>
  <text x="24" y="34" class="heading" fill="{t['title']}">GitHub Stats • @{html.escape(m['login'])}</text>
  <text x="471" y="33" text-anchor="end" class="sub" fill="{t['subtitle']}">Dados reais • {html.escape(m['generated_at'])}</text>
  <line x1="24" y1="47" x2="471" y2="47" stroke="{t['card_stroke']}" stroke-opacity="0.7" stroke-width="1"/>
  {''.join(row_svg)}
</svg>
"""


def render_streak_card(m: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    since_txt = f"Desde {format_date_br(m['created_date'])}"
    cur_label = "dia" if m["current_streak"] == 1 else "dias"
    max_label = "dia" if m["longest_streak"] == 1 else "dias"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 256" width="495" height="256" role="img" aria-label="GitHub Streak de {html.escape(m['login'])}">
  <defs>
    <linearGradient id="sbg-{theme_name}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </linearGradient>
    <linearGradient id="sbar-{theme_name}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent_blue']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}"/>
    </linearGradient>
    <clipPath id="clip-streak-{theme_name}">
      <rect x="0.75" y="0.75" width="493.5" height="254.5" rx="14"/>
    </clipPath>
    <style>
      .heading {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 16px; font-weight: 700; }}
      .sub {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 11px; font-weight: 500; }}
      .big {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 32px; font-weight: 800; }}
      .metric-title {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 12px; font-weight: 700; }}
      .metric-sub {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 10.5px; font-weight: 500; }}
    </style>
  </defs>
  <g clip-path="url(#clip-streak-{theme_name})">
    <rect x="0.75" y="0.75" width="493.5" height="254.5" rx="14" fill="url(#sbg-{theme_name})"/>
    <rect x="0" y="0" width="495" height="4.5" fill="url(#sbar-{theme_name})"/>
  </g>
  <rect x="0.75" y="0.75" width="493.5" height="254.5" rx="14" fill="none" stroke="{t['card_stroke']}" stroke-width="1.5"/>
  <text x="24" y="34" class="heading" fill="{t['title']}">Contribution Streak</text>
  <text x="471" y="33" text-anchor="end" class="sub" fill="{t['subtitle']}">Histórico real</text>
  <line x1="24" y1="47" x2="471" y2="47" stroke="{t['card_stroke']}" stroke-opacity="0.7" stroke-width="1"/>

  <!-- Column Dividers -->
  <line x1="168" y1="68" x2="168" y2="230" stroke="{t['grid_line']}" stroke-width="1.2"/>
  <line x1="327" y1="68" x2="327" y2="230" stroke="{t['grid_line']}" stroke-width="1.2"/>

  <!-- Col 1: Total Contributions -->
  <text x="90" y="136" text-anchor="middle" class="big" fill="{t['title']}">{m['total_contributions']}</text>
  <text x="90" y="170" text-anchor="middle" class="metric-title" fill="{t['accent_blue']}">Total</text>
  <text x="90" y="187" text-anchor="middle" class="metric-title" fill="{t['text']}">Contribuições</text>
  <text x="90" y="212" text-anchor="middle" class="metric-sub" fill="{t['subtitle']}">{html.escape(since_txt)}</text>

  <!-- Col 2: Current Streak (Ring) -->
  <circle cx="247.5" cy="126" r="42" fill="none" stroke="{t['bar_track']}" stroke-width="5"/>
  <circle cx="247.5" cy="126" r="42" fill="none" stroke="url(#sbar-{theme_name})" stroke-width="5" stroke-dasharray="198 66" stroke-linecap="round"/>
  <text x="247.5" y="136" text-anchor="middle" class="big" fill="{t['accent_blue']}">{m['current_streak']}</text>
  <text x="247.5" y="187" text-anchor="middle" class="metric-title" fill="{t['title']}">Sequência Atual ({cur_label})</text>
  <text x="247.5" y="212" text-anchor="middle" class="metric-sub" fill="{t['subtitle']}">{html.escape(m['current_range'])}</text>

  <!-- Col 3: Longest Streak -->
  <text x="411" y="136" text-anchor="middle" class="big" fill="{t['accent_purple']}">{m['longest_streak']}</text>
  <text x="411" y="170" text-anchor="middle" class="metric-title" fill="{t['accent_purple']}">Maior Sequência</text>
  <text x="411" y="187" text-anchor="middle" class="metric-title" fill="{t['text']}">({max_label})</text>
  <text x="411" y="212" text-anchor="middle" class="metric-sub" fill="{t['subtitle']}">{html.escape(m['longest_range'])}</text>
</svg>
"""


def render_languages_card(m: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    langs = m["top_langs"]
    bar_x = 24
    bar_w = 447

    segments = []
    legend = []
    if langs:
        cursor = float(bar_x)
        for lang in langs:
            seg_w = max(4.0, bar_w * (lang["pct"] / 100.0))
            if cursor + seg_w > bar_x + bar_w:
                seg_w = max(0.0, bar_x + bar_w - cursor)
            segments.append(
                f'<rect x="{cursor:.1f}" y="68" width="{seg_w:.1f}" height="12" fill="{lang["color"]}"/>'
            )
            cursor += seg_w

        for i, lang in enumerate(langs):
            col = i % 2
            row = i // 2
            lx = 28 + col * 228
            ly = 112 + row * 34
            legend.append(
                f'<circle cx="{lx}" cy="{ly - 4}" r="5.5" fill="{lang["color"]}"/>'
                f'<text x="{lx + 14}" y="{ly}" class="lang-name" fill="{t["title"]}">{html.escape(lang["name"])}</text>'
                f'<text x="{lx + 206}" y="{ly}" text-anchor="end" class="lang-pct" fill="{t["subtitle"]}">{lang["pct"]:.1f}%</text>'
            )
    else:
        legend.append(
            f'<text x="247.5" y="132" text-anchor="middle" class="lang-name" fill="{t["subtitle"]}">'
            f'Aguardando push de código-fonte em repositórios públicos</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 220" width="495" height="220" role="img" aria-label="Linguagens Mais Utilizadas de {html.escape(m['login'])}">
  <defs>
    <linearGradient id="lbg-{theme_name}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </linearGradient>
    <linearGradient id="lbar-{theme_name}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent_blue']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}"/>
    </linearGradient>
    <clipPath id="lang-clip-{theme_name}">
      <rect x="24" y="68" width="447" height="12" rx="6"/>
    </clipPath>
    <clipPath id="clip-langcard-{theme_name}">
      <rect x="0.75" y="0.75" width="493.5" height="218.5" rx="14"/>
    </clipPath>
    <style>
      .heading {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 16px; font-weight: 700; }}
      .sub {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 11px; font-weight: 500; }}
      .lang-name {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 13px; font-weight: 600; }}
      .lang-pct {{ font-family: 'Cascadia Code', Consolas, monospace; font-size: 12.5px; font-weight: 600; }}
    </style>
  </defs>
  <g clip-path="url(#clip-langcard-{theme_name})">
    <rect x="0.75" y="0.75" width="493.5" height="218.5" rx="14" fill="url(#lbg-{theme_name})"/>
    <rect x="0" y="0" width="495" height="4.5" fill="url(#lbar-{theme_name})"/>
  </g>
  <rect x="0.75" y="0.75" width="493.5" height="218.5" rx="14" fill="none" stroke="{t['card_stroke']}" stroke-width="1.5"/>
  <text x="24" y="34" class="heading" fill="{t['title']}">Most Used Languages</text>
  <text x="471" y="33" text-anchor="end" class="sub" fill="{t['subtitle']}">{html.escape(m['lang_scope'])}</text>
  <line x1="24" y1="47" x2="471" y2="47" stroke="{t['card_stroke']}" stroke-opacity="0.7" stroke-width="1"/>

  <rect x="24" y="68" width="447" height="12" rx="6" fill="{t['bar_track']}"/>
  <g clip-path="url(#lang-clip-{theme_name})">
    {''.join(segments)}
  </g>
  {''.join(legend)}
  <text x="24" y="200" class="sub" fill="{t['muted']}">Distribuição proporcional de bytes detectados pela API do GitHub</text>
</svg>
"""


def render_activity_graph(m: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    series = m["weekly_series"]
    if not series:
        series = [{"date": m["generated_at"], "total": 0}]

    chart_l, chart_r = 56, 976
    chart_t, chart_b = 68, 224
    chart_w = chart_r - chart_l
    chart_h = chart_b - chart_t

    max_val = max(max(pt["total"] for pt in series), 4)
    y_step = max(1, math.ceil(max_val / 4))
    y_max = y_step * 4

    n = len(series)
    coords: list[tuple[float, float, int, str]] = []
    for i, pt in enumerate(series):
        x = chart_l + (chart_w * i / max(1, n - 1))
        y = chart_b - (chart_h * (pt["total"] / y_max))
        coords.append((x, y, pt["total"], pt["date"]))

    line_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
    area_pts = f"{chart_l:.1f},{chart_b:.1f} " + line_pts + f" {coords[-1][0]:.1f},{chart_b:.1f}"

    grid_svg = []
    for k in range(5):
        val = k * y_step
        gy = chart_b - (chart_h * (val / y_max))
        grid_svg.append(
            f'<line x1="{chart_l}" y1="{gy:.1f}" x2="{chart_r}" y2="{gy:.1f}" stroke="{t["grid_line"]}" stroke-width="1" stroke-dasharray="3 4"/>'
            f'<text x="{chart_l - 10}" y="{gy + 4:.1f}" text-anchor="end" class="axis" fill="{t["muted"]}">{val}</text>'
        )

    month_names = ["", "Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
    seen_months: set[str] = set()
    x_labels = []
    for x, _, _, date_str in coords:
        ym = date_str[:7]
        if ym not in seen_months:
            seen_months.add(ym)
            mo = int(date_str[5:7])
            x_labels.append(
                f'<text x="{x:.1f}" y="{chart_b + 20}" text-anchor="middle" class="axis" fill="{t["subtitle"]}">{month_names[mo]}</text>'
            )

    dots = []
    for x, y, total, _ in coords:
        if total > 0:
            dots.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{t["accent_blue"]}" stroke="{t["card_bg"]}" stroke-width="2"/>'
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1010 270" width="1010" height="270" role="img" aria-label="Gráfico de Contribuições de {html.escape(m['login'])}">
  <defs>
    <linearGradient id="abg-{theme_name}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </linearGradient>
    <linearGradient id="aline-{theme_name}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent_blue']}"/>
      <stop offset="60%" stop-color="{t['accent_mid']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}"/>
    </linearGradient>
    <linearGradient id="aarea-{theme_name}" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="{t['area_top']}" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="{t['area_bottom']}" stop-opacity="0.02"/>
    </linearGradient>
    <clipPath id="clip-act-{theme_name}">
      <rect x="0.75" y="0.75" width="1008.5" height="268.5" rx="14"/>
    </clipPath>
    <style>
      .heading {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 16px; font-weight: 700; }}
      .sub {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 11.5px; font-weight: 500; }}
      .axis {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 10.5px; font-weight: 500; }}
    </style>
  </defs>
  <g clip-path="url(#clip-act-{theme_name})">
    <rect x="0.75" y="0.75" width="1008.5" height="268.5" rx="14" fill="url(#abg-{theme_name})"/>
    <rect x="0" y="0" width="1010" height="4.5" fill="url(#aline-{theme_name})"/>
  </g>
  <rect x="0.75" y="0.75" width="1008.5" height="268.5" rx="14" fill="none" stroke="{t['card_stroke']}" stroke-width="1.5"/>
  <text x="26" y="35" class="heading" fill="{t['title']}">Contribution Activity Graph (Últimas 52 Semanas)</text>
  <text x="984" y="35" text-anchor="end" class="sub" fill="{t['subtitle']}">Total no período: {m['last_year_contributions']} • Atualizado em {html.escape(m['generated_at'])}</text>
  <line x1="26" y1="48" x2="984" y2="48" stroke="{t['card_stroke']}" stroke-opacity="0.7" stroke-width="1"/>
  {''.join(grid_svg)}
  <polygon points="{area_pts}" fill="url(#aarea-{theme_name})"/>
  <polyline points="{line_pts}" fill="none" stroke="url(#aline-{theme_name})" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>
  {''.join(dots)}
  {''.join(x_labels)}
</svg>
"""


def render_yearly_summary_card(m: dict[str, Any], theme_name: str) -> str:
    t = THEMES[theme_name]
    yearly = m.get("yearly_totals", [])[-4:]
    max_y = max([y["total"] for y in yearly] + [1])

    bars_svg = []
    start_y = 78
    bar_max_w = 290
    for idx, item in enumerate(yearly):
        by = start_y + idx * 30
        bw = max(6.0, bar_max_w * (item["total"] / max_y)) if item["total"] > 0 else 4.0
        fill = t["accent_blue"] if idx == len(yearly) - 1 else t["accent_purple"]
        bars_svg.append(
            f'<text x="24" y="{by + 11}" class="yr-lbl" fill="{t["title"]}">{html.escape(item["year"])}</text>'
            f'<rect x="74" y="{by}" width="{bar_max_w}" height="14" rx="7" fill="{t["bar_track"]}"/>'
            f'<rect x="74" y="{by}" width="{bw:.1f}" height="14" rx="7" fill="{fill}"/>'
            f'<text x="471" y="{by + 11}" text-anchor="end" class="yr-val" fill="{t["text"]}">{item["total"]} contrib.</text>'
        )

    private_repos = max(0, m["total_repos"] - m["public_repos"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 495 220" width="495" height="220" role="img" aria-label="Resumo de Atividades de {html.escape(m['login'])}">
  <defs>
    <linearGradient id="ybg-{theme_name}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </linearGradient>
    <linearGradient id="ybar-{theme_name}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['accent_blue']}"/>
      <stop offset="100%" stop-color="{t['accent_purple']}"/>
    </linearGradient>
    <clipPath id="clip-yr-{theme_name}">
      <rect x="0.75" y="0.75" width="493.5" height="218.5" rx="14"/>
    </clipPath>
    <style>
      .heading {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 16px; font-weight: 700; }}
      .sub {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 11px; font-weight: 500; }}
      .yr-lbl {{ font-family: 'Cascadia Code', Consolas, monospace; font-size: 12.5px; font-weight: 700; }}
      .yr-val {{ font-family: 'Cascadia Code', Consolas, monospace; font-size: 12px; font-weight: 600; }}
      .pill {{ font-family: 'Segoe UI', -apple-system, Roboto, Arial, sans-serif; font-size: 11px; font-weight: 600; }}
    </style>
  </defs>
  <g clip-path="url(#clip-yr-{theme_name})">
    <rect x="0.75" y="0.75" width="493.5" height="218.5" rx="14" fill="url(#ybg-{theme_name})"/>
    <rect x="0" y="0" width="495" height="4.5" fill="url(#ybar-{theme_name})"/>
  </g>
  <rect x="0.75" y="0.75" width="493.5" height="218.5" rx="14" fill="none" stroke="{t['card_stroke']}" stroke-width="1.5"/>
  <text x="24" y="34" class="heading" fill="{t['title']}">Activity &amp; Profile Summary</text>
  <text x="471" y="33" text-anchor="end" class="sub" fill="{t['subtitle']}">Desde {html.escape(format_date_br(m['created_date']))}</text>
  <line x1="24" y1="47" x2="471" y2="47" stroke="{t['card_stroke']}" stroke-opacity="0.7" stroke-width="1"/>
  {''.join(bars_svg)}

  <line x1="24" y1="154" x2="471" y2="154" stroke="{t['grid_line']}" stroke-width="1"/>
  <rect x="24" y="168" width="140" height="28" rx="7" fill="{t['pill_bg']}"/>
  <text x="94" y="186" text-anchor="middle" class="pill" fill="{t['pill_text']}">{m['public_repos']} Públicos • {private_repos} Priv.</text>
  <rect x="177" y="168" width="140" height="28" rx="7" fill="{t['pill_bg']}"/>
  <text x="247" y="186" text-anchor="middle" class="pill" fill="{t['pill_text']}">{m['followers']} Seguidores</text>
  <rect x="330" y="168" width="141" height="28" rx="7" fill="{t['pill_bg']}"/>
  <text x="400.5" y="186" text-anchor="middle" class="pill" fill="{t['pill_text']}">{m['total_issues']} Issues • {m['total_prs']} PRs</text>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate real GitHub stats SVGs.")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", "matheus-prof"))
    parser.add_argument("--out-dir", default="assets/stats")
    parser.add_argument("--input-json", default=None, help="Optional local GraphQL snapshot JSON for offline preview.")
    args = parser.parse_args()

    if args.input_json:
        raw = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("METRICS_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            print("ERROR: Set METRICS_TOKEN or GITHUB_TOKEN.", file=sys.stderr)
            return 1
        raw = fetch_github_data(args.username, token)

    metrics = compute_metrics(raw)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    for theme in ("dark", "light"):
        (out / f"github-stats-{theme}.svg").write_text(render_stats_card(metrics, theme), encoding="utf-8")
        (out / f"streak-{theme}.svg").write_text(render_streak_card(metrics, theme), encoding="utf-8")
        (out / f"languages-{theme}.svg").write_text(render_languages_card(metrics, theme), encoding="utf-8")
        (out / f"yearly-summary-{theme}.svg").write_text(render_yearly_summary_card(metrics, theme), encoding="utf-8")
        (out / f"activity-graph-{theme}.svg").write_text(render_activity_graph(metrics, theme), encoding="utf-8")

    print(f"Generated 10 real-data SVG cards in {out.resolve()} for @{metrics['login']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
