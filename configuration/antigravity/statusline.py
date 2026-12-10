#!/usr/bin/env python3
"""Custom Antigravity CLI status line showing context, quotas, git, and model."""

import json
import os
import re
import subprocess
import sys

# Standard 16-color ANSI codes (respect terminal themes like Solarized Dark).
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
GRAY = "\033[90m"

ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def format_tokens(count: float) -> str:
    n = max(0.0, float(count))
    if n >= 1_000_000:
        val = n / 1_000_000.0
        return f"{val:.1f}M" if val < 10 else f"{val:.0f}M"
    if n >= 1_000:
        val = n / 1_000.0
        return f"{val:.0f}k" if val >= 10 else f"{val:.1f}k"
    return f"{int(round(n))}"


def format_duration(seconds: float | int | None) -> str:
    if seconds is None:
        return ""
    secs = int(max(0, round(float(seconds))))
    if secs <= 0:
        return ""
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{days}d{hours}h" if hours > 0 else f"{days}d"
    if hours > 0:
        return f"{hours}h{mins}m" if mins > 0 else f"{hours}h"
    return f"{max(1, mins)}m"


def get_git_branch(data: dict) -> tuple[str, bool]:
    vcs = data.get("vcs") or {}
    branch = vcs.get("branch") or ""
    dirty = bool(vcs.get("dirty"))
    if branch:
        return branch, dirty

    ws = data.get("workspace") or {}
    cwd = ws.get("current_dir") or ws.get("project_dir") or data.get("cwd") or ""
    if not cwd or not os.path.isdir(cwd):
        return "", False

    try:
        res = subprocess.run(
            ["git", "-C", cwd, "symbolic-ref", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=0.3,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            branch = res.stdout.strip()
        else:
            res = subprocess.run(
                ["git", "-C", cwd, "rev-parse", "--short", "HEAD"],
                capture_output=True,
                text=True,
                timeout=0.3,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                branch = res.stdout.strip()
    except Exception:
        return "", False

    if branch and "dirty" not in vcs:
        try:
            st = subprocess.run(
                ["git", "-C", cwd, "status", "--porcelain", "--untracked-files=no"],
                capture_output=True,
                text=True,
                timeout=0.3,
                check=False,
            )
            dirty = st.returncode == 0 and bool(st.stdout.strip())
        except Exception:
            dirty = False
    return branch, dirty


def format_context(data: dict) -> str:
    cw = data.get("context_window") or {}
    size = cw.get("context_window_size") or 0
    used_pct = cw.get("used_percentage")
    if used_pct is None:
        total_in = cw.get("total_input_tokens") or 0
        total_out = cw.get("total_output_tokens") or 0
        used_tokens = total_in + total_out
        used_pct = (used_tokens * 100.0 / size) if size > 0 else 0.0
    else:
        used_pct = float(used_pct)
        used_tokens = (used_pct / 100.0) * size if size > 0 else 0.0

    if used_pct >= 85:
        color = RED
    elif used_pct >= 60:
        color = YELLOW
    else:
        color = CYAN

    pct_str = f"{used_pct:.0f}%" if used_pct >= 10 else f"{used_pct:.1f}%"
    if size > 0:
        detail = f"{format_tokens(used_tokens)}/{format_tokens(size)}"
        return f"{DIM}ctx{RESET} {color}{BOLD}{pct_str}{RESET} {GRAY}({detail}){RESET}"
    return f"{DIM}ctx{RESET} {color}{BOLD}{pct_str}{RESET}"


def quota_color(remaining_pct: float) -> str:
    if remaining_pct <= 20:
        return RED
    if remaining_pct <= 50:
        return YELLOW
    return GREEN


def select_quota_buckets(data: dict) -> list[tuple[str, dict]]:
    quota = data.get("quota")
    if not isinstance(quota, dict) or not quota:
        return []

    active = [
        (k, v)
        for k, v in quota.items()
        if isinstance(v, dict) and not v.get("disabled")
    ]
    if not active:
        return []

    model = data.get("model") or {}
    model_text = f"{model.get('id', '')} {model.get('display_name', '')}".lower()

    # Prefer buckets matching the active model family (e.g. gemini-* vs 3p-*).
    family = None
    token_groups: list[tuple[str, ...]] = []
    if "gemini" in model_text or "orchestrator" in model_text:
        family = "gemini"
        token_groups = [("gemini",)]
    elif "claude" in model_text or "anthropic" in model_text:
        family = "3p"
        token_groups = [("claude",), ("3p", "third_party", "third-party")]
    elif "gpt" in model_text or "openai" in model_text:
        family = "3p"
        token_groups = [("gpt",), ("3p", "third_party", "third-party")]

    matched = active
    for tokens in token_groups:
        fam_matches = [
            (k, v)
            for k, v in active
            if any(tok in k.lower() for tok in tokens)
        ]
        if fam_matches:
            matched = fam_matches
            # If both pro and flash buckets exist for Gemini, narrow to the active tier
            # while keeping shared weekly buckets (which omit the tier name).
            if family == "gemini":
                tier = "flash" if "flash" in model_text else ("pro" if "pro" in model_text else None)
                if tier:
                    other = "pro" if tier == "flash" else "flash"
                    narrowed = [
                        (k, v)
                        for k, v in fam_matches
                        if tier in k.lower() or other not in k.lower()
                    ]
                    if narrowed:
                        matched = narrowed
            break

    return matched


def classify_bucket(key: str, info: dict) -> tuple[int, str]:
    lk = key.lower()
    reset_s = info.get("reset_in_seconds")
    if any(tok in lk for tok in ("5h", "5hr", "five", "short", "session")):
        return (0, "5h")
    if any(tok in lk for tok in ("week", "7d", "wk")):
        return (1, "wk")
    if isinstance(reset_s, (int, float)):
        if reset_s <= 21_600:
            return (0, "5h")
        if reset_s > 86_400:
            return (1, "wk")
    short = re.sub(r"^(gemini|claude|gpt|3p|third[-_]?party)[-_]?", "", lk) or lk
    return (2, short)


def format_quotas(data: dict) -> list[str]:
    buckets = select_quota_buckets(data)
    if not buckets:
        return []

    classified = []
    for key, info in buckets:
        order, label = classify_bucket(key, info)
        classified.append((order, label, key, info))
    classified.sort(key=lambda item: (item[0], item[2]))

    parts: list[str] = []
    for _order, label, _key, info in classified:
        frac = info.get("remaining_fraction")
        amt = info.get("remaining_amount")
        reset = format_duration(info.get("reset_in_seconds"))
        reset_suffix = f" {GRAY}[{reset}]{RESET}" if reset else ""
        if isinstance(frac, (int, float)):
            pct = max(0.0, min(100.0, float(frac) * 100.0))
            col = quota_color(pct)
            pct_str = f"{pct:.0f}%"
            parts.append(f"{DIM}{label}{RESET} {col}{BOLD}{pct_str}{RESET}{reset_suffix}")
        elif amt is not None:
            parts.append(f"{DIM}{label}{RESET} {GREEN}{BOLD}{amt}{RESET}{reset_suffix}")
    return parts


def format_right_side(data: dict) -> str:
    items: list[str] = []

    mode = data.get("cycle_mode") or ""
    if mode:
        mode_color = GREEN if mode == "auto" else (CYAN if mode == "plan" else YELLOW)
        items.append(f"{mode_color}{mode}{RESET}")

    model = data.get("model") or {}
    display_name = model.get("display_name") or model.get("id") or ""
    effort = model.get("effort") or ""
    if display_name:
        items.append(f"{MAGENTA}{display_name}{RESET}")
    if effort and f"({effort.lower()})" not in display_name.lower():
        items.append(f"{GRAY}{effort}{RESET}")

    return f" {GRAY}·{RESET} ".join(items)


def main() -> None:
    raw = sys.stdin.read().strip()
    data = json.loads(raw) if raw else {}
    if not isinstance(data, dict):
        data = {}

    left_parts: list[str] = []

    branch, dirty = get_git_branch(data)
    if branch:
        star = f"{YELLOW}*{RESET}" if dirty else ""
        left_parts.append(f"{BLUE}{branch}{RESET}{star}")

    left_parts.append(format_context(data))
    left_parts.extend(format_quotas(data))

    sep = f" {GRAY}│{RESET} "
    left = sep.join(p for p in left_parts if p)
    right = format_right_side(data)

    # Leave a small margin for TUI outer padding so the right side never wraps.
    raw_width = int(data.get("terminal_width") or 0)
    width = max(0, raw_width - 4)
    if right and width > 0:
        gap = width - visible_len(left) - visible_len(right)
        if gap >= 2:
            print(f"{left}{' ' * gap}{right}")
            return
    if right:
        print(f"{left}{sep}{right}")
    else:
        print(left)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("")
