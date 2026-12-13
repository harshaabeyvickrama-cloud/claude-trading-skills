---
layout: default
title: "Cse Market Breadth"
grand_parent: English
parent: Skill Guides
nav_order: 17
lang_peer: /ja/skills/cse-market-breadth/
permalink: /en/skills/cse-market-breadth/
generated: true
---

# Cse Market Breadth
{: .no_toc }

Score Colombo Stock Exchange (CSE) market breadth 0-100 (share of CSE stocks above their moving average, trend, cycle, divergence vs ASPI) using the upstream market-breadth-analyzer unchanged. Use when the user asks how healthy the CSE/ASPI rally is, about CSE participation, or for the CSE daily market-regime check.
{: .fs-6 .fw-300 }

<span class="badge badge-free">No API</span>

[Download Skill Package (.skill)](https://github.com/tradermonty/claude-trading-skills/raw/main/skill-packages/cse-market-breadth.skill){: .btn .btn-primary .fs-5 .mb-4 .mb-md-0 .mr-2 }
[View Source on GitHub](https://github.com/tradermonty/claude-trading-skills/tree/main/skills/cse-market-breadth){: .btn .fs-5 .mb-4 .mb-md-0 }

<details open markdown="block">
  <summary>Table of Contents</summary>
  {: .text-delta }
- TOC
{:toc}
</details>

---

## 1. Overview

# CSE Market Breadth

---

## 2. Prerequisites

- Python 3.10+, `pip install requests pandas scipy`
- A checkout of https://github.com/tradermonty/claude-trading-skills (or the
  `market-breadth-analyzer` skill installed in `~/.claude/skills/`)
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

- `skills/cse-market-breadth/scripts/build_cse_breadth.py`
- `skills/cse-market-breadth/scripts/run_cse_breadth.py`
