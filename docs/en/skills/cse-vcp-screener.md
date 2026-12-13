---
layout: default
title: "Cse VCP Screener"
grand_parent: English
parent: Skill Guides
nav_order: 18
lang_peer: /ja/skills/cse-vcp-screener/
permalink: /en/skills/cse-vcp-screener/
generated: true
---

# Cse VCP Screener
{: .no_toc }

Screen Colombo Stock Exchange (CSE) stocks for Minervini Volatility Contraction Patterns (Stage 2 trend template, contracting bases, pivots, breakouts) using the upstream vcp-screener with CSE data and ASPI as the benchmark. Use when the user wants CSE swing candidates, VCP or tight-base setups, or breakout watchlists on the CSE.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/cse-vcp-screener.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/cse-vcp-screener){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

# CSE VCP Screener

---

## 2. Prerequisites

- Python 3.10+, `pip install requests`
- A claude-trading-skills checkout (or `vcp-screener` in `~/.claude/skills/`)
- Network access to www.cse.lk

---

## 3. Quick Start

Invoke this skill by describing your analysis needs to Claude.

---

## 4. Workflow

See the skill's SKILL.md for the complete workflow.

---

## 5. Resources

**Scripts:**

- `skills/cse-vcp-screener/scripts/screen_cse_vcp.py`
